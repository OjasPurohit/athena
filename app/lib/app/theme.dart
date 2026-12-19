import 'package:flutter/foundation.dart' show listEquals;

import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

import '../core/wire.dart';

const canvas = Color(0xff0f1117),
    surface = Color(0xff161a23),
    line = Color(0xff292e3b),
    ivory = Color(0xffe8e0d0),
    brass = Color(0xffcfac65),
    green = Color(0xff79c4a6),
    red = Color(0xffed8585),
    muted = Color(0xffa1a9b9),
    pane = Color(0xff1e2430);
const mono = TextStyle(fontFamily: 'Ledger', fontSize: 12, color: muted);
const caption = TextStyle(
  fontSize: 11,
  fontWeight: FontWeight.bold,
  letterSpacing: 1.5,
  color: muted,
);

class AthenaStyle extends ThemeExtension<AthenaStyle> {
  const AthenaStyle(this.gap, this.paper);
  final double gap;
  final Color paper;
  @override
  AthenaStyle copyWith({double? gap, Color? paper}) =>
      AthenaStyle(gap ?? this.gap, paper ?? this.paper);
  @override
  AthenaStyle lerp(AthenaStyle? other, double t) =>
      t < .5 ? this : other ?? this;
}

ThemeData theme(bool projector, int density) {
  final colors =
      ColorScheme.fromSeed(
        seedColor: brass,
        brightness: Brightness.dark,
      ).copyWith(
        primary: brass,
        surface: surface,
        onSurface: projector ? Colors.white : ivory,
        outline: muted,
        error: red,
      );
  return ThemeData(
    colorScheme: colors,
    scaffoldBackgroundColor: projector ? Colors.black : canvas,
    fontFamily: 'Athena',
    dividerColor: line,
    focusColor: brass.withValues(alpha: .35),
    visualDensity: VisualDensity(
      horizontal: -density.toDouble(),
      vertical: -density.toDouble(),
    ),
    extensions: [
      AthenaStyle([24.0, 16.0, 8.0][density], colors.onSurface),
    ],
    inputDecorationTheme: const InputDecorationTheme(
      border: OutlineInputBorder(),
      isDense: true,
    ),
    textTheme: ThemeData.dark().textTheme.apply(
      fontFamily: 'Athena',
      bodyColor: colors.onSurface,
      displayColor: colors.onSurface,
      fontSizeFactor: projector ? 1.15 : 1,
    ),
  );
}

String clock(String s) => s.length >= 19 ? s.substring(11, 19) : s;
String short(String id) => id.length > 13
    ? '${id.substring(0, 6)}…${id.substring(id.length - 4)}'
    : id;
String desc(WireSession s) => s.source == 'SYNTHETIC'
    ? (s.campaignId ?? 'fixture')
          .replaceFirst('fixture-', '')
          .replaceAll('-', ' ')
    : s.reasons.map((r) => r.feature.replaceAll('_', ' ')).join(', ');
Color tone(double value) => value >= .5 ? red : green;
Widget tag(String label, [Color color = brass]) => Container(
  padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 5),
  decoration: BoxDecoration(
    borderRadius: BorderRadius.circular(5),
    color: color.withValues(alpha: .11),
  ),
  child: Text(label, style: caption.copyWith(color: color, letterSpacing: .8)),
);
Widget box(String title, List<Widget> children, {Widget? action}) => Builder(
  builder: (context) {
    final gap = Theme.of(context).extension<AthenaStyle>()!.gap;
    return Container(
      width: double.infinity,
      padding: EdgeInsets.all(gap),
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(10),
        color: surface,
        border: Border.all(color: line),
      ),
      child: Material(
        color: Colors.transparent,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          mainAxisSize: MainAxisSize.min,
          children: [
            Row(
              children: [
                Expanded(
                  child: Text(
                    title,
                    style: const TextStyle(
                      fontSize: 17,
                      fontWeight: FontWeight.bold,
                    ),
                  ),
                ),
                ?action,
              ],
            ),
            SizedBox(height: gap),
            ...children,
          ],
        ),
      ),
    );
  },
);
Widget pair(String key, String value, {Color color = ivory}) => Padding(
  padding: const EdgeInsets.symmetric(vertical: 6),
  child: Row(
    children: [
      Expanded(
        child: Text(key, style: const TextStyle(color: muted)),
      ),
      Flexible(
        child: Text(
          value,
          textAlign: TextAlign.end,
          style: mono.copyWith(color: color),
        ),
      ),
    ],
  ),
);
Widget split(Widget left, Widget right) => LayoutBuilder(
  builder: (context, c) => c.maxWidth < 800
      ? Column(children: [left, const SizedBox(height: 16), right])
      : Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Expanded(flex: 3, child: left),
            const SizedBox(width: 16),
            Expanded(flex: 2, child: right),
          ],
        ),
);
Widget empty(String text) => Padding(
  padding: const EdgeInsets.symmetric(vertical: 24),
  child: Text(text, style: const TextStyle(color: muted)),
);
Widget bar(double fraction, Color color) => ClipRRect(
  borderRadius: BorderRadius.circular(3),
  child: LinearProgressIndicator(
    value: fraction.clamp(0, 1),
    color: color,
    backgroundColor: line,
    minHeight: 5,
  ),
);

class Trace extends CustomPainter {
  Trace(List<double> points) : values = List.of(points);
  final List<double> values;
  Size? last;
  Path? path;
  @override
  void paint(Canvas canvas, Size size) {
    final p = Paint()
      ..color = line
      ..strokeWidth = 1;
    for (var i = 0; i <= 4; i++) {
      final y = size.height * i / 4;
      canvas.drawLine(Offset(0, y), Offset(size.width, y), p);
    }
    if (values.isEmpty) return;
    if (size != last) {
      last = size;
      path = Path();
      for (var i = 0; i < values.length; i++) {
        final x = i * size.width / math.max(1, values.length - 1),
            y = 4 + (size.height - 8) * (1 - values[i]);
        if (i == 0) {
          path!.moveTo(x, y);
        } else {
          path!.lineTo(x, y);
        }
      }
    }
    canvas.drawPath(
      path!,
      p
        ..color = brass
        ..style = PaintingStyle.stroke
        ..strokeWidth = 2,
    );
    canvas.drawCircle(
      Offset(
        values.length == 1 ? 0 : size.width,
        4 + (size.height - 8) * (1 - values.last),
      ),
      4,
      p..style = PaintingStyle.fill,
    );
  }

  @override
  bool shouldRepaint(Trace old) => !listEquals(values, old.values);
}

class Network extends CustomPainter {
  Network(this.names);
  final List<String> names;
  @override
  void paint(Canvas canvas, Size size) {
    final center = size.center(Offset.zero);
    final r = math.min(size.height, size.width) * .34;
    final points = [
      for (int i = 0; i < names.length; i++)
        center + Offset.fromDirection(i * 2 * math.pi / names.length, r),
    ];
    final p = Paint()
      ..color = muted
      ..strokeWidth = 1;
    for (final point in points) {
      canvas.drawLine(center, point, p);
    }
    canvas.drawCircle(center, 13, p..color = brass);
    for (var i = 0; i < names.length; i++) {
      canvas.drawCircle(points[i], 6, p..color = green);
      final label = TextPainter(
        text: TextSpan(text: short(names[i]), style: mono),
        textDirection: TextDirection.ltr,
      )..layout();
      label.paint(canvas, points[i] + Offset(-label.width / 2, 9));
    }
  }

  @override
  bool shouldRepaint(Network old) => !listEquals(names, old.names);
}
