"""Sending all tools vs. only the ones tool_select.py picks (v1.8, Phase 7). Nothing is run: only the model's first
reply is read (which tool it would call), never acted on. Prints counts, rates and timings only.

    .venv\\Scripts\\python benchmarks\\tool_selection.py [--model]

  always   selector recall: is the right tool among those picked?
  --model  the model's first choice with all tools vs. picked tools: right tool, prompt tokens, seconds
"""
import json
import statistics
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import agent  # noqa: E402
import plans  # noqa: E402
import registry  # noqa: E402
import settings  # noqa: E402
import tool_select  # noqa: E402

# (question, the tools that would be a right first step; () = should answer without a tool). Made-up names only.
CASES = [
    ("find the pdf invoice from march", {"find_files", "search_content", "search_meaning"}),
    ("which documents talk about my car insurance", {"search_meaning", "search_content"}),
    ("where is the folder with my college projects", {"find_folders", "find_files"}),
    ("what's in my Downloads folder", {"list_dir"}),
    ("read D:\\notes\\todo.txt and summarise it", {"read_file"}),
    ("how much RAM does this PC have", {"system_info"}),
    ("which programs are using the most memory right now", {"system_info"}),
    ("what did I open recently", {"recent_files"}),
    ("describe the picture D:\\photos\\beach.jpg", {"look_at_image"}),
    ("what's this error on my screen", {"look_at_screen"}),
    ("what did I just copy", {"clipboard"}),
    ("which websites did I visit yesterday", {"browser_history"}),
    ("remember that my favourite colour is green", {"remember"}),
    ("will it rain in Pune tomorrow", {"weather"}),
    ("who won the last cricket world cup", {"web_search"}),
    ("summarise https://example.org/article", {"read_webpage"}),
    ("remind me tomorrow at 9 to pay the electricity bill", {"remind_me"}),
    ("turn the volume up a bit", {"pc_controls"}),
    ("send Priya a WhatsApp saying I'm running late", {"send_message"}),
    ("video call Arjun on WhatsApp", {"call"}),
    ("any new Telegram messages?", {"telegram_chats"}),
    ("what did Meera say in our Telegram chat today", {"telegram_read", "telegram_chats"}),
    ("find the Telegram message with the hotel address", {"telegram_search"}),
    ("download the photo Kiran sent me on Telegram", {"telegram_download", "telegram_read", "telegram_chats"}),
    ("open my resume", {"find_files", "open_item", "search_meaning"}),
    ("open spotify and play something", {"open_app"}),
    ("play lofi music on youtube", {"open_website"}),
    ("close chrome", {"close_app"}),
    ("rename D:\\tmp\\a.txt to b.txt", {"move_item"}),
    ("make a folder called Taxes 2026 in Documents", {"create_folder"}),
    ("write a python script that prints the first 10 primes and save it to D:\\code\\primes.py", {"write_file"}),
    ("in D:\\code\\app.py change port 8000 to 9000", {"edit_file", "read_file"}),
    ("what's my IP address", {"run_command", "system_info"}),
    ("delete the file D:\\tmp\\old.log", {"recycle_item"}),
    ("is my battery charging", {"system_info", "run_command", "pc_controls"}),
    ("find spreadsheets I changed this week", {"find_files", "recent_files"}),
    ("what is 17 times 23", set()),
    ("explain what a VPN is in two sentences", set()),
    ("write a haiku about rain", set()),
    ("thanks, that's all", set()),
    ("press the Play button in the Spotify window", {"read_window", "use_window"}),
    ("tick Word wrap in Notepad's Format menu", {"read_window", "use_window"}),
    ("any unread emails from the bank?", {"gmail"}),
    ("what's on my google calendar this week", {"calendar"}),
    ("which github issues are assigned to me", {"github"}),
    ("find the budget sheet in my google drive", {"drive_files"}),
    ("search my notion for the trip plan", {"notion_search"}),
    ("every time I open VS Code, remind me to update my timesheet", {"automation"}),
    ("where was I on the D:\\code\\shop project", {"project"}),
    ("open bbc.com in your browser and tell me the top headline", {"browser", "read_webpage"}),
    ("what do you know about Priya?", {"knowledge"}),
    ("show the git log of D:\\code\\shop", {"code"}),
    ("quiz me on my Physics flashcards", {"study"}),
    ("make an invoice for Acme: website design 25000", {"business"}),
    ("search everywhere for the Zephyr contract", {"search_everywhere"}),
    ("save Code, D:\\code\\shop and localhost:3000 as my dev workspace", {"workspace"}),
    ("run my weekly report skill", {"skill"}),
    ("transcribe D:\\Recordings\\lecture 3.mp3", {"transcribe"}),
    ("find photos that look like D:\\Photos\\goa beach.jpg", {"similar_images"}),
    ("what's in the left half of my screen?", {"look_at_screen"}),
]


