import 'dart:convert';
import 'dart:io';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import 'owner_api.dart';
import 'pairing.dart';
import 'device_management.dart';
import 'invoice_history.dart';
import 'business_browser.dart';

/// A separately provisioned public server profile. It contains no password.
Map parseCommandProfile(String raw) {
  if (raw.length > 8192) throw const FormatException();
  final p = jsonDecode(raw) as Map;
  final uri = Uri.parse(p['url'] as String);
  final ip = InternetAddress.tryParse(uri.host);
  if (p['version'] != 1 || p['purpose'] != 'owner-command' ||
      ip == null || ip.type != InternetAddressType.IPv4 ||
      uri.scheme != 'https' || uri.userInfo.isNotEmpty || uri.hasQuery ||
      uri.hasFragment || uri.path.isNotEmpty || !uri.hasPort ||
      uri.port < 1 || uri.port > 65535 ||
      p['url'] != 'https://${ip.address}:${uri.port}' ||
      !(p['cert'] as String).startsWith('-----BEGIN CERTIFICATE-----') ||
      !RegExp(r'^[A-Za-z0-9_-]{1,80}$').hasMatch(p['device_id'] as String)) {
    throw const FormatException();
  }
  final a = ip.rawAddress;
  if (!(a[0] == 10 || (a[0] == 192 && a[1] == 168) ||
      (a[0] == 172 && a[1] >= 16 && a[1] <= 31))) {
    throw const FormatException();
  }
  return p;
}

typedef CommandRequest = Future<Map> Function(String method, String path,
    String token, Map? body);

class CommandCenter extends StatefulWidget {
  const CommandCenter({super.key, this.request, this.profileLoader});
  final CommandRequest? request;
  final Future<String?> Function()? profileLoader;

  @override
  State<CommandCenter> createState() => _CommandCenterState();
}

class _CommandCenterState extends State<CommandCenter> {
  final user = TextEditingController();
  final password = TextEditingController();
  final deviceToken = TextEditingController();
  Map? profile;
  Map? overview;
  HttpClient? client;
  String token = '';
  String message = '';
  bool busy = false;
  bool rememberDevice = false;
  static const vault = MethodChannel('kanakkupillai/command-vault');

  Future<void> forgetDevice() async {
    if (mounted) deviceToken.clear();
    rememberDevice = false;
    if (Platform.isAndroid) await vault.invokeMethod<void>('clear');
  }

  bool matchesProfile(Map saved, Map current) =>
      saved['url'] == current['url'] && saved['cert'] == current['cert'] &&
      saved['device_id'] == current['device_id'] && saved['version'] == current['version'] &&
      saved['purpose'] == current['purpose'];

  @override
  void initState() {
    super.initState();
    if (Platform.isAndroid && widget.request == null) restoreDevice();
  }

  Future<void> restoreDevice() async {
    busy = true;
    try {
      final raw = await vault.invokeMethod<String>('load');
      if (raw == null || !mounted) return;
      final record = jsonDecode(raw) as Map;
      final p = parseCommandProfile(jsonEncode(record['profile']));
      final credential = record['device_token'] as String;
      final next = pairedClient(p);
      if (!mounted) { next.close(force: true); return; }
      client?.close(force: true);
      client = next;
      deviceToken.text = credential;
      rememberDevice = true;
      profile = p;
    } catch (_) {
      if (mounted) message = 'Saved owner device unavailable. Forget it and enroll again.';
    } finally {
      busy = false;
      if (mounted) setState(() {});
    }
  }

  Future<Map> call(String method, String path, [Map? body]) async {
    if (widget.request != null) return widget.request!(method, path, token, body);
    return requestOwner(client!, profile!['url'], token, method,
        '/owner-command/v1$path', body);
  }

