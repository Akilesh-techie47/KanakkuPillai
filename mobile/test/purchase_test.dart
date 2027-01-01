import 'package:material_ui/material_ui.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:kanakkupillai_mobile/purchase_page.dart';
import 'package:kanakkupillai_mobile/shop_api.dart' as shop;

class FakePurchases implements shop.ShopApi {
  final requests = <shop.Row>[];
  @override
  Future<Object?> call(String method, [shop.Row args = const {}]) async {
    switch (method) {
      case 'suppliers':
        return [
          {'id': 1, 'code': 'SUP', 'name': 'Supplier', 'active': 1},
        ];
      case 'products':
        return [
          {'id': 2, 'sku': 'TST', 'name': 'Notebook', 'quantity': 4},
        ];
      case 'purchases':
        return [];
      case 'purchase':
        requests.add(Map.of(args));
        if (requests.length == 1)
          throw PlatformException(
            code: 'transient',
            message: 'Response uncertain.',
          );
        return {
          'id': 1,
          'supplier_name': 'Supplier',
          'invoice_ref': 'INV-1',
          'sku': 'TST',
          'product_name': 'Notebook',
          'quantity': 3,
          'free_qty': 1,
          'before_qty': 4,
          'after_qty': 8,
          'unit_paise': 109,
          'total_paise': 327,
          'debit_inventory_paise': 327,
          'credit_cash_paise': 327,
        };
      default:
        throw StateError('Unexpected method $method');
    }
  }
}

void main() {
  testWidgets(
    'cash purchase sends exact paid/free/cost, retries unchanged request, displays balanced receipt',
    (tester) async {
      final repo = FakePurchases();
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(body: PurchasePage(api: repo)),
        ),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.text('New purchase'));
      await tester.pumpAndSettle();
      final invoice = find.byKey(const ValueKey('Invoice reference'));
      final qty = find.byKey(const ValueKey('Paid quantity'));
      final free = find.byKey(const ValueKey('Free quantity'));
      final price = find.byKey(const ValueKey('Unit cost (₹)'));
      for (final f in [
        (invoice, 'INV-1'),
        (qty, '3'),
        (free, '1'),
        (price, '1.09'),
      ]) {
        await tester.ensureVisible(f.$1);
        await tester.enterText(f.$1, f.$2);
        await tester.pumpAndSettle();
      }
      await tester.tap(find.text('Record purchase'));
      await tester.pumpAndSettle();
      expect(repo.requests.length, 1);
      final first = repo.requests.first;
      expect(first['supplier_id'], 1);
      expect(first['product_id'], 2);
      expect(first['expected_stock'], 4);
      expect(first['quantity'], 3);
      expect(first['free_qty'], 1);
      expect(first['unit_paise'], 109);
      expect(first['payment_mode'], 'CASH');
      expect(first['tax_paise'], 0);
      expect(first['discount_paise'], 0);
      expect(find.textContaining('Response uncertain.'), findsOneWidget);
      await tester.tap(find.text('Retry same purchase'));
      await tester.pumpAndSettle();
      expect(repo.requests.length, 2);
      expect(repo.requests.last, first);
      expect(find.text('Purchase #1'), findsOneWidget);
      expect(find.textContaining('Inventory Dr'), findsOneWidget);
      expect(find.textContaining('3.27'), findsWidgets);
    },
  );
}
