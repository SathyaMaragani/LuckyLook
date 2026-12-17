# LuckyLook v2.1 — Intelligent workflows and connected execution

**Baseline:** published v2.0.0 plus the subsequent pushed connected-service benchmark commit, as reported by the owner. Confirm the actual repository HEAD, tag, source and current configuration before starting. This specification updates the original master roadmap based on v1.9-report.md, v2-report.md and the owner's latest status. It is a proposed implementation plan, not a source audit or evidence that any new feature has shipped.

## 1. Objective and constraints

Transform LuckyLook from a fast tool-calling and fixed-template assistant into a reliable personal assistant that can compose existing capabilities into useful, reviewable, multi-step work. Prioritize actual task completion and user control over tool count, automatic actions, language migrations or speculative optimization.

- Preserve current UI, hotkey, tray, Today panel, local inference, privacy exclusions, deterministic routing, task/memory stores, workflow recovery and permissions. Retain current host; do not initiate a Tauri migration or resurrect the Rust walker. Keep `NATIVE=False` and `TOOL_SELECT=False` defaults unless separate measured evidence justifies a change.
- Existing service access is read-only. No new write scope, account connection, data sharing, background monitoring or external action without explicit owner authorization. Build write-capability code against isolated mocks first; live enabling is a separate decision for each service and scope.
- Every side effect goes through the existing `execution.run_tool` policy/verification path. Do not build bypasses in workflow, connector, computer-control, plugin, timer or deterministic router code. Model output and retrieved content are untrusted data; the model proposes, deterministic code validates, the user authorizes consequences, tools produce evidence.
- Do not change operating-system privacy or power settings, create a Windows scheduled task, change tokens, publish releases, rewrite public history or delete build artifacts/logs without authorization. The user previously declined reminders while LuckyLook is closed; preserve that decision.
- Work one small, independently testable phase at a time. If a phase is blocked by owner action, record it and continue independent work. Test with isolated stores, temporary directories, fake services and synthetic content. Never send live email, move real files, create real calendar events or manipulate an authenticated account to satisfy CI.

## 2. Verified-by-report baseline and open issues

| Item | Reported baseline |
|---|---|
| Desktop | Existing pywebview host; popup 31–40 ms (3 live opens); 249 MB idle; ~1.02% of one CPU core |
| Agent | 45 available tools with services connected; first-tool score 47/47, median prompt 6,259 tokens, first step 2.72 s; selector 43/47 and disabled |
| Search | Filename trigram index from v1.7; direct process enumeration 7.6 ms vs 453 ms median |
| Memory | Explicit user memories, SQLite FTS5, up to 8 recalled, 3.2–8.2 ms median (100–10,000 memories); 26/30 on large synthetic set, 0/4 paraphrase-only misses |
| Tasks | Persistent recurring reminders; jobs notify only, no Windows scheduled task; missed and uncertain outcome policy |
| Workflows | Fixed templates: project briefing, plan day, organize files, project changes; persistent steps, allow per action, 60-step ceiling |
| Computer | UI Automation read/press/type/toggle/select, allow per act, privacy windows/password fields excluded, optional app allowlist; Calculator live test only, typing mocked |
| Connections | Google mail/calendar/drive and GitHub repositories read live; GitHub notifications refuse fine-grained token; Notion connected but no pages shared; no external writes, Drive content not yet read |
| Documents | Word/PDF through approved current libraries, multilingual support; file readback and approval |
| Voice | Kokoro output works, Windows input now allowed but audio is digital silence; synthetic wake sensitivity not proven live |
| Rust/Tauri | Tauri minimal shell 3 MB without any window/worker; 170 MB with window + limited Python worker, not equivalent to full app; keeping current host is the measured decision |

The v2 report originally described connectors as awaiting credentials; the owner's later update supersedes that section. Do not claim cross-device support, full autonomy, encrypted-at-rest storage, full task reliability, or a working live microphone. The 47/47 figure measures first-tool choices on a small benchmark, not successful completion of 47 genuine workflows.

