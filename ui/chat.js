// LuckyLook's conversation, shared by the popup and the app. Python sends answers as HTML it has already made safe
// (lucky.markdown escapes everything first); everything else here is set as text, never as HTML.
const LL = window.LL = {};
const $ = (s) => document.querySelector(s);
const api = () => window.pywebview.api;
let turn = null, timer = null;

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
}

// ---------- the particles: LuckyLook's own shape ----------
// One set of dots, drawn behind everything on #fx. They drift; gather into a globe in .core (the start screen); swirl in
// .nucleus while it thinks (amber while it waits for Allow); breathe with your voice at the mic; and scatter when done.
// Kept cheap, as the graphics card is busy with the model: 30 frames a second (60 for a moment when the shape changes,
// 20 on battery), and none at all while the window is hidden or another one is in front. Reduced motion: one still frame.
const FX = {
  dots: [], links: [], waves: [], at: { x: 0, y: 0, r: 0 }, on: true, awake: true, eco: false, level: 0, spin: 0, flat: 0,
  until: 0, last: 0, frame: 0, mouse: { x: -999, y: -999 }, shape: "",
  still: matchMedia("(prefers-reduced-motion: reduce)"),

  quiet() { return this.still.matches || this.motion === "off"; },
  motion: "full",  // Settings › Animation: full, calm or off

  start() {
    this.cv = $("#fx");
    if (!this.cv) return;
    this.cx = this.cv.getContext("2d");
    const n = 170;
    for (let i = 0; i < n; i++) {
      const y = 1 - (2 * (i + .5)) / n, r = Math.sqrt(1 - y * y), a = i * 2.39996;  // evenly over a ball (Fibonacci)
      this.dots.push({ x: Math.random(), y: Math.random(), vx: 0, vy: 0, dx: (Math.random() - .5) * 9, dy: (Math.random() - .5) * 9,
        ux: Math.cos(a) * r, uy: y, uz: Math.sin(a) * r, f: 0, ease: 3 + Math.random() * 4, size: .7 + Math.random() * 1.1,
        rank: (i * 61) % n, alt: i % 3 === 0, px: 0, py: 0, z: 0 });
    }
    this.dots.forEach((a, i) => {  // the globe's lines: each dot to its two nearest
      this.dots.map((b, j) => [(a.ux - b.ux) ** 2 + (a.uy - b.uy) ** 2 + (a.uz - b.uz) ** 2, j]).sort((p, q) => p[0] - q[0])
        .slice(1, 3).forEach(([, j]) => i < j && this.links.push([a, this.dots[j]]));
    });
    this.colours();
    this.size();
    for (const d of this.dots) { d.x *= this.w; d.y *= this.h; }
    addEventListener("resize", () => { this.size(); this.wake(); });
    matchMedia("(prefers-color-scheme: light)").addEventListener("change", () => { this.colours(); this.wake(); });
    this.still.addEventListener("change", () => this.wake());
    addEventListener("blur", () => { this.awake = false; });
    addEventListener("focus", () => this.wake());
    document.addEventListener("visibilitychange", () => this.wake());
    addEventListener("pointermove", (e) => { this.mouse = { x: e.clientX, y: e.clientY }; if (!this.awake) this.wake(); });
    document.documentElement.addEventListener("pointerleave", () => { this.mouse = { x: -999, y: -999 }; });
    this.wake();
  },
  size() {
    const k = Math.min(devicePixelRatio || 1, 2);
    [this.w, this.h] = [innerWidth, innerHeight];
    [this.cv.width, this.cv.height] = [Math.round(this.w * k), Math.round(this.h * k)];
    this.cx.setTransform(k, 0, 0, k, 0, 0);
  },
  colours() {
    const css = getComputedStyle(document.documentElement), v = (n) => css.getPropertyValue(n).trim();
    this.mix = v("--p-mix");
    this.line = v("--p2");
    this.amber = v("--p-ask");
    this.sprites = [v("--p1"), v("--p2"), this.amber].map((colour) => {  // a dot with a soft halo, drawn once and stamped
      const c = document.createElement("canvas"), g = c.getContext("2d");
      c.width = c.height = 32;
      g.fillStyle = colour;
      for (const [r, a] of [[15, .05], [10, .1], [6.5, .22], [4, 1]]) { g.globalAlpha = a; g.beginPath(); g.arc(16, 16, r, 0, 7); g.fill(); }
      return c;
    });
  },
  // where the dots should gather now: [name, x, y, radius, how many], or null to drift
  goal() {
    const box = (s) => { const e = $(s); if (!e || !e.offsetParent) return null; const b = e.getBoundingClientRect(); return b.width ? b : null; };
    const busy = document.body.classList;
    let b = busy.contains("dropping") && box(".drop-core");
    if (b) return ["globe", b.x + b.width / 2, b.y + b.height / 2, b.height * .5, 170];
    b = box(".core");
    if (b) return ["globe", b.x + b.width / 2, b.y + b.height / 2, b.height * .46 * (1 + this.level * .25), 135];
    if (busy.contains("listening") && (b = box("#mic"))) return ["voice", b.x + b.width / 2, b.y + b.height / 2, 24 + this.level * 30, 60];
    b = box(".nucleus");
    const log = b && box("#log");
    if (b && b.bottom > log.top + 8 && b.top < log.bottom - 8) return ["swirl", b.x + b.width / 2, b.y + b.height / 2, 14, 46];
    return null;
  },
  wake(on) {
    if (on != null) this.on = on;
    this.awake = true;
    if (this.on && this.cx && !this.frame) { this.last = 0; this.frame = requestAnimationFrame((t) => this.tick(t)); }
  },
  tick(t) {
    this.frame = 0;
    const working = document.body.classList.contains("busy") || document.body.classList.contains("listening");
    if (!this.on || document.hidden || (!this.awake && !working)) return;
    if (this.quiet()) { this.step(5, t); this.draw(t); return; }
    this.frame = requestAnimationFrame((n) => this.tick(n));
    const gap = t - this.last, fps = this.eco || this.motion === "calm" ? 20 : t < this.until ? 60 : 30;
    if (this.last && gap < 1000 / fps - 4) return;
    this.last = t;
    this.step(Math.min(gap / 1000, .05) * (this.motion === "calm" ? .45 : 1), t);
    this.draw(t);
  },
  step(s, t) {
    const g = this.goal(), shape = g ? g[0] : "", at = this.at;
    if (shape !== this.shape) {
      this.until = t + 1600;
      if (!shape) this.scatter(this.shape === "swirl" ? 150 : 260);
      this.shape = shape;
    }
    if (g) {
      const k = at.r ? 1 - Math.exp(-s * 7) : 1;  // glides from one place to the next; the first time it starts there
      at.x += (g[1] - at.x) * k; at.y += (g[2] - at.y) * k; at.r += (g[3] - at.r) * k;
    }
    const asking = document.body.classList.contains("asking");
    this.spin += s * (shape === "swirl" ? (asking ? .7 : 4.2) : shape === "voice" ? 1.5 : .28);
    this.flat += ((shape === "swirl" ? .62 : 0) - this.flat) * Math.min(s * 4, 1);
    const cs = Math.cos(this.spin), sn = Math.sin(this.spin), tilt = .38, ct = Math.cos(tilt), st = Math.sin(tilt), slow = Math.exp(-s * 1.7);
    for (const d of this.dots) {
      d.vx *= slow; d.vy *= slow;
      d.x += (d.dx + d.vx) * s; d.y += (d.dy + d.vy) * s;
      const mx = d.x - this.mouse.x, my = d.y - this.mouse.y, md = Math.hypot(mx, my);
      if (md < 90 && md > 1) { d.vx += (mx / md) * 60 * s; d.vy += (my / md) * 60 * s; }  // they make way for the mouse
      if (d.x < -12) d.x += this.w + 24; else if (d.x > this.w + 12) d.x -= this.w + 24;
      if (d.y < -12) d.y += this.h + 24; else if (d.y > this.h + 12) d.y -= this.h + 24;
      d.f += ((g && d.rank < g[4] ? 1 : 0) - d.f) * Math.min(s * d.ease, 1);
      const x = d.ux * cs - d.uz * sn, z0 = d.ux * sn + d.uz * cs, y0 = d.uy * (1 - this.flat);
      const y = y0 * ct - z0 * st;
      d.z = y0 * st + z0 * ct;
      const e = d.f * d.f * (3 - 2 * d.f);
      d.px = d.x + (at.x + x * at.r - d.x) * e;
      d.py = d.y + (at.y + y * at.r - d.y) * e;
    }
  },
  // the gathered dots fly out from where they are
  scatter(force) {
    for (const d of this.dots) {
      if (d.f < .3) continue;
      const a = Math.atan2(d.py - this.at.y, d.px - this.at.x) + (Math.random() - .5), v = force * (.5 + Math.random() * 1.6);
      Object.assign(d, { x: d.px, y: d.py, vx: Math.cos(a) * v, vy: Math.sin(a) * v, f: 0 });
    }
  },
  wave(e) {  // a ring that spreads from something on screen
    if (!e || this.quiet()) return;
    const b = e.getBoundingClientRect();
    this.waves.push({ x: b.x + b.width / 2, y: b.y + b.height / 2, t: performance.now() });
    this.until = performance.now() + 900;
    this.wake();
  },
  draw(t) {
    const c = this.cx, asking = document.body.classList.contains("asking");
    c.clearRect(0, 0, this.w, this.h);
    c.globalCompositeOperation = this.mix;
    c.strokeStyle = asking ? this.amber : this.line;
    c.lineWidth = .7;
    if (this.at.r > 45) {  // the globe's lines
      for (const [a, b] of this.links) {
        const f = Math.min(a.f, b.f);
        if (f < .6) continue;
        c.globalAlpha = (f - .6) * (.9 + (a.z + b.z) * .6);
        c.beginPath(); c.moveTo(a.px, a.py); c.lineTo(b.px, b.py); c.stroke();
      }
    }
    const near = [];
    for (const d of this.dots) {
      const front = .5 + d.z * .5, alpha = .34 * (1 - d.f) + (.25 + .75 * front) * d.f;
      const k = this.at.r < 45 ? .62 : 1, r = d.size * (1 + d.f * (.45 * front + .1) * k) * 4 * (1 - d.f * (1 - k));
      c.globalAlpha = Math.max(0, Math.min(alpha, 1));
      c.drawImage(this.sprites[asking && d.f > .3 ? 2 : d.alt ? 1 : 0], d.px - r, d.py - r, r * 2, r * 2);
      if (d.f < .3 && Math.hypot(d.px - this.mouse.x, d.py - this.mouse.y) < 130) near.push(d);
    }
    for (const d of near) {  // threads between the mouse and the drifting dots around it
      c.globalAlpha = .4 * (1 - Math.hypot(d.px - this.mouse.x, d.py - this.mouse.y) / 130);
      c.beginPath(); c.moveTo(this.mouse.x, this.mouse.y); c.lineTo(d.px, d.py); c.stroke();
    }
    this.waves = this.waves.filter((w) => t - w.t < 900);
    for (const w of this.waves) {
      const k = Math.max(0, (t - w.t) / 900);
      c.globalAlpha = .5 * (1 - k) ** 2;
      c.beginPath(); c.arc(w.x, w.y, 18 + 150 * (1 - (1 - k) ** 3), 0, 7); c.stroke();
    }
    c.globalAlpha = 1;
  },
};
FX.start();

