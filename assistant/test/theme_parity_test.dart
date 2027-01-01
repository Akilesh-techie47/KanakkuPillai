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
      final icons = await File('${File(font).parent.path}${Platform.pathSeparator}materialicons-regular.otf').readAsBytes();
      await (FontLoader('MaterialIcons')..addFont(Future.value(ByteData.sublistView(icons)))).load();
    }
  });

  test('every canonical preset has a unique persisted palette', () {
    expect(themeCatalog.values.toSet(), AssistantPalette.values.toSet());
    final colors = <int>{};
    for (final palette in AssistantPalette.values) {
      expect(AssistantPalette.values.byName(palette.name), palette);
      final theme = buildYuvaTheme(Brightness.light, palette: palette);
      colors.add(theme.colorScheme.surface.toARGB32() ^ theme.colorScheme.primary.toARGB32());
    }
    expect(colors.length, AssistantPalette.values.length);
  });

  for (final palette in [AssistantPalette.traditionalWood, AssistantPalette.stonedWood]) {
    test('${palette.name} has readable surfaces and carved controls', () {
      final theme = buildYuvaTheme(Brightness.light, palette: palette);
      final scheme = theme.colorScheme;
      expect(contrast(scheme.onSurface, scheme.surface), greaterThanOrEqualTo(4.5));
      expect(contrast(scheme.onPrimary, scheme.primary), greaterThanOrEqualTo(4.5));
      expect(theme.cardTheme.shape, isA<CarvedBorder>());
      expect(theme.inputDecorationTheme.focusedBorder, isNotNull);
    });
  }

  testWidgets('wood and desktop counterparts select and persist across restarts', (tester) async {
    String? saved;
    final boundary = GlobalKey();
    Widget app() => RepaintBoundary(key: boundary, child: YuvaOwnerApp(
      loadPalette: () async => saved,
      savePalette: (value) async { saved = value; },
    ));
    await tester.pumpWidget(app());
    await tester.pumpAndSettle();
    final options = <String, AssistantPalette>{
      'Traditional Wood': AssistantPalette.traditionalWood,
      'Stoned Wood': AssistantPalette.stonedWood,
      'Light (Default)': AssistantPalette.desktopLight,
      'Dark (Default)': AssistantPalette.desktopDark,
      'Burgundy / Wine': AssistantPalette.burgundy,
      'Midnight / Graphite': AssistantPalette.midnight,
      'Slate / Indigo': AssistantPalette.slateIndigo,
      'Forest / Teal': AssistantPalette.forestTeal,
      'Assistant Classic Dark': AssistantPalette.assistantClassicDark,
    };
    for (final entry in options.entries) {
      await tester.tap(find.byTooltip('Appearance'));
      await tester.pumpAndSettle();
      await tester.ensureVisible(find.text(entry.key));
      await tester.tap(find.text(entry.key));
      await tester.pumpAndSettle();
      expect(saved, entry.value.name);
      if (isCarvedWoodPalette(entry.value)) {
        expect(find.byWidgetPredicate((w) => w is Image && w.image is AssetImage), findsOneWidget);
        final output = Platform.environment['KANAKKU_THEME_PREVIEW_DIR'];
        if (output != null) {
          await tester.runAsync(() async {
            final render = boundary.currentContext!.findRenderObject()! as RenderRepaintBoundary;
            final image = await render.toImage(pixelRatio: 1);
            final bytes = await image.toByteData(format: ui.ImageByteFormat.png);
            await File('$output/${entry.value.name}.png').writeAsBytes(bytes!.buffer.asUint8List());
            image.dispose();
          });
        }
      }
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox.shrink());
      await tester.pumpWidget(app());
      await tester.pumpAndSettle();
      expect(find.byWidgetPredicate((w) => w is Owner && w.palette == entry.value), findsOneWidget);
    }
  });
}