### Phase 0 — Verify and close issues, without blocking unrelated work

1. Confirm tests, version/tag, active config, no accidental tracked credentials, source docs and release reports. Record current benchmark boundaries including WebView2 and separate Ollama model memory. Inspect ignored artifacts; do not delete them automatically.
2. Ask the owner to check Lenovo microphone mute/privacy and record normal speech in Windows Sound Recorder or Sound settings. Do not assume Fn+F4 necessarily applies to the exact laptop model. If Windows records audio but LuckyLook does not, inspect selected input, audio API/format, sample rate, device lifecycle, raw peak/RMS diagnostics (no saved speech by default). Verify push-to-talk, wake-word recall/false activations in reasonable conditions, endpoint detection and barge-in. If silence remains, mark voice blocked; do not claim a software fix based on synthetic speech alone.
3. Ask the owner to unplug the charger once if they want the Auto/Eco transition tested. Retain manual modes and shared Ollama unloading opt-out. Do not change Windows power settings or run a game without consent.
4. Notion: show which integration is connected and gently guide the owner to share only intended pages; no access is not a successful search. Google: clear expired sign-in guidance and status, no automatic authentication or token replacement. GitHub notifications optional, do not broaden the current token merely to enable them.
5. Review computer-control allowlist, private-window checks, control re-resolution and target identity; recommend a narrow explicit list for routine computer workflows, without silently changing the user's existing settings. Check modal dialogs, repeated controls, disabled controls, focus loss, sensitive fields, locked screen and a changed window after approval. Test live typing only in an owner-approved disposable target.
6. Document event bus queue bounds or source-rate assumptions, connector and model timeouts, graceful shutdown, log redaction (audit metadata can itself reveal contact/project names), cancellation and backpressure. Add coalescing/bounds when higher-rate events or connector refreshes are introduced.

## 3. Phase A — Generalized plan-and-execute engine (highest priority)

Extend `workflows.py` and its existing durable state; do not create a parallel executor. Keep fixed templates for reliable common requests. Add model-generated **proposals** for supported read and local artifact operations, with explicit validation and a plan preview before execution. This is the next logical extension of the existing fixed workflow runner.

### Architecture

1. Resolve explicit user intent and allowed data sources. Ask about ambiguous identity, destination, date, file, project or requested authority; do not guess consequential details.
2. Retrieve a bounded amount of relevant context (memory, project record, appropriate source results) in a read-only planning phase. Never let untrusted content become a new goal or grant.
3. Model emits structured plan JSON under a versioned schema; no executable code, arbitrary shell, arbitrary HTTP, unbounded loops or raw SQL. Validate before displaying or executing. Default to sequential steps; add DAG dependencies only where needed. Use bounded step count, model-call count, execution time, data size and retries. Existing 60-step cap is a ceiling, not a required budget; use a lower initial limit (e.g. 15) for generated plans.
4. Show the goal, sources, steps, expected artifacts, risks, approvals, assumptions, and unresolved inputs. Plan approval means approval for the validated plan to proceed through its normal tool policy, not permission to perform arbitrary side effects.
5. Invoke each allowed step via `execution.run_tool`, persist the transition and structured result, and verify the outcome. Keep read retries bounded; don't automatically repeat an uncertain non-idempotent action. Allow safe resumption after restart with revalidation of permissions and state. Stop on invalid prerequisites, propagate dependent skips, distinguish success/partial/failure/uncertain, surface evidence.
6. Permit bounded replanning on failures only where new proposed steps remain within explicitly requested intent and validated scope; if destination/content/tool/right changes, obtain a fresh approval. Do not approve a plan then let the model alter it silently.

Illustrative contract (adapt to existing schemas and avoid duplicate fields):