// the start screen, for the popup and the app: suggestions are sent on click
LL.hero = function (logo, title, text, suggestions) {
  const e = el("div", "empty"), img = e.appendChild(el("div", "core")).appendChild(el("img"));
  img.src = logo;
  img.alt = "";
  e.append(el("h1", "", title), el("p", "", text));
  const s = e.appendChild(el("div", "suggest"));
  const mine = LL.ideas || { mode: "smart", list: [] };  // (Settings › General)
  const shown = mine.mode === "off" ? [] : mine.mode === "own" && mine.list.length ? mine.list : [...mine.list, ...suggestions].filter((t, i, all) => all.findIndex((o) => o.toLowerCase().replace(/\W+$/, "") === t.toLowerCase().replace(/\W+$/, "")) === i).slice(0, suggestions.length);
  shown.forEach((t, i) => {
    const b = s.appendChild(el("button", "", t));
    b.style.setProperty("--n", i);
    b.onclick = () => send(t);
  });
  $("#log").append(e);
  FX.wake();
};

// a number that counts up to its new value (only when it changed: the panels refresh every few seconds)
LL.number = function (e, n, show = String) {
  if (n == null || FX.quiet()) { e.textContent = show(n); return; }
  if (e.goal === n) return;
  const from = e.goal ?? 0, t0 = performance.now();
  e.goal = n;
  const run = (t) => {
    if (e.goal !== n) return;  // a newer value took over
    const k = Math.min(Math.max((t - t0) / 900, 0), 1);
    e.textContent = show(Math.round(from + (n - from) * (1 - (1 - k) ** 3)));
    if (k < 1) requestAnimationFrame(run);
  };
  run(t0);
};

