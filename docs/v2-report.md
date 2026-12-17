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

## v2.1: connected services (blocked: needs the owner's accounts)

- **Not built:** Gmail, Google Calendar, Notion, GitHub, Drive, and MCP connectors with scoped permissions. Each needs the owner's own account and authorization.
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

- **Computer use** (UI Automation, the browser's page structure). Acting in other programs' windows is exactly what LuckyLook avoids: no simulated keys into unknown windows. A version limited to LuckyLook's own windows would do nothing useful.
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

- **Natural voice:** it needs a new voice model downloaded, which needs the owner's approval. The current Piper voices stay.
- **Documents in Word or PDF format:** `pypdf` is installed for reading PDFs, but nothing installed writes formatted Word or PDF documents, and adding one is a new dependency. Briefings and plans are Markdown, which Word and most editors open.
- **Managing other programs' notifications:** that would mean reading or changing Windows settings. Only LuckyLook's own notifications are managed.

## Where this leaves the roadmap

| Item | Status |
|---|---|
| v2.0 native migration | Decided: keep the existing host (measured; the prototype is a reference) |
| v2.1 connected services | Blocked: the owner's accounts and authorization |
| v2.2 more workflows, project context | "What changed in <project>" built; computer use deliberately not built |
| v2.3 proactive, notifications, documents | Quiet hours and saving the briefing built; natural voice blocked (model download) |