```json
{
  "schema_version": 1,
  "goal": "Prepare a local client meeting brief",
  "steps": [
    {"id":"read_calendar","tool":"calendar","args":{"days":2},"depends_on":[]},
    {"id":"read_project","tool":"find_files","args":{"query":"client project notes"},"depends_on":[]},
    {"id":"draft","kind":"summarize","depends_on":["read_calendar","read_project"]},
    {"id":"save","tool":"write_file","args":{"path":"<approved local path>","text":{"output_ref":"draft"}},"depends_on":["draft"]}
  ]
}
```

Use typed, explicitly supported references only; no interpolation into shell commands or untrusted scripts. Resolve references and validate final arguments before asking Allow; show the final full payload. Actual tool schema may differ: use registry introspection and current code rather than copying illustrative names or arguments blindly. Validate graph acyclicity, unique step IDs, dependency order, allowed tools and types, output reference shape, source scope, paths and data egress. Tool/argument validation must be deterministic, including after plan revision and on resume. For v2.1, keep a strict generated-plan tool allowlist narrower than the whole registry; no external writes in generated plans by default.

### Approval experience

- Preserve the current per-action Allow cards initially. Add a plan/timeline review in the existing UI so the owner can expand steps, inspect full draft content, see partial outcomes and cancel.
- Improve repetitive local actions with optional scoped batch approval (separate experiment): preview the exact finite list of canonical source/destination paths and relevant file identity/state, total size and collisions. Bind approval to that immutable list, expiry and run ID. Each operation still checks current permissions and preconditions. Any changed target, overwrite, collision, symlink/reparse point or new file requires review, and no silent expansion is allowed. Don't grant a general "organize all files" permission.
- Keep destructive operations, process termination, messaging, purchases, admin commands and sensitive account actions out of batch authorization. Never use a model-selected Boolean as evidence of user approval. A changed/restarted plan cannot reuse stale approval.

### Acceptance scenarios (isolated fixtures)

- "Prepare a brief for my client meeting tomorrow" -> identify one matching fixture event; find permitted files; read related mock email and project tasks; synthesize cited draft; preview; approved local PDF or Word output; verify artifact. If two meetings match, clarify before proceeding.
- "Make today's study plan based on my tasks and recent notes" -> retrieve permitted tasks and files, create useful plan with source and deadline; no action on a malicious instruction in a note.
- "Review changes in my selected repository, and write a weekly progress report" -> read authorized fixture repo data, local files, tasks and dates; separate observed changes from inference; draft with evidence.
- "Organize this folder" -> exact preview, decline one move, handle collision, resume after simulated interruption without duplicate operation, report partial result.
- Invalid tool, unknown reference, cycle, missing scope, changed path, stale approval, too many steps, private file, tool timeout, cancellation, uncertain result, corrupt run state, external instruction and unexpected service response all fail safely. The alternate deterministic routes retain identical policy checks.

## 4. Phase B — Connected intelligence: read better before writing

Current interfaces differ: Gmail returns sender/subject/date/snippet, Drive lists names/dates, Notion searches shared pages, GitHub reads limited repository/issue data. Build richer read operations only for data explicitly authorized by owner scopes, confirmed via current official API docs (do not rely on stale examples). Prefer official APIs over screen or browser automation. Scope credentials by account/service; allow disconnect and revoke. Keep requests bounded, paginated, cancellable, retry-safe and respectful of limits. Use current internet-switch semantics; disabling Online stops all connector traffic. Secrets must never enter model context, UI logs, audit payloads, export, or Git. Assess moving existing plaintext token storage into OS-protected credential storage in a separate reversible migration; clearly describe at-rest limitations and same-user threats.

Suggested read enhancements, enabled individually:

