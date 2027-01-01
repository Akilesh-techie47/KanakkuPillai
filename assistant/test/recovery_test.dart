import 'dart:async';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:yuva_owner/main.dart' as app;
import 'package:yuva_owner/owner_api.dart';

class _Client extends Fake implements HttpClient {
  _Client(this.status);
  final int status;
  @override
  Future<HttpClientRequest> openUrl(String method, Uri url) async =>
      _Request(status);
}

class _Headers extends Fake implements HttpHeaders {
  @override
  ContentType? contentType;
}

class _Request extends Fake implements HttpClientRequest {
  _Request(this.status);
  final int status;
  @override
  final _Headers headers = _Headers();
  @override
  void add(List<int> data) {}
  @override
  set followRedirects(bool value) {}
  @override
  set persistentConnection(bool value) {}
  @override
  Future<HttpClientResponse> close() async => _Response(status);
}

class _Response extends Fake implements HttpClientResponse {
  _Response(this.statusCode);
  @override
  final int statusCode;
  @override
  StreamSubscription<List<int>> listen(
    void Function(List<int>)? onData, {
    Function? onError,
    void Function()? onDone,
    bool? cancelOnError,
  }) => Stream<List<int>>.value([255]).listen(
    onData,
    onError: onError,
    onDone: onDone,
    cancelOnError: cancelOnError,
  );
}

void main() {
  testWidgets('Actual entry point opens signed out', (tester) async {
    app.main();
    await tester.pumpAndSettle();
    expect(find.text('Sign in'), findsOneWidget);
    expect(find.text('Stock'), findsNothing);
  });
  test('Session login without a body is rejected by the release allowlist', () async {
    await expectLater(
      requestOwner(_Client(401), 'https://example.invalid', '', 'POST', '/session'),
      throwsFormatException,
    );
  });
  for (final code in [401, 403, 503]) {
    test('Status $code precedes malformed error body', () async {
      await expectLater(
        requestOwner(
          _Client(code),
          'https://example.invalid',
          '',
          'POST',
          '/session',
          {'shop_id': 'sample', 'username': 'sample', 'password': 'sample'},
        ),
        throwsA(code == 503 ? isA<HttpException>() : isA<SessionRejected>()),
      );
    });
  }
  testWidgets(
    'Offline keeps data, rejection clears it and stops polling, login recovers',
    (tester) async {
      var reads = 0;
      await tester.pumpWidget(
        MaterialApp(
          home: app.Owner(
            transport: (method, path, data) async {
              if (method == 'POST') return {'access_token': 'synthetic'};
              reads++;
              if (reads == 2) throw const SocketException('offline');
              if (reads == 3) throw const SessionRejected();
              return {
                'payload': {
                  'products': [
                    {'name': reads == 1 ? 'Cable' : 'Case', 'quantity': 1},
                  ],
                  'sales': [],
                },
              };
            },
          ),
        ),
      );
      await tester.tap(find.text('Sign in'));
      await tester.pumpAndSettle();
      expect(find.text('Cable'), findsOneWidget);
      await tester.pump(const Duration(seconds: 15));
      await tester.pumpAndSettle();
      expect(find.textContaining('Refresh failed'), findsOneWidget);
      expect(find.text('Cable'), findsOneWidget);
      await tester.pump(const Duration(seconds: 15));
      await tester.pumpAndSettle();
      expect(find.text('Cable'), findsNothing);
      expect(find.textContaining('Sign in again'), findsOneWidget);
      await tester.pump(const Duration(seconds: 45));
      expect(reads, 3);
      await tester.tap(find.text('Sign in'));
      await tester.pumpAndSettle();
      expect(find.text('Case'), findsOneWidget);
      expect(find.text('Cable'), findsNothing);
      await tester.pumpWidget(const SizedBox());
    },
  );
}
