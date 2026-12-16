"""The internet: websites in Edge, and answers in the chat (weather, web search, reading pages). Every
connection goes only to a checked public address, redirects included."""
import base64
import html
import http.client
import ipaddress
import json
import os
import re
import socket
import urllib.error
import urllib.request
from urllib.parse import quote_plus

import indexer
import permissions
import settings


def open_website(url: str = "", search: str = "", play: bool = False):
    """Open a website in Microsoft Edge, or search on it. url: an address ("youtube.com", "https://…") or a site name.
    search: what to look for there: url "youtube", search "Shape of You Ed Sheeran" opens YouTube's results for that
    song. play=True (with url "youtube"): plays the top result straight away: for "play …", "put on …".
    With only search, it shows a web search in Edge. Only when the user asks to open, show or play something: to answer a
    question use weather or web_search instead. Asks the user first."""
    play = play and bool(search)
    if play:
        url = "youtube"
    if search:
        site = next((k for k in settings.SEARCH if k in url.lower()), "") if url else "bing"
        target = settings.SEARCH[site] + quote_plus(search) if site else settings.SEARCH["bing"] + quote_plus(f"{search} site:{url}")
    else:
        has_scheme = "://" in url or re.match(r"[a-z]+:(?!\d)", url, re.I)  # javascript:…, but not localhost:3000
        target = url if has_scheme else "https://" + (url if "." in url or ":" in url else url + ".com")
    if not re.match(r"https?://[^\s\"]+$", target):
        return "only web addresses (http or https) can be opened"
    if edge_private():
        return permissions.REFUSED
    if not permissions.CONFIRM(f"play the top YouTube result for “{search}” in Edge" if play else f"open {target} in Edge"):
        return permissions.NO
    hit = play and settings.ONLINE and top_video(search)  # after Allow: nothing goes to YouTube before (offline: the results)
    if hit:
        target = hit[0]
    edge(target)
    if hit:
        return f"playing “{hit[1]}” ({target})"
    return f"opened {target}" + (" (couldn't read YouTube's results, so they're shown instead of playing one)" if play else "")


