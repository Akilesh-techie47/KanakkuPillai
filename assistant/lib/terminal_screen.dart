import 'dart:convert';
import 'dart:math';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

typedef TerminalRequest = Future<Map> Function(String method, String path,
    String token, Map? body);

abstract class PendingStore {
  Future<String?> read();
  Future<void> write(String value);
  Future<void> clear();
}

class AndroidPendingStore implements PendingStore {
  static const channel = MethodChannel('kanukku/terminal-draft');
  @override
  Future<String?> read() => channel.invokeMethod<String>('read');
  @override
  Future<void> write(String value) => channel.invokeMethod<void>('write', value);
  @override
  Future<void> clear() => channel.invokeMethod<void>('clear');
}

String newTerminalRequestId() {
  final random = Random.secure();
  return List.generate(16, (_) => random.nextInt(256).toRadixString(16).padLeft(2, '0')).join();
}

class TerminalScreen extends StatefulWidget {
  const TerminalScreen({super.key, required this.server, required this.send,
    this.store = const _DefaultStore()});
  final String server;
  final TerminalRequest send;
  final PendingStore store;
  @override
  State<TerminalScreen> createState() => _TerminalScreenState();
}

// Defer platform channel construction until a terminal is used.
class _DefaultStore implements PendingStore {
  const _DefaultStore();
  @override
  Future<String?> read() => AndroidPendingStore().read();
  @override
  Future<void> write(String value) => AndroidPendingStore().write(value);
  @override
  Future<void> clear() => AndroidPendingStore().clear();
}

class _TerminalScreenState extends State<TerminalScreen> {
  final username = TextEditingController();
  final password = TextEditingController();
  final counter = TextEditingController();
  final credential = TextEditingController();
  final search = TextEditingController();
  final discount = TextEditingController(text: '0');
  String token = '', message = '', mode = 'Cash', discountType = 'Fixed';
  bool busy = false;
  List catalog = [];
  final Map<String, Map> cart = {};
  Map? quote, pending, receipt;

  String key(Map item) => '${item['item_type']}:${item['product_id']}:${item['lot_id'] ?? ''}';
  Map identity() => {'server': widget.server, 'counter': counter.text.trim(),
    'username': username.text.trim()};
  Future<Map> call(String method, String path, [Map? body]) =>
      widget.send(method, path, token, body);

  Future<void> login() async {
    await run(() async {
      try {
        final response = await call('POST', '/session', {
          'username': username.text.trim(), 'password': password.text,
          'counter_id': counter.text.trim(), 'terminal_token': credential.text.trim(),
        });
        token = response['access_token'] as String;
        password.clear();
        credential.clear();
        final saved = await widget.store.read();
        if (saved != null) {
          final record = jsonDecode(saved) as Map;
          if (jsonEncode(record['identity']) != jsonEncode(identity())) {
            throw const FormatException('Pending bill belongs to another terminal.');
          }
          pending = record['body'] as Map;
          message = 'A previous bill needs reconciliation. Retry or reconcile it first.';
        }
        catalog = (await call('GET', '/terminal/v1/catalog'))['items'] as List;
      } catch (_) {
        token = '';
        rethrow;
      }
    });
  }

  Future<void> signOut() async {
    await run(() async {
      try { await call('DELETE', '/session'); } catch (_) {}
      token = '';
      pending = null;
      quote = null;
      receipt = null;
      catalog = [];
      cart.clear();
    });
  }

