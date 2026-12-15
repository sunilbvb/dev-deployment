import 'package:dart_mcp/server.dart';

import 'console_api.dart';

const maxLogChars = 8000;
const _d = '/api/deployment/';

/// Job statuses that mean the job has not finished yet (backend `jobs.py`).
const activeJobStatuses = {'running', 'chaining', 'stopping'};

/// Optional project path, sent as `X-Workspace` (per-request project).
final _workspace = Schema.string(
  description:
      'Absolute project path. Omit to use the console\'s active project.',
);
final _app = Schema.string(description: 'App id from list_apps.');
final _flavor = Schema.string(
  description: 'Flavor/environment, e.g. dev, staging, prod. Default prod.',
);
final _platform = Schema.string(description: 'android or ios.');
final _confirmed = Schema.bool(
  description:
      'true only after the user approved THIS PROD store deploy in chat. '
      'The server may still ask the user to confirm.',
);
final _notes = Schema.object(
  description: 'Optional {locale: text}, e.g. {"en-US": "Bug fixes"}.',
  additionalProperties: Schema.string(),
);

/// One HTTP call to the console's REST API (docs/API.md).
class Req {
  const Req(this.method, this.path, {this.query = const {}, this.body});
  final String method;
  final String path;
  final Map<String, String?> query;
  final Map<String, Object?>? body;
}

/// A fixed tool and the single console route it maps to.
///
/// Rule 4: requests carry ids (template, pipeline, job), never command text.
class ToolSpec {
  ToolSpec(
    this.name,
    String description, {
    Map<String, Schema> props = const {},
    List<String> required = const [],
    bool readOnly = true,
    bool destructive = false,
    bool openWorld = false,
    bool workspace = true,
    this.gated = false,
    required this.request,
  }) : tool = Tool(
         name: name,
         description: description,
         inputSchema: Schema.object(
           properties: {if (workspace) 'workspace': _workspace, ...props},
           required: required,
         ),
         annotations: ToolAnnotations(
           readOnlyHint: readOnly,
           destructiveHint: !readOnly && destructive,
           openWorldHint: openWorld,
         ),
       );

  final String name;
  final Tool tool;

  /// Can start a PROD store deploy; the server confirms with the user.
  final bool gated;
  final Req Function(Map<String, Object?> a) request;
}

String? _s(Map<String, Object?> a, String k) => a[k] as String?;

Map<String, Object?>? _notesOf(Map<String, Object?> a) {
  final n = a['releaseNotes'];
  return n is Map && n.isNotEmpty ? n.cast<String, Object?>() : null;
}