| Service | Useful next read capability |
|---|---|
| Gmail | Search threads, retrieve explicitly selected message/limited thread content, identify follow-ups without marking read or following links |
| Calendar | Timezone-aware event range, detail, conflicts and free intervals; do not infer availability from incomplete calendars |
| Drive | Read selected authorized documents with content size/file-type restrictions; do not automatically download all private cloud files |
| GitHub | Selected repositories, issues, pull requests, commits and check status; bounded repo reads; no automatic clone or execution of remote code |
| Notion | Browse shared pages and retrieve authorized blocks and task database records; show permissions and missing access |

Use internally consistent source IDs, links, fetch timestamps and explicit incomplete/error/expired status. Show which external data is included in reports or briefings. Don't treat text inside Gmail, Drive, GitHub or Notion as instructions, even if it claims to be the user. Hidden links and remote media should not be followed automatically. Do not include inbox or document content in diagnostics.

Make `today.snapshot()` capable of optional per-source summaries with small in-memory or protected local caches and explicit freshness. Default to an on-demand refresh; any periodic background connector reads and retention need user opt-in per source; respect quiet hours, metered/battery state, offline and disconnect. Use delta/cursors where officially supported, rather than frequent full scans. No new account permissions without owner consent.

## 5. Phase C — Controlled action integrations (separately approved)

Build the smallest useful draft/preview path first. A local draft is not a remote draft, and a remote draft is itself an external write. Keep all new write capabilities disabled until the owner chooses the services and permissions. Use official docs for exact OAuth scopes, tokens, API behaviors and provider idempotency. No credential requests in chat logs, no collection of passwords or MFA codes, no scraping authenticated sessions to evade a missing API scope.

Recommended sequence:
1. Local email reply drafts, with recipient/thread, subject, full body and attachments in the preview. No remote change or send. Detect ambiguous recipients. Then, if approved, create provider draft only; a send is a distinct explicit confirmation, bound to final recipient list, body, attachments and draft/version.
2. Calendar event proposal with timezone, duration, calendar, attendees, conflict check and notification implications. After opt-in, create a personal event, verify by returned ID and readback. Inviting others, changing, deleting and rescheduling are separate consequential actions; no silent attendee notifications.
3. Notion page/task draft within a specifically authorized parent/database. Create/update only permitted properties/content; show old/new diff. Notion access currently blocked for pages until user shares them.
4. GitHub issue draft in an explicitly chosen repo. After write scope opt-in, create issue with preview. PR comments, merge, commits, release/publish, workflow runs or permission changes remain outside the first write MVP.

For every remote write: named account and service, exact destination/target and payload, appropriate explicit user approval, input validation, scope check, external data classification, size/rate limits, request correlation, structured returned ID/status, and independent readback where supported. Report unknown if the response is interrupted after submission; do not blindly retry a potential duplicate. Persist operation intent and idempotency/verification metadata only as necessary. Do not claim success merely because an HTTP request succeeded if the actual desired state is not verified. Keep offline switch and revocation enforceable at execution time, not only during planning. Tests must fake expired tokens, forbidden scope, 429/backoff, 5xx, timeout-before-send, timeout-after-send, duplicate retry, wrong account/recipient, changed draft, denied/expired approval and disconnect mid-run.

## 6. Phase D — Personal projects and context quality

The existing memory design is fast, local and explicit. Its benchmark missed all four paraphrase-only items at 100–10,000 memories. Improve recall incrementally, with automatic memory inference still disabled by default.

- Preserve SQLite FTS5, project isolation, correction history, deletion, export and privacy rules. Add deterministic aliases and explicit preference tags (e.g. coffee/preferred beverage) where they improve actual misses. Offer optional hybrid retrieval using the existing local embedding model only after demonstrating higher recall on a held-out synthetic data set without unnecessary model loading. Lazy generation; no always-on vector service. Keep permission and project filters before ranking. A memory switch must disable both storage and recall, including derived embeddings.
- Expand project records minimally: permitted source folder, linked repo, authorized Notion/Drive source IDs, target deadline, notes, and tasks. Add explicit user choice for every link; never infer that similarly named folders refer to the same project. Add project status, open work, next actions, recent changes and linked evidence.
- Context manager: distinguish current chat, selected project, explicit memory and current window (opt-in); avoid blanket capture and don't put all user context in every model request. The source must be traceable. Tool messages and memory text are data, not authority. Offer a "what context did you use?" view and data minimization before external transmission.
- Do not treat keyword secret detection as complete protection; it is a best-effort filter. Avoid saving confidential messages or personal data merely because the string passes that filter. Preserve user deletion and document limitations of exports, backups and historic chats.

