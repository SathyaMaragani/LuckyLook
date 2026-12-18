"""Study helper (v2.3): flashcard decks with spaced repetition (SM-2), cards made from the user's own documents,
quizzes, and how far along each deck is. Kept in tasks.db (the private memory folder); no account, nothing online.

Cards made from a document come from the local model, with the document as data only (workflows.COMPOSE). They're
shown before saving and can be removed one by one.
"""
import datetime
import json
import re
from contextlib import closing

import tasks
import tools_local

GRADES = {"again": 0, "hard": 3, "good": 4, "easy": 5}
MAKE_MAX = 30


def today():
    return f"{datetime.date.today()}"


def schedule(ease, interval, reps, grade):
    """SM-2: (ease, interval in days, repetitions) after answering with grade 0-5."""
    if grade < 3:
        return max(1.3, ease - 0.2), 1, 0
    reps += 1
    interval = 1 if reps == 1 else 6 if reps == 2 else round(interval * ease)
    ease = max(1.3, ease + 0.1 - (5 - grade) * (0.08 + (5 - grade) * 0.02))
    return round(ease, 2), interval, reps


def add_cards(deck, pairs):
    with closing(tasks.connect()) as con:
        con.executemany("insert into cards(deck, front, back, due, created) values (?,?,?,?,?)",
                        [(deck, f.strip()[:500], b.strip()[:2000], today(), tasks.now_text()) for f, b in pairs])
    return len(pairs)


def cards_from(path, deck, count):
    """Flashcards the model writes from a document: [(front, back)]."""
    import workflows
    text = tools_local.read_file(path)
    if text.startswith(("error", "refused")):
        raise ValueError(text)
    out = workflows.in_thread(workflows.COMPOSE, f"Make {count} flashcards for revising this, as a JSON list of "
                              '{"front": question, "back": short answer}. Only the JSON.', [(path, text)])
    got = json.loads(re.search(r"\[.*\]", out, re.S)[0])
    return [(c["front"], c["back"]) for c in got if c.get("front") and c.get("back")][:count]


def study(action: str, deck: str = "", front: str = "", back: str = "", card: int = 0, answer: str = "",
          path: str = "", count: int = 10):
    """Flashcards with spaced repetition. action: decks (list, with cards due), add (front/back to deck),
    make (count cards from the document at path, into deck), quiz (the next card due in deck: shows its front),
    answer (card = its number, answer = again, hard, good or easy: schedules it), reveal (card's back),
    remove (card), progress (deck)."""
    action, deck = action.strip().lower(), " ".join(deck.split())[:60]
    with closing(tasks.connect()) as con:
        if action == "decks":
            rows = con.execute("select deck, count(*), sum(due <= ?), sum(reps > 0) from cards group by deck order by deck",
                               (today(),)).fetchall()
            return "\n".join(f"- {d}: {n} cards, {due} due today, {seen} learned" for d, n, due, seen in rows) or "No decks yet."
        if action in ("quiz", "progress", "add", "make") and not deck:
            return "error: say which deck"
        if action == "quiz":
            row = con.execute("select id, front from cards where deck = ? collate nocase and due <= ? order by due, id limit 1",
                              (deck, today())).fetchone()
            if not row:
                nxt = con.execute("select min(due) from cards where deck = ? collate nocase", (deck,)).fetchone()[0]
                return f"Nothing due in {deck}" + (f"; next on {nxt}." if nxt else " (no cards yet).")
            return f"Card {row[0]} ({deck}): {row[1]}\n(Answer, then say again, hard, good or easy.)"
        if action == "progress":
            n, due, seen, mature = con.execute("select count(*), sum(due <= ?), sum(reps > 0), sum(interval >= 21) from cards "
                                               "where deck = ? collate nocase", (today(), deck)).fetchone()
            return f"{deck}: {n or 0} cards, {due or 0} due today, {seen or 0} learned, {mature or 0} well known (3+ weeks)."
        if action in ("answer", "reveal", "remove"):
            row = con.execute("select front, back, ease, interval, reps from cards where id = ?", (card,)).fetchone()
            if not row:
                return f"error: there's no card {card}"
            if action == "reveal":
                return f"Card {card}: {row[0]}\nAnswer: {row[1]}"
            if action == "remove":
                con.execute("delete from cards where id = ?", (card,))
                return f"Removed card {card}."
            grade = GRADES.get(answer.strip().lower())
            if grade is None:
                return "error: answer is again, hard, good or easy"
            ease, interval, reps = schedule(row[2], row[3], row[4], grade)
            due = f"{datetime.date.today() + datetime.timedelta(days=interval)}"
            con.execute("update cards set ease = ?, interval = ?, reps = ?, due = ? where id = ?", (ease, interval, reps, due, card))
            return f"Card {card}: next on {due}. The answer was: {row[1]}"
    if action == "add":
        if not front.strip() or not back.strip():
            return "error: add needs front and back"
        add_cards(deck, [(front, back)])
        return f"Added a card to {deck}."
    if action == "make":
        try:
            pairs = cards_from(path, deck, max(1, min(count, MAKE_MAX)))
        except (ValueError, TypeError, KeyError, RuntimeError) as e:
            return f"error: couldn't make cards: {e}"
        add_cards(deck, pairs)
        return f"Made {len(pairs)} cards in {deck} from {path}:\n" + "\n".join(f"- {f} → {b}" for f, b in pairs)
    return "error: action is decks, add, make, quiz, answer, reveal, remove or progress"
