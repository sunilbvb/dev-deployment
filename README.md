# Dev Deployment Console 🚀

<div align="center">

**A lightweight, self-hosted web console to build, sign, inspect, upload and release mobile apps — Flutter first, with React Native, native Android/iOS, and web projects supported — without typing terminal commands.**

[![GitHub Stars](https://img.shields.io/github/stars/sunilbvb/dev-deployment?style=social)](https://github.com/sunilbvb/dev-deployment)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![Zero External Dependencies](https://img.shields.io/badge/dependencies-zero%20pip-success.svg)](#)
[![App Doctor Pre-Flight](https://img.shields.io/badge/App%20Doctor-12%20Checks%20Passed-10b981.svg)](#-pre-flight-diagnostics-app-doctor)

<br/>

<a href="https://github.com/sunilbvb/dev-deployment">
  <img src="docs/assets/demo.gif" alt="Dev Deployment Console Animated Demo" width="860">
</a>

<p align="center">
  <sub>⭐ If Dev Deployment Console saves your team time, <b><a href="https://github.com/sunilbvb/dev-deployment">please star this repository on GitHub</a></b> — it helps other developers discover the tool!</sub>
</p>

</div>

---

Open `http://localhost:18112`, pick a project tab, select an app, choose an environment, run pre-flight diagnostics, click a build command, and watch real-time streamed logs.

> **Backend:** `features/deployment/backend/` — Pure Python standard library (no pip dependencies)  
> **Frontend:** `features/deployment/web/` — React 19 + Meta **Astryx** (`@astryxdesign/core` + StyleX), with legacy vanilla JS fallback at `/legacy/` (`features/deployment/frontend/`)  
> **Build/Release Scripts:** `features/deployment/scripts/` — Bash + Dart Conventional Commit release engine  
> **Default Port:** `18112` (`DEPLOYMENT_PORT`)

---

## 📑 Table of Contents

1. [Key Features & Capabilities](#-key-features--capabilities)
2. [Quick Start & Launchers (Zero-Terminal Setup)](#-quick-start--launchers-zero-terminal-setup)
3. [Offline Welcome Console & Interactive Demo Mode](#-offline-welcome-console--interactive-demo-mode)
4. [Projects: Import & Independent Tabs](#-projects-import--independent-tabs)
5. [Workspace Discovery & Monorepo Support](#-workspace-discovery--monorepo-support)
6. [Configure: Per-App Settings & Auto-Scanning](#️-configure-per-app-settings--auto-scanning)
7. [Credentials: Play Keys, Apple .p8 & Keystores](#-credentials-play-keys-apple-p8--keystores)
8. [Pre-flight Diagnostics ("App Doctor")](#-pre-flight-diagnostics-app-doctor)
9. [Certificate & Keystore Expiry Sentinel](#-certificate--keystore-expiry-sentinel)
10. [Build Size Inspector & Uncompressed Asset Diff](#-build-size-inspector--uncompressed-asset-diff)
11. [Building & Store Deployments](#-building--store-deployments) (incl. [Release Notes](#-release-notes))
12. [Artifact Distribution: Local APK Hosting & Instant iOS OTA QR](#-artifact-distribution-local-apk-hosting--instant-ios-ota-qr)
13. [Wireless ADB Multi-Device Push (Instant Test Desk Sync)](#-wireless-adb-multi-device-push-instant-test-desk-sync)
14. [Build Time Profiler & Compilation Bottleneck Heatmap](#-build-time-profiler--compilation-bottleneck-heatmap)
15. [Smart Silent Cache Warmer (Zero Cold-Start Lag)](#-smart-silent-cache-warmer-zero-cold-start-lag)
16. [Deployment & Build Queue (Sequential Multi-App Runner)](#-deployment--build-queue-sequential-multi-app-runner)
17. [Saved Pipelines (Chained Workflows)](#-saved-pipelines-chained-workflows)
18. [Releases: Conventional Commits, Changelog & Git Tags](#️-releases-conventional-commits-changelog--git-tags)
19. [AI Assistants (MCP Server)](#-ai-assistants-mcp-server)
20. [Outgoing Webhooks, CI/CD Ingestion & ChatOps](#-outgoing-webhooks-cicd-ingestion--chatops)
21. [Design System: developer-dashboard-ui](#-design-system-developer-dashboard-ui)
22. [Safety & Security Hardening](#️-safety--security-hardening)
23. [Configuration & Data Files](#-configuration--data-files)
24. [Environment Variables](#-environment-variables)
25. [Contributing & Documentation Index](#-contributing--documentation-index)

---

## 💡 Key Features & Capabilities

- **Automatic Project & App Discovery:** Finds apps across any repository layout: single app, multi-app, shared package monorepos, Melos monorepos, and Dart 3.5+ pub workspaces.
- **Zero-Terminal Startup:** 1-click desktop shortcut creation (`.desktop`) and systemd user login daemon to run in background automatically.
- **Interactive Offline Demo Mode:** Explore, test simulated builds, diagnostics, and size diffs without running the backend server.
- **Pre-flight "App Doctor":** 12+ diagnostic checks (Flutter SDK, Android SDK, CocoaPods, keystores, provisioning profiles, Git cleanliness, Firebase configs) catching issues before long builds.
- **Pre-Release Deep Link & Universal Link Validator:** Live `assetlinks.json` & `apple-app-site-association` verification, intent-filter inspection, and universal domain health audits.
- **Store Access, TestFlight Account Lookup & iOS Device Inspector:** Search TestFlight external testers, App Store Connect internal users, and Sandbox IAP accounts by colleague name/email across all apps & flavors; cross-check Apple Developer Portal UDIDs against `.ipa` `embedded.mobileprovision`; inspect TestFlight builds/groups and Google Play track release states (flagging `draft` traps).
- **Optional multi-language release notes:** shipped with every Play / TestFlight upload (never blocks a build), added inline in the Run panel, reused from the last build, and fixed later from History (iOS can publish to the TestFlight build). Opt-in auto-fill takes the source language from `CHANGELOG.md` and translates the others with DeepL. See [Release notes](#-release-notes).
- **Store Metadata & Localized Release Notes Previewer:** Fastlane metadata manager with character limit checks and live Google Play & App Store update card mockups.
- **Crash Symbol Vault (dSYM & ProGuard Mappings):** Discovers ProGuard/R8 `mapping.txt` and Apple `.dSYM` archives with SHA-256 integrity digests and 1-click in-memory ZIP export.
- **Git Auto-Changelog & Semantic Version Bumper:** 1-click semantic version bump (+1 Patch, Minor, Major, Build) preserving `pubspec.yaml` comments and grouped changelog preview.
- **APK / IPA Security & Dangerous Permissions Inspector:** Audits `AndroidManifest.xml` and `Info.plist` for dangerous runtime permissions, cleartext HTTP traffic, and missing Apple privacy strings.
- **Certificate & Keystore Expiry Sentinel:** Proactive alerts when Apple `.p8` keys, distribution certificates, or Android keystores expire within 30 days, or when Firebase project IDs mismatch.
- **Build Size Inspector & Diff:** Analyzes AAB/APK ZIP central directories without disk extraction. Displays deltas (`AAB: 24.2 MB (+3.8 MB, +18%) ⚠️`) and warns if raw uncompressed assets (`ZIP_STORED` ≥ 500 KB) are packaged.
- **Instant iOS OTA QR Install:** Serve native Apple `itms-services://?action=download-manifest` and `manifest.plist` over HTTPS to install development/ad-hoc IPAs on iPhones via QR code in 10s (bypassing the 25-minute TestFlight processing delay).
- **Wireless ADB 1-Click Multi-Device Push:** Detects local USB, Wi-Fi, and emulator Android devices via `adb devices -l` and pushes built APKs to all QA desk phones in parallel.
- **Two-Way ChatOps Bot:** Handles incoming Slack/Discord/WhatsApp triggers and replies directly in the thread with generated QR code images, OTA install links, and download buttons.
- **Deployment & Build Queue (Sequential Multi-App Runner):** Queue multiple builds across different apps and pipelines back-to-back. Executes sequentially via FIFO worker to prevent machine freezing and RAM exhaustion. Supports pause/resume, reordering, stop-on-error, and instant re-try.
- **Build Time Profiler & Compilation Bottleneck Heatmap:** Parses Gradle and Xcode compile timings to display a visual breakdown bar (Dependencies, Compilation, Assets, Linking, Packaging, Signing) and flags compile bottlenecks (`>= 30%`).
- **Smart Silent Cache Warmer:** Low-priority background daemon watching Git branch switches and dependency lockfile changes, running silent `flutter pub get` to eliminate cold-start build lag.
- **System Keep Awake Toggle (Auto-Off):** Header toggle (`Keep Awake`) prevents OS idle sleep during long builds, pipelines, and queues (`caffeinate` on macOS, `systemd-inhibit` on Linux, `SetThreadExecutionState` on Windows) and automatically turns off once all active builds finish so your machine can sleep normally.
- **Local APK Wireless QR Code:** Instantly host completed APKs over local HTTP and scan a QR code from any physical device on the local Wi-Fi to install without USB cables.
- **Visual Pipeline Builder UI:** Drag-and-drop workflow builder with category filtering, custom shell steps, and live step execution tracking.
- **Universal Multi-Destination Webhooks & CI/CD Ingestion:** Broadcast build notifications across Slack, Discord, Microsoft Teams, Google Chat, WhatsApp (Cloud API/Twilio), and custom templated JSON. Ingest incoming webhooks from GitHub Actions, GitLab CI, Slack slash commands, and cURL.
- **Automated Conventional Changelogs:** Generates `CHANGELOG.md`, annotated git tags, and release commits grouped by `feat:`, `fix:`, and `perf:`.
- **Zero-Dependency Backend:** Built 100% on Python's standard library. No `pip install` required.

---

## 🏁 Quick Start & Launchers (Zero-Terminal Setup)

### Prerequisites

| Tool | Purpose | Minimum Version |
|:---|:---|:---|
| **Python** | Backend server daemon | ≥ 3.10 (Standard Library only) |
| **Bash** | Build & execution shell | Standard POSIX Bash |
| **Flutter SDK & Dart** | Flutter compilation & release tagger | Flutter 3.x / Dart 3.x |
| **Xcode & CocoaPods** | iOS compilation & codesigning | macOS with Xcode 15+ |
| **JDK & Android SDK** | Android APK / AAB compilation | JDK 17 |
| **Fastlane** | App Store Connect & Google Play upload | Bundler or system gem |
| **Git** | Release commits, tags, and origin push | Standard Git |

### Start the Console

```bash
# Clone the repository
git clone -b develop https://github.com/sunilbvb/dev-deployment.git
cd dev-deployment

# Start the foreground server
./start.sh
```

If macOS ships Python 3.9, install Python 3.12 via Homebrew:
```bash
PATH="/opt/homebrew/opt/python@3.12/libexec/bin:$PATH" ./start.sh
```

Open `http://localhost:18112` in any modern web browser.

### 1-Click Launchers (Never Touch the Terminal Again)

Click the **Server Console badge** (`Server: Online`) in the top navigation bar to open the server management modal:
1. **Create Desktop Shortcut:** Creates `~/.local/share/applications/dev-deployment.desktop`. Launch the deployment console directly from your OS application menu or dock.
2. **Auto-Start on Login (systemd):** Installs and enables `~/.config/systemd/user/dev-deployment.service`. The server daemon starts automatically every time you log into your computer.

### Daemon Management CLI

```bash
./features/deployment/bin/start-deployment.sh    # Start in background
./features/deployment/bin/status-deployment.sh   # Check PID, uptime & logs
./features/deployment/bin/restart-deployment.sh  # Graceful restart
./features/deployment/bin/stop-deployment.sh     # Terminate background daemon
```

---

## 🧪 Offline Welcome Console & Interactive Demo Mode

Opening `features/deployment/frontend/index.html` directly (or double-clicking the file) while the backend server is stopped presents the **Offline Welcome Console**:
- Informs the developer that live builds require the local backend daemon.
- Displays an auto-reconnecting status indicator listening on port 18112.
- Provides an **Explore Interactive Demo** button that launches a full simulation:
  - Mock multi-flavor consumer and rider apps.
  - Simulated terminal output streams with progress bars.
  - Interactive Pre-flight Doctor diagnostics with sample fix recommendations.
  - Simulated build size comparisons and sentinel expiration badges.

---

## 📂 Projects: Import & Independent Tabs

1. Click **+ Import Project** in the header.
2. Choose your project directory via the native folder dialog.
3. The modal displays what was detected: directory name, layout architecture, detected apps, and non-deployable packages.
4. Click **Add Project**. It appears as a persistent tab on the top bar.

**Tab Isolation:** Each browser tab maintains its own active project context via the `X-Workspace` header. Multiple engineers or multiple browser windows can inspect and deploy different repositories simultaneously.

---

## 🔍 Workspace Discovery & Monorepo Support

The discovery engine inspects project directories up to 4 levels deep:
- **Melos Monorepos:** Automatically parses `melos.yaml` `packages:` globs and honors `ignore:` rules.
- **Dart Pub Workspaces:** Reads `workspace: [ ... ]` definitions from the root `pubspec.yaml`.
- **Apps vs Packages:** Flutter packages declaring `flutter: plugin:` or pure Dart libraries are classified as non-deployable packages, listed in a collapsible panel to keep the command grid clean.
- **Flavor Discovery:** Statically inspects Gradle `productFlavors` and iOS `.xcconfig` files to configure Dev, QA, and Prod tabs automatically.

---

## ⚙️ Configure: Per-App Settings & Auto-Scanning

Click **Configure** on any app to manage:
- **General:** App display name, custom flavors, bundle IDs, and Android package names.
- **Keys:** Association with Google Play Service Accounts, App Store Connect `.p8` keys, and keystores.
- **iOS:** Apple ID, App Store Connect Issuer UUID, and provisioning profiles.
- **Android:** Keystore path, key alias, and Play publishing tracks.
- **Firebase:** Android `google-services.json` and iOS `GoogleService-Info.plist` path mappings.
- **Auto-Scan App:** Statically inspects native files to automatically fill missing bundle IDs and flavor names without overwriting manual settings.

---

## 🔑 Credentials: Play Keys, Apple .p8 & Keystores

### Strict Security Isolation
**Zero credentials are stored in your project repository.**
All imported keys are stored in your user home folder with restricted `chmod 600` permissions:
- Google Play JSON keys: `~/.config/dev-deployment/keys/`
- App Store Connect `.p8` keys: `~/.appstoreconnect/private_keys/`
- Key mappings: `~/.config/dev-deployment/credentials.json`

### Content-Based Key Scanner
In **Configure → Keys**, click **Choose folder to scan…**. The scanner analyzes files by their cryptographic content:
- Distinguishes Google Play publishing service accounts from Firebase Admin keys.
- Recognizes `AuthKey_<KEYID>.p8` App Store Connect API keys.
- Finds keystores (`*.jks`, `*.keystore`) and reads certificate metadata.

---

## 🩺 Pre-flight Diagnostics ("App Doctor")

Click **App Doctor** to evaluate your environment before starting a build:
- **SDK Verifications:** Flutter SDK, Dart SDK, Android SDK, JDK 17, and Xcode CLI tools.
- **Build Utilities:** Fastlane Bundler status, CocoaPods podfile locks.
- **Signing Assets:** Apple `.p8` key syntax, keystore validity, and provisioning profile expiry.
- **Cross-Platform Consistency:** Confirms Android and iOS Firebase project IDs match.
- **Repository State:** Flags uncommitted changes on release branches.
- **Stack-aware:** apps detected as `generic` or `node` skip the Android, iOS and store-credential checks (a folder that merely contains `android/` or `ios/` is not treated as a mobile app); React Native and native apps skip the `pubspec.yaml` checks.

---

## 🛡️ Certificate & Keystore Expiry Sentinel

The Sentinel continuously inspects signing assets and raises alerts:
- **30-Day Expiry Warnings:** Amber banner when Apple distribution certificates or `.p8` API keys expire within 30 days.
- **Keystore Alerts:** Warnings when Android release keystore validity nears its limit.
- **Firebase Mismatches:** Detects if development Firebase configs are accidentally linked to a production build target.

---

## 📦 Build Size Inspector & Uncompressed Asset Diff

Upon completion of any AAB or APK build:
- **Fast In-Memory ZIP Analysis:** Reads the ZIP Central Directory without extracting files.
- **Run-to-Run Delta:** Compares byte size against the previous successful run (`AAB: 24.2 MB (+3.8 MB, +18%) ⚠️`).
- **Oversized Raw Asset Warnings:** Flags any uncompressed assets (`ZIP_STORED`) exceeding **500 KB** to prevent bloated app releases.

---

## 🚀 Building & Store Deployments

1. Select target app and environment tab (**Dev**, **QA**, **Prod**).
2. Click the desired command tile (e.g. `Build & Upload AAB`).
3. View the generated command in the **Ready to Execute** box.
4. Click **Run**. Output streams live into the terminal.
5. **Safety Confirmation:** Production store uploads require explicit confirmation before running.
6. **Keep System Awake:** Click **Keep Awake: Off** in the top header before or during a build/queue to prevent idle system sleep; it automatically toggles back off as soon as all active builds, pipelines, and queued jobs complete.
7. **Stop Job:** Click **Stop** to immediately terminate the process tree (`SIGTERM` → `SIGKILL`) and release the lock.

---

## 📱 Artifact Distribution: Local APK Hosting & Instant iOS OTA QR

### Android APK Wireless Scan-to-Install
1. When an Android APK build finishes, the backend immediately exposes the APK over local HTTP.
2. An **Android APK Ready** banner appears above the terminal.
3. Click **Scan to Install** to view an SVG QR code.
4. Scan the QR code with any physical test device on the same local Wi-Fi network to install the APK directly—no USB cables or third-party distribution services needed.

### Instant Apple iOS OTA QR Install (Bypass 25-Min TestFlight Wait)
1. When an iOS `.ipa` is compiled for development/ad-hoc testing, the backend dynamically generates Apple's XML `manifest.plist` over HTTPS.
2. An **iOS IPA Ready** banner appears above the terminal.
3. Click **Scan to Install (iPhone)** to view the camera QR code.
4. Open the native iPhone Camera app, point at the screen, and tap the prompt. The app installs directly onto the home screen in **10 seconds**, completely eliminating TestFlight processing lag.

---

## 🔌 Wireless ADB Multi-Device Push (Instant Test Desk Sync)

Eliminate the tedious task of plugging in USB cables or manually downloading APKs on every QA device:
1. The backend automatically queries all connected Android devices (`adb devices -l`), categorizing them into **USB**, **Wi-Fi**, or **Emulator**.
2. **Wi-Fi Pairing:** Click **ADB Push** on the APK banner, enter your test phone's local IP and port (e.g. `192.168.1.50:5555`), and click **Connect**.
3. **Parallel Push:** Check the target devices and click **Push APK to Selected**. The server leverages a multi-threaded pool to install the new build across 3–5 desk phones simultaneously in seconds.

---

## 📊 Build Time Profiler & Compilation Bottleneck Heatmap

Debug build regressions instantly without digging through thousands of raw terminal lines:
1. The real-time profiling engine categorizes compile events into 6 key phases: **Dependencies**, **Compilation**, **Assets**, **Linking**, **Packaging**, and **Signing**.
2. **Segmented Visual Heatmap:** Displays an interactive horizontal color bar with percentage breakdown and phase timings.
3. **Bottleneck Alerts:** Any phase consuming **≥ 30%** of total build time is flagged as a bottleneck with concrete, actionable speed-up tips (e.g., Gradle daemon tuning, asset compression, or Swift compilation settings).

---

## 🔥 Smart Silent Cache Warmer (Zero Cold-Start Lag)

Never suffer from cold-start dependency lag when switching Git branches:
1. A low-priority background daemon monitors Git `HEAD` commits and dependency lockfile digests (`pubspec.yaml`, `pubspec.lock`, `Podfile.lock`).
2. When a branch switch or dependency change is detected, the warmer waits until no builds are actively executing, then silently runs `flutter pub get` in the background.
3. A live **Cache Warmer badge** in the top navigation bar displays daemon status (`Idle`, `Warming`, `Warm`). Click the badge at any time to manually trigger an immediate warm.

---

## 📋 Deployment & Build Queue (Sequential Multi-App Runner)

Eliminate the need to babysit the console when compiling multiple apps across a monorepo:
1. **Multi-App Queueing:** Select App 1 (`prod apk`) and click **Add to Queue**, then select App 2 (`staging aab`) and click **Add to Queue**, then select App 3 (`ios testflight`).
2. **Sequential FIFO Execution:** Runs in a dedicated background worker thread executing tasks one after another. Because heavy compilation tools (Gradle, Xcode, `dart compile`) max out CPU and RAM, running them sequentially prevents workstation freezing and out-of-memory errors.
3. **Queue Controls & Reordering:** Open the **Queue** modal to view active building items with live elapsed timers, reorder upcoming pending builds with `↑` and `↓` buttons, pause/resume the queue, or stop active jobs.
4. **Resilience & Safety:** Built with configurable **Stop queue on failure** protection (prevents cascading failures). Failed items can be re-enqueued with a single click on **Retry**.
5. **PROD approval up front:** queued items run unattended, so adding a PROD store deploy (or a pipeline containing one) asks for confirmation when you click **Add to Queue**.
6. **Restart-safe:** the queue is saved to `~/.config/dev-deployment/deployment_queue.json` (each project's own items also go to its `.dev-dashboard/`). After a console restart, leftover pending items wait until you click **Resume**. An upload with auto-release counts as done when its release action finishes, and a queued **GitHub Actions** build stays on GitHub Actions.

---

## ⛓️ Visual Pipeline Builder & Saved Workflows

Automate complex multi-stage release workflows directly from the visual dashboard:
- **Visual Sequence Builder:** Chain actions such as `App Doctor Diagnostics` → `Run Unit Tests` → `Build Release AAB` → `Upload to Google Play` → `Post Webhook Notification`.
- **Interactive Step Picker:** Filter candidate steps by category (`Build`, `Test`, `Release`, `Custom`), view descriptions, and append steps with a single click.
- **Custom Shell Steps:** Add arbitrary shell commands (e.g. `flutter test && dart run build_runner build`) executing directly within the selected app directory.
- **Stop-on-Failure:** If any stage fails, all subsequent stages are automatically skipped and the app lock is safely released.
- **Live Progress & Streaming:** Real-time animated pipeline badges, elapsed step timers, and live console logs.

---

## 🏷️ Releases: Conventional Commits, Changelog & Git Tags

Powered by `release_changelog_tagger.dart`:
- Groups commits by Conventional Commit prefixes: `feat:`, `fix:`, `perf:`, `refactor:`, `chore:`.
- Automatically calculates version numbers: Patch, Minor, or Major.
- Updates `CHANGELOG.md`, bumps `pubspec.yaml`, creates annotated git tags (`<app>-v<version>`), and pushes to `origin`.

---

## 📝 Release Notes

Notes are **optional** — a build or upload never fails because they are missing.

- **Add them when you run.** Selecting an upload command shows a collapsible *Release notes* box under the command. It is autofilled (this build's notes, else the shared default, else the last build's), so you can edit it, clear it, or press *Use last build's notes*. Clicking **Run** starts immediately — notes never add a confirmation.
- **Fill them in automatically (opt-in per app).** Open *Auto-fill* in the Release notes box once:
  - **From the changelog:** the source language (e.g. `en-US`) is taken from this version's section of `CHANGELOG.md` (the release tool writes it from conventional commits). Only user-facing bullets are kept (features, fixes); refactors, tooling, dependency updates, breaking API notes, commit hashes, scopes and ticket ids are dropped, and whole bullets are cut to the store limit.
  - **Translate with DeepL:** the other languages (e.g. `de-DE`) are translated from the source language. Paste a DeepL API key there (Free keys end in `:fx`) or set `DEEPL_API_KEY`; it is stored in `~/.config/dev-deployment/credentials.json`, never in the project, and never returned by the API. Translations are cached, so the same text is translated once.
  - The box shows where each language came from (*From CHANGELOG.md [1.2.3]*, *Translated (DeepL from en-US) — check before running*). **Translate from en-US** previews translations; a language left empty is translated at upload, so pipelines and the queue get it too. The job log prints one line per auto-filled language.
  - The most specific text wins: a language's own per-build file, then a translation of this build's (or the changelog's) source text, then the language's own default file. A failed translation never fails the upload; that language goes without notes (or keeps its own default).
- **Languages are per app.** Use the language chips (e.g. `en-US`, `de-DE`) to add or remove languages, or **Languages from store** to read what the Play / App Store listing already supports. Each language has its own text and character counter (Play 500, App Store 4000).
- **Other ways in.** Set `RELEASE_NOTES_JSON='{"en-US":"…","de-DE":"…"}'`, or `RELEASE_NOTES` (plain text, first language), or keep files in the fastlane metadata (`changelogs/<build>.txt` / `default.txt` on Android, `release_notes_<build>.txt` / `release_notes.txt` on iOS). Priority: Run panel → `RELEASE_NOTES_JSON` → `RELEASE_NOTES` → per-build file → default file.
- **Fix them later.** In **History**, press **Release notes** on an upload: you see the notes (or add them), edit per language and **Save**. On iOS, **Save & publish to TestFlight** pushes them to that build.
- **Android limit.** Google Play cannot edit the notes of an already-published release, so on Android *Save* keeps them for the next upload only. (Uploads stay `completed`; there is no draft mode.)
- **TestFlight timing.** Uploads that carry notes wait for Apple to finish processing so the notes attach, which makes them slower.

Status and the pending list: [docs/proposals/0003-release-notes.md](docs/proposals/0003-release-notes.md).

---

## 🤖 AI Assistants (MCP Server)

`features/mcp/` is an MCP server (Dart, stdio) so Claude Code, Claude Desktop and other MCP clients can drive the console in plain English: check readiness, build, upload, watch jobs, manage the queue and pipelines, bump versions and edit release notes.

```bash
cd features/mcp && dart pub get
claude mcp add dev-deployment -- dart run "$PWD/bin/server.dart"
```

- **37 fixed tools**, e.g. `doctor`, `list_commands`, `run_command`, `wait_job` (waits with progress), `queue_add`, `pipeline_run`, `version_bump`, `release_notes_save`, `testflight_lookup`, `ios_device_check`, `store_status`, `testflight_invite`. Tools send ids only, never command text.
- **PROD store deploys** need approval: when the client supports it, the server shows the user an approve/decline dialog; otherwise the model may set `confirmed: true` only after the user said yes in chat.
- **Resources:** full job logs (`deployment://jobs/{jobId}/log`), doctor reports and console docs. **Prompts:** `preflight_check`, `release_app`, `deployment_status`.
- Keys, credential uploads, webhooks and server controls are not exposed.

Details: [docs/proposals/0004-mcp-server.md](docs/proposals/0004-mcp-server.md).

---

## 🔔 Universal Webhooks: Multi-Destination Channels & CI/CD Ingestion

Broadcast deployment outcomes and trigger automated builds from any third-party system:

### 1. Multi-Destination Outgoing Webhooks
- **Simultaneous Broadcasts:** Configure multiple notification channels per application plus a workspace-level default fallback.
- **Supported Providers:**
  - **Slack:** Interactive Block Kit message cards with status color bars and button actions.
  - **Discord:** Rich Embeds featuring color codes, durations, and download links.
  - **Microsoft Teams:** Adaptive MessageCard format with actionable buttons.
  - **Google Chat:** Cards v2 widgets with formatted details and commit author tags.
  - **WhatsApp:** Direct push to Meta Cloud API, Twilio, and webhook gateways with recipient phone numbers in E.164 format.
  - **Custom Payload Template:** JSON/text engine supporting variable substitution (`{appName}`, `{version}`, `{buildNumber}`, `{status}`, `{flavor}`, `{platform}`, `{duration}`, `{downloadUrl}`, `{track}`, `{commitHash}`, `{error}`).
  - **Generic JSON:** Standard payload structure accepted by microservices and internal webhooks.
- **Custom HTTP Headers:** Inject custom headers (such as `Authorization: Bearer <token>`) for Telegram, PagerDuty, Mattermost, Zapier, or Webex.

### 2. Universal Incoming Webhook Ingestion
Trigger builds or multi-step pipelines via HTTP POST to `/api/deployment/webhook/incoming`:
- **GitHub Actions:** Ingests `ping`, `push`, `workflow_dispatch`, and `repository_dispatch` events (`X-GitHub-Event`, `X-Hub-Signature-256`).
- **GitLab CI:** Ingests Push and Pipeline webhooks authenticated via `X-Gitlab-Token`.
- **Slack Slash Command:** Ingests `/deploy <app> <flavor> <template>`, `/deploy pipeline <pipeline_id>`, or self-service lookups (`/deploy whois <name-or-email>`, `/deploy devices <udid-or-name>`, `/deploy store-status <app> [flavor]`) directly from Slack channels (`application/x-www-form-urlencoded`).
- **cURL / Generic JSON:** Trigger any deployment command or pipeline with a simple cURL snippet.
- **Authentication:** Protected by `WEBHOOK_SECRET` (HMAC SHA-256 / Bearer token) or session `X-API-Token`.

---

## 🎨 Design System: Meta Astryx (`@astryxdesign/core`)

The primary web console (`features/deployment/web/`) is built on **React 19 + Meta Astryx** (`@astryxdesign/core`, `@astryxdesign/theme-neutral`, and StyleX, MIT licensed):
- Unified dark/light theme support (`<Theme theme={neutralTheme}>`), `AppShell` navigation, accessible dialogs, segmented controls, cards, and inline release-notes & pipeline editors.
- Pre-built static assets live in `features/deployment/web/dist/` so `./start.sh` requires **no Node.js at runtime**.
- To rebuild the frontend after edits: `npm run build --prefix features/deployment/web`.
- The previous vanilla JS UI remains available at `http://localhost:18112/legacy/`.

---

## 🔒 Safety & Security Hardening

- **Localhost Only:** Bound strictly to `127.0.0.1` and `::1`.
- **DNS Rebinding Protection:** Non-localhost `Host` headers are rejected (`403`).
- **CSRF Isolation:** Foreign browser origins are blocked.
- **Bearer Token Auth:** Generated on first run (`~/.config/dev-deployment/auth_token.txt`, `chmod 600`).
- **Command Whitelisting:** Arbitrary shell execution is impossible; only verified template commands can execute.

---

## 📁 Configuration & Data Files

| File | Scope | Description |
|:---|:---|:---|
| `<project>/.dev-dashboard/apps_config.json` | Project | Detected applications and framework stack |
| `<project>/.dev-dashboard/deploy_config.json` | Project | Bundle IDs, flavors, and release settings |
| `<project>/.dev-dashboard/deployment_history.jsonl` | Project | Persistent execution logs and durations |
| `~/.config/dev-deployment/auth_token.txt` | User | Local bearer API token (`chmod 600`) |
| `~/.config/dev-deployment/credentials.json` | User | App-to-credential mapping (`chmod 600`) |
| `~/.config/dev-deployment/keys/` | User | Imported Google Play service accounts |
| `~/.appstoreconnect/private_keys/` | User | Imported App Store Connect `.p8` keys |

---

## 🔧 Environment Variables

| Variable | Default | Purpose |
|:---|:---|:---|
| `DEPLOYMENT_PORT` | `18112` | Port for the deployment backend server |
| `WORKSPACE_ROOT` | Active root | Startup project shown on launch |
| `DEPLOYMENT_AUTH_TOKEN` | Auto-generated | Fixed token override |
| `DEPLOYMENT_TMP_DIR` | System tmp | Directory for ephemeral build logs |
| `WEBHOOK_SECRET` | None | Shared secret for CI webhook triggers |
| `GOOGLE_CHAT_WEBHOOK_URL` | None | Webhook URL for Google Chat notifications |
| `RELEASE_NOTES_JSON` | None | Release notes per language for an upload, e.g. `{"en-US":"…","de-DE":"…"}` (the Run panel sets it per job) |
| `RELEASE_NOTES` | None | Plain-text release notes for the app's first language |
| `DEEPL_API_KEY` | None | DeepL key for release-notes auto-translate when none is saved in the console (*Release notes ▸ Auto-fill*) |

---

## 🤝 Contributing & Documentation Index

- [FAQ & Troubleshooting Reference](FAQ.md) — 18 comprehensive sections covering every question and scenario.
- [Architecture & Design Decisions](ARCHITECTURE.md) — Internal mechanics, process groups, and threading.
- [REST API Specification](docs/API.md) — Complete endpoint reference and schemas.
- [Contributing Guidelines](CONTRIBUTING.md) — Code style, pull request workflows, and test execution.
- [Security Policy](SECURITY.md) — Localhost protection and vulnerability reporting.

---

## 📄 License

[MIT](LICENSE)
