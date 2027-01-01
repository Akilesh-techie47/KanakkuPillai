import 'dart:async';
import 'dart:convert';
import 'dart:io';

class SessionRejected implements Exception {
  const SessionRejected();
}

Future<Map> requestOwner(
  HttpClient client,
  String server,
  String token,
  String method,
  String path, [
  Map? data,
]) async {
  if (!earlyAccessRequestAllowed(method, path, data)) {
    throw const FormatException('Action unavailable in early access');
  }
  final base = Uri.parse(server.trim());
  if (base.scheme != 'https' || base.host.isEmpty || base.userInfo.isNotEmpty) {
    throw const FormatException();
  }
  final req = await client.openUrl(method, base.resolve(path));
  req.followRedirects = false;
  // A shop server may close idle sockets between foreground polls.
  req.persistentConnection = false;
  if (token.isNotEmpty) req.headers.set('Authorization', 'Bearer $token');
  if (data != null) {
    req.headers.contentType = ContentType.json;
    req.add(utf8.encode(jsonEncode(data)));
  }
  final res = await req.close().timeout(const Duration(seconds: 15));
  // A rejected session must never become an offline fallback because an
  // error page was truncated, malformed or slow. No error body is needed.
  if (res.statusCode != 200) {
    final subscription = res.listen(null, onError: (Object _) {});
    unawaited(subscription.cancel().catchError((Object _) {}));
    if (res.statusCode == 401 || res.statusCode == 403) {
      throw const SessionRejected();
    }
    throw const HttpException('Request failed');
  }
  final body = await utf8.decoder
      .bind(res)
      .join()
      .timeout(const Duration(seconds: 15));
  return jsonDecode(body) as Map;
}

// Exact, immutable release scope. No network transport for terminal or billing writes.
bool earlyAccessRequestAllowed(String method, String raw, Map? data) {
  final uri = Uri.tryParse(raw);
  if (uri == null || uri.hasAuthority || uri.hasScheme || uri.hasFragment ||
      !raw.startsWith('/') || raw.startsWith('//') || raw.contains('\\') ||
      raw.contains('%') && raw.split('?').first.contains('%')) {
    return false;
  }
  final path = uri.path;
  if (method == 'GET' && data == null) {
    if (const {'/snapshot', '/owner-command/v1/overview', '/owner-command/v1/management',
      '/owner-command/v1/invoices'}.contains(path)) {
      return true;
    }
    if (RegExp(r'^/owner-command/v1/invoices/[0-9]+(/receipt)?$').hasMatch(path)) return true;
    return RegExp(r'^/owner-command/v1/business/(purchases|suppliers|customers|stock|expenses|income|bank|closings|services|recharge|xerox|damage|sales-orders|purchase-orders|purchase-tax)(/[0-9]+/entries)?$').hasMatch(path);
  }
  if (uri.hasQuery) return false;
  if (method == 'POST' && path == '/pair' && data == null) return true;
  if (const {'/session','/owner-command/v1/session'}.contains(path)) {
    return method == 'POST' && data != null || method == 'DELETE' && data == null;
  }
  return method == 'POST' && path == '/owner-command/v1/management/change' &&
      data != null && const {'revoke','revoke_counter'}.contains(data['action']) &&
      data.keys.toSet().difference({'action','target','password','expected_version'}).isEmpty &&
      data['target'] is String && data['password'] is String && data['expected_version'] is int;
}