  Future<void> choose() async {
    setState(() { busy = true; message = ''; });
    try {
      final raw = widget.profileLoader != null
          ? await widget.profileLoader!()
          : await const MethodChannel('yuva/pair').invokeMethod<String>('choose');
      if (raw == null || !mounted) return;
      // Never submit credentials entered for one server to another.
      password.clear();
      deviceToken.clear();
      user.clear();
      final p = parseCommandProfile(raw);
      final next = widget.request == null ? pairedClient(p) : null;
      client?.close(force: true);
      client = next;
      setState(() => profile = p);
      deviceToken.clear();
      rememberDevice = false;
      if (Platform.isAndroid && widget.request == null) {
        final stored = await vault.invokeMethod<String>('load');
        if (!mounted) return;
        if (stored != null) {
          final record = jsonDecode(stored) as Map;
          if (record['profile'] is Map && matchesProfile(record['profile'] as Map, p) &&
              record['device_token'] is String) {
            deviceToken.text = record['device_token'] as String;
            rememberDevice = true;
          } else {
            await forgetDevice();
          }
        }
      }
    } catch (_) {
      if (mounted) setState(() => message = 'Invalid owner server profile.');
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> signIn() async {
    if (profile == null || busy) return;
    setState(() { busy = true; message = ''; });
    try {
      final result = await call('POST', '/session', {
        'username': user.text.trim(), 'password': password.text,
        'device_id': profile!['device_id'],
        'device_token': deviceToken.text.trim(),
      });
      if (!mounted) return;
      final issued = result['access_token'];
      if (issued is! String || issued.trim().isEmpty) throw const FormatException();
      token = issued;
      if (rememberDevice && Platform.isAndroid && widget.request == null) {
        try {
          await vault.invokeMethod<void>('save', jsonEncode({
            'profile': profile, 'device_token': deviceToken.text.trim(),
          }));
        } catch (_) {
          if (mounted) setState(() => message = 'Device credential could not be saved.');
        }
      }
      if (!mounted) return;
      password.clear();
      deviceToken.clear();
      await refresh();
    } on SessionRejected {
      try { await forgetDevice(); } catch (_) {}
      if (mounted) setState(() => message = 'Owner authorization rejected. Check your account and device.');
    } on HandshakeException {
      try { await forgetDevice(); } catch (_) {}
      if (mounted) setState(() => message = 'Server trust changed. Verify the Windows profile again.');
    } catch (_) {
      if (mounted) setState(() => message = 'Owner sign-in failed. Check the server and account.');
    } finally {
      if (mounted) password.clear();
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> refresh() async {
    try {
      final data = await call('GET', '/overview');
      if (data['sessions'] is! List || data['checks'] is! List ||
          data['registered_counters'] is! List || data['captured_at'] is! String) {
        throw const FormatException();
      }
      if (mounted) setState(() { overview = data; message = ''; });
    } catch (e) {
      if (e is SessionRejected || e is HandshakeException) {
        token = '';
        overview = null;
        try { await forgetDevice(); } catch (_) {}
      }
      if (mounted) {
        setState(() => message = token.isEmpty
            ? 'Owner access ended. Verify the Windows account and device before signing in again.'
            : 'Connection unavailable. Any displayed snapshot may be stale.');
      }
    }
  }

  Future<void> signOut() async {
    if (busy || token.isEmpty) return;
    // Start DELETE with the existing bearer, then hide data before awaiting I/O.
    final pending = call('DELETE', '/session');
    setState(() { token = ''; overview = null; busy = true; message = ''; });
    try {
      await pending;
    } catch (_) {
      if (mounted) setState(() => message = 'Signed out here. Server sign-out was not confirmed.');
    }
    if (!mounted) return;
    setState(() => busy = false);
    // Restore only the opted-in device credential, never the owner session.
    if (mounted && rememberDevice && Platform.isAndroid && widget.request == null) {
      await restoreDevice();
    }
  }

  @override
  void dispose() {
    user.dispose();
    password.dispose();
    deviceToken.dispose();
    client?.close(force: true);
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final sessions = overview?['sessions'] as List? ?? const [];
    final counters = overview?['registered_counters'] as List? ?? const [];
    final checks = overview?['checks'] as List? ?? const [];
    return Scaffold(
      appBar: AppBar(title: const Text('Owner Command Center')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Text('Business control', style: Theme.of(context).textTheme.headlineSmall),
          const Text('Authenticated service and instrumented desktop observations'),
          const SizedBox(height: 16),
          if (message.isNotEmpty) Text(message, semanticsLabel: message),
          if (token.isEmpty) ...[
            OutlinedButton(onPressed: busy ? null : choose,
                child: const Text('Open owner server profile')),
            if (profile != null) ...[
              Text('Trusted server: ${profile!['url']}'),
              const Text('Early access: view sample business records and revoke access. Billing is unavailable.'),
              TextField(controller: user, enabled: !busy, decoration: const InputDecoration(labelText: 'Owner username')),
              TextField(controller: password, enabled: !busy, obscureText: true,
                  autocorrect: false, decoration: const InputDecoration(labelText: 'Password')),
              TextField(controller: deviceToken, enabled: !busy, obscureText: true, autocorrect: false,
                  decoration: const InputDecoration(labelText: 'Device authorization token')),
              if (Platform.isAndroid)
                CheckboxListTile(
                  title: const Text('Remember trusted owner device'),
                  subtitle: const Text('Password is never saved.'),
                  value: rememberDevice,
                  onChanged: busy ? null : (value) async {
                    if (value == true) {
                      setState(() => rememberDevice = true);
                    } else {
                      try {
                        await forgetDevice();
                        if (mounted) setState(() {});
                      } catch (_) {
                        if (mounted) setState(() => message = 'Could not forget the saved device.');
                      }
                    }
                  },
                ),
              if (Platform.isAndroid)
                TextButton(onPressed: busy ? null : () async {
                  try {
                    await forgetDevice();
                    if (mounted) setState(() => message = 'Saved device forgotten.');
                  } catch (_) {
                    if (mounted) setState(() => message = 'Could not forget the saved device.');
                  }
                }, child: const Text('Forget saved device')),
              FilledButton(onPressed: busy ? null : signIn, child: const Text('Owner sign in')),
            const Text('Forgot your password? Use Forgot password on the Windows shop computer. '
                'Then sign in here with the new password. This phone cannot reset the Windows account.'),

            ],
          ] else ...[
            OutlinedButton(onPressed: () => Navigator.of(context).push(MaterialPageRoute<void>(
              builder: (_) => BusinessBrowser(request: call),
            )), child: const Text('Browse business records')),
            OutlinedButton(onPressed: () => Navigator.of(context).push(MaterialPageRoute<void>(
              builder: (_) => InvoiceHistory(request: call,
                  previewAvailable: false),
            )), child: const Text('Invoice history and exports')),
            if (overview?['management_available'] == true)
              OutlinedButton(onPressed: () => Navigator.of(context).push(MaterialPageRoute<void>(
                builder: (_) => DeviceManagement(request: call),
              )), child: const Text('Manage devices and counters'))
            else
              const Text('Device management requires a durable registry.'),
            Wrap(spacing: 8, children: [
              OutlinedButton(onPressed: busy ? null : () async {
                setState(() => busy = true);
                await refresh();
                if (mounted) setState(() => busy = false);
              }, child: const Text('Refresh')),
              TextButton(onPressed: busy ? null : signOut, child: const Text('Sign out')),
            ]),
            if (overview != null) Text('Captured ${overview!['captured_at']}'),
            Text('Registered counters · ${counters.length}',
                style: Theme.of(context).textTheme.titleLarge),
            for (final c in counters)
              Card(child: ListTile(title: Text('${c['label']}'),
                  subtitle: Text('${c['section']}'))),
            Text('Observed sessions · ${sessions.length}',
                style: Theme.of(context).textTheme.titleLarge),
            if (sessions.isEmpty) const Text('No sessions observed by this service.'),
            for (final s in sessions)
              Card(child: ListTile(title: Text('${s['counter']} · ${s['employee']}'),
                  subtitle: Text('${s['section']} · ${s['status']} · ${s['source'] ?? 'shop-service'}\nLast seen ${s['last_seen']}'))),
            Text('Reconciliation checks', style: Theme.of(context).textTheme.titleLarge),
            for (final c in checks)
              Card(child: ListTile(title: Text('${c['count']} · ${c['code']}'),
                  subtitle: Text('${c['reason']}'))),
            const Text('Uninstrumented desktops are unknown. Other reconciliation checks remain pending.'),
          ],
          if (busy) const LinearProgressIndicator(),
        ],
      ),
    );
  }
}
