import 'package:flutter_test/flutter_test.dart';
import 'package:yuva_owner/report_guard.dart';

void main() {
  const payload = {'products': [], 'sales': []};
  const report = {'payload': payload, 'grant_expires': 2000};
  test('Valid Windows grant permits a complete snapshot', () {
    expect(checkedPairedReport(report, null, 1999), report);
  });
  test('Reject missing, expired, and wrong-type grants', () {
    for (final invalid in [
      {'payload': payload},
      {'payload': payload, 'grant_expires': '2001'},
      {'payload': payload, 'grant_expires': 2000},
      {'payload': payload, 'grant_expires': 1999},
    ]) {
      expect(() => checkedPairedReport(invalid, null, 2000), throwsFormatException);
    }
  });
  test('Still validates the business payload', () {
    expect(() => checkedPairedReport({'grant_expires': 2001, 'payload': {}}, null, 2000), throwsFormatException);
  });
}
