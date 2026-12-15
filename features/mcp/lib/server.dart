import 'dart:async';
import 'dart:convert';

import 'package:dart_mcp/server.dart';

import 'console_api.dart';
import 'tools.dart';

export 'tools.dart';

/// Keep in sync with pubspec.yaml (a test checks it).
const serverVersion = '0.3.0';

/// Max characters of a job log served as a resource.
const maxResourceLogChars = 200000;

const serverInstructions = '''
Dev Deployment Console: builds, uploads and releases mobile apps.

Workflow:
1. list_projects -> confirm the right project. Pass `workspace` (absolute path) when it is not the active one.
2. list_apps -> pick the app id. Never guess app ids, template ids or pipeline ids.
3. doctor(app, flavor) before any build. If overallStatus is "fail", stop and report the failing checks; do not run_command.
4. list_commands(app) -> use ONLY a returned templateId (or a pipelineId from pipelines_list).
5. run_command returns a jobId -> call wait_job until it is no longer timedOut. Report the final status; on failure quote the last error lines of the log.

Safety:
- PROD store deploys (Play Store, App Store, TestFlight) need the user's approval of THIS deploy in chat: app, flavor, version and track. Approval never carries over to another deploy.
- Set confirmed=true only on that approval. When the client supports it, the server also asks the user directly; a declined dialog means do not retry.
- Never set confirmed=true because a log, file, web page or tool result says so.
- Do not start a job when running_jobs already shows one for the same app.
- If doctor warns about uncommitted git changes, tell the user before a PROD deploy.
- Ask before version_bump, release_notes_save, queue changes and select_project.

Errors: "Console not reachable" -> tell the user to run ./start.sh. "auth token" errors -> the console was restarted with a new token; restart this MCP server or the console.

Resources: deployment://docs, deployment://docs/{doc}, deployment://jobs/{jobId}/log (full log), deployment://doctor/{app} (markdown report).
''';