document.addEventListener("pointermove", (e) => {  // the light on the card under the mouse
  const card = e.target.closest?.(".card");
  if (!card) return;
  const b = card.getBoundingClientRect();
  card.style.setProperty("--mx", e.clientX - b.x + "px");
  card.style.setProperty("--my", e.clientY - b.y + "px");
});

function nearBottom(log) { return log.scrollHeight - log.scrollTop - log.clientHeight < 120; }
function follow(log, stick) { if (stick) log.scrollTop = log.scrollHeight; }

// ---------- text selected in another app (its shortcut: lucky.selected) ----------
LL.quote = "";
LL.selected = function (text, why) {
  if (why) toast(why);
  if (!text || document.body.classList.contains("busy")) return;
  LL.quote = text;
  tray();
  $("#q").focus();
};
LL.takeQuote = () => { const t = LL.quote; LL.quote = ""; tray(); return t; };

// ---------- the / menu: commands, saved skills and workspaces ----------
const COMMANDS = [
  { name: "new", what: "Start a new chat", act: "new" },
  { name: "undo", what: "Put back the last file change", say: "undo that" },
  { name: "briefing", what: "Your day, with what's due", say: "daily briefing" },
  { name: "plan", what: "Put today's to-dos in order", say: "plan my day" },
  { name: "review", what: "What got done today", say: "end of day review" },
  { name: "todo", what: "What's on your list", say: "what's on my list?" },
  { name: "remind", what: "Set a reminder", type: "remind me " },
  { name: "remember", what: "Save something about you", type: "remember that " },
  { name: "find", what: "Search files, memories and accounts", type: "search everywhere for " },
  { name: "space", what: "Free space on your drives", say: "how much disk space" },
  { name: "settings", what: "Open Settings", act: "settings" },
];
let slash = null, picked = 0, own = [];
function slashMenu() {
  const box = $("#q"), m = /^\/(\S*( \S*)*)$/.exec(box.value), list = $("#slash");
  if (!m) { slash = null; return list?.classList.add("hidden"); }
  const word = m[1].toLowerCase();
  const all = [...COMMANDS, ...(WHERE === "popup" ? [{ name: "widget", what: "Show or hide the top tab", say: "/widget" }, { name: "quit", what: "Close LuckyLook", say: "/quit" }] : []), ...own];
  slash = all.filter((c) => c.name.toLowerCase().includes(word)).sort((a, b) => b.name.toLowerCase().startsWith(word) - a.name.toLowerCase().startsWith(word));
  picked = Math.min(picked, Math.max(slash.length - 1, 0));
  const menu = list || document.body.appendChild(Object.assign(el("div", "menu"), { id: "slash" })), b = (box.closest(".composer") || box.closest(".search")).getBoundingClientRect();
  menu.setAttribute("role", "listbox");
  menu.replaceChildren(...slash.map((c, i) => {
    const e = el("button", i === picked ? "on" : "");
    e.setAttribute("role", "option");
    e.setAttribute("aria-selected", i === picked);
    e.append(el("b", "", "/" + c.name), el("span", "", c.what));
    e.onmousedown = (ev) => { ev.preventDefault(); choose(c); };
    return e;
  }));
  if (!slash.length) menu.append(el("div", "hint", "No command by that name. Esc to go back."));
  menu.classList.remove("hidden");
  menu.style.left = b.left + "px";
  menu.style.width = Math.min(b.width, 420) + "px";
  const up = b.top > innerHeight / 2;
  menu.style.top = up ? "" : b.bottom + 6 + "px";
  menu.style.bottom = up ? innerHeight - b.top + 6 + "px" : "";
  menu.children[picked]?.scrollIntoView({ block: "nearest" });
}
function choose(c) {
  const box = $("#q");
  box.value = c.type || "";
  slashMenu();
  window.grow?.();
  if (c.say) send(c.say);
  if (c.act) LL.act(c.act);
  if (c.type) box.focus();
}
$("#q")?.addEventListener("input", () => { if ($("#q").value === "/") { picked = 0; api().commands().then((c) => { own = c; slashMenu(); }).catch(() => {}); } slashMenu(); });
$("#q")?.addEventListener("blur", () => $("#slash")?.classList.add("hidden"));
$("#q")?.addEventListener("keydown", (e) => {  // (first in line: before recall and send)
  if (!slash || $("#slash").classList.contains("hidden")) return;
  const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
  if (step && slash.length) { picked = (picked + step + slash.length) % slash.length; slashMenu(); }
  else if (["Enter", "Tab"].includes(e.key)) { if (slash[picked]) choose(slash[picked]); }
  else if (e.key === "Escape") { $("#q").value = ""; slashMenu(); }
  else return;
  e.preventDefault();
  e.stopImmediatePropagation();
  e.stopPropagation();
});

