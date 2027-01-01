import 'package:material_ui/material_ui.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:kanakkupillai_mobile/shop_api.dart' as shop;
import 'package:kanakkupillai_mobile/sale_ui.dart';

class ReturnFake implements shop.ShopApi {
  final calls = <shop.Row>[];
  shop.Row quote = {
    'original_sale': 10,
    'product_id': 1,
    'qty': 1,
    'previous_qty': 0,
    'before_qty': 1,
    'after_qty': 2,
    'sku': 'SKU',
    'name': 'Notebook',
    'tax_mode': 'INCLUSIVE',
    'tax_rate_bp': 1800,
    'gross_paise': 5900,
    'discount_paise': 590,
    'net_price_paise': 5310,
    'taxable_paise': 4500,
    'tax_paise': 810,
    'total_paise': 5310,
    'quote_key':
        'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb',
  };
  @override
  Future<Object?> call(String method, [shop.Row args = const {}]) async {
    if (method == 'previewReturn') {
      expect(args, {'sale_id': 10, 'product_id': 1, 'qty': 1});
      return quote;
    }
    if (method == 'returnSale') {
      calls.add(Map.of(args));
      if (calls.length == 1)
        throw PlatformException(
          code: 'uncertain',
          message: 'Response uncertain.',
        );
      return {...quote, 'id': 3, 'reason': 'synthetic return'};
    }
    throw StateError('Unexpected method $method');
  }
}

void main() {
  testWidgets(
    'reviewed single-line cash refund retry retains exact request and quote',
    (tester) async {
      final repo = ReturnFake();
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: Builder(
              builder: (context) => FilledButton(
                onPressed: () => returnLineDialog(context, repo, {
                  'id': 10,
                  'items': [
                    {'product': 1, 'sku': 'SKU', 'qty': 3},
                  ],
                }),
                child: const Text('Open return'),
              ),
            ),
          ),
        ),
      );
      await tester.tap(find.text('Open return'));
      await tester.pumpAndSettle();
      await tester.enterText(
        find.widgetWithText(TextField, 'Reason'),
        'synthetic return',
      );
      await tester.tap(find.text('Preview refund'));
      await tester.pumpAndSettle();
      expect(find.textContaining('53.10'), findsWidgets);
      await tester.tap(find.text('Record reviewed refund'));
      await tester.pumpAndSettle();
      expect(repo.calls.length, 1);
      expect(find.textContaining('Response uncertain.'), findsOneWidget);
      await tester.tap(find.text('Retry same return'));
      await tester.pumpAndSettle();
      expect(repo.calls.length, 2);
      expect(repo.calls[0], repo.calls[1]);
      expect(find.text('Return #3'), findsOneWidget);
    },
  );
}