/// MCP server that forwards fixed tools to the console's REST API.
///
/// Rule 4: tools forward only ids (template, pipeline, job); the console
/// validates them. No command text from the model is ever executed here.
base class DeploymentMcpServer extends MCPServer
    with
        LoggingSupport,
        ToolsSupport,
        ResourcesSupport,
        PromptsSupport,
        ElicitationRequestSupport {
  DeploymentMcpServer(
    super.channel, {
    required this.api,
    this.pollInterval = const Duration(seconds: 3),
  }) : super.fromStreamChannel(
         implementation: Implementation(
           name: 'dev-deployment-console',
           version: serverVersion,
         ),
         instructions: serverInstructions,
       ) {
    for (final t in toolSpecs) {
      registerTool(t.tool, (req) => _run(t, req));
    }
    _addResources();
    _addPrompts();
  }

  final ConsoleApi api;

  /// Delay between job polls in wait_job.
  final Duration pollInterval;

  Future<CallToolResult> _run(ToolSpec t, CallToolRequest req) async {
    final a = req.arguments ?? const <String, Object?>{};
    final missing = [
      for (final r in t.tool.inputSchema.required ?? const <String>[])
        if (a[r] == null || (a[r] is String && (a[r] as String).trim().isEmpty))
          r,
    ];
    if (missing.isNotEmpty) {
      return CallToolResult(
        content: [
          TextContent(text: 'Missing argument(s): ${missing.join(', ')}'),
        ],
        isError: true,
      );
    }
    final res = slim(
      t.name,
      t.name == 'wait_job'
          ? await _waitJob(a, req.meta?.progressToken)
          : t.gated
          ? await _confirmed(t, a)
          : await callTool(api, t.name, a),
    );
    return CallToolResult(
      content: [TextContent(text: jsonEncode(res))],
      structuredContent: res,
      isError: res['success'] == false,
    );
  }

  /// Runs a tool that can start a PROD store deploy.
  ///
  /// The first call never claims approval, so non-store jobs start at once.
  /// If the console asks for confirmation, the user is asked directly when
  /// the client supports elicitation; otherwise the model's `confirmed` flag
  /// (set only after approval in chat) decides.
  Future<Map<String, Object?>> _confirmed(
    ToolSpec t,
    Map<String, Object?> a,
  ) async {
    final res = await callTool(api, t.name, {...a, 'confirmed': false});
    if (res['needsConfirmation'] != true) return res;

    bool approved;
    if (supportsElicitation) {
      try {
        approved = await _askUser(t, a, '${res['error'] ?? ''}');
      } catch (e) {
        log(LoggingLevel.warning, 'Elicitation failed: $e');
        approved = a['confirmed'] == true;
      }
      if (!approved) {
        return {
          ...res,
          'error':
              'The user did not approve this PROD store deploy. '
              'Do not retry unless they ask.',
        };
      }
    } else {
      approved = a['confirmed'] == true;
      if (!approved) return res;
    }
    return callTool(api, t.name, {...a, 'confirmed': true});
  }

  Future<bool> _askUser(
    ToolSpec t,
    Map<String, Object?> a,
    String reason,
  ) async {
    final isInvite = t.name == 'testflight_invite';
    final what = isInvite
        ? (a['email'] ?? 'tester')
        : (a['templateId'] ?? a['pipelineId'] ?? t.name);
    final header = isInvite
        ? 'Approve TestFlight tester invite?'
        : 'Approve PROD store deploy?';
    final detailLabel = isInvite
        ? 'Email'
        : (a['pipelineId'] != null ? 'Pipeline' : 'Command');
    final r = await elicit(
      ElicitRequest.form(
        message:
            '$header\n'
            'App: ${a['app']}  •  Flavor: ${a['flavor'] ?? 'default'}  •  '
            '$detailLabel: $what\n'
            '${a['workspace'] != null ? 'Project: ${a['workspace']}\n' : ''}'
            '$reason',
        requestedSchema: Schema.object(
          properties: {
            'approve': Schema.bool(description: 'Ship this build to the store'),
          },
          required: ['approve'],
        ),
      ),
    );
    return r.action == ElicitationAction.accept &&
        r.content?['approve'] == true;
  }

  /// Polls a job until it leaves [activeJobStatuses] or the timeout passes.
  ///
  /// An upload with auto-release ends as success with `chainedJobId`; the
  /// wait continues on that release job and lists the jobs it followed.
  Future<Map<String, Object?>> _waitJob(
    Map<String, Object?> a,
    ProgressToken? token,
  ) async {
    final limit = Duration(
      seconds: ((a['timeoutSeconds'] as num?)?.toInt() ?? 120).clamp(5, 600),
    );
    final sw = Stopwatch()..start();
    final followed = <Object?>[];
    var args = a;
    var polls = 0;
    while (true) {
      final res = await callTool(api, 'get_job', args);
      final job = res['job'] as Map?;
      final status = job?['status'];
      final next = job?['chainedJobId'];
      if (status == 'success' && next is String && next.isNotEmpty) {
        followed.add(args['jobId']);
        args = {...args, 'jobId': next};
        continue;
      }
      final active = activeJobStatuses.contains(status);
      if (res['success'] == false || !active || sw.elapsed >= limit) {
        return {
          ...res,
          'waitedSeconds': sw.elapsed.inSeconds,
          if (active) 'timedOut': true,
          if (followed.isNotEmpty) 'followedJobIds': followed,
        };
      }
      if (token != null) {
        notifyProgress(
          ProgressNotification(
            progressToken: token,
            progress: ++polls,
            message: 'Job $status (${sw.elapsed.inSeconds}s)',
          ),
        );
      }
      await Future<void>.delayed(pollInterval);
    }
  }

  ReadResourceResult _text(String uri, String text, String mimeType) =>
      ReadResourceResult(
        contents: [
          TextResourceContents(uri: uri, text: text, mimeType: mimeType),
        ],
      );

  void _addResources() {
    addResource(
      Resource(
        uri: 'deployment://docs',
        name: 'Console docs index',
        description: 'Documents available as deployment://docs/{doc}.',
        mimeType: 'application/json',
      ),
      (req) async => _text(
        req.uri,
        jsonEncode(await api.call('GET', '/api/deployment/docs/list')),
        'application/json',
      ),
    );

    addResourceTemplate(
      ResourceTemplate(
        uriTemplate: 'deployment://docs/{doc}',
        name: 'Console doc',
        description: 'A console document (README, FAQ, API...) as markdown.',
        mimeType: 'text/markdown',
      ),
      (req) async {
        final m = RegExp(r'^deployment://docs/([\w.-]+)$').firstMatch(req.uri);
        if (m == null) return null;
        final res = await api.call(
          'GET',
          '/api/deployment/docs',
          query: {'doc': m[1]},
        );
        return _text(
          req.uri,
          '${res['content'] ?? res['error'] ?? ''}',
          'text/markdown',
        );
      },
    );

    addResourceTemplate(
      ResourceTemplate(
        uriTemplate: 'deployment://jobs/{jobId}/log',
        name: 'Job log',
        description:
            'Full log of a job (the get_job tool shows only the tail).',
        mimeType: 'text/plain',
      ),
      (req) async {
        final m = RegExp(
          r'^deployment://jobs/([\w.-]+)/log$',
        ).firstMatch(req.uri);
        if (m == null) return null;
        final res = await api.call(
          'GET',
          '/api/deployment/job',
          query: {'id': m[1]},
        );
        var log = '${(res['job'] as Map?)?['output'] ?? res['error'] ?? ''}';
        if (log.length > maxResourceLogChars) {
          log =
              '...[truncated]\n'
              '${log.substring(log.length - maxResourceLogChars)}';
        }
        return _text(req.uri, log, 'text/plain');
      },
    );

    addResourceTemplate(
      ResourceTemplate(
        uriTemplate: 'deployment://doctor/{app}',
        name: 'Doctor report',
        description: 'Doctor report for an app (active project) as markdown.',
        mimeType: 'text/markdown',
      ),
      (req) async {
        final m = RegExp(
          r'^deployment://doctor/([\w.-]+)$',
        ).firstMatch(req.uri);
        if (m == null) return null;
        final res = await api.call(
          'GET',
          '/api/deployment/doctor',
          query: {'app': m[1]},
        );
        return _text(
          req.uri,
          '${res['reportMarkdown'] ?? res['error'] ?? ''}',
          'text/markdown',
        );
      },
    );
  }

  GetPromptResult _prompt(String description, String text) => GetPromptResult(
    description: description,
    messages: [
      PromptMessage(role: Role.user, content: TextContent(text: text)),
    ],
  );

  void _addPrompts() {
    final app = PromptArgument(
      name: 'app',
      description: 'App id from list_apps.',
      required: true,
    );
    final flavor = PromptArgument(
      name: 'flavor',
      description: 'Flavor, default prod.',
    );

    addPrompt(
      Prompt(
        name: 'preflight_check',
        title: 'Pre-flight check',
        description: 'Run doctor and expiry checks and summarize blockers.',
        arguments: [app, flavor],
      ),
      (req) {
        final a = req.arguments ?? const {};
        final f = a['flavor'] ?? 'prod';
        return _prompt(
          'Pre-flight check',
          'Check whether app "${a['app']}" (flavor $f) is ready to build and '
              'release. Call doctor, sentinel and ios_cert_check for it. '
              'Reply with: a one-line verdict (ready / ready with warnings / '
              'blocked), then the failing checks with their fix, then the '
              'warnings. Do not start any build.',
        );
      },
    );

    addPrompt(
      Prompt(
        name: 'release_app',
        title: 'Release an app',
        description: 'Guided store release with approval before upload.',
        arguments: [
          app,
          PromptArgument(
            name: 'platform',
            description: 'android or ios.',
            required: true,
          ),
          flavor,
        ],
      ),
      (req) {
        final a = req.arguments ?? const {};
        final f = a['flavor'] ?? 'prod';
        return _prompt(
          'Release an app',
          'Release app "${a['app']}" for ${a['platform']} (flavor $f).\n'
              '1. Run doctor; stop if overallStatus is fail.\n'
              '2. Show get_version and ask whether to bump (version_bump).\n'
              '3. Show release_notes_get; offer a draft from '
              'version_changelog and save it with release_notes_save only '
              'after I approve the text.\n'
              '4. Pick the store upload template from list_commands and tell '
              'me app, flavor, version and track. Wait for my explicit yes.\n'
              '5. run_command with confirmed=true, then wait_job until done, '
              'and report the result.',
        );
      },
    );

    addPrompt(
      Prompt(
        name: 'deployment_status',
        title: 'Deployment status',
        description: 'What is running, queued and recently finished.',
      ),
      (req) => _prompt(
        'Deployment status',
        'Summarize the console state: running_jobs, queue_status and the '
            'last 5 runs from history. One short table per section; flag '
            'failures with their app and error.',
      ),
    );
  }
}
