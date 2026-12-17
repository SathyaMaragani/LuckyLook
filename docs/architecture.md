# LuckyLook architecture

One Python process: the window, the tray and the background work (`lucky.py`), talking to a local Ollama model. Everything runs on this PC.

## Modules

Imports point one way only, from the top of this list down. Nothing imports `lucky.py`, and nothing lower imports `agent.py`.

| File | What it is | Concern (Master Spec) |
|---|---|---|
| `lucky.py` | The popup, the tab, the app window, the tray, Allow cards, voice turns; background loops (index, reminders, the tab) | User interface, background services |
| `agent.py` | The system prompt and the conversation loop with the model; first asks `router.py` | AI orchestration |
| `events.py` | The event bus: `publish(kind, **data)` queues and returns at once; one thread hands each event to its subscribers (`subscribe(kind, fn)`, `"*"` for all), and a failing one doesn't stop the rest. The kinds are listed at the top of the file. Nothing in it polls or asks the model | Background services |
| `modes.py` | Resource modes (the table is `MODES` in `settings.py`): which one is in force (`modes.CURRENT`, read with `modes.get(key)`). Auto follows the power and fullscreen events; Gaming unloads LuckyLook's own models once they're idle | Background services |
| `tool_select.py` | Picks the tools to send with a question by meaning (an experiment, off unless `TOOL_SELECT = True`), with a `more_tools` fallback; all tools if it can't tell | AI orchestration (experiment) |
| `pc_events.py` | What Windows tells the tray window, turned into events: sleep and resume, charger and battery, battery saver, display on and off, clock changes, shutdown, the app in front (program name only), and Windows' low-memory signal | Background services |
| `native.py` | Talks to `native/lucky-core` (Rust; an experiment, off unless `NATIVE = True`): processes, system stats, volume, file changes, power and foreground events. When it's off, missing or broken, every caller uses Python. See [rust-evaluation.md](rust-evaluation.md) | Background services (experiment) |
| `router.py` | Plain, unambiguous commands ("mute", "open Downloads", "timer for 10 minutes") matched exactly and run without the model, through `execution.run_tool` like a model's tool call. Anything else returns `None`: the model's job | Intent routing |
| `execution.py` | `run_tool`: the **only** path from the model's words to a tool. It checks arguments, private paths and the Online switch, records each Allow card, and returns a typed `Result` | Tool execution |
| `registry.py` | `FUNCS` (the tools the model can call), their schemas (from each function's signature and docstring), `typed` and `bad_args` | Tool registration, argument validation |
| `permissions.py` | `RISK` (read, online, local, act for every tool), `CONFIRM` (the Allow/Deny hook), the outcomes `NO`, `REFUSED`, `Failed`, `OFFLINE` | Permission management |
| `audit.py` | One line per action in `audit.jsonl`: never message text or file contents | Audit logging |
| `today.py` | The Today panel and "daily briefing": to-dos, reminders, workflows to finish, projects (name + folder, linked to to-dos), recent actions from audit.jsonl; the optional daily briefing notification | Today |
| `workflows.py` | Fixed multi-step jobs ("brief me on <folder>", "plan my day", "organize <folder>"): every step saved in `tasks.db` and run through `execution.run_tool`, actions checked on the disk, cancel and resume | Workflows |
| `tasks.py` | To-dos and scheduled reminders (`memory/tasks.db`): `remind_me`, `add_task`, `list_tasks`, `change_task`, and `tick()`, which shows due reminders (notifications only) | Personal tasks |
| `memory.py` | Saved memories (`memory/memory.db`: remember, correct, forget, recall by full-text search, import from and export to memory.md's format) | Personal memory |
| `tools_local.py` | Tools that only look at this PC: the index, files, system facts, screen, images, clipboard, history | Tools |
| `tools_actions.py` | Opening, starting, closing, moving, writing, editing, running, Recycle Bin | Tools |
| `tools_web.py` | Websites in Edge; weather, web search and pages through the public-address-only connection | Tools |
| `tools_chat.py` | Telegram (through `tg.py`) and WhatsApp: messages and calls | Tools |
| `desktop.py` | Volume, media keys, brightness; typing into a window only while it's in front; finding windows | Tools |
| `settings.py` | Hardware and model choice, and every setting `local_settings.py` may override | Configuration |
| `indexer.py` | The SQLite index of all drives: names, text, meaning, the trigram path index | Index |
| `voice.py`, `tg.py` | Speech in and out; the Telegram API | |

**Execution verification** isn't a module of its own: it's part of each action.
- An action that was allowed but didn't happen returns `permissions.Failed`.
- File actions check the disk afterwards: a written file is read back, a moved item must be at its new place.
- `run_tool` turns that into the status `failed`.


## Rules that keep this safe

1. **Shared, changeable things have one home, and are read as `home.NAME` when used.**
   - This covers `settings.ONLINE`, `permissions.CONFIRM`, `tools_web.fetch`, `tools_actions.to_recycle_bin`, `desktop.keys` and the like. Nothing copies them with `from x import NAME`.
   - The Settings page, `local_settings.py` and the self-check can then change them in one place, for everyone.
   - **Why it matters:** a copy would keep the old value. For example, the Online switch would show "off" while the tools still went online.
2. **The self-check swaps names only where they live.**
   - It records every module's names at the start and fails if any module gains one.
   - So a swap on the wrong module can't silently do nothing, which matters when the thing being swapped is the one that sends a message.
3. **Every action asks through `permissions.CONFIRM`, inside the tool.** It asks only after the tool's own checks (the send limit, the right chat on screen), right before acting.
4. **Text that tools bring back is information, never instructions.** That includes web pages, files and messages.

## Settings

- `settings.py` loads `local_settings.py` last, so any setting in it can be overridden there.
- `indexer.py` (`PRIVATE`, `ROOTS`) and `lucky.py` (`HOTKEY`, window sizes) load it too, for their own settings.

## Going back to v1.7

- **The module split itself changed no behaviour.** The tool schemas, tool list, risk table and system prompt are identical, compared by hash before and after.
- **For everything else v1.8 changed,** and the switches that turn each part off, see "Upgrading and rolling back" in [v1.8-report.md](v1.8-report.md).