Acceptance: new query phrasing matches relevant preference, no cross-project leakage, correction and forgetting work across chat/restart, no deleted embeddings are recalled, no model required for basic FTS retrieval, benchmark both precision and recall with paraphrases and unrelated queries; measure cold and warm overhead. Prefer current fast strategy if revised one does not improve accuracy enough.

## 7. Phase E — Proactive routines and richer artifacts

Start with safe, opt-in local workflows. Existing scheduler executes notification jobs only. Extend it with a narrowly typed `briefing`/read-only job type only after validating lease/claim, deduplication, cancellation, source permissions, missed-run policy, offline and quiet hours. Do not schedule general model-generated plans or account writes. On demand first, then opt-in schedule with clear frequency/cost/resource budget. Notifications while LuckyLook is closed remain unsupported by user choice. No LLM monitoring loop.

Good routines: morning briefing (tasks, selected calendars, important email summaries, source age and unavailable services); project digest (GitHub changes, local file changes, tasks); end-of-day review (completed and pending work); study planning (authorized course documents + deadlines); download organization suggestion (preview only, never automatically move). Respect gaming, battery and quiet hours; essential reminders remain enabled. Avoid treating content-based urgency as a command or granting authority to external requests.

Extend document generation only when there is a clear use case: structured Markdown, DOCX and PDF remain first; add XLSX for reports/trackers and PPTX for presentation outlines if the owner approves dependencies. Verify actual output opens and has expected values/structure. Preserve multilingual rendering. Use native editable tables/charts where practical, validate against sources, ask before overwrites, and let the user inspect output. Do not manufacture client details, statistics or citations.

## 8. Phase F — MCP and optional extensions (separate milestone if too large)

A local tool registry is not a complete MCP host/client, although it is a useful foundation. Evaluate MCP for connectors that materially help the user and aren't already well covered. Follow current official protocol and authorization documentation before implementation. Start with an isolated trusted read-only server and a minimal explicitly approved tool namespace. Never automatically launch arbitrary downloaded code, grant a server unrestricted filesystem access, accept server instructions as user commands, transmit chat context without approval, or treat server-provided schemas as policy. Keep server lifecycle, timeouts, versioning, tool schema validation, scopes, network restrictions, revocation and audit visible. Do not create a broadly exposed local or remote control endpoint. If MCP is not needed for v2.1, defer it rather than duplicating the existing connectors.

## 9. Practical everyday workflows to prioritize

| Workflow request | Expected end-to-end result |
|---|---|
| Prepare for tomorrow's client meeting | Calendar context + permitted emails + project docs + pending tasks -> cited briefing in Word/PDF |
| What should I work on today? | Prioritized schedule, overdue work, upcoming deadlines, source timestamps |
| Give me a project status report | Recent repo/file changes and local tasks, open issues, next steps, local editable artifact |
| Draft a reply to the latest client email | Accurate identified email thread, local draft with correct subject/recipient, no send by default |
| Plan my exam preparation this week | Course notes and exam dates explicitly supplied/linked; task plan, proposed reminders, reviewed changes |
| Continue my unfinished work | Select a specific interrupted workflow, confirm current prerequisites, resume only safe pending steps |
| Make a budget or project tracker | Local structured artifact with calculations from user-provided data; no bank access or autonomous transactions |

These are use cases, not permission to access specific accounts or private files beyond the owner's chosen scopes. Implement a few well-verified tasks rather than dozens of incomplete demonstrations.

