# 0004. MCP server — drive builds in plain English

- **Status:** Built (v0.3.0: tools, resources, prompts, approval dialog); follow-ups in §7
- **Related:** `features/mcp/` (Dart package: `bin/server.dart`, `lib/`, `test/`), [docs/API.md](../API.md)

## 1. Summary

An MCP server (stdio) lets an AI client (Claude Desktop, Claude Code, …) list apps, check readiness, run builds/uploads, manage the queue and pipelines, edit versions and release notes, and read history from plain-English requests. The model does the language work; the server only exposes fixed tools.

## 2. Design

- **Thin bridge** over the existing REST API. No new backend logic. Each tool maps to one route (`lib/tools.dart`).
- **Dart**, built on the official [`dart_mcp`](https://pub.dev/packages/dart_mcp) package (stdio transport, schema validation). It is a separate package under `features/mcp/`, so the Python backend stays standard-library only (rule 6). `dart compile exe` gives a single binary.
- **Rule 4:** tools send ids only (`templateId`, `pipelineId`, `jobId`, `itemId`), never command text. Extra fields are dropped; the console validates every id. A test checks that no tool accepts a `command` field.
- **Rule 2:** tools that read a project take an optional `workspace`, sent as `X-Workspace`. No server-side "current project".
- **Rule 3:** the token is read from `~/.config/dev-deployment/auth_token.txt` (or `DEPLOYMENT_AUTH_TOKEN`) and never returned. Credential, key upload, webhook, server-control and download routes are not exposed.
- **Instructions:** the server sends a workflow (projects → apps → doctor → commands → run → wait) and safety rules to the client on connect.
- **Output:** results are compact JSON in the text content and in `structuredContent`. Long strings (logs) are trimmed to the last 8000 characters at any depth; `doctor` drops `reportMarkdown` (it repeats `checks`; read it as a resource instead). HTTP 401/403 and timeouts return a clear error.

## 3. PROD store deploy approval

`run_command`, `queue_add` and `pipeline_run` are *gated*:

1. The server always calls the console with `confirmed: false` first, so builds that are not store deploys start at once.
2. If the console answers `needsConfirmation`, and the client supports **elicitation**, the server asks the user directly (app, flavor, template/pipeline, project). Only an explicit *approve* resends with `confirmed: true`. A decline blocks the deploy even if the model sent `confirmed: true`.
3. Clients without elicitation fall back to the model's `confirmed` flag, which the instructions allow only after the user approved that deploy in chat.

The console enforces the same gate: `/execute`, `/pipelines/run` and, since v0.3.0, `/queue/add` (queued items later run unattended, so approval is taken when they are added).

## 4. Tools

| Area | Read-only | Changes state |
|---|---|---|
| Projects | `list_projects`, `list_apps`, `server_health` | `select_project` |
| Diagnostics | `doctor`, `sentinel`, `ios_cert_check`, `security_scan`, `deep_links`, `deep_links_verify` (fetches the domain's files) | — |
| Jobs | `list_commands`, `get_job`, `wait_job`, `running_jobs`, `history`, `build_size` | `run_command`*, `stop_job` |
| Versions & notes | `get_version`, `version_changelog`, `release_notes_get` | `version_bump`, `release_notes_save` |
| Queue | `queue_status` | `queue_add`*, `queue_remove`, `queue_retry`, `queue_pause`, `queue_resume` |
| Pipelines | `pipelines_list`, `pipeline_status` | `pipeline_run`*, `pipeline_stop` |

\* gated, see §3. `wait_job` polls every 3 s up to `timeoutSeconds` (default 120, max 600), sends MCP progress notifications, follows an upload into its auto-release job (`followedJobIds`), and returns `timedOut: true` if the job is still running.

## 5. Resources and prompts

Resources:

- `deployment://docs` — index of console docs; `deployment://docs/{doc}` — one doc as markdown.
- `deployment://jobs/{jobId}/log` — the full job log (up to 200 000 characters; `get_job` shows only the tail).
- `deployment://doctor/{app}` — the doctor report as markdown (active project).

Prompts (shown as slash commands by most clients):

- `preflight_check(app, flavor?)` — doctor + expiry checks, verdict and blockers; never builds.
- `release_app(app, platform, flavor?)` — doctor → version → release notes → explicit yes → upload → wait.
- `deployment_status()` — running jobs, queue and the last 5 runs.

## 6. Use

Start the console (`./start.sh`), then register the server, e.g. Claude Code:

```bash
cd features/mcp && dart pub get
claude mcp add dev-deployment -- dart run /path/to/dev-deployment-repo/features/mcp/bin/server.dart
# or a native binary:
dart compile exe bin/server.dart -o dev-deployment-mcp
```

Restart the MCP server after changing the console's auth token. Tests: `cd features/mcp && dart analyze && dart test`.

## 7. Pending

- Log secret filtering audit (confirm job logs never contain keys).
- Optional auto-start of the console when unreachable.
- Verify the approval dialog in Claude Desktop and a real (non-store) build end to end.
- `queue_add` / `queue_retry` of an item added before v0.3.0 is not re-confirmed.
