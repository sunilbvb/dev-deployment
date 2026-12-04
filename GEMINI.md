# Dev Deployment Console — Project Guidelines & Standards

## Code Architecture & Modular Structure Standards (Mandatory)
Always structure and organize codebase files according to clean industry and modular standards:

### 1. Backend (Python ≥ 3.10)
- **Zero External Dependencies**: Built 100% on the Python standard library. Never add `pip install` requirements.
- **Minimal Root Directory**: The root `features/deployment/backend/` must only hold core servers and coordinators (`server.py`, `router.py`, `jobs.py`).
- **Domain Sub-Packages**: All functional domains must be organized in dedicated sub-packages with an `__init__.py`:
  - `automation/`: Device discovery, compilation profiling, cache warming, cloud CI.
  - `artifacts/`: APK, AAB, and IPA binary scanning, downloading, and Apple OTA manifest generation.
  - `notifications/`: Multi-provider webhooks and two-way ChatOps.
  - `build_size/`: In-memory ZIP central directory diffing and uncompressed asset detection.
  - `doctor/`: Pre-flight diagnostics and SDK/keystore checks.
  - `pipelines/`: Chained workflow execution and catalog.
  - `sentinel/`: Certificate, keystore, and Firebase expiration monitors.
  - `server_manager/`: Daemon lifecycle, systemd user services, and desktop launchers.
  - `qr/`: GF(256) Reed-Solomon pure Python QR code generator.
  - `config_modules/`: Workspace layout, Melos monorepo, and Dart pub workspaces.
- **Backward Compatibility**: If any file is relocated, leave a backward-compatibility module shim (`sys.modules[__name__] = _impl`) so no tests or scripts break.

### 2. Frontend (React + Meta Astryx UI & Legacy Fallback)
- **Primary UI (`features/deployment/web/`)**: TypeScript + React 19 + Meta's **Astryx** (`@astryxdesign/core`, `@astryxdesign/theme-neutral`, StyleX) built with Vite (`npm run build` outputs static assets to `features/deployment/web/dist/`, served automatically by `server.py` at `/`).
  - Keep modules organized by responsibility under `features/deployment/web/src/`: `api/client.ts`, `types.ts`, and `components/` (`ImportProjectDialog.tsx`, `ExecutionPanel.tsx`, `ToolsModals.tsx`, `ConfigureDialog.tsx`).
  - Pre-built `features/deployment/web/dist/` is kept in the repository so `./start.sh` requires zero Node.js runtime dependencies for end users.
- **Legacy Vanilla JS Fallback (`features/deployment/frontend/`)**: Plain vanilla JS modules under `modules/dashboard/` and `modules/setup/` remain accessible at `/legacy/` (and as automatic fallback if `web/dist/` is missing).

### 3. Living Documentation
- Whenever code is added, updated, or reorganized, immediately update:
  - `README.md`
  - `ARCHITECTURE.md`
  - `FAQ.md` (living questions and new sections)
  - `docs/API.md`
  - In-app docs generator in `features/deployment/backend/docs_provider.py`
- All tests must remain 100% green (`python3 -m unittest discover tests`).
