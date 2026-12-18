"""Saved-memory recall on made-up memories (100, 1,000, 10,000): time per recall (p50/p95), whether the memory a
question needs comes back, what it adds to the prompt against putting every memory in, and the database size.
Everything is invented and kept in a temporary folder; nothing touches the real store. No model is used, except with
--placement: then Ollama measures re-reading a chat with memories next to the question vs. in the system prompt.

    .venv\\Scripts\\python benchmarks\\memory_recall.py [--meaning] [--placement]   (--meaning: also with MEMORY_MEANING)
"""
import json
import pathlib
import random
import statistics
import sys
import tempfile
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import settings  # noqa: E402

settings.MEMORY_DB = pathlib.Path(tempfile.mkdtemp()) / "memory" / "memory.db"
import memory  # noqa: E402

# (memory, kind, project, question, words in common with it?)
CASES = [
    ("prefers a flat white with oat milk", "preference", "", "what coffee should I order for me?", False),
    ("likes window seats on flights", "preference", "", "book me a seat on the flight to Lisbon", True),
    ("wants answers short, no tables", "preference", "", "explain how DNS works", False),
    ("is vegetarian", "profile", "", "suggest something for dinner tonight", False),
    ("lives in a flat on the third floor", "profile", "", "which floor is my flat on?", True),
    ("Shreya's birthday is 14 March", "fact", "", "when is Shreya's birthday?", True),
    ("the car is due for a service in May", "fact", "", "when is the car service due?", True),
    ("the passport renewal form is in the blue folder", "fact", "", "where did I put the passport renewal form?", True),
    ("the gym closes at 10 pm on weekdays", "fact", "", "what time does the gym close?", True),
    ("the dentist is Dr Rao at Smile Clinic", "fact", "", "who is my dentist?", True),
    ("Kiran prefers calls after 6 pm", "fact", "", "when should I call Kiran?", True),
    ("the router admin page is at 192.168.0.1", "fact", "", "what's the router admin page address?", True),
    ("the spare charger is in the desk drawer", "fact", "", "where's the spare charger?", True),
    ("the library books are due on the 20th", "fact", "", "when are the library books due back?", True),
    ("bought the monitor on 2 June with a 3 year warranty", "fact", "", "is the monitor still under warranty?", True),
    ("parking spot is B-14", "fact", "", "which parking spot is mine?", True),
    ("the dev server runs on port 3000", "project", "Alpha", "which port does the Alpha dev server use?", True),
    ("deploys go out on Thursdays", "project", "Alpha", "when does Alpha deploy?", True),
    ("the database is Postgres 16", "project", "Beta", "what database does Beta use?", True),
    ("the client contact is Mira", "project", "Beta", "who is the contact for Beta?", True),
    ("the tests run with pytest -x", "project", "Gamma", "how do I run the Gamma tests?", True),
    ("the design files live in the Figma team space", "project", "Gamma", "where are the Gamma designs?", True),
    ("allergic to penicillin", "profile", "", "can I take amoxicillin?", False),
    ("the wifi at the cabin is called PineNet", "fact", "", "what is the cabin wifi network called?", True),
    ("the plants need water every Sunday", "fact", "", "how often should I water the plants?", True),
    ("the electricity bill is paid on the 5th", "fact", "", "when is the electricity bill paid?", True),
    ("Mom's flight lands at 7:40 on Friday", "fact", "", "when does Mom land?", True),
    ("the bike lock number is written in the notebook", "fact", "", "where is the bike lock number?", True),
    ("the team standup is at 9:30", "fact", "", "what time is standup?", True),
    ("keeps receipts in the green envelope", "fact", "", "where do I keep receipts?", True),
]
# held out (v2.1 Phase D): written apart from CASES and never used to tune anything; every question shares no word
# with its memory, the way people actually ask
HELD_OUT = [
    ("drinks only decaf after 4 pm", "preference", "", "can I have an espresso this evening?"),
    ("hates cilantro", "preference", "", "should I put coriander in the salsa?"),
    ("is lactose intolerant", "profile", "", "is a cheese pizza ok for me?"),
    ("Aarav's school pickup is at 3:15", "fact", "", "when do I collect my son from class?"),
    ("the landlord is Mr Iyer", "fact", "", "who owns the apartment I rent?"),
    ("running shoes are size 10", "fact", "", "what footwear should I buy for jogging?"),
    ("the car is a 2019 Honda City", "fact", "", "what model is my vehicle?"),
    ("takes vitamin D every morning", "profile", "", "which supplements am I on?"),
    ("prefers aisle seats on trains", "preference", "", "book me a rail ticket to Pune"),
    ("is afraid of heights", "profile", "", "should I try paragliding this weekend?"),
    ("the kids' pediatrician is Dr Menon", "fact", "", "which children's doctor do we see?"),
    ("wants work emails to sound formal", "preference", "", "draft a note to my manager about leave"),
]
UNRELATED = ["what's the capital of France?", "convert 5 km to miles", "how do I reverse a list in python?",
             "who wrote Hamlet?", "what is 17 times 23?", "translate good morning into Spanish"]