def recall():
    hits, sizes = 0, []
    for q, want in CASES:
        picked = {s["function"]["name"] for s in tool_select.pick(q)}
        sizes.append(len(picked) - 1)
        hits += (not want) or bool(want & picked)
    return {"cases": len(CASES), "right_tool_offered": hits, "tools_offered": statistics.median(sizes)}


def first_choice(q, tools):
    msgs = [{"role": "system", "content": agent.system_prompt()}, {"role": "user", "content": q}]
    body = {"model": settings.MODEL, "messages": msgs, "tools": tools, "stream": False, "think": settings.THINK,
            "options": {"num_ctx": settings.NUM_CTX}}
    t = time.perf_counter()
    try:
        with urllib.request.urlopen(urllib.request.Request(settings.OLLAMA, json.dumps(body).encode(),
                                                           {"Content-Type": "application/json"}), timeout=600) as r:
            d = json.load(r)
    except urllib.error.HTTPError:  # Ollama couldn't parse the model's tool call: counts as a wrong pick
        return "(malformed tool call)", 0, 0.0, time.perf_counter() - t
    calls = d["message"].get("tool_calls") or []
    return (calls[0]["function"]["name"] if calls else None), d["prompt_eval_count"], d["prompt_eval_duration"] / 1e9, \
        time.perf_counter() - t


def model():
    out = {}
    first_choice("hello", registry.SCHEMAS)  # loaded
    for label in ("all", "picked"):
        right, more, tokens, evals, totals = 0, 0, [], [], []
        for q, want in CASES:
            t = time.perf_counter()
            tools = (registry.SCHEMAS if label == "all" else tool_select.pick(q)) + [plans.SCHEMA]  # (as agent.ask sends)
            pick_s = time.perf_counter() - t
            name, n, ev, total = first_choice(q, tools)
            if name == "more_tools":  # the fallback: everything, as LuckyLook would do
                more += 1
                name, n2, ev2, total2 = first_choice(q, registry.SCHEMAS + [plans.SCHEMA])
                n, ev, total = n + n2, ev + ev2, total + total2
            right += (name in want) if want else name is None
            tokens.append(n)
            evals.append(ev)
            totals.append(total + pick_s)
        out[label] = {"right_first_step": f"{right}/{len(CASES)}", "fell_back_to_all": more,
                      "prompt_tokens_median": statistics.median(tokens), "prompt_eval_s_median": round(statistics.median(evals), 2),
                      "seconds_to_first_step_median": round(statistics.median(totals), 2),
                      "seconds_to_first_step_total": round(sum(totals), 1)}
    return out


if __name__ == "__main__":
    result = {"selector": recall()}
    if "--model" in sys.argv:
        result["model"] = model()
    out = HERE / "benchmarks" / "results" / f"tools-{time.strftime('%Y%m%d-%H%M')}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(json.dumps(result, indent=1))
