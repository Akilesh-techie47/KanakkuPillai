import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'reversal_preview.dart';

typedef InvoiceRequest = Future<Map> Function(String method, String path, [Map? body]);
typedef InvoiceExport = Future<void> Function(int id, String text, bool share);

Future<void> exportInvoice(int id, String text, bool share) async {
  if (share) {
    await const MethodChannel('kanukku/terminal-draft').invokeMethod<void>('share', text);
  } else {
    await const MethodChannel('kanukku/sales-files').invokeMethod<void>(
        'exportInvoice', {'id': id, 'text': text});
  }
}

class InvoiceHistory extends StatefulWidget {
  const InvoiceHistory({super.key, required this.request, this.export = exportInvoice,
    this.previewAvailable = false});
  final InvoiceRequest request;
  final InvoiceExport export;
  final bool previewAvailable;

  @override
  State<InvoiceHistory> createState() => _InvoiceHistoryState();
}

class _InvoiceHistoryState extends State<InvoiceHistory> {
  final search = TextEditingController();
  final List<Map> invoices = [];
  Map? detail;
  int? next;
  String message = '';
  bool busy = false;

  @override
  void initState() {
    super.initState();
    load();
  }

  @override
  void dispose() {
    search.dispose();
    super.dispose();
  }

  Future<void> load({bool more = false}) async {
    if (busy) return;
    setState(() {
      busy = true;
      message = '';
      if (!more) {
        invoices.clear();
        detail = null;
        next = null;
      }
    });
    try {
      final query = Uri(queryParameters: {
        'q': search.text.trim(), 'limit': '25',
        if (more && next != null) 'before': '$next',
      }).query;
      final result = await widget.request('GET', '/invoices?$query');
      final rows = (result['invoices'] as List).cast<Map>();
      if (mounted) {
        setState(() {
          invoices.addAll(rows);
          next = result['next_before'] as int?;
        });
      }
    } catch (_) {
      if (mounted) {
        setState(() => message = 'History unavailable. Any displayed results may be stale. Refresh to retry.');
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> open(int id) async {
    if (busy) return;
    setState(() { busy = true; message = ''; detail = null; });
    try {
      final data = await widget.request('GET', '/invoices/$id');
      if (data['invoice'] is! Map || data['items'] is! List ||
          data['version'] is! String) {
        throw const FormatException();
      }
      if (mounted) {
        setState(() => detail = data);
      }
    } catch (_) {
      if (mounted) {
        setState(() => message = 'Invoice unavailable. Refresh to retry.');
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> save(bool share) async {
    if (busy || detail == null) return;
    final id = detail!['invoice']['bill_id'] as int;
    final version = detail!['version'];
    setState(() { busy = true; message = ''; });
    try {
      final result = await widget.request('GET', '/invoices/$id/receipt');
      if (result['version'] != version) {
        if (mounted) {
          setState(() {
            detail = null;
            message = 'Invoice changed. Open it again before exporting.';
          });
        }
        return;
      }
      await widget.export(id, result['text'] as String, share);
    } catch (_) {
      if (mounted) {
        setState(() => message = 'Export unavailable. Refresh and retry.');
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final h = detail?['invoice'] as Map?;
    return Scaffold(
      appBar: AppBar(title: const Text('Invoice history')),
      body: ListView(padding: const EdgeInsets.all(16), children: [
        if (message.isNotEmpty) Text(message),
        if (busy) const LinearProgressIndicator(),
        if (h != null) ...[
          TextButton(onPressed: busy ? null : () => setState(() => detail = null),
              child: const Text('Back to history')),
          Text('Invoice ${h['bill_no'] ?? h['bill_id']}',
              style: Theme.of(context).textTheme.headlineSmall),
          Text('Snapshot ${detail!['captured_at'] ?? 'time unknown'}'),
          Text('${h['bill_date']} · ${h['bill_status']}'),
          for (final i in detail!['items'] as List)
            Card(child: ListTile(title: Text('${i['product_name']}'),
                subtitle: Text('Qty ${i['quantity']} · Rate ${i['selling_price']}\n'
                    'Gross ${i['subtotal']} · Discount ${i['discount_share'] ?? 'Unknown'}\n'
                    'Net ${i['net_subtotal'] ?? 'Unknown'} · GST ${i['tax_rate']}% / ${i['gst_amount']}'))),
          if ((detail!['items'] as List).isEmpty)
            const Text('Original line details unavailable.'),
          Text('Total ₹${h['total_amount']} · ${h['payment_mode']}'),
          Text('Discount ${h['discount_amount']} · ${h['discount_type']}'),
          Text('Cash ${h['cash_amount']} · UPI ${h['upi_amount']} · Change ${h['change_given']}'),
          if (h['original_bill_id'] != null) Text('Original invoice ID ${h['original_bill_id']}'),
          for (final r in detail!['related'] as List)
            Text('Related ${r['bill_no'] ?? r['bill_id']} · ${r['bill_status']} · ₹${r['total_amount']}'),
          Wrap(spacing: 8, children: [
            OutlinedButton(onPressed: busy ? null : () => save(false), child: const Text('Save invoice text')),
            OutlinedButton(onPressed: busy ? null : () => save(true), child: const Text('Share invoice')),
          ]),
          if (widget.previewAvailable)
            OutlinedButton(onPressed: busy ? null : () => Navigator.of(context).push(MaterialPageRoute<void>(
              builder: (_) => ReversalPreview(request: widget.request,
                  billId: h['bill_id'] as int, lines: detail!['items'] as List),
            )), child: const Text('Preview return or cancellation')),
          const Text('Read-only snapshot. Returns and cancellations are unavailable here.'),
        ] else ...[
          TextField(controller: search, enabled: !busy, onSubmitted: (_) => load(),
              decoration: const InputDecoration(labelText: 'Invoice number or ID')),
          OutlinedButton(onPressed: busy ? null : () => load(), child: const Text('Search / refresh')),
          if (!busy && invoices.isEmpty) const Text('No invoices found.'),
          for (final row in invoices)
            Card(child: ListTile(title: Text('${row['bill_no'] ?? row['bill_id']}'),
                subtitle: Text('${row['bill_date']} · ${row['bill_status']} · ₹${row['total_amount']}'),
                onTap: busy ? null : () => open(row['bill_id'] as int))),
          if (next != null)
            OutlinedButton(onPressed: busy ? null : () => load(more: true), child: const Text('Load more')),
        ],
      ]),
    );
  }
}