final List<ToolSpec> toolSpecs = [
  // ---- Projects and apps ----
  ToolSpec(
    'list_projects',
    'List projects added to the console and which one is active.',
    workspace: false,
    request: (a) => const Req('GET', '${_d}workspaces'),
  ),
  ToolSpec(
    'select_project',
    'Make a project (absolute path from list_projects) the console\'s active '
        'project. Changes the console UI too; prefer passing `workspace` to '
        'single calls instead.',
    props: {'path': Schema.string(description: 'Path from list_projects.')},
    required: ['path'],
    readOnly: false,
    workspace: false,
    request: (a) =>
        Req('POST', '${_d}workspace/select', body: {'path': a['path']}),
  ),
  ToolSpec(
    'list_apps',
    'List deployable apps and packages detected in the project, with stack '
        'and version. Use the returned id as `app` everywhere.',
    request: (a) => const Req('GET', '${_d}apps'),
  ),
  ToolSpec(
    'server_health',
    'Quick console and toolchain health check. Call first if other tools '
        'fail.',
    workspace: false,
    request: (a) => const Req('GET', '${_d}health'),
  ),

  // ---- Diagnostics ----
  ToolSpec(
    'doctor',
    'Pre-flight diagnostics (SDKs, signing, credentials, git) for an app. '
        'overallStatus fail = do not build. Checks that do not apply to the '
        'app\'s stack are skipped.',
    props: {'app': _app, 'flavor': _flavor},
    required: ['app'],
    request: (a) => Req('GET', '${_d}doctor',
        query: {'app': _s(a, 'app'), 'flavor': _s(a, 'flavor')}),
  ),
  ToolSpec(
    'sentinel',
    'Certificate, provisioning profile and keystore expiry plus Firebase '
        'project mismatches. Omit app to check the whole project.',
    props: {'app': _app, 'flavor': _flavor},
    request: (a) => Req('GET', '${_d}sentinel',
        query: {'app': _s(a, 'app'), 'flavor': _s(a, 'flavor')}),
  ),
  ToolSpec(
    'ios_cert_check',
    'iOS signing certificate and provisioning profile expiry for an app.',
    props: {'app': _app, 'flavor': _flavor},
    required: ['app'],
    request: (a) => Req('GET', '${_d}ios-cert-check',
        query: {'app': _s(a, 'app'), 'flavor': _s(a, 'flavor')}),
  ),
  ToolSpec(
    'security_scan',
    'Dangerous Android/iOS permissions and insecure settings in an app.',
    props: {'app': _app},
    required: ['app'],
    request: (a) =>
        Req('GET', '${_d}security', query: {'app': _s(a, 'app')}),
  ),
  ToolSpec(
    'deep_links',
    'Deep link / universal link setup found in the app\'s manifests and '
        'entitlements.',
    props: {
      'app': _app,
      'domain': Schema.string(description: 'Optional domain to check.'),
    },
    required: ['app'],
    request: (a) => Req('GET', '${_d}deep-links',
        query: {'app': _s(a, 'app'), 'domain': _s(a, 'domain')}),
  ),
  ToolSpec(
    'deep_links_verify',
    'Fetch a domain\'s assetlinks.json and apple-app-site-association and '
        'check them against the app ids. Makes requests to that domain.',
    props: {
      'domain': Schema.string(description: 'e.g. example.com'),
      'packageName': Schema.string(description: 'Android package name.'),
      'fingerprint': Schema.string(description: 'SHA-256 cert fingerprint.'),
      'teamId': Schema.string(description: 'Apple team id.'),
      'bundleId': Schema.string(description: 'iOS bundle id.'),
    },
    required: ['domain'],
    openWorld: true,
    workspace: false,
    request: (a) => Req('POST', '${_d}deep-links/verify', body: {
      for (final k in ['domain', 'packageName', 'fingerprint', 'teamId', 'bundleId'])
        if (a[k] != null) k: a[k],
    }),
  ),

  // ---- Store access, TestFlight & Devices ----
  ToolSpec(
    'testflight_lookup',
    'Search TestFlight external testers, App Store Connect internal users, and '
        'optional sandbox IAP accounts by colleague name, email, domain, or '
        'group. Also reports invite state, group builds, and Apple caveats.',
    props: {
      'query': Schema.string(
        description: 'Name, email, or domain substring. Omit to list all.',
      ),
      'app': _app,
      'flavor': _flavor,
      'sandbox': Schema.bool(
        description: 'Include Sandbox IAP accounts in results.',
      ),
    },
    openWorld: true,
    request: (a) => Req('GET', '${_d}store/testflight-lookup', query: {
      'q': _s(a, 'query'),
      'app': _s(a, 'app'),
      'flavor': _s(a, 'flavor'),
      if (a['sandbox'] == true) 'sandbox': '1',
    }),
  ),
  ToolSpec(
    'ios_device_check',
    'Compare registered Apple Developer Portal iOS device UDIDs against the '
        'built .ipa embedded.mobileprovision to diagnose OTA install failures.',
    props: {
      'query': Schema.string(description: 'UDID or device name substring.'),
      'app': _app,
      'flavor': _flavor,
    },
    openWorld: true,
    request: (a) => Req('GET', '${_d}store/devices', query: {
      'q': _s(a, 'query'),
      'app': _s(a, 'app'),
      'flavor': _s(a, 'flavor'),
    }),
  ),
  ToolSpec(
    'store_status',
    'Live iOS TestFlight builds/groups and Android Google Play track release '
        'statuses (flags draft vs completed releases).',
    props: {'app': _app, 'flavor': _flavor},
    required: ['app'],
    openWorld: true,
    request: (a) => Req('GET', '${_d}store/status', query: {
      'app': _s(a, 'app'),
      'flavor': _s(a, 'flavor'),
    }),
  ),
  ToolSpec(
    'testflight_invite',
    'Invite a colleague to a TestFlight beta group or resend their invite. '
        'Requires user confirmation (`confirmed`).',
    props: {
      'app': _app,
      'email': Schema.string(description: 'Colleague email address.'),
      'firstName': Schema.string(),
      'lastName': Schema.string(),
      'groupName': Schema.string(description: 'Beta group name (optional).'),
      'resend': Schema.bool(description: 'Resend invite to an existing tester.'),
      'flavor': _flavor,
      'confirmed': _confirmed,
    },
    required: ['app', 'email'],
    readOnly: false,
    openWorld: true,
    gated: true,
    request: (a) => Req('POST', '${_d}store/testflight-invite', body: {
      'app': a['app'],
      'email': a['email'],
      if (a['firstName'] != null) 'firstName': a['firstName'],
      if (a['lastName'] != null) 'lastName': a['lastName'],
      if (a['groupName'] != null) 'groupName': a['groupName'],
      if (a['resend'] != null) 'resend': a['resend'],
      if (a['flavor'] != null) 'flavor': a['flavor'],
      'confirmed': a['confirmed'] == true,
    }),
  ),

  // ---- Commands and jobs ----
  ToolSpec(
    'list_commands',
    'List runnable build/upload commands (templateId, flavor, platform) for '
        'an app. Call before run_command or queue_add.',
    props: {'app': _app},
    required: ['app'],
    request: (a) =>
        Req('GET', '${_d}commands', query: {'app': _s(a, 'app')}),
  ),
  ToolSpec(
    'run_command',
    'Start a build/upload job from a templateId returned by list_commands. '
        'Returns jobId; then call wait_job. PROD store deploys need user '
        'approval (see `confirmed`).',
    props: {
      'app': _app,
      'templateId': Schema.string(description: 'From list_commands.'),
      'flavor': _flavor,
      'confirmed': _confirmed,
      'releaseNotes': _notes,
    },
    required: ['app', 'templateId'],
    readOnly: false,
    destructive: true,
    gated: true,
    request: (a) => Req('POST', '${_d}execute', body: {
      'app': a['app'],
      'templateId': a['templateId'],
      'flavor': _s(a, 'flavor') ?? '',
      'confirmed': a['confirmed'] == true,
      if (_notesOf(a) case final n?) 'releaseNotes': n,
    }),
  ),
  ToolSpec(
    'get_job',
    'Status and the tail of the log of a job. Prefer wait_job while it runs.',
    props: {'jobId': Schema.string()},
    required: ['jobId'],
    request: (a) =>
        Req('GET', '${_d}job', query: {'id': _s(a, 'jobId')}),
  ),
  ToolSpec(
    'wait_job',
    'Wait until a job finishes (or timeoutSeconds passes) and return its '
        'final status and log tail. Follows an upload into its auto-release '
        'job (followedJobIds). Sends progress notifications. Use instead of '
        'polling get_job.',
    props: {
      'jobId': Schema.string(),
      'timeoutSeconds': Schema.int(
        description: 'Max wait, 5-600. Default 120. Call again if timedOut.',
      ),
    },
    required: ['jobId'],
    request: (a) =>
        Req('GET', '${_d}job', query: {'id': _s(a, 'jobId')}),
  ),
  ToolSpec(
    'stop_job',
    'Stop a running job.',
    props: {'jobId': Schema.string()},
    required: ['jobId'],
    readOnly: false,
    destructive: true,
    request: (a) => Req('POST', '${_d}stop', body: {'jobId': a['jobId']}),
  ),
  ToolSpec(
    'running_jobs',
    'List jobs currently running in any project.',
    request: (a) => const Req('GET', '${_d}running-jobs'),
  ),
  ToolSpec(
    'history',
    'Past runs, newest first.',
    props: {
      'app': _app,
      'flavor': _flavor,
      'status': Schema.string(description: 'e.g. success, failed, stopped.'),
      'limit': Schema.int(description: '1-50, default 10.'),
    },
    request: (a) => Req('GET', '${_d}history', query: {
      'app': _s(a, 'app'),
      'flavor': _s(a, 'flavor'),
      'status': _s(a, 'status'),
      'limit': '${((a['limit'] as num?)?.toInt() ?? 10).clamp(1, 50)}',
    }),
  ),
  ToolSpec(
    'build_size',
    'Size of the latest build artifact and the change from the previous '
        'one. Pass jobId for a specific build.',
    props: {'app': _app, 'flavor': _flavor, 'jobId': Schema.string()},
    request: (a) => Req('GET', '${_d}build-size', query: {
      'app': _s(a, 'app'),
      'flavor': _s(a, 'flavor'),
      'jobId': _s(a, 'jobId'),
    }),
  ),

  // ---- Versions and release notes ----
  ToolSpec(
    'get_version',
    'Current version name and build number of an app.',
    props: {'app': _app},
    required: ['app'],
    request: (a) =>
        Req('GET', '${_d}version', query: {'app': _s(a, 'app')}),
  ),
  ToolSpec(
    'version_changelog',
    'Commits since the last release tag (or `since`), grouped for a '
        'changelog. Useful to draft release notes.',
    props: {
      'app': _app,
      'since': Schema.string(description: 'Git ref; default last tag.'),
      'max': Schema.int(description: 'Max commits, default 50.'),
    },
    required: ['app'],
    request: (a) => Req('GET', '${_d}version/changelog', query: {
      'app': _s(a, 'app'),
      'since': _s(a, 'since'),
      'max': (a['max'] as num?)?.toInt().toString(),
    }),
  ),
  ToolSpec(
    'version_bump',
    'Bump the app version in its project files. bumpType: major, minor, '
        'patch, build or custom (with customVersion/customBuild). Ask the user '
        'which bump before calling.',
    props: {
      'app': _app,
      'bumpType': Schema.string(
        description: 'major | minor | patch | build | custom',
      ),
      'customVersion': Schema.string(description: 'e.g. 2.4.0 (custom only).'),
      'customBuild': Schema.int(description: 'Build number (custom only).'),
    },
    required: ['app', 'bumpType'],
    readOnly: false,
    request: (a) => Req('POST', '${_d}version/bump', body: {
      'app': a['app'],
      'bumpType': a['bumpType'],
      if (a['customVersion'] != null) 'customVersion': a['customVersion'],
      if (a['customBuild'] != null) 'customBuild': a['customBuild'],
    }),
  ),
  ToolSpec(
    'release_notes_get',
    'Saved store release notes per locale for an app/platform/version, '
        'plus the store\'s character limit.',
    props: {
      'app': _app,
      'platform': _platform,
      'version': Schema.string(description: 'Omit for the shared default.'),
    },
    required: ['app'],
    request: (a) => Req('GET', '${_d}release-notes', query: {
      'app': _s(a, 'app'),
      'platform': _s(a, 'platform'),
      'version': _s(a, 'version'),
    }),
  ),
  ToolSpec(
    'release_notes_save',
    'Save store release notes {locale: text} for a version (omit version '
        'for the shared default). Empty text removes that locale\'s notes. '
        'Show the text to the user before saving.',
    props: {
      'app': _app,
      'platform': _platform,
      'version': Schema.string(),
      'notes': _notes,
    },
    required: ['app', 'platform', 'notes'],
    readOnly: false,
    request: (a) => Req('POST', '${_d}release-notes/save', body: {
      'app': a['app'],
      'platform': a['platform'],
      'version': _s(a, 'version') ?? '',
      'notes': a['notes'],
    }),
  ),

  // ---- Queue ----
  ToolSpec(
    'queue_status',
    'Deployment queue: items, their status, active item, paused or not.',
    workspace: false,
    request: (a) => const Req('GET', '${_d}queue'),
  ),
  ToolSpec(
    'queue_add',
    'Add a command (templateId) or pipeline (pipelineId) to the sequential '
        'deployment queue. Queued PROD store deploys need user approval (see '
        '`confirmed`).',
    props: {
      'app': _app,
      'templateId': Schema.string(description: 'From list_commands.'),
      'pipelineId': Schema.string(description: 'From pipelines_list.'),
      'flavor': _flavor,
      'title': Schema.string(),
      'stopOnError': Schema.bool(description: 'Default true.'),
      'confirmed': _confirmed,
      'releaseNotes': _notes,
    },
    required: ['app'],
    readOnly: false,
    gated: true,
    request: (a) => Req('POST', '${_d}queue/add', body: {
      'app': a['app'],
      'type': a['pipelineId'] != null ? 'pipeline' : 'command',
      'templateId': a['pipelineId'] ?? a['templateId'] ?? '',
      'flavor': _s(a, 'flavor') ?? 'prod',
      if (a['title'] != null) 'title': a['title'],
      if (a['stopOnError'] != null) 'stopOnError': a['stopOnError'],
      'confirmed': a['confirmed'] == true,
      if (_notesOf(a) case final n?) 'releaseNotes': n,
    }),
  ),
  ToolSpec(
    'queue_remove',
    'Remove a pending item from the queue.',
    props: {'itemId': Schema.string()},
    required: ['itemId'],
    readOnly: false,
    workspace: false,
    request: (a) =>
        Req('POST', '${_d}queue/remove', body: {'itemId': a['itemId']}),
  ),
  ToolSpec(
    'queue_retry',
    'Retry a failed or cancelled queue item.',
    props: {'itemId': Schema.string()},
    required: ['itemId'],
    readOnly: false,
    workspace: false,
    request: (a) =>
        Req('POST', '${_d}queue/retry', body: {'itemId': a['itemId']}),
  ),
  ToolSpec(
    'queue_pause',
    'Pause the queue after the current item.',
    readOnly: false,
    workspace: false,
    request: (a) => const Req('POST', '${_d}queue/pause', body: {}),
  ),
  ToolSpec(
    'queue_resume',
    'Resume a paused queue.',
    readOnly: false,
    workspace: false,
    request: (a) => const Req('POST', '${_d}queue/resume', body: {}),
  ),

  // ---- Pipelines ----
  ToolSpec(
    'pipelines_list',
    'Saved pipelines (ordered command steps) for an app.',
    props: {'app': _app},
    required: ['app'],
    request: (a) =>
        Req('GET', '${_d}pipelines', query: {'app': _s(a, 'app')}),
  ),
  ToolSpec(
    'pipeline_run',
    'Run a saved pipeline. Returns runId; check pipeline_status. Pipelines '
        'with a PROD store deploy need user approval (see `confirmed`).',
    props: {
      'app': _app,
      'pipelineId': Schema.string(description: 'From pipelines_list.'),
      'flavor': _flavor,
      'confirmed': _confirmed,
    },
    required: ['app', 'pipelineId'],
    readOnly: false,
    destructive: true,
    gated: true,
    request: (a) => Req('POST', '${_d}pipelines/run', body: {
      'app': a['app'],
      'pipelineId': a['pipelineId'],
      'flavor': _s(a, 'flavor') ?? '',
      'confirmed': a['confirmed'] == true,
    }),
  ),
  ToolSpec(
    'pipeline_status',
    'Live status and step progress of a pipeline run.',
    props: {'runId': Schema.string()},
    required: ['runId'],
    workspace: false,
    request: (a) =>
        Req('GET', '${_d}pipelines/run', query: {'id': _s(a, 'runId')}),
  ),
  ToolSpec(
    'pipeline_stop',
    'Stop a running pipeline.',
    props: {'runId': Schema.string()},
    required: ['runId'],
    readOnly: false,
    destructive: true,
    workspace: false,
    request: (a) =>
        Req('POST', '${_d}pipelines/stop', body: {'runId': a['runId']}),
  ),
];

