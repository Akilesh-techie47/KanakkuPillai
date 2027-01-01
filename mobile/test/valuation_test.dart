import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:kanakkupillai_mobile/valuation_page.dart';
import 'package:kanakkupillai_mobile/shop_api.dart' as shop;

class ValuationFake implements shop.ShopApi {
  bool opened = false;
  shop.Row? opening;
  @override
  Future<Object?> call(String method, [shop.Row args = const {}]) async {
    if (method == 'valuationReport')
      return {
        'valued_products': opened ? 1 : 0,
        'unvalued_products': opened ? 0 : 1,
        'valued_units': opened ? 3 : 0,
        'unvalued_units': opened ? 0 : 3,
        'valued_inventory_paise': opened ? 300 : 0,
        'opening_value_paise': opened ? 300 : 0,
        'linked_purchase_paise': 0,
        'known_cogs_paise': 0,
        'known_return_cost_paise': 0,
        'known_net_cogs_paise': 0,
        'valuation_adjustment_paise': 0,
        'unvalued_sale_lines': 1,
        'unvalued_purchases': 1,
        'items': [
          {
            'id': 1,
            'sku': 'SKU',
            'name': 'Notebook',
            'quantity': 3,
            'valuation_status': opened ? 'VALUED' : 'UNVALUED',
            if (opened) 'value_paise': 300,
          },
        ],
      };
    if (method == 'openValuation') {
      opening = Map.of(args);
      opened = true;
      return 300;
    }
    throw StateError('Unexpected method $method');
  }
}

void main() {
  testWidgets(
    'reviewed explicit opening value changes eligible report, no fake historic value',
    (tester) async {
      final repo = ValuationFake();
      await tester.pumpWidget(MaterialApp(home: ValuationPage(api: repo)));
      await tester.pumpAndSettle();
      expect(find.text('Verified valued stock'), findsOneWidget);
      await tester.scrollUntilVisible(find.text('Open value'), 200);
      await tester.tap(find.text('Open value'));
      await tester.pumpAndSettle();
      await tester.enterText(
        find.byKey(const Key('opening-unit-cost')),
        '1.00',
      );
      await tester.enterText(
        find.byKey(const Key('opening-reason')),
        'Reviewed opening stock',
      );
      await tester.tap(find.text('Review opening value'));
      await tester.pumpAndSettle();
      expect(find.textContaining('3.00'), findsWidgets);
      expect(repo.opening, isNull);
      await tester.tap(find.text('Confirm opening'));
      await tester.pumpAndSettle();
      expect(repo.opening, {
        'id': 1,
        'expected_stock': 3,
        'unit_cost_paise': 100,
        'reason': 'Reviewed opening stock',
      });
      expect(find.textContaining('1 valued products'), findsOneWidget);
    },
  );
}