# written after MEANING_MIN was set (on UNRELATED) and never used to tune anything
UNRELATED_2 = ["how many days are in a leap year?", "what does HTTP stand for?", "recommend a good sci-fi novel",
               "how do I center a div in CSS?", "what's the boiling point of water in Fahrenheit?",
               "summarize the plot of Romeo and Juliet", "what time zone is Tokyo in?", "how do I make a git branch?"]
NOUNS = "box shelf drawer folder notebook cabinet jar bag basket tray case binder envelope crate pouch".split()
THINGS = ("stamps batteries cables screws manuals tickets coupons seeds keys bulbs fuses tape glue pens labels sockets "
          "adapters magnets brushes clips rubber bands sponges filters candles matches dice cards coins").split()
ADJ = "red blue green small large old new top bottom left right spare kitchen garage hall attic".split()


def filler(rng, n):
    """n made-up, unrelated memories."""
    out = []
    for i in range(n):
        r = rng.random()
        if r < 0.7:
            out.append((f"the {rng.choice(THINGS)} are in the {rng.choice(ADJ)} {rng.choice(NOUNS)} #{i}", "fact", ""))
        elif r < 0.85:
            out.append((f"likes {rng.choice(THINGS)} in the {rng.choice(ADJ)} {rng.choice(NOUNS)} ({i})", "preference", ""))
        else:
            out.append((f"note {i}: the {rng.choice(ADJ)} {rng.choice(NOUNS)} holds {rng.choice(THINGS)}", "project",
                        rng.choice(["Alpha", "Beta", "Gamma", "Delta"])))
    return out


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(len(xs) * p))]


def tokens(text):
    return round(len(text) / 4)  # ~4 characters a token for English (an estimate; --placement measures with Ollama)


def run(size, rng):
    for f in settings.MEMORY_DB.parent.glob("*"):
        f.unlink()
    memory._vectors.clear()
    ids = {}
    for content, kind, project, *_ in CASES + HELD_OUT:
        ids[content] = memory.add(content, kind, project)
    for content, kind, project in filler(rng, size - len(CASES) - len(HELD_OUT)):
        memory.add(content, kind, project)
    t = time.perf_counter()
    memory.recall("warm up")  # (with meaning on: the first recall gives every memory its vector)
    first_s = round(time.perf_counter() - t, 1)
    times, found, notes, by_kind = [], 0, [], {"shared words": [0, 0], "no shared words": [0, 0]}
    for content, kind, project, question, overlap in CASES:
        for _ in range(5):
            t = time.perf_counter()
            got = memory.recall(question)
            times.append((time.perf_counter() - t) * 1000)
        hit = ids[content] in {i for i, *_ in got}
        found += hit
        k = by_kind["shared words" if overlap else "no shared words"]
        k[0] += hit
        k[1] += 1
        notes.append(tokens(memory.note(got)))
    always = {i for i, *_ in memory.recall("ok")}  # what every question gets (profile and preference, newest)
    held, wrong = 0, 0
    for c, _, _, q in HELD_OUT:
        got = {i for i, *_ in memory.recall(q)}
        held += ids[c] in got
        wrong += len(got - always - {ids[c]})  # recalled for it, but not what it needs
    leaks = {name: sum(bool({i for i, *_ in memory.recall(q)} - always) for q in qs)
             for name, qs in (("tuning", UNRELATED), ("unseen", UNRELATED_2))}
    everything = tokens("".join(f"- {m['content']}\n" for m in memory.listing()))
    return {"memories": size, "recall_ms_p50": round(statistics.median(times), 2), "recall_ms_p95": round(pct(times, 0.95), 2),
            "right_memory_recalled": f"{found}/{len(CASES)}",
            **{f"recalled_{k.replace(' ', '_')}": f"{a}/{b}" for k, (a, b) in by_kind.items()},
            "held_out_paraphrases_recalled": f"{held}/{len(HELD_OUT)}", "held_out_other_memories_recalled": wrong,
            "unrelated_questions_given_any_memory": {k: f"{v}/{len(UNRELATED if k == 'tuning' else UNRELATED_2)}"
                                                     for k, v in leaks.items()},
            "first_recall_s": first_s,
            "prompt_tokens_added_median": statistics.median(notes), "prompt_tokens_if_all_in_prompt": everything,
            "db_kb": round(sum(f.stat().st_size for f in settings.MEMORY_DB.parent.glob("*")) / 1024)}