  Future<void> run(Future<void> Function() operation) async {
    if (busy) return;
    setState(() { busy = true; message = ''; });
    try {
      await operation();
    } catch (e) {
      message = pending != null
          ? 'Bill outcome is unconfirmed. Retry the same bill or reconcile it.'
          : 'Terminal request failed. Check connection, authorization and cart.';
      if (e is FormatException && e.message.contains('another terminal')) {
        message = 'A pending bill belongs to another terminal. Sign in with that identity.';
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  void change(Map item, int delta) {
    if (busy || pending != null) return;
    setState(() {
      final k = key(item);
      final quantity = (cart[k]?['quantity'] as int? ?? 0) + delta;
      final limit = item['available_quantity'] as int?;
      if (limit != null && quantity > limit) return;
      if (quantity <= 0) {
        cart.remove(k);
      } else {
        cart[k] = {...item, 'quantity': quantity};
      }
      quote = null;
      receipt = null;
    });
  }

  Future<void> addItem(Map item) async {
    if (item['tracking'] == null) {
      change(item, 1);
      return;
    }
    Map? response;
    await run(() async {
      response = await call('POST', '/terminal/v1/lots', {'product_id': item['product_id']});
    });
    if (!mounted || response == null) return;
    final result = response!;
    final lots = result['lots'] as List;
    final selected = await showDialog<Map>(context: context, builder: (dialog) => SimpleDialog(
        title: Text(result['mode'] == 'serial' ? 'Select serial' : 'Select batch'),
        children: [
          if (lots.isEmpty) const Padding(padding: EdgeInsets.all(16), child: Text('No available lots.')),
          for (final lot in lots)
            SimpleDialogOption(onPressed: () => Navigator.pop(dialog, lot as Map),
              child: Text('${lot['label']} · ${lot['quantity']} available')),
          TextButton(onPressed: () => Navigator.pop(dialog), child: const Text('Cancel')),
        ],
      ));
    if (mounted && selected != null) {
      final lot = selected;
      change({...item, 'lot_id': lot['id'], 'lot_label': lot['label'],
        'available_quantity': lot['quantity']}, 1);
    }
  }

  Future<void> getQuote() async {
    await run(() async {
      final amount = double.tryParse(discount.text);
      if (amount == null || !amount.isFinite || amount < 0 || cart.isEmpty) {
        throw const FormatException();
      }
      final body = {
        'items': [for (final item in cart.values) {
          'product_id': item['product_id'], 'item_type': item['item_type'],
          'quantity': item['quantity'],
          if (item['lot_id'] != null) 'lot_id': item['lot_id'],
        }],
        'discount_amount': amount, 'discount_type': discountType, 'payment_mode': mode,
      };
      final response = await call('POST', '/terminal/v1/quote', body);
      quote = {'cart': body, 'response': response};
    });
  }

  Future<void> commit() async {
    if (quote == null || pending != null) return;
    final confirmed = await showDialog<bool>(context: context, builder: (dialog) => AlertDialog(
      title: const Text('Finalize bill?'),
      content: Text('Record $mode payment of ₹${money(quote!['response']['total_paise'])}?'),
      actions: [
        TextButton(onPressed: () => Navigator.pop(dialog, false), child: const Text('Cancel')),
        FilledButton(onPressed: () => Navigator.pop(dialog, true), child: const Text('Finalize')),
      ],
    ));
    if (confirmed != true || !mounted) return;
    await run(() async {
      final response = quote!['response'] as Map;
      final lines = [
        for (final row in response['items'] as List)
          Map<String, dynamic>.from(row as Map)..remove('name'),
      ];
      final body = {...quote!['cart'] as Map, 'items': lines,
        'request_id': newTerminalRequestId(), 'expected_total_paise': response['total_paise']};
      // Persist the exact request before any commit attempt.
      await widget.store.write(jsonEncode({'identity': identity(), 'body': body}));
      pending = body;
      await submitPending();
    });
  }

  Future<void> submitPending() async {
    final result = await call('POST', '/terminal/v1/commit', pending);
    if (result['bill_id'] == null || result['bill_no'] == null) throw const FormatException();
    receipt = result;
    await widget.store.clear();
    pending = null;
    quote = null;
    cart.clear();
    catalog = (await call('GET', '/terminal/v1/catalog'))['items'] as List;
    message = 'Bill ${result['bill_no']} committed.';
  }

  Future<void> reconcile() async {
    final confirmed = await showDialog<bool>(context: context, builder: (dialog) => AlertDialog(
      title: const Text('Reconcile pending bill?'),
      content: const Text('Check the server. If the bill was never committed, this request will be permanently cancelled.'),
      actions: [
        TextButton(onPressed: () => Navigator.pop(dialog, false), child: const Text('Back')),
        FilledButton(onPressed: () => Navigator.pop(dialog, true), child: const Text('Reconcile')),
      ],
    ));
    if (confirmed != true || !mounted) return;
    await run(() async {
      final result = await call('POST', '/terminal/v1/settle', {'request_id': pending!['request_id']});
      if (result['status'] == 'accepted') {
        receipt = result['receipt'] as Map;
      } else if (result['status'] != 'cancelled') {
        throw const FormatException();
      }
      await widget.store.clear();
      pending = null;
      quote = null;
      cart.clear();
      message = result['status'] == 'accepted' ? 'Committed bill recovered.' : 'Uncommitted request cancelled.';
    });
  }

  String money(dynamic paise) => ((paise as num) / 100).toStringAsFixed(2);

  @override
  void dispose() {
    for (final c in [username, password, counter, credential, search, discount]) {
      c.dispose();
    }
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final query = search.text.trim().toLowerCase();
    final matches = catalog.where((p) => query.isEmpty ||
        '${p['name']} ${p['code']}'.toLowerCase().contains(query)).take(50);
    return Scaffold(
      appBar: AppBar(title: const Text('Billing terminal'), actions: [
        if (token.isNotEmpty)
          TextButton(onPressed: busy ? null : signOut, child: const Text('Sign out')),
      ]),
      body: ListView(padding: const EdgeInsets.all(16), children: [
        Text('Connected billing', style: Theme.of(context).textTheme.headlineSmall),
        Text(widget.server),
        if (message.isNotEmpty) Text(message),
        if (token.isEmpty) ...[
          TextField(controller: counter, decoration: const InputDecoration(labelText: 'Registered counter ID')),
          TextField(controller: username, decoration: const InputDecoration(labelText: 'Employee username')),
          TextField(controller: password, obscureText: true, decoration: const InputDecoration(labelText: 'Password')),
          TextField(controller: credential, obscureText: true, decoration: const InputDecoration(labelText: 'Terminal authorization token')),
          FilledButton(onPressed: busy ? null : login, child: const Text('Sign in to terminal')),
        ] else if (pending != null) ...[
          const Text('Pending server confirmation'),
          FilledButton(onPressed: busy ? null : () => run(submitPending), child: const Text('Retry same bill')),
          OutlinedButton(onPressed: busy ? null : reconcile, child: const Text('Reconcile pending bill')),
        ] else ...[
          TextField(controller: search, onChanged: (_) => setState(() {}),
              decoration: const InputDecoration(labelText: 'Search product or barcode')),
          for (final p in matches)
            ListTile(title: Text('${p['name']}'), subtitle: Text('${p['code']} · Stock ${p['quantity']}'),
              trailing: IconButton(icon: const Icon(Icons.add_circle_outline), onPressed: () => addItem(p as Map))),
          const Divider(),
          Text('Cart', style: Theme.of(context).textTheme.titleLarge),
          for (final p in cart.values)
            ListTile(title: Text('${p['name']}'), subtitle: Text('Quantity ${p['quantity']}${p['lot_label'] == null ? '' : ' · ${p['lot_label']}'}'),
              trailing: IconButton(icon: const Icon(Icons.remove_circle_outline), onPressed: () => change(p, -1))),
          TextField(controller: discount, keyboardType: const TextInputType.numberWithOptions(decimal: true),
            onChanged: (_) => setState(() => quote = null),
            decoration: const InputDecoration(labelText: 'Discount')),
          Wrap(spacing: 8, children: [
            for (final t in ['Fixed', 'Percentage'])
              ChoiceChip(label: Text(t), selected: discountType == t, onSelected: (_) => setState(() { discountType = t; quote = null; })),
            for (final t in ['Cash', 'UPI'])
              ChoiceChip(label: Text(t), selected: mode == t, onSelected: (_) => setState(() { mode = t; quote = null; })),
          ]),
          FilledButton(onPressed: busy || cart.isEmpty ? null : getQuote, child: const Text('Get server quote')),
          if (quote != null) ...[
            Text('GST included ₹${money(quote!['response']['gst_paise'])}'),
            Text('Discount ₹${money(quote!['response']['discount_paise'])}'),
            Text('Total ₹${money(quote!['response']['total_paise'])}'),
            FilledButton(onPressed: busy ? null : commit, child: const Text('Review and finalize')),
          ],
          if (receipt != null) ...[
            Text('Receipt ${receipt!['bill_no']} · ₹${receipt!['total_amount']}'),
            TextButton(onPressed: () => const MethodChannel('kanukku/terminal-draft')
                .invokeMethod<void>('share', 'Receipt ${receipt!['bill_no']}\nTotal ₹${receipt!['total_amount']}'),
              child: const Text('Share receipt')),
          ],
        ],
        if (busy) const LinearProgressIndicator(),
      ]),
    );
  }
}
