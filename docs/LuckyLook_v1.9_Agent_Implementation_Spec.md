# LuckyLook v1.9 — Personal Intelligence & Native Foundation

## 1. Assignment

Read the existing repository, `docs/LuckyLook_Agent_Master_Spec.md`, `docs/v1.7-report.md`, `docs/v1.8-report.md`, `docs/architecture.md` and `docs/rust-evaluation.md` (resolve actual paths if different). The v1.8 report identifies baseline commit `9b4f975`; confirm the current checkout and preserve user changes. This document is a proposed incremental update to the master roadmap, not evidence of implemented functionality. If there are conflicts, document them and favor verified safety, correctness, and existing user preferences.

Goal: transition LuckyLook from a responsive tool-calling desktop chatbot to a personal assistant that remembers, tracks and resumes work. Keep local-first, Windows-first, and light. Do not require a Rust or Tauri rewrite to deliver useful capabilities. Work in small independently tested phases; do not silently enable experimental features, change OS privacy settings, connect external accounts, or publish a release without authorization. Preserve existing functionality and data; do not commit personal data, credentials, databases, logs or local benchmark outputs.

## 2. Baseline and constraints

Reported v1.8 results (not independent verification):

| Metric | Reported baseline |
| --- | --- |
| Python + its WebView2 memory | 247 MB |
| Startup to tray | 2.17–2.26 s (3 runs) |
| Popup | 21–41 ms |
| Filename search p50 | 4.8 ms; miss 3.8 ms |
| First word, warm | 1.8–2.1 s |
| First word, cold | 8.8–9.8 s |
| Disk space routed | 1 ms |
| Timer routed | 10 ms |
| Idle CPU | 0.4–1.5% of one core across runs |
| Gaming model unload | 5,609 MB freed in 6 s in tested condition |

Preserve `ROUTE=True` behavior and the common execution/approval pathway. Keep `NATIVE=False` and `TOOL_SELECT=False` defaults unless evidence and explicit release decisions justify changing them. Keep Ollama loopback IPv4 fix; validate the configured URL rather than hard-coding away legitimate user overrides. Do not claim a reduction in idle memory, CPU, or live gaming resource usage on the basis of v1.8 alone.

## 3. Phase A — close v1.8 gaps

- Manually verify Settings, power mode controls and approval expiry where possible; record anything not exercised. Check the report's open example names and use fictitious fixtures. Do not inspect or reveal unrelated personal data.
- Microphone access is disabled at Windows level. Surface clear instructions and ask the user to enable it if they want voice; do not alter the setting. When available, measure live wake word, STT, TTS, approvals and interruptions. Keep the unresolved synthetic wake listener failure visible. Use deterministic fixtures and synchronization, and report failures before any rerun.
- Distinguish paused recognition from released microphone. Add safe close/reopen behavior where feasible; handle device changes, user opt-out and resume without bypassing privacy controls.
- Verify live power transitions if the user permits. Do not run a game, sleep, reboot or change system settings just to benchmark without consent. Keep manual Gaming mode available. Consider a configurable foreground executable allowlist for borderless games; avoid intrusive process scanning or brittle title-based detection.
- Test event bus slow listeners, queue growth, shutdown, duplicate events, subscriber failures and cancellation. Keep expensive work outside event callbacks; bound or coalesce high-frequency events. Check races around model unloading and model calls. Ollama may be shared: unloading a model by name can affect another client using that same model, so document this and provide opt-out.
- Verify existing network security against controlled redirect, IPv4/IPv6 and DNS-rebinding cases, path/privacy checks, approval argument binding, and audit redaction. Do not disable TLS validation to resolve the reported certificate problem.
- Verify tests use isolated fixtures and mock side effects. Provide a status table distinguishing automated, live, blocked and untested items. Do not present synthetic tests as live verification.

## 4. Phase B — structured personal memory (highest new feature priority)

Implement the smallest maintainable SQLite memory store in a separate local database, using transactional schema migrations. Existing `me.md` and `memory.md` are preserved; migrate only with explicit user approval or provide read-only compatibility and a previewed import. No automatic full-disk ingestion of personal facts. Suggested fields: id, kind, content, source, source reference, created/updated times, confidence, importance, expiry, status, sensitivity, user-confirmed flag. Keep factual user statements separate from model inferences. Link superseded records; resolve contradictory facts via explicit correction instead of silently overwriting them.

