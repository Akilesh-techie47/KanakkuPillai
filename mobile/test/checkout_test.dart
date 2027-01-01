import 'package:material_ui/material_ui.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:kanakkupillai_mobile/main.dart';
import 'package:kanakkupillai_mobile/shop_api.dart' as api;

class RetryShop implements api.ShopApi {
  final requests = <String>[];
  @override
  Future<Object?> call(String method, [api.Row args = const {}]) async {
    switch (method) {
      case 'state':
        return {
          'configured': true,
          'role': 'CASHIER',
          'username': 'synthetic',
          'shop': 'Synthetic Shop',
        };
      case 'products':
        return [
          {
            'id': 1,
            'sku': 'TEST',
            'name': 'Notebook',
            'category': 'Demo',
            'quantity': 3,
            'threshold': 0,
            'sell_paise': 1500,
          },
        ];
      case 'history':
        return [];
      case 'quoteSale':
        expect(args['payment_mode'], 'CASH');
        expect(args['discount_input'], 0);
        return {
          'quote_key': 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',
          'gross_paise': 1500,
          'discount_paise': 0,
          'net_price_paise': 1500,
          'taxable_paise': 1500,
          'tax_paise': 0,
          'total_paise': 1500,
          'items': [
            {'name': 'Notebook', 'qty': 1, 'total_paise': 1500},
          ],
        };
      case 'sell':
        expect(
          args['quote_key'],
          'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',
        );
        requests.add(args['request'] as String);
        expect(args['items'], [
          {'id': 1, 'qty': 1},
        ]);
        if (requests.length == 1)
          throw PlatformException(
            code: 'transient',
            message: 'Response uncertain.',
          );
        return {
          'id': 1,
          'created': 1,
          'total_paise': 1500,
          'items': [
            {'name': 'Notebook', 'qty': 1, 'unit_paise': 1500},
          ],
        };
      default:
        throw StateError('Unexpected call $method');
    }
  }
}

void main() {
  testWidgets(
    'same checkout request retained after failed response and navigation',
    (tester) async {
      final repo = RetryShop();
      await tester.pumpWidget(KanakkuPillaiMobile(api: repo));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('nav-Billing')));
      await tester.pumpAndSettle();
      await tester.tap(find.byTooltip('Add TEST'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Review sale'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Record cash sale'));
      await tester.pumpAndSettle();
      expect(repo.requests.length, 1);
      expect(find.textContaining('Response uncertain.'), findsOneWidget);
      expect(find.text('Retry same request'), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('nav-Receipts')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('nav-Billing')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Retry same request'));
      await tester.pumpAndSettle();
      expect(repo.requests.length, 2);
      expect(repo.requests[0], repo.requests[1]);
      expect(find.text('Receipt #1'), findsOneWidget);
      await tester.tap(find.text('Done'));
      await tester.pumpAndSettle();
      expect(find.text('Review sale'), findsOneWidget);
    },
  );
}
