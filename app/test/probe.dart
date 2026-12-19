// Windows release-only frame timing probe. No service or network required.
import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:ui' show FrameTiming;

import 'package:athena_console/main.dart';
import 'package:athena_console/core/connection.dart';
import 'package:athena_console/core/wire.dart';
import 'package:flutter/widgets.dart';

Future<void> main() async {
  final startup = Stopwatch()..start();
  final binding = WidgetsFlutterBinding.ensureInitialized();
  final data = AthenaConnection();
  await data.init();
  runApp(Athena(connection: data));
  await binding.waitUntilFirstFrameRasterized;
  final first = startup.elapsedMilliseconds;
  final timing = <int>[];
  final rss = <int>[];
  final clock = Stopwatch()..start();
  int samples = 0;
  void record(List<FrameTiming> batch) {
    if (clock.elapsedMilliseconds >= 3000 &&
        clock.elapsedMilliseconds <= 13000) {
      timing.addAll(batch.map((f) => f.totalSpan.inMicroseconds));
    }
  }

  binding.addTimingsCallback(record);
  Timer.periodic(const Duration(milliseconds: 5), (t) {
    final due = clock.elapsedMilliseconds ~/ 5;
    while (samples < due && samples < 2800) {
      final row = data.tape[samples % data.tape.length];
      final event = Json.of(row['event'] as Json)..['id'] = 'sample-$samples';
      data.sample(WireSession(row['session'] as Json), WireEvent(event));
      samples++;
      if (samples % 200 == 0) rss.add(ProcessInfo.currentRss);
    }
    if (samples == 2800) {
      t.cancel();
      binding.removeTimingsCallback(record);
      timing.sort();
      File('probe.json').writeAsStringSync(
        const JsonEncoder.withIndent('  ').convert({
          'environment':
              'Windows release, hidden runner, synthetic fixture update path',
          'dart_entry_to_first_raster_ms': first,
          'samples': samples,
          'elapsed_ms': clock.elapsedMilliseconds,
          'frame_window_seconds': 10,
          'frames': timing.length,
          'over_16ms': timing.where((v) => v > 16000).length,
          'p95_total_span_us': timing.isEmpty
              ? null
              : timing[(timing.length * .95).floor()],
          'rss_every_200_updates': rss,
          'retained_events': data.events.length,
        }),
      );
      exit(0);
    }
  });
}