def placement():
    """Ollama's prompt_eval for the next question of a 6-turn chat: memories with the question vs. in the system prompt
    (which changes with each question, so the cached chat before it can't be reused)."""
    import urllib.request
    import agent

    import modes
    import registry

    def chat(messages):  # LuckyLook's own request (a stripped-down one showed no caching at all: misleading)
        body = json.dumps({"model": settings.MODEL, "messages": messages, "tools": registry.SCHEMAS, "think": settings.THINK,
                           "options": {"num_ctx": settings.NUM_CTX}, **modes.keep_alive()}).encode()
        d = {}
        with urllib.request.urlopen(urllib.request.Request(settings.OLLAMA, body, {"Content-Type": "application/json"}),
                                    timeout=300) as r:
            for line in r:
                d = json.loads(line) if json.loads(line).get("done") else d
        return round(d.get("prompt_eval_duration", 0) / 1e9, 2), d.get("prompt_eval_count")
    system = agent.system_prompt()
    history = []
    for i in range(6):
        history += [{"role": "user", "content": f"Question {i}: tell me a fact about the number {i * 7}, in 80 words."},
                    {"role": "assistant", "content": f"Here is a fact about {i * 7}. " + "It is a number. " * 30}]
    out = {}
    for name, q1, q2 in [("with the question", "Which port? (Saved: - #1 [Alpha] port 3000)",
                          "Which database? (Saved: - #2 [Beta] Postgres 16)")]:
        chat([{"role": "system", "content": system}, *history, {"role": "user", "content": q1}])
        out[name] = chat([{"role": "system", "content": system}, *history, {"role": "user", "content": q2}])
    chat([{"role": "system", "content": system + "\n- #1 [Alpha] port 3000"}, *history, {"role": "user", "content": "Which port?"}])
    out["in the system prompt"] = chat([{"role": "system", "content": system + "\n- #2 [Beta] Postgres 16"}, *history,
                                        {"role": "user", "content": "Which database?"}])
    return {k: {"prompt_eval_s": s, "tokens_read": n} for k, (s, n) in out.items()}


if __name__ == "__main__":
    rng = random.Random(7)
    result = {}
    aliases = memory.ALIASES
    for mode in ("v2.0 words", "words + aliases", "meaning + aliases")[:3 if "--meaning" in sys.argv else 2]:
        settings.MEMORY_MEANING = mode.startswith("meaning")
        memory.ALIASES = [] if mode == "v2.0 words" else aliases
        result[mode] = [run(n, random.Random(7)) for n in (100, 1000, 10000)]
    if "--placement" in sys.argv:
        result["placement"] = placement()
    print(json.dumps(result, indent=1))
    out = pathlib.Path(__file__).parent / "results" / f"memory-{time.strftime('%Y%m%d-%H%M')}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(result, indent=1), encoding="utf-8")
