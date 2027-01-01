import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:yuva_owner/pairing.dart';

void main() {
  String fixture(String url) => jsonEncode({
    'url': url,
    'cert': '-----BEGIN CERTIFICATE-----',
    'version': 1,
    'invitation': 'a' * 43,
  });

  test('Invitations are restricted to private HTTPS origins', () {
    for (final host in ['10.0.1.2', '192.168.137.1', '172.16.1.2']) {
      final url = 'https://$host:18766';
      expect(parseInvitation(fixture(url))['url'], url);
    }
    for (final url in [
      'http://192.168.137.1:18766',
      'https://127.0.0.1:18766',
      'https://172.32.0.1:18766',
      'https://8.8.8.8:18766',
      'https://example.com:18766',
      'https://user@192.168.137.1:18766',
      'https://192.168.137.1:18766/path',
      'https://192.168.137.1:18766?x=1',
    ]) {
      expect(() => parseInvitation(fixture(url)), throwsFormatException);
    }
  });
}
