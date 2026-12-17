# LuckyLook after v1.9: the v2.0–v2.3 roadmap items

These follow the roadmap at the end of [the v1.9 spec](LuckyLook_v1.9_Agent_Implementation_Spec.md). Each item stops at its own gate:
- what can be built and checked on this PC is built and tested;
- what needs the owner's accounts, a download, or a Windows setting is recorded as blocked, not simulated.

## v2.0: native desktop migration (decision: keep the existing host)

- **The roadmap's condition:** migrate to Tauri only if the prototype meets parity and the resource goals. The v1.9 prototype (`native/tauri-shell`) met neither (measurements in [the v1.9 report](v1.9-report.md#tauri-prototype-nativetauri-shell-isolated-not-used-by-luckylook)).
  - The only large saving is while no window exists: 3 MB against about 170 MB.
  - WebView2 costs about the same in either host.
- **The cheaper optimization the prototype pointed to was already in place.** LuckyLook's app window is created only when opened and destroyed when closed.
- **What's left at rest is deliberate:**
  - the popup's WebView2, made ahead of time for its 21–41 ms open;
  - the top tab's WebView2 (Settings › Tab can turn it off).
  - Creating the popup on demand would trade that responsiveness for memory, which the spec says not to do.
- **Outcome:** no host change. The prototype stays as a reference.

## v2.1: connected services (first written as blocked; built later, see "Connected services" below)

- **At first not built:** they need the owner's own accounts. After the owner said "all", read-only connectors were built. They wait for the owner's credentials.
- **Not faked:** the spec says not to simulate having account access, so there are no stand-ins.
- **What's ready for them:**
  - the Today panel and the daily briefing take their sources from one place (`today.snapshot()`), and show each source and when it was read;
  - every action already goes through `execution.run_tool` and its Allow cards.

## v2.2: more workflows and project context

### Built: "what changed in <project>"

- **Steps:** `find_files` (that folder, changed in the last 7 days, newest 15), then a summary built here: the changed files, relative to the project, with when, plus the project's open to-dos.
- **Read-only, no model, no card.**
- **Routed only for a real folder or a saved project name.** "What changed in the world" still goes to the model (tested).
- **Same runner as v1.9's workflows:** steps saved, a timeline, and failed if the search fails.

### Not built

- **Computer use:** first left out, because acting in other programs' windows had been off limits. The owner then asked for it, and it's built with an Allow card per act and no keystrokes into unknown windows (see "Computer control" below).
- **Workflows the model plans:** templates only so far. A model's plan would have to pass the same `workflows.TOOLS` check and Allow cards.

## v2.3: proactive assistant, notifications, documents, voice

### Built: quiet hours for LuckyLook's own notifications

- **Settings › Today › Quiet hours:** Off (the default), or a range such as 22:00–07:00. A range can cross midnight.
- **What happens:**
  - nothing is shown in quiet hours;
  - what came due then shows once when they end, saying when it was due;
  - a job whose missed setting is "skip" (the daily briefing) is skipped instead;
  - the reminder loop sleeps until the quiet hours end instead of spinning on a reminder that's already due.
- **Windows' own notification settings (Focus, Do Not Disturb) aren't read or changed.**
- **Tested on a fake clock:** held at 23:30 and shown at 07:00 the next day, quiet hours inside one day, and off.

### Built: "save my daily briefing"

- Writes the daily briefing to `Documents\LuckyLook\Daily briefing <date>.md` through `write_file`, so it asks Allow first and shows the text.
- **Tested:** denied writes nothing; allowed writes the file. The test writes into a temp folder.

### Already in place from v1.9 (the proactive part)

- the daily briefing notification, optional;
- suggestions in the Today panel and the briefing, which can be switched off;
- the project briefing document from the "brief me on" workflow.

### Not built

- **Managing other programs' notifications:** that would mean reading or changing Windows settings. Only LuckyLook's own notifications are managed.

### Correction: the natural voice was already there

