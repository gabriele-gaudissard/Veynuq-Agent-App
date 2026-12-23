# Veynuq 4.6.8 — desktop and integration improvements from the modified local OpenUltron

Verified: 2026-12-23.

## Reference actually reviewed

The primary reference was the user's existing modified local OpenUltron checkout, not just its public README. Its base commit was d54f138943b00dcd1806514129f9a2ad1758445a; the working tree also contains local tracked changes and new source files.

Reviewed areas included server/desktop_control.py, pilot_mode.py, pc_control.py, youtube_reports.py, presentation_reports.py, google_workspace.py, email_replies.py and the related local tests. No source, configuration or credential file in that checkout was modified. The new Veynuq implementation adapts the useful patterns to its own tool schemas, permission gates, account system and verification loop; it does not bundle OpenUltron.

Useful concrete patterns:
- Scope observations to the relevant pane and use labels rather than guessing coordinates.
- Preserve accessible source text separately from click targets, including canvas accessibility layers.
- Keep layout information for slides and verify document/page identity before claiming coverage.
- Use timestamped captions, explicit source provenance and honest missing-source errors for videos.
- Separate a service configuration, a personal account authorization and the later actual operation.
- Keep independent activity state and verify side effects rather than treating an intention or opened URL as completion.

## Implemented capabilities

### Windows computer use

computer_inspect accepts an optional observed snapshot/index as a subtree root and a literal query filter. Label search has a larger bounded traversal budget without flooding the returned targets. A scoped screenshot captures that observed pane, supplies its actual screen rectangle and image dimensions, and retains existing vision capability checks.

computer_read returns accessibility text, control type, visibility and screen rectangles with pagination and truncation metadata. Optional offscreen text is reference data only; it never creates an offscreen mouse target. Password subtrees are not traversed. The tool is subject to normal desktop permissions and is unavailable to project-only read-only activities.

computer_action additionally supports fill, select, toggle, expand and collapse. fill replaces a native editable value literally, including an explicit empty value. Toggle requires the desired on/off state and leaves an already correct state unchanged. Native patterns operate only on the inspected control. Interrupted native actions report outcome_unknown and consume the snapshot, preventing blind use of its old target. Subsequent inspection is still required.

### Browser reliability and services

Browser tabs have observed IDs, can be listed/created/switched, and support back, forward and reload. Tab switches invalidate the old element snapshot; snapshots are bound to a page identity as well as URL. A request for visible personal sign-in can replace a headless context using the same profile.

Persistent browser profiles are scoped to a chat. Two concurrent chats therefore avoid competing for the original single browser-profile lock. Sign-in remains per isolated chat; the default desktop browser can instead be opened when the user wants to operate an already signed-in session. Credentials/cookies are not imported from OpenUltron or another browser.

service_catalog and service_open cover YouTube, Canva, Gmail, Calendar, Drive, Docs, Sheets, GitHub, Notion and Figma. YouTube searches and exact Canva project searches use encoded predefined routes. Other services open their official entry point and are then operated using existing browser/desktop tools. These are not claims of ten new direct API adapters. Default-browser opening is only a request to open a URL and creates pending desktop verification. Offline mode, disabled-browser settings and Windows Sandbox scope remain enforced.

### YouTube

youtube_video reads real public oEmbed metadata or captions using youtube-transcript-api, installed with the application's normal dependencies. HTTPS requests use Veynuq's existing DNS-checked, bounded transport, fixed YouTube hosts and cancellation; JSON request bodies are preserved. No account/cookie import or automatic video/audio download is performed.

Captions retain start/duration, language, generated/manual provenance, segment offsets, total count and next_offset. Full transcripts can be read in pages and reused from an activity-local cache. Metadata is explicitly insufficient to summarize the video. Caption speech is explicitly insufficient to prove all visual contents. Missing/restricted captions produce a real failure; authorized audio transcription can use the existing optional-tool workflow.

### Canva and reusable workflows

service_connect prepares the official Canva remote MCP configuration through the existing Plugins implementation. Preparation does not authorize an account. Existing configuration is reused and disabled integrations remain disabled. The user authorizes the required account through Tools → Plugins → Connect account. Subsequent plugin_tools discovery and plugin_call use the real provider capabilities, normal permissions and existing protected token storage. Provider eligibility can still prevent authorization.

The presentation procedure requires matching the requested design, checking each observed page, preserving source/page notes and reporting missing coverage. The YouTube procedure requires actual source segments, timestamped provenance and verification of any report written with existing file/document tools. Reports/PDFs are not declared produced merely because a background intention or a source title exists.

Official references checked:
- Canva connection guide: https://www.canva.com/en_gb/help/mcp-agent-setup/
- Published Canva MCP configuration: https://github.com/openai/plugins/blob/main/plugins/canva/.mcp.json
- Caption library API: https://github.com/jdepoix/youtube-transcript-api

## Changed files

Runtime:
- veyq/computer.py, browser.py: scoped native observation, text reading, native actions, observed tabs and per-chat profiles.
- veyq/youtube.py, services.py: new public caption transport and service entry points/Canva configuration.
- veyq/tools.py, tool_routing.py, workflows.py: validated tools, relevant selection and reusable source-reading procedures.
- veyq/engine.py, verification.py, outcomes.py, progress.py, parallel.py: expose and account for the new actions while preserving existing verification and coordination.
- veyq/desktop.py: includes every new tool in the existing toggleable catalog; no graphical redesign.
- requirements.txt: lightweight caption dependency.
- README, ignore rules and 4.6.8 release/version files.

Checks:
- .github/tests/test_local_integrations.py: 34 new checks.
- .github/tests/catalog-count.patch and release workflow: replace the restored baseline's obsolete constant 49 with the actual tool count; its uniqueness/completeness assertions remain in place.

## Executed verification

- Baseline backend suite: 240 cases; all runnable local cases passed, one optional local Docker case skipped.
- Complete regression suite: 185 cases passed, including 34 new cases.
- Existing UI, context/settings and parallel UI checks passed.
- Python compilation, JavaScript syntax and git diff --check passed.
- Real controlled-browser test: two separate worker processes/profiles against a temporary loopback HTTP server. Opened and switched real tabs, rejected an old snapshot, filled a harmless test field, and opened the second browser concurrently. No personal browser profile or website account was used.
- Real public YouTube probe, video M7lc1UVf-VE: metadata request succeeded; caption request returned five actual timestamped segments. This is a connectivity/source test, not a claim of full-video analysis.
- Desktop automation branches use simulated UIA controls to avoid changing the user's applications. These checks cover scoped text, offscreen/reference separation, password exclusion, pagination, native field replacement, desired-state toggling, schema exposure and uncertain outcomes.
- Account eligibility/login and authenticated Canva design mutations were not tested: no account authorization was obtained or reused from OpenUltron.

The GitHub workflow independently repeats the baseline, regressions, UI checks, real Linux offline-container checks, fresh installation and native installer checks before publishing the signed bundle and installer. Publication and downloaded artifact integrity are checked before the final response.

## Remaining limits

Canvas diagrams/columns require a vision-capable model or a verified document export; accessibility text alone is not spatial interpretation. UI Automation support depends on the application. Browser profile isolation can require personal sign-in in a new chat. Private services require an appropriately authorized account; prepared configuration does not guarantee provider access. A model can still fail to choose a useful sequence, and page/transcript coverage must be verified rather than inferred. Wake word, voice identification, floating cursor overlays, automatic audio downloading and OpenUltron's bespoke Google OAuth app were not imported.
