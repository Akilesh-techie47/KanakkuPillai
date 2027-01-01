import 'dart:convert';
import 'dart:io';

import 'owner_api.dart';

Map parseInvitation(String data) {
  if (data.length > 8192) throw const FormatException();
  final profile = jsonDecode(data) as Map;
  final uri = Uri.parse(profile['url'] as String);
  final addr = InternetAddress.tryParse(uri.host);
  if (addr == null ||
      addr.type != InternetAddressType.IPv4 ||
      profile['version'] != 1 ||
      uri.scheme != 'https' ||
      uri.userInfo.isNotEmpty ||
      uri.hasQuery ||
      uri.hasFragment ||
      uri.path.isNotEmpty ||
      !uri.hasPort ||
      uri.port < 1 ||
      uri.port > 65535 ||
      profile['url'] != 'https://${addr.address}:${uri.port}' ||
      !(profile['cert'] as String).startsWith('-----BEGIN CERTIFICATE-----') ||
      !RegExp(r'^[A-Za-z0-9_-]{43}$')
          .hasMatch(profile['invitation'] as String)) {
    throw const FormatException();
  }
  final ip = addr.rawAddress;
  if (!(ip[0] == 10 ||
      (ip[0] == 192 && ip[1] == 168) ||
      (ip[0] == 172 && ip[1] >= 16 && ip[1] <= 31))) {
    throw const FormatException();
  }
  return profile;
}

HttpClient pairedClient(Map profile) {
  final trust = SecurityContext(withTrustedRoots: false)
    ..setTrustedCertificatesBytes(utf8.encode(profile['cert']));
  return HttpClient(context: trust)
    ..connectionTimeout = const Duration(seconds: 6)
    ..findProxy = (_) => 'DIRECT';
}

Future<Map> redeemInvitation(Map invitation) async {
  final client = pairedClient(invitation);
  try {
    final result = await requestOwner(
      client,
      invitation['url'],
      invitation['invitation'],
      'POST',
      '/pair',
    );
    if (!RegExp(r'^[A-Za-z0-9_-]{43}$').hasMatch(result['token'] as String)) {
      throw const FormatException();
    }
    return {
      'url': invitation['url'],
      'cert': invitation['cert'],
      'token': result['token'],
    };
  } finally {
    client.close(force: true);
  }
}
