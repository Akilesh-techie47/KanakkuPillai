import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:yuva_owner/reversal_preview.dart';

void main() {
  testWidgets('preview binds selected lines and keeps commit disabled', (tester) async {
    Map? submitted;
    await tester.pumpWidget(MaterialApp(home: ReversalPreview(
      billId: 7, lines: [{'id': 12, 'product_name': 'Fixture', 'quantity': 2}],
      request: (method, path, [body]) async {
        expect(method, 'POST');
        expect(path, '/reversals/7/preview');
        submitted = body;
        return {'can_commit': false, 'amount_paise': 11767, 'reason': 'Damaged',
          'lines': [{'name': 'Fixture', 'quantity': 1}]};
      },
    )));
    await tester.tap(find.byIcon(Icons.add));
    await tester.enterText(find.byType(TextField).first, 'Damaged');
    await tester.enterText(find.byType(TextField).last, 'fixture-password');
    await tester.ensureVisible(find.text('Request preview'));
    await tester.tap(find.text('Request preview'));
    await tester.pumpAndSettle();
    expect(submitted!['lines'], [{'line_id': 12, 'quantity': 1}]);
    expect(find.textContaining('₹117.67'), findsOneWidget);
    expect(tester.widget<OutlinedButton>(find.widgetWithText(OutlinedButton, 'Commit unavailable'))
        .onPressed, isNull);
    await tester.enterText(find.byType(TextField).first, 'Changed');
    await tester.pumpAndSettle();
    expect(find.text('Commit unavailable'), findsNothing);
  });

  testWidgets('failed preview shows refusal and never enables commit', (tester) async {
    await tester.pumpWidget(MaterialApp(home: ReversalPreview(
      billId: 7, lines: const [],
      request: (method, path, [body]) async => throw Exception('offline'),
    )));
    await tester.tap(find.text('Cancel invoice'));
    await tester.enterText(find.byType(TextField).first, 'Mistake');
    await tester.enterText(find.byType(TextField).last, 'fixture-password');
    await tester.ensureVisible(find.text('Request preview'));
    await tester.tap(find.text('Request preview'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Preview refused'), findsOneWidget);
    expect(find.text('Commit unavailable'), findsNothing);
  });
}