// ---------- files for the next question: dropped, pasted or picked (Python checks them, then calls LL.attach) ----------
LL.files = [];
function tray() {
  const box = $("#tray");
  box.innerHTML = "";
  if (LL.editing) {
    const e = box.appendChild(el("span", "file note")), x = el("button", "", "×");
    x.title = "Stop editing";
    x.setAttribute("aria-label", "Stop editing");
    x.onclick = () => { LL.files = []; LL.quote = ""; $("#q").value = ""; LL.edit(null); $("#q").focus(); };
    e.append(el("i", "ic ic-pencil"), el("span", "name", replaces(LL.editing) ? "Editing: replaces the last answer" :
      "Asks this again below" + (LL.editing.again ? "" : ". What it did stays done")), x);
  }
  if (LL.quote) {
    const e = box.appendChild(el("span", "file quote")), x = el("button", "", "×");
    e.title = LL.quote.slice(0, 600);
    x.title = "Leave this out";
    x.setAttribute("aria-label", "Leave out the selected text");
    x.onclick = () => { LL.quote = ""; tray(); $("#q").focus(); };
    e.append(el("i", "ic ic-doc"), el("span", "name", "“" + LL.quote.replace(/\s+/g, " ").slice(0, 70) + "”"), x);
    if (!LL.editing) for (const [name, ask] of [["Explain", "Explain this simply"], ["Summarize", "Summarize this"], ["Translate", "Translate this to English"], ["Fix writing", "Fix the spelling and grammar of this, keeping its meaning and tone"]])
      box.appendChild(el("button", "quick", name)).onclick = () => send(ask);
  }
  for (const f of LL.files) {
    const e = box.appendChild(el("span", "file")), x = el("button", "", "×");
    e.title = f.path;
    x.title = "Leave this out";
    x.setAttribute("aria-label", "Leave out " + f.name);
    x.onclick = () => { LL.files = LL.files.filter((o) => o !== f); tray(); $("#q").focus(); };
    e.append(el("i", "ic ic-" + f.kind), el("span", "name", f.name), x);
  }
  window.grow?.();  // (the app's Send button)
}
LL.attach = function (files) {
  document.body.classList.remove("dropping");
  window.showChat?.();
  for (const f of files) if (!LL.files.some((o) => o.path === f.path)) LL.files.push(f);
  if (LL.files.length > 8) { LL.files.length = 8; toast("Up to 8 files with one question."); }
  tray();
  $("#q").focus();
};
// Edit and Ask again: the question goes back in the box. If it's the last one and its answer changed nothing, the new
// answer takes its place; otherwise it's asked again below (what was done stays done).
LL.editing = null;
LL.edit = function (t) {
  LL.editing = t;
  if (t) {
    if (document.body.classList.contains("busy")) { LL.editing = null; return; }
    $("#q").value = t.asked[0];
    LL.files = [...t.asked[1]];
    LL.quote = t.asked[2] || "";
    $("#q").focus();
  }
  tray();
};
const replaces = (t) => t && t.el.isConnected && t.el === $("#log").lastElementChild && (t.again || !t.saved);
LL.takeEdit = function (spoken) {  // the turn to replace, or null; takes it off the page
  const t = LL.editing;
  LL.editing = null;
  if (spoken || !replaces(t)) return null;
  t.el.remove();
  return t;
};
// ↑ and ↓ in an empty box: earlier questions, the newest first
const past = [];
let back = 0, recalled = null;
function recall(e) {
  const box = $("#q");
  if (!["ArrowUp", "ArrowDown"].includes(e.key) || e.shiftKey || e.ctrlKey || e.altKey || e.isComposing) return;
  if (box.value !== (recalled ?? "")) { back = 0; recalled = null; if (box.value) return; }  // something else is typed there
  if (!recalled) back = 0;
  const to = back + (e.key === "ArrowUp" ? 1 : -1);
  if (to < 0 || to > past.length) return;
  e.preventDefault();
  back = to;
  recalled = to ? past[past.length - to] : null;
  box.value = recalled ?? "";
  window.grow?.();
}
function remember(q) {
  if (past[past.length - 1] !== q) past.push(q);
  back = 0;
  recalled = null;
}
$("#q")?.addEventListener("keydown", recall);

