import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:kanakkupillai_mobile/main.dart';
import 'package:kanakkupillai_mobile/shop_api.dart' as shop;

class MutableStockFake implements shop.ShopApi {
  final data = <shop.Row>[];
  final calls = <String>[];
  bool rejectAdjustment = false;
  @override
  Future<Object?> call(String method, [shop.Row args = const {}]) async {
    calls.add(method);
    switch (method) {
      case 'state':
        return {
          'configured': true,
          'role': 'ADMIN',
          'username': 'test',
          'shop': 'Synthetic',
        };
      case 'products':
        return [for (final row in data) Map.of(row)];
      case 'createProduct':
        data.add({'id': 1, ...args, 'valuation_enabled': 0});
        return 1;
      case 'adjustStock':
        if (rejectAdjustment) throw StateError('rejected');
        expect(args['expected_stock'], data.single['quantity']);
        data.single['quantity'] =
            (data.single['quantity'] as int) + (args['delta'] as int);
        return true;
      default:
        throw StateError('Unexpected $method');
    }
  }
}

Finder dialogField(int i) => find
    .descendant(of: find.byType(AlertDialog), matching: find.byType(TextField))
    .at(i);

void main() {
  testWidgets(
    'stock add and adjust refresh in place, failed write does not reload',
    (tester) async {
      tester.view.physicalSize = const Size(1080, 1920);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      final fake = MutableStockFake();
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: StockPage(api: fake, role: 'ADMIN'),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('No products found.'), findsOneWidget);
      await tester.tap(find.byTooltip('Add product'));
      await tester.pumpAndSettle();
      await tester.enterText(dialogField(0), 'SYNTH');
      await tester.enterText(dialogField(1), 'Synthetic product');
      await tester.enterText(dialogField(3), '10');
      await tester.enterText(dialogField(5), '118.00');
      await tester.tap(find.text('Save'));
      await tester.pumpAndSettle();
      expect(find.text('Synthetic product'), findsOneWidget);
      expect(fake.data.single['quantity'], 10);
      expect(find.textContaining('Stock: 10'), findsOneWidget);
      expect(fake.calls, ['products', 'createProduct', 'products']);
      await tester.tap(find.byTooltip('Adjust stock'));
      await tester.pumpAndSettle();
      await tester.enterText(dialogField(0), '2');
      await tester.enterText(dialogField(1), 'Synthetic count');
      await tester.tap(find.text('Save'));
      await tester.pumpAndSettle();
      expect(find.textContaining('Stock: 12'), findsOneWidget);
      expect(fake.calls, [
        'products',
        'createProduct',
        'products',
        'adjustStock',
        'products',
      ]);
      fake.rejectAdjustment = true;
      await tester.tap(find.byTooltip('Adjust stock'));
      await tester.pumpAndSettle();
      await tester.enterText(dialogField(0), '2');
      await tester.enterText(dialogField(1), 'Synthetic fail');
      await tester.tap(find.text('Save'));
      await tester.pumpAndSettle();
      expect(find.text('Operation failed. Please retry.'), findsOneWidget);
      expect(fake.calls.last, 'adjustStock');
      expect(fake.calls.where((x) => x == 'products').length, 3);
      await tester.tap(find.text('Cancel'));
      await tester.pumpAndSettle();
      expect(find.textContaining('Stock: 12'), findsOneWidget);
    },
  );
  testWidgets(
    'returning to stock reloads committed changes without clearing workspace',
    (tester) async {
      final fake = MutableStockFake();
      fake.data.add({
        'id': 1,
        'sku': 'X',
        'name': 'Synthetic',
        'category': 'General',
        'quantity': 3,
        'threshold': 1,
        'sell_paise': 100,
        'valuation_enabled': 0,
      });
      await tester.pumpWidget(KanakkuPillaiMobile(api: fake));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('nav-Stock')));
      await tester.pumpAndSettle();
      expect(find.textContaining('Stock: 3'), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('nav-Home')));
      await tester.pumpAndSettle();
      fake.data.single['quantity'] = 8;
      await tester.tap(find.byKey(const ValueKey('nav-Stock')));
      await tester.pumpAndSettle();
      expect(find.textContaining('Stock: 8'), findsOneWidget);
      expect(find.textContaining('Stock: 3'), findsNothing);
    },
  );
}
