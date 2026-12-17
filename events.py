"""LuckyLook's event bus: things that happen (the PC sleeps or wakes, the charger is pulled, another app comes to the
front, a reminder is set, the index finishes, the model starts or stops working) are published here, and whoever
cares subscribes. Windows reports them (lucky.py's tray window); nothing here polls, and nothing here asks the model.

publish() never waits: it queues the event and returns, so Windows' message thread is never held up. One thread
hands events to subscribers in order; one that fails is logged and the others still get it.

Limits, by design:
- A slow listener delays the events after it, never a publisher. Listeners do quick work or start a thread.
- The queue isn't bounded: every source is low-rate (foreground once per app switch, files_changed once per batch,
  model events once per call). 20,000 queued events behind a stuck listener are delivered in order (self-check).
- unsubscribe() during delivery: an event already being handed out can still reach that listener once.
- Delivery is on a daemon thread: events still queued when LuckyLook exits are dropped. Nothing depends on
  "shutdown" being delivered.
- model_busy/idle arrive a moment after the call starts, so Gaming can unload just as a question begins: Ollama
  then finishes that answer, or loads the model again for it. Slower once, never wrong.

Kinds and their data:
  startup, shutdown                          -
  suspend, resume                            -
  power         on_ac (bool), battery_pct (int or None), saver (bool)
  display       on (bool)
  time_change                                -
  foreground    exe (program file name only, never a window title)
  fullscreen    on (bool)                    a full-screen app, game or slides in front
  memory_low, memory_ok                      Windows' own low-memory signal
  files_changed count
  index_started, index_finished              full passes
  reminder_set, reminder_due   text
  memory_changed                             a memory was saved, corrected or forgotten (no content)
  task_changed                               a to-do was added or changed (no content)
  model_busy, model_idle       what (chat, meaning, pictures): only around LuckyLook's own calls to the model. They
                               can overlap (a chat while pictures are described): keep count per `what`
"""
import collections
import queue
import threading
import time

_subscribers = collections.defaultdict(list)
_queue = queue.Queue()
_lock = threading.Lock()


def subscribe(kind, fn):
    """fn(kind, data) for every event of this kind; kind "*" gets every event."""
    with _lock:
        _subscribers[kind].append(fn)


def unsubscribe(kind, fn):
    with _lock:
        if fn in _subscribers[kind]:
            _subscribers[kind].remove(fn)


def publish(kind, **data):
    _queue.put((time.time(), kind, data))


def _deliver():
    while True:
        at, kind, data = _queue.get()
        with _lock:
            fns = _subscribers[kind] + _subscribers["*"]
        for fn in fns:
            try:
                fn(kind, data)
            except Exception as e:  # one listener's mistake mustn't stop the others
                print(f"event {kind}: {fn.__name__}: {e!r}", flush=True)


threading.Thread(target=_deliver, daemon=True, name="events").start()