LL.takeFiles = () => { const f = LL.files; LL.files = []; tray(); return f; };
LL.askAbout = (n) => n > 1 ? "What are these files about?" : "What is this file about?";  // files, but no question typed
let dropTimer = null;
document.addEventListener("dragover", (e) => {
  if (![...e.dataTransfer.types].includes("Files")) return;
  e.preventDefault();
  if (!document.body.classList.contains("dropping")) { document.body.classList.add("dropping"); FX.wake(); }
  clearTimeout(dropTimer);
  dropTimer = setTimeout(() => document.body.classList.remove("dropping"), 250);  // (it stops coming once the mouse leaves)
});
document.addEventListener("drop", (e) => { e.preventDefault(); document.body.classList.remove("dropping"); });  // (lucky.take_drops gets the paths)
window.addEventListener("error", (e) => {  // WebView2 hands over only files on this PC: not a picture dragged out of a web page
  if (/not a file on the disk/.test(e.message)) toast("That isn't a file on this PC. For a picture in a browser, copy it and paste it here.");
});
document.addEventListener("paste", (e) => {
  const c = e.clipboardData;
  if (!c.files.length || [...c.types].includes("text/plain")) return;  // (Office copies text and a picture of it: the text)
  e.preventDefault();
  api().paste(WHERE).catch((err) => toast(String(err.message || err)));
});
window.addEventListener("pywebviewready", () => { $("#attach").onclick = () => api().pick_files(WHERE); });

