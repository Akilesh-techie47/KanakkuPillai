import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:yuva_owner/invoice_history.dart';

void main() {
  testWidgets('search, pagination, detail and export use confirmed snapshots', (tester) async {
    final calls = <String>[];
    final exports = <String>[];
    await tester.pumpWidget(MaterialApp(home: InvoiceHistory(
      request: (method, path, [body]) async {
        calls.add(path);
        if (path.startsWith('/invoices?')) {
          return path.contains('before=2')
              ? {'invoices': [{'bill_id': 1, 'bill_no': 'INV-1'}], 'next_before': null}
              : {'invoices': [{'bill_id': 2, 'bill_no': 'INV-2'}], 'next_before': 2};
        }
        if (path.endsWith('/receipt')) return {'version': 'v1', 'text': 'Full receipt'};
        return {
          'invoice': {'bill_id': 2, 'bill_no': 'INV-2', 'total_amount': 99},
          'items': [{'product_name': 'Fixture item', 'quantity': 1}],
          'related': [], 'version': 'v1',
        };
      },
      export: (id, text, share) async => exports.add('$id:$text:$share'),
    )));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Load more'));
    await tester.pumpAndSettle();
    expect(find.text('INV-1'), findsOneWidget);
    await tester.enterText(find.byType(TextField), 'INV-2');
    await tester.tap(find.text('Search / refresh'));
    await tester.pumpAndSettle();
    expect(calls.last, contains('q=INV-2'));
    await tester.tap(find.descendant(of: find.byType(ListTile), matching: find.text('INV-2')));
    await tester.pumpAndSettle();
    expect(find.text('Fixture item'), findsOneWidget);
    await tester.ensureVisible(find.text('Save invoice text'));
    await tester.tap(find.text('Save invoice text'));
    await tester.pumpAndSettle();
    expect(exports, ['2:Full receipt:false']);
  });

  testWidgets('changed invoice cannot be exported as the viewed snapshot', (tester) async {
    var exported = false;
    await tester.pumpWidget(MaterialApp(home: InvoiceHistory(
      request: (method, path, [body]) async {
        if (path.startsWith('/invoices?')) {
          return {'invoices': [{'bill_id': 1, 'bill_no': 'INV-1'}], 'next_before': null};
        }
        if (path.endsWith('/receipt')) return {'version': 'v2', 'text': 'Changed'};
        return {'invoice': {'bill_id': 1}, 'items': [], 'related': [], 'version': 'v1'};
      },
      export: (id, text, share) async { exported = true; },
    )));
    await tester.pumpAndSettle();
    await tester.tap(find.text('INV-1'));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('Share invoice'));
    await tester.tap(find.text('Share invoice'));
    await tester.pumpAndSettle();
    expect(exported, isFalse);
    expect(find.textContaining('Invoice changed'), findsOneWidget);
  });
}
