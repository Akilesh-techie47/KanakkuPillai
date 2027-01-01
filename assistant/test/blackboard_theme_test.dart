import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:yuva_owner/main.dart';
import 'package:yuva_owner/theme.dart';

double _contrast(Color a, Color b) {
  final x = a.computeLuminance(), y = b.computeLuminance();
  return x > y ? (x + .05) / (y + .05) : (y + .05) / (x + .05);
}

void main() {
  test('blackboard has readable controls and chalk outlines', () {
    final theme = buildYuvaTheme(Brightness.light, palette: AssistantPalette.blackboardChalk);
    final colors = theme.colorScheme;
    expect(_contrast(colors.onSurface, colors.surface), greaterThanOrEqualTo(4.5));
    expect(_contrast(colors.onPrimary, colors.primary), greaterThanOrEqualTo(4.5));
    expect(theme.cardTheme.shape, isA<ChalkBorder>());
    expect(theme.inputDecorationTheme.focusedBorder, isA<ChalkInputBorder>());
    expect(themeCatalog['blackboard_chalk'], AssistantPalette.blackboardChalk);
  });

  testWidgets('blackboard selection persists and loads its local texture', (tester) async {
    String? saved;
    Widget app() => YuvaOwnerApp(loadPalette: () async => saved,
      savePalette: (value) async { saved = value; });
    await tester.pumpWidget(app());
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('Appearance'));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('Blackboard / Chalk'));
    await tester.tap(find.text('Blackboard / Chalk'));
    await tester.pumpAndSettle();
    expect(saved, 'blackboardChalk');
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.pumpWidget(app());
    await tester.pumpAndSettle();
    expect(find.byWidgetPredicate((w) => w is Image &&
      w.image is AssetImage && (w.image as AssetImage).assetName ==
      'assets/materials/chalkboard.png'), findsOneWidget);
  });
}