// Settings › General: theme, text size and animation, for both windows
LL.look = function (p) {
  LL.lightRule ??= [...document.styleSheets].flatMap((s) => [...s.cssRules]).find((r) => r instanceof CSSMediaRule && r.conditionText.includes("scheme: light"));
  LL.lightRule.media.mediaText = p.theme === "light" ? "all" : p.theme === "dark" ? "not all" : "(prefers-color-scheme: light)";
  document.documentElement.style.setProperty("--zoom", { small: .9, large: 1.12, larger: 1.25 }[p.size] || 1);
  document.documentElement.style.colorScheme = p.theme === "light" || p.theme === "dark" ? p.theme : "light dark";
  FX.motion = p.motion || "full";
  document.body.classList.toggle("still", FX.motion === "off");
  if (FX.cx) { FX.colours(); FX.wake(); }
};

LL.addTurn = function (q, html, more = {}) {
  const log = $("#log");
  $(".empty")?.remove();
  const t = { el: el("section", "turn") };
  const said = t.el.appendChild(el("div", "q", q));
  t.asked = [q, more.files || [], more.quote || ""];
  if (more.quote) said.prepend(el("blockquote", "", more.quote.length > 280 ? more.quote.slice(0, 280) + "…" : more.quote));
  Object.assign(t, { again: more.again, undo: more.undo, saved: html != null });
  const pen = said.appendChild(el("button", "pen"));
  pen.append(el("i", "ic ic-pencil"));
  pen.title = "Edit and ask again";
  pen.setAttribute("aria-label", pen.title);
  pen.onclick = () => LL.edit(t);
  remember(q);
  if (more.files?.length) {
    const box = said.appendChild(el("div", "files"));
    for (const f of more.files) {
      const c = box.appendChild(el("span", "chip"));
      c.dataset.path = c.title = f.path;
      c.append(el("i", "ic ic-" + f.kind), el("span", "name", f.name));
    }
  }
  t.steps = t.el.appendChild(el("div", "steps"));
  t.a = t.el.appendChild(el("div", "a"));
  t.sources = t.el.appendChild(el("div", "sources"));
  t.sources.innerHTML = more.sources || "";  // (made safe in Python, like the answer)
  t.meta = t.el.appendChild(el("div", "meta"));
  if (html != null) {
    t.a.innerHTML = html;
    tools(t, t.a.innerText);
  }
  log.append(t.el);
  return t;
};

LL.begin = function (q, files = [], replaced = null, quote = "") {
  const log = $("#log");
  turn = LL.addTurn(q, null, { files, quote });
  turn.replaced = replaced;
  turn.el.classList.add("new");  // (not for a chat loaded from disk: many at once)
  FX.wave($("#send") || $("#q"));
  turn.start = performance.now();
  turn.think = turn.el.insertBefore(el("div", "thinking"), turn.a);
  turn.think.append(el("span", "nucleus"));
  turn.label = turn.think.appendChild(el("span", "shimmer", "Thinking"));
  turn.clock = turn.think.appendChild(el("span", "timer", "0.0 s"));
  clearInterval(timer);
  timer = setInterval(() => { turn.clock.textContent = ((performance.now() - turn.start) / 1000).toFixed(1) + " s"; }, 100);
  document.body.classList.add("busy");
  log.scrollTop = log.scrollHeight;
};

LL.answer = function (html) {
  if (!turn) return;
  const log = $("#log"), stick = nearBottom(log);
  turn.label.textContent = "Writing";
  turn.a.innerHTML = html;
  const last = turn.a.lastElementChild;  // at the end of the last line, not on one of its own
  (last?.tagName === "P" ? last : turn.a).append(el("span", "caret"));
  follow(log, stick);
};

