# Changelog

All notable changes to this project are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); commits follow [Conventional Commits](https://www.conventionalcommits.org).

## [Unreleased]

### Fixed
- Play upload error "does not allow any existing users to upgrade" (version code not higher than one on Play) now stops at once instead of retrying 3 times, and names the exact numbers when it can (e.g. *this build has version code 191, but Google Play already has 192 (track: beta)* → *set `version: 1.4.0+193`*). The Play numbers come from a read-only `google_play_track_version_codes` lookup with the upload's own key; if that fails, the general hint is shown. Fail-fast messages show *Why* and *Fix* lines; the generic Play failure footer no longer blames the service-account JSON, and the stray `Terminated: 15 sleep` line is gone.

### Added
- **Astryx React Frontend (`features/deployment/web/`)**: Rebuilt the console UI on **React 19 + TypeScript + Meta Astryx** (`@astryxdesign/core`, `@astryxdesign/theme-neutral`, StyleX, MIT license) bundled via Vite into `features/deployment/web/dist/`. Includes `AppShell` navigation, dark/light theme toggle, project import, command & pipeline cards, inline release notes, Live Terminal, History, and all diagnostics/setup dialogs. `server.py` serves the built Astryx app at `/` (with `window.__DEPLOYMENT_TOKEN__` injected) and keeps the legacy vanilla JS UI available at `/legacy/`.
- Release notes auto-fill (opt-in per app, Run panel ▸ Release notes ▸ *Auto-fill*): the source language comes from this version's section of `CHANGELOG.md` (user-facing bullets only, cut to the store limit), and the other languages are translated with DeepL (standard-library HTTP, key in the per-user credential store or `DEEPL_API_KEY`, never in the project or API responses, translations cached). Works for the Run panel, pipelines and the queue; never blocks an upload; the job log names each language's source. New endpoints `release-notes/auto`, `release-notes/translate`, `release-notes/translator-key` ([proposal 0003](docs/proposals/0003-release-notes.md) §6.7).
- MCP server (`features/mcp/`, Dart, built on `dart_mcp`, stdio): lets AI clients list apps, run builds, poll jobs and read history. See `docs/proposals/0004-mcp-server.md`.
- MCP server v0.3.0: 33 tools (new: `server_health`, `select_project`, `sentinel`, `ios_cert_check`, `security_scan`, `deep_links`, `deep_links_verify`, `wait_job`, `build_size`, `get_version`, `version_changelog`, `version_bump`, `release_notes_get`, `release_notes_save`, `queue_*`, `pipelines_list`, `pipeline_run`, `pipeline_status`, `pipeline_stop`); a user approve/decline dialog (MCP elicitation) before PROD store deploys; `wait_job` with progress notifications; resources for full job logs, doctor reports and docs; prompts `preflight_check`, `release_app`, `deployment_status`; workflow and safety instructions sent to the client.
- Run timer: the Live Terminal timer now ends with a `⏱ Total time: 12m 34s` line and keeps the final duration on screen when a job finishes, fails or is stopped.
- Keep awake: on macOS every job runs under `caffeinate -i -w <pid>`, so the Mac no longer idle-sleeps mid-build or mid-upload; released when the job ends ([proposal 0002](docs/proposals/0002-after-build-power-action.md) task 1.2).
- Docs: [proposal 0003](docs/proposals/0003-release-notes.md) records what is built for release notes, the store limits, and the pending list; README, FAQ, ARCHITECTURE, FEATURES and API updated.
- Languages per app (`release_locales`), editable in the Run panel and readable from the store listing (`fastlane android|ios list_locales`).
- History: a "Release notes" button opens a finished build's notes (add / edit / save; iOS can also publish them to the TestFlight build). Android is save-only because Play cannot edit a published release.
- `/execute` accepts `releaseNotes` (`{locale: text}`); history entries record `platform`, `buildNumber`, `version` and `releaseNotes`.
- Per-version release notes: `changelogs/<build>.txt` (Android) and `release_notes_<build>.txt` (iOS) win over the shared default; the Store Metadata editor has a Version / build field. `save` accepts `version`.
- `POST /api/deployment/metadata/update-build` and the `ios update_testflight_notes` lane update the TestFlight notes of an already-uploaded build (editor button "Push notes to TestFlight build").
- Release notes are optional and multi-language. They ship with every Play / TestFlight upload when present (`release_notes` per language / `localized_build_info`) and never block an upload. Sources, in order: the Run panel (inline, no confirmation; autofilled from the build's, default or last build's notes), `RELEASE_NOTES_JSON` / `RELEASE_NOTES`, then fastlane metadata files.
- iOS OTA install: the QR now encodes an HTTPS install page (`/api/deployment/ota/install`) with an Install button, because iOS Camera ignores bare `itms-services://` codes.
- HTTPS support: `--tls-cert` / `--tls-key` (or `DEPLOYMENT_TLS_CERT` / `DEPLOYMENT_TLS_KEY`) serve over TLS (use `mkcert` and trust its root CA on the iPhone). `--public-url` / `DEPLOYMENT_PUBLIC_URL` points OTA links at an https tunnel (Cloudflare Tunnel, ngrok).
- `ipa-info` returns `installPageUrl`, `otaReady` and `otaWarning`; plain-HTTP servers now warn that iOS OTA cannot work.

### Fixed
- iOS build: a half-deleted Swift Package cache (`build/ios/SourcePackages`) made every archive fail with "There is no XCFramework found at …" (seen with Sentry), because Xcode trusts `workspace-state.json` and never downloads a listed binary framework again. Each iOS build now removes the cache when a framework it lists is missing (logged), and the failure output names the cause and the fix.
- iOS build: the real `flutter build ipa` exit code was lost (a local variable shadowed the caller's), so every failed build was reported as "produced no IPA and no archive/export options to export from" and ran the export fallback. The real error and exit code now reach the job.
- Queue: the worker never finished an item. It read `status` from the top of `get_job()` / `get_pipeline_run()` instead of `job.status` / `run.status`, so the first item showed "running" forever and the rest never started. The worker now reads the nested status, follows auto-release jobs, and fails an item whose job disappeared instead of polling forever. The old test mocked the same wrong shape; the new tests use the real `jobs.get_job`.
- Auto-release after an upload: the upload job stayed `chaining` forever (the release job id was discarded), so the Live Terminal, History (recorded as `chaining`), the queue and MCP `wait_job` never saw it finish; the app lock was also never released, blocking later runs of that app until restart. The upload now ends `success` with `chainedJobId`, the release job releases the lock, and if the release cannot start the lock is released and the reason is added to the job's error.
- GitHub Actions runner: `/execute` and `queue/add` replaced the requested `github_actions` runner with the command's own runner, so cloud builds ran locally. Android build templates now keep it (`commands.resolve_runner`).
- Queue: `retry` accepted running and pending items (a second run of the same build); now only failed or cancelled items. After a restart, a queue with pending items starts paused so old deploys never start on the next "Add to Queue". The worker starts via `jobs._start_in_context` (rule 2).
- Queue storage: the user-level file path was fixed at import time, so tests wrote into the real `~/.config/dev-deployment/deployment_queue.json`; it is now resolved per call. Each project's `.dev-dashboard/deployment_queue.json` now holds only that project's items instead of every project's.
- Queue: adding a PROD store deploy (or a pipeline that needs confirmation) to the queue skipped the approval gate, because queued items run with `confirmed=True`. `queue/add` now returns `needsConfirmation` unless `confirmed: true`; the UI asks before resending.
- App Doctor: apps detected as `generic`/`node` (e.g. a scripts folder with `android/` and `ios/` subfolders) failed on a missing `pubspec.yaml` and ran Android/iOS/credential checks. Checks now follow the detected stack.
- MCP server: blank required arguments are rejected; logs are trimmed at any depth; HTTP 401/403 explains the token mismatch; reading a slow response times out after 30 s; `doctor` output no longer repeats the report as markdown.
- Project switching: the selected project (`X-Workspace` / `?ws=`) was ignored after the queue change dropped `import config` from `router.py`, so other projects (e.g. a second monorepo) showed no apps. Restored; covered by `TestRequestWorkspaceHeader`.

- iOS build: when `flutter build ipa` exits 0 but leaves no IPA (archive only), the archive is now exported with `xcodebuild -exportArchive`; if that fails the build fails with the reason instead of a later "IPA file not found".
- iOS raw upload: the "IPA file not found" message was swallowed by command substitution, so the job failed with no reason. It now goes to stderr and shows in the log.
- Play upload failed with `<locale> - Invalid request` when the release notes had a language the Play listing lacks (e.g. `de`): notes are now sent only for languages the listing has (`de` maps to `de-DE`); others are skipped with a warning.
- Android upload aborted silently before reaching Play: the new AAB pre-flight checks returned `grep`'s exit 1 under `set -euo pipefail` when the AAB had no foreground-service permissions. The Play lane also passed the non-existent `release_notes` option; notes now go through `metadata_path` changelogs.
- Store uploads fail fast, with a fix hint, on errors a retry can never fix: Play Console declaration errors (e.g. "Foreground Service permissions") and App Store Connect 90062 ("must contain a higher version than the previously approved version"). Transient errors still retry 3x.
- Known store errors now live in `features/deployment/scripts/core/known_store_errors.tsv` (class, pattern, hint); add a line to teach the tool a new error. Override the file with `KNOWN_STORE_ERRORS_FILE`.
- `run_build.sh` forces a UTF-8 locale when the environment has none (CocoaPods crashed with `Unicode Normalization not appropriate for ASCII-8BIT`).
- Android upload preflight: warns before uploading when the AAB declares foreground-service permissions (needs `bundletool`; never blocks).
- `_retryUpload` watchdog left a `sleep` running that kept the job's output pipe open for up to 300s after an attempt finished; it is now killed with the watchdog.
- `deployBothPlatforms` still runs iOS when Android fails, then reports both exit codes and returns failure if either failed.
- `uploadAndroid <APP>_<ENV>` for a profile not in `build_profiles.json` (e.g. `GYO_BUSINESS_QA`) resolved the default (prod) package, so QA/dev AABs failed with "APK has the wrong package name". The flavor is now taken from the profile's env.
- Android uploads now verify the AAB's real package (via `bundletool`, when installed) against the upload package before calling Play, and "APK has the wrong package name" fails fast with a fix hint instead of retrying 3x.
- `find_apk_artifact` treated an unknown app id as the workspace root when the workspace path was a symlink (macOS `/var` -> `/private/var`), returning another app's APK; paths are now compared resolved.

- **Profile names not in `build_profiles.json`**: `buildAndUploadIOS GYO_DEV`-style calls (from Melos wrapper scripts) failed with "app_name and secret_file must be provided". `getProfileValue` now derives app, env and secret file from `<APP>_<ENV>` when the app exists in the workspace. When a profile still cannot be resolved, the job log now says why and how to fix it instead of only "must be provided".

### Added

- **Universal Webhooks & Multi-Destination Alerts**: Multi-channel deployment notifications for Google Chat, Slack, Discord, Microsoft Teams, and WhatsApp (Meta Cloud API + Twilio REST API) with instant test dispatch.
- **Custom Payload & Header Engine**: Configurable JSON payload templates with dynamic variable interpolation (`{app}`, `{status}`, `{flavor}`, `{version}`, `{commit}`, `{author}`, `{summary}`, `{run_id}`, `{download_url}`) and custom HTTP headers.
- **Universal Incoming CI/CD Ingestion Gateway**: Ingest external triggers from GitHub Actions, GitLab CI/CD, Slack slash commands, and generic cURL triggers with HMAC SHA-256 (`X-Hub-Signature-256`), GitLab token (`X-Gitlab-Token`), Slack signature, and Bearer token verification.
- **Visual Pipeline Builder UI**: Interactive pipeline creator with categorized step picker (Diagnostics, Builds, Uploads, Quality/Test, Custom Shell), custom shell command steps, step reordering, continue-on-failure toggles, and live terminal progress tracking.
- **Server Lifecycle Management**: In-place server hot restart (`os.execv`), background daemon process controls (`/api/deployment/server/status`, `/start`, `/stop`, `/restart`, `/end`), 1-click Linux `.desktop` launcher creation, and auto-start systemd user service registration.
- **Local Artifact Hosting & Wireless QR Scanning**: Automatic local HTTP hosting of built APKs and pure Python QR code generation (SVG/PNG matrix, zero pip dependencies) for cable-free LAN installation on mobile devices.
- **Pre-flight App Doctor & Expiry Sentinels**: 1-click system diagnostics (Flutter, Java, CocoaPods, Xcode, Fastlane, Melos, Git), proactive expiration monitors for Apple certificates, `.p8` keys, and Android keystores (< 30 days), and cross-platform Firebase project ID mismatch detection.
- **Build Size Inspector & Archive Diffing**: Archive size regression comparison against historical builds and deep zip inspection alerting on uncompressed raw assets (`ZIP_STORED` ≥ 500 KB).
- **Generic project detection** for every layout: single app (with or without local packages), several apps, apps with shared packages, Melos monorepos and Dart pub workspaces — any folder names, nested packages, Flutter plugins recognised as packages, `main_*.dart` flavor entry points recognised as apps.
- **Import Project** with the native folder dialog (macOS `osascript`, Linux `zenity`), showing the detected layout, apps and packages before adding.
- **Remove a project** (× on its tab): drops it from the list without touching the folder or its settings.
- **Project tabs**: each added project is a tab; the project is chosen per browser tab (`X-Workspace`), so several projects can be open at once.
- **Credentials handled by the tool**: scan any folder for Play service accounts, App Store Connect `.p8` keys and Firebase configs by content; import with one click; keys stored outside the project (`chmod 600`); credentials passed to every job as environment variables; status shown per app.
- **Configure dialog tabs** (General, Keys, iOS, Android, Firebase, Release) with credential status dots.
- **Release logging**: commit table with included/skipped reasons, every mutating git command with its output, final release summary.
- Full Release pushes a release that was already tagged locally (e.g. after Bump Patch).
- Melos workspaces without deploy scripts run the build/upload steps directly.
- Packages listed separately as *not deployable*; commands grouped by platform.
- Documentation: `ARCHITECTURE.md`, `docs/API.md`, `docs/adr/`, `docs/proposals/0001-pipelines.md`, `SECURITY.md`, `CLAUDE.md`, this changelog.

### Changed

- **Modular Backend Feature Architecture**: Refactored monolithic backend files into dedicated, single-responsibility feature packages:
  - `notifications/`: `templates.py`, `channels.py`, `incoming.py`
  - `pipelines/`: `storage.py`, `engine.py`
  - `doctor/`: `tool_checks.py`, `project_checks.py`, `runner.py`
  - `sentinel/`: `parsers.py`, `apple_sentinel.py`, `android_sentinel.py`, `firebase_sentinel.py`, `runner.py`
  - `build_size/`: `formatter.py`, `archive_inspector.py`, `history_tracker.py`, `analyzer.py`
  - `qr/`: `matrix.py`, `renderer.py`
  - `artifacts/`: `network.py`, `scanner.py`, `distributor.py`
  - `server_manager/`: `paths.py`, `desktop.py`, `service.py`
- **Modular Scripts Directory Architecture**: Reorganized deployment shell scripts and release tools into specialized domain folders: `core/` (common resolution & build profiles), `release/` (Dart tagger & changelog generator), `security/` (Keychain & secrets injection), `git/` (branch & merge utilities), and `tools/` (maintenance & string scanning), while preserving root backward-compatibility delegator entrypoints.
- **Modularized Core Scripts**: Refactored the monolithic 997-line `core/json_utils.sh` into single-responsibility shell modules: `melos_runner.sh`, `fastlane_utils.sh`, `project_resolver.sh`, `retry_utils.sh`, `release_commands.sh`, and `multiplatform.sh`, keeping `json_utils.sh` as a lightweight coordinator hub.
- **Modularized Android Automation Scripts**: Decomposed the monolithic 760-line `features/deployment/scripts/android/android_utils.sh` into single-responsibility modules matching the iOS pattern: `android_build.sh` (pure build automation & Flutter compilation), `android_upload.sh` (Play Store Fastlane upload & env wrapper), and `android_utils.sh` (lightweight coordinator hub sourcing sub-components).
- **Modularized Dart Release Automation Suite**: Decomposed the monolithic 2,074-line `features/deployment/scripts/release/release_changelog_tagger.dart` into clean domain-specific modules under `release/src/`: `models.dart` (models & CLI options), `semver_ops.dart` (version bumping), `store_notes.dart` (app store notes), `git_ops.dart` (git execution & tag operations), `branch_governance.dart` (branch allowlist & ancestry verification), `workspace_scanner.dart` (monorepo & dependency scanning), `changelog_builder.dart` (markdown generation & commit tables), and `release_notifier.dart` (summary printing & webhook dispatch), preserving 100% backward compatibility for all callers.
- App IDs are folder names; display names still come from `pubspec.yaml`.
- `.p8` keys are no longer embedded in `deploy_config.json`; existing inline keys are migrated out on startup.
- Android package names, app folders and the Play key are resolved for any layout instead of `apps/<app>` and fixed file names.
- Credentials imported in the console take precedence over `env/<flavor>.json` in iOS scripts.
- The release tool works without a root `pubspec.yaml` and attributes commits by exact package paths.
- `FILES.md` became `ARCHITECTURE.md`; the API reference moved to `docs/API.md`.

### Removed

- **Deploy All Apps** (batch deploy) and the `batch-plan` API.
- Recent-workspaces dropdown, manual path field and global workspace switching in the UI.
- The non-functional **Inject Melos Scripts** button.

### Fixed

- API calls from the page did not send the auth token, so no apps or commands loaded.
- Running a command crashed the server (`KeyError: 'command'`), and requests with a selected workspace crashed it (`router.config`).
- **Stop** did not stop jobs (wrong route and field); **Regenerate Commands** called a missing route and had a wrong signature.
- "Auto-run Release after successful Deploy/Upload" never ran (read an unsaved setting and a non-existent action).
- Android uploads failed with "package_name must be provided" for any project without bundled profiles.
- Release commands pointed to a non-existent script path in non-Melos workspaces; seven release actions and four utility actions called non-existent script functions.
- A Gyo release included Gyo Business commits (path prefix matching); unrelated packages appeared as "tooling" in every changelog.
- Section headings were stripped from tag and commit messages.
- A failed git push was reported as success.
- Discovery treated `ios/` folders as native apps when using `apps/**` globs, dropped the root app when local packages existed, and hung on large `pubspec.yaml` files.
- Flavor tabs showed for apps without flavors; all commands were grouped under "Release".
- Setup sidebar buttons showed browser default styling.
- Tests wrote a dummy `.p8` into the real `~/.appstoreconnect` folder.

## Earlier history

Before this changelog, changes were recorded only in git history (`git log`), including: security hardening (DNS-rebinding protection, API auth on all endpoints, command quoting, request size limits), workspace discovery and flavor detection improvements, production confirmation gate, deployment history, system health checks and notifications.
