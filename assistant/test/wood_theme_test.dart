import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:yuva_owner/main.dart';
import 'package:yuva_owner/theme.dart';

double contrast(Color a, Color b) {
  final x = a.computeLuminance(), y = b.computeLuminance();
  return x > y ? (x + .05) / (y + .05) : (y + .05) / (x + .05);
}

void main() {
  setUpAll(() async {
    final font = Platform.environment['KANAKKU_PREVIEW_FONT'];
    if (font != null) {
      final bytes = await File(font).readAsBytes();
      await (FontLoader('Roboto')..addFont(Future.value(ByteData.sublistView(bytes)))).load();
      await (FontLoader('Ahem')..addFont(Future.value(ByteData.sublistView(bytes)))).load();
    }
  });
  for (final palette in [AssistantPalette.ezhuththaani, AssistantPalette.chalkwood]) {
    test('wood palette ${palette.name} has readable solid surfaces', () {
      final theme = buildYuvaTheme(Brightness.light, palette: palette);
      final colors = theme.colorScheme;
      expect(contrast(colors.onSurface, colors.surface), greaterThanOrEqualTo(4.5));
      expect(contrast(colors.onPrimary, colors.primary), greaterThanOrEqualTo(4.5));
      expect(theme.cardTheme.shape, isA<PencilBorder>());
      expect(theme.inputDecorationTheme.focusedBorder, isNotNull);
      expect(AssistantPalette.values.byName(palette.name), palette);
    });
  }

  testWidgets('wood themes can be selected and painted', (tester) async {
    final boundary = GlobalKey();
    await tester.pumpWidget(RepaintBoundary(key: boundary, child: const YuvaOwnerApp()));
    await tester.pumpAndSettle();
    for (final label in ['Ezhuththaani / Palm', 'Chalkwood / Walnut']) {
      await tester.tap(find.byTooltip('Appearance'));
      await tester.pumpAndSettle();
      await tester.ensureVisible(find.text(label));
      await tester.tap(find.text(label));
      await tester.pumpAndSettle();
      expect(find.byWidgetPredicate((w) => w is CustomPaint && w.painter is WoodGrainPainter),
          findsOneWidget);
      expect(tester.takeException(), isNull);
      final output = Platform.environment['KANAKKU_THEME_PREVIEW_DIR'];
      if (output != null) {
        await tester.runAsync(() async {
          final render = boundary.currentContext!.findRenderObject()! as RenderRepaintBoundary;
          final image = await render.toImage(pixelRatio: 1);
          final bytes = await image.toByteData(format: ui.ImageByteFormat.png);
          await File('$output/${label.startsWith('Ezhuththaani') ? 'ezhuththaani' : 'chalkwood'}.png')
              .writeAsBytes(bytes!.buffer.asUint8List());
          image.dispose();
        });
      }
    }
    await tester.tap(find.byTooltip('Appearance'));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('Classic'));
    await tester.tap(find.text('Classic'));
    await tester.pumpAndSettle();
    expect(find.byWidgetPredicate((w) => w is CustomPaint && w.painter is WoodGrainPainter),
        findsNothing);
  });
}