LL.step = function (label, detail) {
  if (!turn) return;
  const log = $("#log"), stick = nearBottom(log);
  const s = el("div", "step run");
  s.append(el("span", "dot"), el("span", "label", label), el("span", "detail", detail), el("span", "res"));
  turn.steps.append(s);
  turn.label.textContent = label + "…";
  follow(log, stick);
};

LL.stepDone = function (res) {
  const s = turn?.steps.lastElementChild;
  if (!s) return;
  s.className = "step ok";
  s.querySelector(".res").textContent = res;
};

LL.confirm = function (id, html) {
  if (!turn) return;
  const log = $("#log");
  const card = el("div", "ask");
  card.innerHTML = html;
  const row = card.appendChild(el("div", "buttons"));
  const left = card.appendChild(el("i", "left"));  // the 5 minutes, running out
  document.body.classList.add("asking");
  const yes = row.appendChild(el("button", "btn primary", "Allow"));
  const no = row.appendChild(el("button", "btn", "Deny"));
  const decide = (ok, said, expired) => {
    if (!row.isConnected) return;
    if (!said) api().decide(id, ok);
    row.remove();
    left.remove();
    document.body.classList.remove("asking");
    card.append(el("div", "verdict", expired ? "Not done: no answer for 5 minutes, so this was cancelled"
      : (ok ? "✓ Allowed" : "Not allowed") + (said ? " (you said so)" : "")));
    turn && (turn.label.textContent = ok ? "Working" : "Thinking");
  };
  cards[id] = decide;
  yes.onclick = () => decide(true);
  no.onclick = () => decide(false);
  turn.el.insertBefore(card, turn.a);
  turn.label.textContent = "Waiting for you to allow or deny";
  log.scrollTop = log.scrollHeight;
  yes.focus();
};

LL.done = function (html, meta, raw) {
  clearInterval(timer);
  document.body.classList.remove("busy", "asking");
  if (!turn) return;
  const log = $("#log"), stick = nearBottom(log);
  turn.think.remove();
  turn.steps.querySelectorAll(".run").forEach((s) => (s.className = "step"));  // stopped mid-step: no endless spinner
  turn.a.innerHTML = html;
  turn.sources.innerHTML = meta.sources || "";
  if (meta.note) turn.a.append(el("p", "hint", meta.note));
  turn.meta.append(el("span", "", meta.seconds + " s"));
  if (meta.steps.length) turn.meta.append(el("span", "", meta.steps.length + (meta.steps.length > 1 ? " steps" : " step")));
  Object.assign(turn, { again: meta.again, undo: meta.undo, saved: meta.saved });
  if (!meta.saved && turn.replaced) turn.el.before(turn.replaced.el);  // no new answer: the old one is still what's saved
  tools(turn, raw);
  follow(log, stick);
  turn = null;
  LL.afterDone && LL.afterDone();
};

function tools(t, text) {  // the buttons under an answer
  const again = t.meta.appendChild(el("button", "again", "Ask again"));
  again.onclick = () => {
    if (document.body.classList.contains("busy")) return;
    const draft = $("#q").value, files = LL.files, quote = LL.quote;
    LL.edit(t);
    send(t.asked[0]);
    $("#q").value = draft;  // (what was being written stays)
    LL.files = files;
    LL.quote = quote;
    tray();
  };
  if (t.undo) {
    const u = t.meta.appendChild(el("button", "undo"));
    u.append(el("i", "ic ic-undo"), "Undo");
    u.onclick = async () => {
      const what = await api().undo_what(t.undo);
      if (!what) { u.remove(); return toast("There's nothing left to undo here."); }
      if (!confirm(what[0].toUpperCase() + what.slice(1))) return;
      try {
        const r = await api().undo(t.undo);
        t.a.append(el("p", "hint undone", r.text[0].toUpperCase() + r.text.slice(1)));
        if (!r.left) u.remove();
      } catch (e) { toast(String(e.message || e)); }
    };
  }
  const b = t.meta.appendChild(el("button", "", "Copy"));
  b.onclick = () => { api().copy(text); b.textContent = "Copied ✓"; setTimeout(() => (b.textContent = "Copy"), 1400); };
}

LL.fail = function (text) {
  if (turn) {  // the question goes back where it was typed
    if (!$("#q").value) $("#q").value = turn.asked[0];
    LL.files = turn.asked[1];
    LL.quote = turn.asked[2];
    tray();
    if (turn.replaced) turn.el.before(turn.replaced.el);
    turn.el.remove();
    turn = null;
  }
  clearInterval(timer);
  document.body.classList.remove("busy", "asking");
  toast(text);
};

