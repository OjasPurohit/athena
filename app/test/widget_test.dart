import 'package:athena_console/main.dart';
import 'package:athena_console/core/connection.dart';
import 'package:athena_console/app/theme.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  setUpAll(() async {
    await (FontLoader(
      'MaterialIcons',
    )..addFont(rootBundle.load('fonts/MaterialIcons-Regular.otf'))).load();
    for (final (name, file) in [
      ('Athena', 'Roboto-Regular'),
      ('Ledger', 'RobotoMono-Regular'),
    ]) {
      await (FontLoader(
        name,
      )..addFont(rootBundle.load('assets/$file.ttf'))).load();
    }
  });
  test('origin policy', () {
    expect(AthenaConnection.valid('http://127.0.0.1:8001'), isTrue);
    expect(AthenaConnection.valid('https://example.test'), isTrue);
    for (final url in [
      'http://example.test',
      'http://127.0.0.1.example.test',
      'https://user@example.org',
      'ftp://localhost',
      'https://example.test/?token=x',
    ]) {
      expect(AthenaConnection.valid(url), isFalse);
    }
  });
  test('text contrast on panels', () {
    for (final color in [ivory, muted, red, brass, green]) {
      expect(
        (color.computeLuminance() + .05) / (surface.computeLuminance() + .05),
        greaterThan(4.5),
      );
    }
  });
  test('recorded replay round trip', () async {
    final data = AthenaConnection();
    await data.init();
    expect(data.events.length, 30);
    expect(data.sessions.length, 6);
    final ids = data.events.keys.toList();
    data.seek(1);
    expect(data.events.length, 1);
    data.seek(30);
    expect(data.events.keys, ids);
    data.dispose();
  });
  for (final size in [const Size(1366, 900), const Size(390, 844)]) {
    for (final (i, slug) in slugs.indexed) {
      testWidgets('${pages[i]} ${size.width}', (tester) async {
        tester.view.physicalSize = size;
        tester.view.devicePixelRatio = 1;
        addTearDown(tester.view.reset);
        final data = AthenaConnection();
        await tester.runAsync(data.init);
        await tester.pumpWidget(Athena(connection: data, route: '/$slug'));
        await tester.pumpAndSettle();
        expect(find.text(pages[i]), findsWidgets);
        expect(find.text('SYNTHETIC'), findsWidgets);
        expect(tester.takeException(), isNull);
        if (i == 0) {
          expect(find.text('lab-006'), findsWidgets);
          await expectLater(
            find.byType(Scaffold),
            matchesGoldenFile('goldens/console-${size.width.toInt()}.png'),
          );
        }
        if (i == 5) {
          await tester.tap(find.text('Play'));
          await tester.pump(const Duration(seconds: 2));
          await tester.tap(find.text('Pause'));
          await tester.pumpAndSettle();
          expect(find.text('2 / 30 events'), findsOneWidget);
        }
        await tester.pumpWidget(const SizedBox());
      });
    }
  }
}
