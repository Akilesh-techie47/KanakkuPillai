import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:yuva_owner/business_browser.dart';

void main() {
  testWidgets('service and order records open read-only line details', (tester) async {
    final calls = <String>[];
    await tester.pumpWidget(MaterialApp(home: BusinessRecords(domain: 'sales-orders',
      request: (method, path, [body]) async {
        calls.add(path);
        if (path.contains('/1/entries')) {
          return {'rows': [{'id': 2, 'product_name': 'Order item', 'remaining': 2}],
            'captured_at': 'fixture', 'next_before': null};
        }
        return {'rows': [{'id': 1, 'stage': 'Quotation'}],
          'captured_at': 'fixture', 'next_before': null};
      },
    )));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Quotation'));
    await tester.pumpAndSettle();
    expect(find.text('Order item'), findsOneWidget);
    expect(calls.last, contains('/business/sales-orders/1/entries'));
  });

  testWidgets('business navigation opens stock lots and flags mismatch', (tester) async {
    final calls = <String>[];
    await tester.pumpWidget(MaterialApp(home: BusinessBrowser(
      request: (method, path, [body]) async {
        calls.add(path);
        if (path.contains('/1/entries')) {
          return {'rows': [{'id': 2, 'label': 'Lot A', 'quantity': 2}],
            'captured_at': 'fixture', 'next_before': null};
        }
        return {'rows': [{'id': 1, 'name': 'Fixture product', 'quantity': 3,
          'tracking_mode': 'batch', 'lot_quantity': 2}],
          'scope': 'Product stock only', 'captured_at': 'fixture', 'next_before': null};
      },
    )));
    await tester.tap(find.text('Stock and lots'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Stock and lot totals disagree'), findsOneWidget);
    await tester.tap(find.text('Fixture product'));
    await tester.pumpAndSettle();
    expect(find.text('Lot A'), findsOneWidget);
    expect(calls.last, contains('/business/stock/1/entries'));
  });

  testWidgets('search and failed next page show stale warning', (tester) async {
    final calls = <String>[];
    await tester.pumpWidget(MaterialApp(home: BusinessRecords(domain: 'suppliers',
      request: (method, path, [body]) async {
        calls.add(path);
        if (path.contains('before=')) throw Exception('fixture offline');
        return {'rows': [{'id': 1, 'name': 'Supplier', 'dues_paise': 7000}],
          'captured_at': 'fixture', 'next_before': 1};
      },
    )));
    await tester.pumpAndSettle();
    expect(find.textContaining('₹70.00'), findsOneWidget);
    await tester.enterText(find.byType(TextField), 'Supplier');
    await tester.tap(find.text('Search / refresh'));
    await tester.pumpAndSettle();
    expect(calls.last, contains('q=Supplier'));
    await tester.tap(find.text('Load more'));
    await tester.pumpAndSettle();
    expect(find.textContaining('may be stale'), findsOneWidget);
  });
}
