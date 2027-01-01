import 'package:flutter_test/flutter_test.dart';
import 'package:kanakkupillai_mobile/shop_api.dart';

void main() {
  test('parse rupees exactly into integer paise', () {
    expect(paise('12.34'), 1234);
    expect(paise('2.3'), 230);
    expect(paise('0'), 0);
    expect(money(1234), '₹12.34');
  });
  test('reject decimal overprecision and non-price input', () {
    for (final bad in ['-1', '1.234', 'abc', '1e3', '10000000.01']) {
      expect(() => paise(bad), throwsFormatException);
    }
  });
  test('whole quantity and signed stock change', () {
    expect(whole('12', label: 'Quantity'), 12);
    expect(whole('-5', label: 'Adjustment', min: -10), -5);
    expect(() => whole('1.1', label: 'Quantity'), throwsFormatException);
    expect(() => whole('-1', label: 'Quantity'), throwsFormatException);
  });
}
