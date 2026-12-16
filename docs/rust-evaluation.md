# Rust native core — evaluation (LuckyLook v1.8, Phase 4)

**Verdict:** keep `lucky-core` as an **opt-in experiment** (`NATIVE = False` by default). No tool uses it yet.
- **It works correctly.** It gives the same answers as Python, isolates itself cleanly, uses about 3 MB of memory, and costs no CPU when idle.
- **Where it wins:** handling bursts of file changes, with about half the CPU of the fixed Python version.
- **Where it doesn't:** single calls are as fast in Python, and the idle cost of a running LuckyLook doesn't come from anything Rust would replace.
- **What would change the verdict:** Phase 5 (event bus) and Phase 6 (resource modes) may need to watch many folders continuously, or to keep running while the Python app is unloaded. At that point the helper becomes worth wiring in.

## What was built

| | |
|---|---|
| `native/lucky-core/` | A Rust program with **no dependencies**: only Windows' own functions, so nothing is downloaded from crates.io. 321 lines; `unsafe` appears 12 times, all of it around Windows calls. Release exe: 173 KB. A clean build takes 2.7 s. |
| `native.py` | The Python side, 160 lines. It starts the helper, checks the version handshake, sends a request and waits at most 2 s for the answer, and passes events on. If anything is wrong, it returns `None` and the caller uses Python. |
| Commands | `processes`, `stats` (CPU, memory, power and battery), `volume`, `volume_set`, `mute`, `watch` (file changes in a folder tree, batched every 0.5 s) |
| Events (subscribed, not polled) | sleep and resume, and power changes (`WM_POWERBROADCAST` to a hidden window); which app is in front (`SetWinEventHook`). The app is reported by program name only, never by window title. **Not yet seen firing:** testing them means sleeping the PC or taking the foreground away from you, so they're unverified until Phase 5. |

### Safety design
- **Private channel:** the helper is a child process that talks only over its own stdin/stdout. There's no port or named pipe another program could reach.
- **No way to run anything:** it has no command for running programs or opening files. Changes such as volume are still made by the tool, after your Allow and with an audit line.
- **Dies with LuckyLook:**
  - it sits in a Windows job object with kill-on-close, so it ends even if LuckyLook is force-killed (tested);
  - it also exits when its input closes.
- **Python takes over when it can't help:**
  - If it's off, not built, wrong version, too slow, or dead, Python does the job.
  - If it dies mid-session, it isn't restarted until LuckyLook restarts. The next call goes to Python at once (the self-check requires under 0.5 s).
- **Private folders filtered in Python:**
  - `native.py` refuses to watch a private folder.
  - It drops every reported path inside one before any listener sees it, using the same rule as the Python watcher.
  - The self-check writes a file into a private folder under a watched one and asserts that neither the folder's name nor the file's name ever reaches the listener.
- **Job object checked:** if Windows won't put the helper in the job object, it's ended at once and Python is used.
- **Known gap, shared with the Python watcher:** a change in the instant between "watching" and the listener's first read is missed. The full index pass catches those.

## Measurements (this PC; `benchmarks/native_vs_python.py`)

| What | Rust helper | Python (same Windows calls) | Notes |
|---|---|---|---|
| Starting it, up to the handshake | 47 ms | — | once per session |
| List processes | 10.9 ms | 10.3 ms | Today's `processes` tool runs `tasklist`, which takes **601 ms**. Switching it to the same call from Python is a 60× win that needs no Rust. |
| CPU, memory and power stats | 0.11 ms | 0.04 ms | the round trip between processes costs more than the call itself |
| Read the volume | 4.2 ms | 4.0 ms | same answer (checked) |
| Idle: CPU / memory | 0.0 % / 2.7–3.5 MB | — | it sleeps in Windows until there's an event |
| 60,000 file changes (create, rename and delete in a temporary folder, Unicode names, a subfolder) | **2.3 CPU-s** | 4.3 CPU-s (25–36 s before the fix below) | both saw all 40,001 distinct paths; Windows dropped none |
| Memory for file watching | about 3 MB (the helper process) | one thread and a 1 MB buffer per watched folder, inside LuckyLook's process | measured in separate processes: helper 3.3 MB; a Python process doing only the watching, 31 MB, of which about 26 MB is Python itself |

## Findings along the way
- **A Python bug, found by the comparison.**
  - `indexer.Watcher` read `buf.raw` for every change record. That copies the whole 1 MB buffer each time, so a burst of 60,000 changes cost 25–36 CPU-seconds.
  - The fix is one line: copy only the bytes Windows filled, with `ctypes.string_at`. It brings the burst down to 4.3 CPU-seconds, so most of the gap was this bug, not Python.
  - The watcher runs only when `LIVE = True`, which is off by default, so most users never hit it.
- **Idle CPU: inconclusive, and small.**
  - LuckyLook was measured idle for 60 s per run, twice each, with nothing else running. Results, in % of one core:

    | Loops | Run 1 | Run 2 |
    |---|---|---|
    | all on | 1.51 | 0.73 |
    | all off | 0.99 | 0.65 |
    | tab loop off | 0.52 | 0.68 |
    | reminder loop off | 0.42 | 0.70 |

  - Run-to-run variation is larger than any loop's effect.
  - Nearly all of it is in LuckyLook's Python process. Its WebView2 children measured 0.03 %.
  - Replacing the loops with Rust or with events wouldn't measurably lower idle CPU.
- **Python can subscribe too.** It can make the same two subscriptions (power broadcast, `SetWinEventHook`) through ctypes on the tray window it already runs. That's an option for Phase 5 that needs no extra process.

## Not built, and why
- **Persistent scheduling:** a child process dies with LuckyLook, so it can't make reminders fire while LuckyLook is closed.
  - The right tool for that is **Windows Task Scheduler**: per user, no admin rights, nothing running in between.
  - A second program writing `reminders.json` would also race Python's lock.
- **USN journal (whole-drive change history):** not evaluated. Reading it normally needs admin rights, and LuckyLook must not run elevated.
- **Brightness and media keys:** these already work through Python; moving them adds nothing.

## Criteria used (set before measuring)

| Criterion | Result |
|---|---|
| Correctness | the same answers as Python; self-check parity tests pass |
| Security | stdin/stdout only, can't run anything, job object, Python takes over |
| Memory | about +3 MB (an extra process can only add memory) |
| CPU idle | 0.0 % |
| CPU under load (file bursts) | about half of the fixed Python |
| Startup | 47 ms, off the critical path (started on first use) |
| Speed per call | the same or slower: a round trip between processes against a direct Windows call |
| Maintainability | 321 lines of Rust with 12 uses of `unsafe`, against Python's ctypes for the same calls |
| Packaging | needs cargo to build. Unsigned exes can trigger SmartScreen and antivirus warnings, and ZIP users have no cargo, so it isn't shipped in releases. |

## How to try it, and how to roll back
1. Build it:
   ```powershell
   cd native\lucky-core; cargo build --release
   ```
2. Put `NATIVE = True` in `local_settings.py`.

To roll back, use `NATIVE = False` (the default) or delete `native\lucky-core\target`. Python then does everything, exactly as before.