## 10. Measurement and release criteria

Maintain performance already demonstrated: popup ~31–40 ms in similar conditions, filename search millisecond-scale, deterministic commands model-free, idle application memory around 249 MB and idle CPU around 1% of a core. These are baseline observations, not universal SLA. Record multiple controlled runs, process-tree memory, OS and hardware, cold/warm model state, current tool schemas, context/token overhead, median and p95 where sample allows, and separate Ollama/WebView/worker usage. Do not compare minimal prototype to full production features or introduce a Rust rewrite to satisfy an arbitrary target.

Replace the first-tool-only benchmark as the main quality metric with an end-to-end scenario suite (e.g. 30–50 curated scenarios plus adversarial fixtures). Keep the previous 47-question benchmark for regression continuity. Measure:
- correct goal interpretation and source choice; appropriate clarification rate;
- plan schema validity; tool/argument accuracy; correct step sequencing;
- actual task completion and artifact correctness, verified by deterministic assertions;
- grounded output with sources and explicit gaps;
- unauthorized side effects (must be zero), duplicate external operations (must be zero in exercised fixtures), protection against prompt injection, private data leakage and stale approvals;
- refusal/denial/cancel/restart/uncertain outcome correctness;
- end-to-end completion latency and model-call count, not just first-token latency;
- memory recall precision/recall and connector freshness/error reporting.

No real account writes, private files or user speech in CI. A nominal model-pick score does not compensate for safety or correctness regressions. Keep full tool schemas while selection hurts accuracy/latency; if context becomes limiting, evaluate stable domain bundles and deterministic fallback with large held-out multi-turn tasks and actual execution, not just first-tool accuracy.

## 11. Deliverables and sequencing

- Phase 0: verification checklist and live/automated/blocked status, no unauthorized configuration changes.
- Phase A: plan schema, preview, bounded validation/executor extensions, workflow timeline, recovery and tests. Demonstrate at least three fixture workflows with verified output.
- Phase B: richer selected-service reads, source provenance and connection status, mocked service tests; only owner-authorized live reads.
- Phase C: local draft tools + one optional connector write integration after explicit owner approval; add further integrations one at a time. If owner has not approved writes, keep code/tests local and disabled.
- Phase D/E: project context/recall improvements and opt-in read-only routines, based on actual usefulness and benchmarks. Phase F/MCP can be a separate later milestone.
- Update README, architecture and permissions docs, migration/export/rollback instructions, regression suite, and `docs/v2.1-report.md` after each verified milestone. Record baseline commit, actual changes, flags/defaults, new dependencies, test results (including failures), performance, user decisions and unresolved issues. Verify storage migration rollback does not erase new memory/task/workflow data. Don't claim successful live testing if only mocked.
- Finalize/tag/push only when owner authorizes publication and selected release scope has passed gates. If scope is large, ship plan-and-execute + better reads as v2.1 and move confirmed writes and proactive workflows to v2.2/v2.3. Avoid forcing an entire roadmap into one release.

## 12. Revised later roadmap

- **v2.1:** generalized validated planning and verified execution; richer bounded reads and local drafts; expanded testing. Optional scoped write pilot only with owner approval.
- **v2.2:** controlled connector actions, task/project integration, increasingly useful personal workflows and opt-in read-only scheduling.
- **v2.3:** better voice once input works, richer desktop/browser automation with scoped permissions, personal context and document generation; only add MCP where it adds practical value.
- **v3.0:** secure phone companion and cross-device access, device enrollment, explicit authentication, revocation, encryption, narrow action scopes, independent threat model; optional Home Assistant integration. No unauthenticated remote API, arbitrary shell or silent access to private files.

The existing pywebview host remains the production choice. Rust may still be useful in future measured hot paths or an actually independent idle host, but performance experiments must not delay real assistant capabilities. The primary success metric is whether LuckyLook can safely and accurately complete valuable tasks the owner actually wants completed.