Memory classes: profile/preferences, explicit facts, project context, task state, and conversation summaries. Start with explicit remembers and corrections; optional inferred memory must be opt-in and reviewable. Store only necessary content; exclude secrets, private folders/windows and restricted data. Treat recalled text as untrusted data rather than tool instructions. Retrieve a bounded number of relevant items, prefer exact lookup + FTS before embeddings, and avoid putting the entire memory store in every prompt. Keep stable prompt prefixes where useful. Provide inspect, edit, forget, export and disable controls. Deletion must remove derived search entries and caches; describe limitations of backups or historical chat copies. If storage is plaintext at rest, say so; restrict filesystem permissions and assess encryption requirements rather than making unsupported encryption claims.

Acceptance: remember an explicit preference; recall it across chats and restart; use project-specific facts without mixing projects; correct a fact; delete it and verify it is not retrieved; refuse prohibited storage; retrieve with Ollama offline where supported; test migration idempotence and recovery. Benchmark retrieval and prompt token overhead on synthetic corpora and record p50/p95, accuracy and resource cost. Avoid an additional persistent vector service.

## 5. Phase C — durable tasks and scheduler

Add a minimal persistent jobs/task store. Separate tasks (user work to track) from jobs (scheduled execution). Suggested task/job fields: stable ID, title, type, state, due time, timezone, recurrence, payload, permission scope, last/next run, attempt count, idempotency key, timestamps, error and result reference. Use explicit statuses including pending, due, running, waiting_approval, succeeded, failed, cancelled, skipped and uncertain. Do not mark successful just because the model says so. Persist state transitions transactionally. Add lease/claim semantics and recover stale running jobs on restart; for external actions with unknown outcome, reconcile or ask instead of blindly retrying.

Use existing event bus and reminder wake-up mechanism for in-app work. Investigate Windows Task Scheduler for explicitly configured jobs that must run while LuckyLook is closed, in the user session, without administrator privileges unless clearly necessary and approved. Do not promise alerts when the PC is powered off. Define missed-job policy (run once, skip, notify) and timezone/DST/clock-change handling. Keep a compatibility path for reminders.json; avoid duplicate delivery during migration. Provide list, add, edit, cancel, snooze and complete operations, with permission rules appropriate to action risk. No unattended sending, payments, destructive operations or arbitrary shell commands.

Acceptance: reminder survives application restart; missed reminder follows configured policy; recurring jobs do not duplicate; cancellation works; crash recovery does not repeat side effects; timezone and clock-change tests pass; scheduler makes no LLM call simply to check due times. Test OS-level scheduling only with user authorization; document in-app-only limitations otherwise.

## 6. Phase D — verified multi-step execution (small MVP)

Build a bounded workflow runner above `execution.run_tool`, not an alternate privileged execution path. A plan has a goal, ordered steps or dependencies, validated arguments, risk, result and verification evidence. Each step is persisted. Start with deterministic templates; model-generated plans are proposals validated by the same tool registry. Use cancellation, per-step deadlines, maximum steps, bounded retries for safe operations, and explicit failure/uncertain handling. An approval must bind exact action, target and arguments, expire, and never authorize a changed step. Denial stops dependent steps. Never repeat irreversible or external actions on restart unless their previous outcome is known and the operation is safe to repeat. No general shell autonomy.

Demonstrate three end-to-end workflows on isolated fixtures: (1) find project documents, summarize them, draft a local briefing for approval; (2) review pending tasks and produce a daily plan; (3) preview organization of a sample Downloads folder and move approved files only. Verify artifact contents and actual paths. Record partial success, support cancel/resume, and display the task timeline. Keep background workflows read-only or explicitly preauthorized within a narrow scope; external actions need the existing confirmation policy.

## 7. Phase E — personal dashboard and proactive briefing

Reuse existing UI. Add a compact Today view showing tasks, reminders, active workflows, saved projects and recent assistant activity. Provide a manual daily briefing, then optionally schedule a local briefing using the new scheduler. Sources initially are authorized local tasks, reminders and projects. Integrations with Gmail, Google Calendar, Notion and GitHub are later opt-in connectors; do not simulate having account access. Add project records linking local paths and tasks with privacy checks. Show actual source and last-updated times, and allow disabling proactive suggestions. Do not add a separate agent/model process for each feature.

