import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:yuva_owner/owner_api.dart';

class _Headers extends Fake implements HttpHeaders {
  final values = <String, Object>{};
  @override
  ContentType? contentType;
  @override
  void set(String name, Object value, {bool preserveHeaderCase = false}) {
    values[name] = value;
  }
}

class _Request extends Fake implements HttpClientRequest {
  _Request(this.status, this.body);
  final int status;
  final String body;
  @override
  final _Headers headers = _Headers();
  @override
  bool followRedirects = true;
  @override
  bool persistentConnection = true;
  final bytes = <int>[];
  @override
  void add(List<int> data) => bytes.addAll(data);
  @override
  Future<HttpClientResponse> close() async => _Response(status, body);
}

class _Response extends Fake implements HttpClientResponse {
  _Response(this.statusCode, this.body);
  @override
  final int statusCode;
  final String body;
  @override
  StreamSubscription<List<int>> listen(void Function(List<int>)? onData,
      {Function? onError, void Function()? onDone, bool? cancelOnError}) =>
      Stream<List<int>>.value(utf8.encode(body)).listen(onData,
          onError: onError, onDone: onDone, cancelOnError: cancelOnError);
}

class _Client extends Fake implements HttpClient {
  _Client(this.request);
  final _Request request;
  Uri? url;
  String? method;
  @override
  Future<HttpClientRequest> openUrl(String method, Uri url) async {
    this.method = method;
    this.url = url;
    return request;
  }
}

void main() {
  test('owner request sends explicit bearer and JSON without redirects', () async {
    final request = _Request(200, '{"ok":true}');
    final client = _Client(request);
    final result = await requestOwner(client, 'https://192.168.1.4:18768',
        'fixture-token', 'POST', '/session', {'username': 'fixture'});
    expect(result, {'ok': true});
    expect(client.url.toString(), 'https://192.168.1.4:18768/session');
    expect(client.method, 'POST');
    expect(request.followRedirects, isFalse);
    expect(request.persistentConnection, isFalse);
    expect(request.headers.values['Authorization'], 'Bearer fixture-token');
    expect(request.headers.contentType, ContentType.json);
    expect(jsonDecode(utf8.decode(request.bytes)), {'username': 'fixture'});
  });

  test('invalid origins never open a transport', () async {
    final client = _Client(_Request(200, '{}'));
    for (final origin in ['http://192.168.1.4:18768', 'https://user@example.com']) {
      await expectLater(requestOwner(client, origin, '', 'GET', '/snapshot'),
          throwsFormatException);
    }
    expect(client.url, isNull);
  });

  test('redirect and malformed success are not accepted', () async {
    await expectLater(requestOwner(_Client(_Request(302, '{}')),
        'https://example.invalid', '', 'GET', '/snapshot'), throwsA(isA<HttpException>()));
    await expectLater(requestOwner(_Client(_Request(200, 'not json')),
        'https://example.invalid', '', 'GET', '/snapshot'), throwsFormatException);
  });
}