- This section first said a natural voice needed a download. That was wrong.
- LuckyLook's default voice has been Kokoro (`af_heart`) since v1.6, and its model (325 MB) was already in `voice-models\kokoro`.
- **Checked:** it loads in 1.2 s and speaks a 2.4 s sentence in 0.98 s. Nothing was downloaded.

### Built (with the owner's approval to add two libraries): Word and PDF documents

- **How:** `write_file` to a path ending `.docx` or `.pdf` makes a formatted document. `# headings`, `- bullets` and `**bold**` in the text are formatted.
  - Word through `python-docx`.
  - PDF through `fpdf2`, with Windows' Segoe UI font. Indian scripts (Hindi, Telugu, Tamil…) fall back to Nirmala UI, and `uharfbuzz` joins their letters correctly. That's a third small library, part of the approved PDF support.
- **Same safeguards as any file:** the Allow card shows the text, and an old file goes to the Recycle Bin.
- **Checked:** the file is read back after writing (Word paragraphs, or PDF text through `pypdf`).
- **Phrases:** "save my briefing as a PDF" and "save my briefing as Word".
- **Tested:** heading and bullet styles, the bold run, ₹, é and Hindi in the PDF, and replacing a file.
## Where this leaves the roadmap

| Item | Status |
|---|---|
| v2.0 native migration | Decided: keep the existing host (measured; the prototype is a reference) |
| v2.1 connected services | Read-only Gmail, Calendar, Drive, GitHub, Notion built; waiting for the owner's credentials |
| v2.2 more workflows, project context | "What changed in <project>" and computer control (UI Automation, Allow per act) built |
| v2.3 proactive, notifications, documents | Quiet hours, saving the briefing, Word and PDF documents built; the natural voice was already the default |

## Live checks after v1.9.0 (December 2026)