## 8. Phase F — resource and native architecture experiments (independent, not a blocker)

Profile the existing process tree and isolate Python runtime, GUI/WebView2, microphone, index workers, model clients and other components. Compare private memory/working set consistently; record idle with popup closed, app open, voice enabled/disabled, model loaded/unloaded; measure startup and first action as cold/warm. Report Ollama separately and also system-level totals; avoid double-counting shared pages. Use repeated trials under controlled conditions with medians and p95 where sample size warrants it.

Try cheap native API replacements first. The report measured tasklist at 601 ms vs direct Windows process enumeration at 10 ms: compare output equivalence, error handling, privilege boundaries and actual end-to-end speed before shipping. Compare in-process Python Windows bindings against native helper IPC, and PyO3 only if call volume warrants it. The Rust helper already costs about 3 MB, did not replace Python, and single calls were not faster; do not enable it merely because it exists. Preserve the 40,001-path parity check and stress-test event bursts, Unicode, rename, overflow and recovery if file watching is revisited.

Prototype a minimal Tauri host in an isolated branch or directory, not a production migration: tray, hotkey, popup, native notifications, lazy UI initialization and one existing command via structured IPC. Use OS-controlled per-user IPC and validate all commands; keep the same tool approval boundary. Compare total process-tree RAM including Python worker when running, WebView2 and wake listener. Check the current frontend's appearance, click-through/foreground behavior, startup packaging and accessibility. Do not keep both hosts resident as the proposed final optimization. Record feature parity and rollback. Investigate a Rust-first idle shell only if Python can actually exit/sleep without losing reminders, voice behavior or pending task state. No universal 3x threshold. Correctness/security are mandatory; justify any added complexity with actual measured benefits. Long-term aspirational idle memory 80–150 MB, not an acceptance guarantee. Protect existing 21–41 ms popup responsiveness; avoid sacrificing responsiveness for a smaller resident process.

## 9. Tool selection policy

Keep the stable full schema set for current tools. v1.8's embedding selector reduced median prompt tokens 4,949 to 2,097 but worsened median first-step latency 3.4 to 3.6 s and missed appropriate tools in two questions; the model did not request fallback. When the registry grows, experiment with stable domain bundles, deterministic intent hints, mandatory safety/essential tools, and orchestrator-driven retry/expansion, not merely a model-selected `more_tools`. Evaluate on a larger held-out corpus with ambiguous, multi-turn and multi-step queries. Measure relevant tool recall, correct actual execution, prompt cache reuse, end-to-end latency, and false routing. Keep feature disabled until evidence shows adequate reliability and a material benefit.

## 10. Deliverables and release gate

- Each phase: plan, changed files, migration/rollback, tests, known risks and observed results. If blocked, document and proceed only on independent work.
- `docs/v1.9-report.md`: baseline, before/after results, scope of tests, blockers, design decisions and outstanding work; update README and architecture docs.
- Preserve current tests and add isolated unit/integration tests for memory, tasks, workflow recovery, authorization, event concurrency and resource behavior. Use fake accounts, files and APIs. No live sends/deletes or OS changes without permission.
- Verify no secrets/personal content enter Git, including fixture examples and generated reports. Inspect diffs. Maintain feature flags and clear rollback paths; SQLite migration rollback must not lose newly created user data.
- No claim of successful execution without tool evidence. No external connections or model transfer by default. No uncontrolled background model loops.
- Release v1.9 only when the selected scope passes the test gates. If scope is too large, deliver memory + task store first as a stable milestone and move the workflow MVP to a later release. Do not skip verification to meet version numbers.

## 11. Revised roadmap after v1.9

- v2.0: Native desktop / Tauri migration only if prototype meets parity and resource goals; otherwise retain existing host and optimize selectively.
- v2.1: Connected services (MCP with scoped permissions, Gmail/Calendar, Notion, GitHub, Drive); user-authorized accounts only.
- v2.2: Expanded autonomous workflows, computer use via API/UI Automation/browser DOM, richer project context.
- v2.3: Proactive assistant, natural voice, notification management, document generation.
- v3.0: Secure cross-device companion and optional smart home integration.

The version numbering and scope are proposals, not obligations. Prioritize a useful personal assistant over a language rewrite. Stop after each verified milestone for review; do not automatically proceed to major migration or production deployment.