final Map<String, ToolSpec> toolsByName = {
  for (final t in toolSpecs) t.name: t,
};

/// Keeps only the tail of long strings (logs) at any depth, so one poll
/// cannot flood the model.
Object? trimLogs(Object? v) {
  if (v is String && v.length > maxLogChars) {
    return '...[truncated]\n${v.substring(v.length - maxLogChars)}';
  }
  if (v is Map) {
    return {for (final e in v.entries) '${e.key}': trimLogs(e.value)};
  }
  if (v is List) return [for (final e in v) trimLogs(e)];
  return v;
}

/// Drops fields that repeat other fields, to keep tool output small.
Map<String, Object?> slim(String name, Map<String, Object?> res) {
  if (name == 'doctor') res.remove('reportMarkdown');
  return res;
}

/// Maps a tool call to the console API. Throws [ArgumentError] on unknown names.
Future<Map<String, Object?>> callTool(
  ConsoleApi api,
  String name,
  Map<String, Object?> a,
) async {
  final spec = toolsByName[name];
  if (spec == null) throw ArgumentError('Unknown tool: $name');
  final r = spec.request(a);
  final res = await api.call(r.method, r.path,
      query: r.query, body: r.body, workspace: a['workspace'] as String?);
  return (trimLogs(res) as Map).cast<String, Object?>();
}
