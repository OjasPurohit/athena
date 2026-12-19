import 'dart:io';
import 'dart:convert';
import 'dart:math';

import 'package:athena_console/core/connection.dart';
import 'package:flutter_test/flutter_test.dart';

Future<void> until(bool Function() done) async {
  for (int i = 0; i < 200; i++) {
    if (done()) return;
    await Future<void>.delayed(const Duration(milliseconds: 50));
  }
  fail('Timed out waiting for the Athena service');
}

void main() {
  test('loopback HTTP + socket handshake, labelled replay, scope check and updates', () async {
    final random = Random.secure();
    String token() =>
        base64Url.encode(List.generate(32, (_) => random.nextInt(256)));
    final read = token(), admin = token(), inject = token();
    final service = await Process.start(
      'python',
      ['tool/serve_test.py'],
      environment: {
        'ATHENA_READ_TOKEN': read,
        'ATHENA_ADMIN_TOKEN': admin,
        'ATHENA_INJECT_TOKEN': inject,
      },
    );
    addTearDown(() async {
      service.kill();
      await service.exitCode;
    });
    service.stderr.transform(utf8.decoder).listen(stderr.write);
    final port = await service.stdout
        .transform(utf8.decoder)
        .transform(const LineSplitter())
        .first;
    final origin = 'http://127.0.0.1:$port';
    final data = AthenaConnection();
    data.addListener(
      () => printOnFailure(
        '${data.status} ${data.sessions.length} sessions, ${data.events.length} events, ${data.campaigns.length} campaigns. ${data.message}',
      ),
    );
    addTearDown(data.dispose);
    data.connect(origin, read);
    await until(() => data.link is Online && data.evaluation != null);
    await data.action('inject/benign', read);
    expect(data.message, contains('failed'));
    await data.action('inject/benign', inject);
    await until(() => data.sessions.isNotEmpty && data.events.length == 5);
    await data.action('budget', admin, method: 'PUT', body: {'target': 7});
    await until(() => data.budget?.target == 7);
    await data.action(
      'replay/start',
      admin,
      body: {'dataset_id': 'classroom', 'speed': 50},
    );
    await until(
      () =>
          data.events.length == 15 &&
          data.sessions.length == 3 &&
          data.campaigns.length == 3,
    );
    expect(data.source, 'SYNTHETIC');
    expect(data.budget?.used, 2);
    data.connect(origin, admin);
    await until(() => data.link is Denied);
  });
}