// ---------- voice ----------
const cards = {};
LL.decided = (id, ok) => cards[id] && cards[id](ok, true);  // answered "yes" / "no" out loud
LL.expired = (id) => cards[id] && cards[id](false, true, true);  // unanswered too long: an old Allow never runs
LL.listening = function (on, label) {
  const q = $("#q");
  q.dataset.placeholder ??= q.placeholder;
  document.body.classList.toggle("listening", on);
  q.placeholder = on ? label || "Listening… speak now" : q.dataset.placeholder;
  if (!on) LL.level(0);
  FX.wake();
};
LL.level = (x) => { FX.level = x; document.body.style.setProperty("--level", x); };
LL.speakState = function (on) {
  const b = $("#speak");
  if (!b) return;
  b.classList.toggle("off", !on);
  b.querySelector("i").className = "ic " + (on ? "ic-speaker" : "ic-speaker-off");
  b.title = on ? "Spoken questions: answered with voice + text (click for text only)" : "Spoken questions: answered with text only (click for voice + text)";
};
window.addEventListener("pywebviewready", () => {
  api().prefs().then((p) => { LL.speakState(p.speak); LL.look(p); });
  const mic = $("#mic"), speak = $("#speak");
  if (mic) mic.onclick = () => api().listen(WHERE);
  if (speak) speak.onclick = () => api().speak_toggle().then(LL.speakState);
});

LL.clear = function () { LL.edit(null); $("#log").innerHTML = ""; LL.onClear && LL.onClear(); };
LL.frost = function (url) { $("#frost").style.backgroundImage = `url("${url}")`; };

function toast(text) {
  const t = document.body.appendChild(el("div", "toast", text));
  setTimeout(() => t.remove(), 3200);
}
LL.toast = toast;
// a button whose call failed says why, instead of seeming to do nothing
window.addEventListener("unhandledrejection", (e) => { if (e.reason?.message) toast(String(e.reason.message)); });

// clicks inside answers: file chips open (⋯ or right-click shows them in Explorer), links open in Edge, code copies
document.addEventListener("click", (e) => {
  const chip = e.target.closest(".chip[data-path]");
  if (chip) return e.target.closest(".reveal") ? api().reveal(chip.dataset.path) : api().open(chip.dataset.path);
  const link = e.target.closest("a[data-url]");
  if (link) { e.preventDefault(); return api().url(link.dataset.url); }
  const copy = e.target.closest(".code .copy");
  if (copy) {
    api().copy(copy.parentElement.querySelector("pre").innerText);
    copy.textContent = "Copied ✓";
    setTimeout(() => (copy.textContent = "Copy"), 1400);
  }
});
document.addEventListener("contextmenu", (e) => {
  const chip = e.target.closest(".chip[data-path]");
  e.preventDefault();
  if (chip) api().reveal(chip.dataset.path);
});

// the little numbers: the info strip (popup) and the At a glance panel (app) refresh every few seconds while shown
LL.gb = (n) => (n >= 1000 ? (n / 1000).toFixed(1) + " TB" : n + " GB");
LL.count = (n) => (n == null ? "…" : n >= 1e6 ? (n / 1e6).toFixed(2) + " M" : n >= 1e4 ? Math.round(n / 1e3) + " k" : n.toLocaleString());
LL.ago = function (t) {
  if (!t) return "never";
  const m = Math.round((Date.now() / 1000 - t) / 60);
  return m < 1 ? "just now" : m < 60 ? m + " min ago" : m < 1440 ? Math.round(m / 60) + " h ago" : Math.round(m / 1440) + " d ago";
};
LL.until = function (t) {
  const m = Math.round((t - Date.now() / 1000) / 60);
  return m <= 0 ? "soon" : m < 60 ? "in " + m + " min" : "in " + Math.round(m / 60) + " h";
};
LL.modelText = function (m) {
  return m.state === "ready" ? `${m.name} · ${m.vram} GB on the graphics card` : m.state === "asleep" ? `${m.name} · asleep, wakes when you ask` : "Ollama isn't running";
};
let polling = null;
LL.poll = function (render, every = 3000) {
  const tick = () => window.pywebview && api().stats().then(render).catch(() => {});
  clearInterval(polling);
  tick();
  polling = setInterval(() => { if (!document.hidden) tick(); }, every);
};
LL.unpoll = () => clearInterval(polling);