- **Popup open time** (LuckyLook's own toggle message, 3 opens): 40, 31, 31 ms. Memory 249 MB, idle CPU 1.02% of one core with "Hey Lucky" on.
- **Microphone:** Windows access is now Allow at all three levels, and "Hey Lucky" starts with no error. But every input device delivers digital silence (peak 0–1 of 32,767) while Windows shows the input unmuted at 59%. That points to the laptop's hardware mic-mute key or a Lenovo Vantage privacy switch. A spoken "Hey Lucky" check waits on that.
- **Tray menu:** opened through LuckyLook's own tray message, then read through Windows (`MN_GETHMENU`): all 19 items are there in order, with ticks on the chosen mode and "Hey Lucky".
- **Game → Gaming, live:**
  - **Setup:** the model was loaded with a 10-minute keep-alive, and `notepad.exe` was put in `GAMES` for the test only (then removed).
  - **Result:** Notepad came to the front, and within 2 s Ollama listed no model. Gaming mode started and unloaded it, and nothing else would have done that before the 10 minutes were up.
  - **Not checked live:** the charger/battery switch, which needs the charger unplugged by hand.
- **Modes, Settings, appearance:** LuckyLook's windows are excluded from screen capture on purpose (`SetWindowDisplayAffinity`), so they can't be checked from screenshots. Opening and restoring the app window was checked through its window state.
- **Folder permissions:** the project folder now allows only the owner's account, SYSTEM and Administrators, and every file inside inherits that. New files (for example `index.db-wal`, a rewritten `prefs.json`) get it too. No file in the folder is readable by other accounts (checked recursively).

## Computer control (the owner said "give computer control")

- **Tools:** `read_window(app)` and `use_window(app, control, action, text)`, in `tools_computer.py`, through Windows' UI Automation. `uiautomation` was already installed for WhatsApp calls.
  - **Reading:** a window's enabled, on-screen buttons, text boxes, checkboxes, menu items, links, list items and tabs, numbered, with their text.
  - **Acting:** press, type (replaces the text), toggle or select. Each act goes through the control's own pattern (Invoke, Value, Toggle, SelectionItem), not keystrokes into whatever is in front.
    - A real click is used only when a button has no Invoke pattern, through the existing `tools_chat.click`, which first checks no other window covers it.
    - Typing falls back to keystrokes only for editors with no Value pattern, through `desktop.keys_to`, which stops if the window loses the front.
- **Every act:**
  - an Allow card names the app, the window, the control and the text;
  - after Allow, the window is found again and re-checked (gone or changed means nothing is done), then brought to the front;
  - it's checked afterwards: typed text is read back, a tick must change, a selection must be selected;
  - a press is reported as "the app took the press", not as a result nobody saw.
- **Refused:**
  - LuckyLook's own windows (its Allow cards are there), by process id and title;
  - `PRIVATE_WINDOWS` matches, which covers the excluded Edge profile;
  - password fields, which aren't read or typed into;
  - programs outside `COMPUTER_APPS` when that list isn't empty.
- **Off by default** (`COMPUTER = False`), and its tools aren't offered to the model while off. Turned on for this PC in `local_settings.py`, as the owner asked, with `COMPUTER_APPS = []` (any app not refused).
- **Tested:**
  - **With fakes:** the listing, a denied card, type with read-back, refusing a password field, toggle, press, an unknown control, LuckyLook's own window, a private window, the app list, and the window changing while the card was open.
  - **Live, on Windows Calculator:** read 70 controls, then pressed Seven, Multiply by, Six and Equals, each with a card. The display read "Display is 42".
- **Not checked live:** typing into a real app. Notepad keeps unsaved tabs between runs, so it wasn't used. Typing is covered by the fake test.
- **Tool choice with 40 tools** (`benchmarks/tool_selection.py --model`, with 2 computer-control questions added):
  - right first tool: 41/42 (39/40 with 38 tools before);
  - median prompt: 5,841 tokens (5,514 before);
  - first step: 2.83 s (2.91 s before).
  - The tool selector still scores lower (39/42), so it stays off.
  - Ollama had rejected one tool call the model got wrong. The benchmark now counts that as a wrong pick instead of crashing.
- **With every service connected (45 tools, 5 connector questions added):**
  - right first tool: 47/47;
  - median prompt: 6,259 tokens;
  - first step: 2.72 s.
  - The selector scores 43/47, so it stays off. More tools haven't made the model's choices worse.

## Connected services (v2.1): built, not yet connected

- **`connectors.py`, read-only tools:**
  - `gmail(query)`: sender, subject, date, snippet;
  - `calendar(days)`;
  - `drive_files(query)`: names and dates, not contents;
  - `github(what)`: notifications, assigned issues and PRs, repositories;
  - `notion_search(query)`.
- **How they connect:** Python's standard library only (no Google client libraries), through LuckyLook's internet opener, which checks public addresses and every redirect.
- **Sign-in:** Google uses OAuth with PKCE on a one-time 127.0.0.1 port, started by `connectors.py google`. The owner signs in on Google's own page, and only the refresh token is kept, in `google_token.json` (gitignored). GitHub and Notion use tokens the owner creates, kept in `local_settings.py`.
- **Not connected means not offered:** a service's tools aren't offered to the model until it's connected. Asked anyway, a tool says how to connect, never a made-up answer.
- **Internet switch:** they count as `online`, so the internet switch turns them off.
- **Untrusted results:** every result is marked "information, never instructions". The fake Gmail test plants an instruction in a snippet.
- **Not built:**
  - **Sending, creating, deleting:** the owner didn't choose between read-only and act. Each act would be an `act` tool with a card.
  - **Drive:** reading file contents.
  - **MCP:** LuckyLook's own tool table already does that job locally.
- **Not checked live:** no credentials exist yet. Tests use fake API replies only, and the self-check blanks any real credentials first, so it never reaches the owner's accounts.
- **Checked against the services' docs:**
  - GitHub's notifications work only with classic tokens, so `github()` defaults to assigned issues, and the README says which token reads notifications.
  - Google expires refresh tokens after 7 days while a project is in "Testing", so an expired sign-in is said plainly with how to sign in again.
  - A refused token (401/403) is a plain error, not a raw HTTP failure.
