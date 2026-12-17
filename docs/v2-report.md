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
