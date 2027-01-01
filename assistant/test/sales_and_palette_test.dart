import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:yuva_owner/sales_csv.dart';
import 'package:yuva_owner/theme.dart';

void main() {
  test('daily sales round trip includes refunds', () {
    final rows = [
      {'day': '2026-01-02', 'documents': 2, 'revenue': -10.5, 'profit': -2},
    ];
    final imported = importSalesCsv(exportSalesCsv(rows));
    expect(imported.single['day'], '2026-01-02');
    expect(imported.single['revenue'], -10.5);
    expect(imported.single['profit'], -2);
  });

  test('reject malformed, duplicate and formula cells', () {
    const header = 'day,documents,revenue,profit\n';
    for (final row in [
      '2026-02-30,1,2,3',
      '2026-01-01,1,=1+2,3',
      '2026-01-01,-1,2,3',
      '2026-01-01,1,2,3\n2026-01-01,1,2,3',
      '2026-01-01,1,NaN,3',
    ]) {
      expect(() => importSalesCsv(header + row), throwsFormatException);
    }
  });

  test('paper has pencil outlines and ink has black surfaces', () {
    final paper = buildYuvaTheme(Brightness.light, palette: AssistantPalette.paper);
    final ink = buildYuvaTheme(Brightness.light, palette: AssistantPalette.ink);
    expect(paper.cardTheme.shape, isA<PencilBorder>());
    expect(ink.colorScheme.surface, const Color(0xFF000000));
    expect(ink.colorScheme.onSurface, const Color(0xFFFFFFFF));
  });
}