def edge_private():
    return indexer.private(os.path.join(os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Edge\User Data"), settings.EDGE_PROFILE))


def edge(url):
    """Opens a web address in Edge, in EDGE_PROFILE (never a private profile: then nothing opens)."""
    if re.match(r"https?://[^\s\"]+$", url) and not edge_private():
        os.startfile("msedge", arguments=f'--profile-directory="{settings.EDGE_PROFILE}" "{url}"')


def top_video(search):
    """(watch URL, title) of YouTube's first result (ads aren't videoRenderers), or None if its page couldn't be read."""
    req = urllib.request.Request(settings.SEARCH["youtube"] + quote_plus(search),
                                 headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            page = r.read().decode("utf-8", "replace")
    except OSError:
        return None
    # ponytail: reads the JSON inside YouTube's page; if YouTube changes it, open_website falls back to the results
    m = re.search(r'"videoRenderer":\{"videoId":"([\w-]{11})".*?"title":\{"runs":\[\{"text":"((?:[^"\\]|\\.)*)"', page, re.S)
    return m and ("https://www.youtube.com/watch?v=" + m[1], json.loads(f'"{m[2]}"'))


BROWSER = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                         "Chrome/120 Safari/537.36", "Accept-Language": "en"}


class NotPublic(OSError):
    """An address on this PC or the home network: the internet tools never go there."""


def public_ip(host):
    """The address to connect to for host, if every address it has is on the public internet; else NotPublic."""
    try:
        ips = {ipaddress.ip_address(a[4][0].split("%")[0]) for a in socket.getaddrinfo(host, None)}
    except (OSError, ValueError) as e:
        raise OSError(f"couldn't find {host} ({e})") from None
    if not ips or not all(ip.is_global and not ip.is_multicast for ip in ips):
        raise NotPublic(f"{host} isn't on the public internet")
    return str(min(ips, key=lambda ip: ip.version))  # IPv4 first


class PublicOnly:
    """Connects to the address public_ip checked, for every connection, so redirects are checked too, and a second
    DNS answer can't swap in another address."""
    def connect(self):
        self.sock = socket.create_connection((public_ip(self.host), self.port), self.timeout)


class PublicHTTP(PublicOnly, http.client.HTTPConnection):
    pass


class PublicHTTPS(PublicOnly, http.client.HTTPSConnection):
    def connect(self):
        super().connect()
        self.sock = self._context.wrap_socket(self.sock, server_hostname=self.host)


class PublicHTTPHandler(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(PublicHTTP, req)


class PublicHTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(PublicHTTPS, req, context=self._context)


# ponytail: a proxy on the home network would be refused too; allow its address here if one is ever needed
INTERNET = urllib.request.build_opener(PublicHTTPHandler, PublicHTTPSHandler)


def fetch(url, timeout=15):
    """A web page's text, from the public internet only (every redirect checked again)."""
    with INTERNET.open(urllib.request.Request(url, headers=BROWSER), timeout=timeout) as r:
        return r.read(3_000_000).decode(r.headers.get_content_charset() or "utf-8", "replace")


def weather(place: str = ""):
    """The weather now and the next 3 days' forecast, from the internet (wttr.in). place: a city or area ("London",
    "Paris"); if the user names none, their city from About the user; empty = guessed from the internet connection.
    Use this for temperature, rain, weather questions: answer in the chat."""
    d = json.loads(fetch("https://wttr.in/" + quote_plus(place.strip()) + "?format=j1"))
    c, a = d["current_condition"][0], d["nearest_area"][0]
    where = ", ".join(x[0]["value"] for x in (a["areaName"], a["region"], a["country"]) if x[0]["value"])
    if not place.strip():
        where += " (guessed from the internet connection, may be off: say so, and that they can name their city)"
    out = [f"{where}, now: {c['temp_C']}°C (feels like {c['FeelsLikeC']}°C), {c['weatherDesc'][0]['value'].strip()}, "
           f"humidity {c['humidity']}%, wind {c['windspeedKmph']} km/h {c['winddir16Point']}, rain {c['precipMM']} mm"]
    for day in d["weather"]:
        rain = max(int(h["chanceofrain"]) for h in day["hourly"])
        sky = day["hourly"][len(day["hourly"]) // 2]["weatherDesc"][0]["value"].strip()
        out.append(f"{day['date']}: {day['mintempC']}–{day['maxtempC']}°C, {sky}, chance of rain up to {rain}%")
    return "\n".join(out)


def web_search(query: str, limit: int = 8):
    """Search the internet and get the top results' titles, addresses and snippets, to answer in the chat without
    opening a browser: news, scores, prices, facts, anything not on this PC. read_webpage a result for more."""
    out = duckduckgo(query, limit) or bing(query, limit)  # DuckDuckGo sometimes answers bots with a puzzle page
    return "\n\n".join(out) or f"no results for {query!r}"


def plain(s):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", "", s)).split())


def duckduckgo(query, limit):
    page = fetch("https://html.duckduckgo.com/html/?q=" + quote_plus(query))
    out = []
    for m in re.finditer(r'class="result__a" href="([^"]+)">(.*?)</a>.*?class="result__snippet"[^>]*>(.*?)</a>', page, re.S):
        link = re.search(r"uddg=([^&]+)", m[1])
        url = urllib.parse.unquote(link[1]) if link else html.unescape(m[1])
        if "duckduckgo.com/y.js" not in url:  # not an ad
            out.append(f"{plain(m[2])}\n{url}\n{plain(m[3])}")
    return out[:limit]


def bing(query, limit):
    page = fetch("https://www.bing.com/search?setlang=en&q=" + quote_plus(query))
    out = []
    for result in page.split('class="b_algo"')[1:]:
        a = re.search(r'<h2[^>]*>\s*<a\b[^>]*href="([^"]+)"[^>]*>(.*?)</a>', result, re.S)
        p = re.search(r"<p\b[^>]*>(.*?)</p>", result, re.S)
        if not a:
            continue
        url = html.unescape(a[1])
        real = re.search(r"[?&]u=a1([\w-]+)", url)  # Bing's click-through link carries the address, base64
        if real:
            url = base64.urlsafe_b64decode(real[1] + "=" * (-len(real[1]) % 4)).decode("utf-8", "replace")
        out.append(f"{plain(a[2])}\n{url}\n{plain(p[1]) if p else ''}".rstrip())
    return out[:limit]


def read_webpage(url: str):
    """Read a web page's text (an http or https address, like one from web_search), to answer from it in the chat."""
    host = urllib.parse.urlsplit(url).hostname or ""
    if not re.match(r"https?://", url) or not host:
        return "only web addresses (http or https) can be read"
    try:
        public_ip(host)  # checked here for a clear answer, and again for every connection fetch makes
        page = fetch(url)
    except NotPublic:
        return "only public internet pages can be read"
    except urllib.error.URLError as e:
        if isinstance(e.reason, NotPublic):
            return "only public internet pages can be read (that page sent it somewhere else)"
        raise
    page = re.sub(r"(?is)<(script|style|noscript|svg|head)\b.*?</\1>|<!--.*?-->", " ", page)
    page = re.sub(r"(?i)<(br|p|div|li|h\d|tr)\b[^>]*>", "\n", page)
    text = html.unescape(re.sub(r"<[^>]+>", " ", page))
    return re.sub(r"\n\s*\n+", "\n", re.sub(r"[ \t\r\f\v]+", " ", text)).strip() or "the page has no text"
