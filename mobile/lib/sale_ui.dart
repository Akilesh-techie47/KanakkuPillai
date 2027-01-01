import 'dart:math';

import 'package:material_ui/material_ui.dart';

import 'kp_locale.dart';

import 'dialog_route.dart';
import 'shop_api.dart' as shop;

String rateLabel(int basisPoints) =>
    '${basisPoints ~/ 100}.${(basisPoints % 100).toString().padLeft(2, '0')}%';
String newRequestId() {
  final random = Random.secure();
  return List.generate(
    16,
    (_) => random.nextInt(256).toRadixString(16).padLeft(2, '0'),
  ).join();
}

Widget amountSummary(BuildContext context, shop.Row data) => Column(
  crossAxisAlignment: CrossAxisAlignment.stretch,
  mainAxisSize: MainAxisSize.min,
  children: [
    Text(kpText(context, 'quoted_gross', {'amount': shop.money(data['gross_paise'] as int)})),
    Text(kpText(context, 'quoted_discount', {'amount': shop.money(data['discount_paise'] as int)})),
    Text(kpText(context, 'taxable_value', {'amount': shop.money(data['taxable_paise'] as int)})),
    Text(kpText(context, 'aggregate_gst', {'amount': shop.money(data['tax_paise'] as int)})),
    Text(
      kpText(context, 'quoted_total', {'amount': shop.money(data['total_paise'] as int)}),
      style: Theme.of(context).textTheme.titleLarge,
    ),
  ],
);
Future<bool> confirmSaleQuote(BuildContext context, shop.Row quote) async =>
    await showDialog<bool>(
      context: context,
      barrierDismissible: false,
      builder: (c) => AlertDialog(
        title: Text(kpLabel(context, 'Review cash sale')),
        content: SingleChildScrollView(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            mainAxisSize: MainAxisSize.min,
            children: [
              for (final item in shop.rows(quote['items']))
                Text(
                  '${item['name']} × ${item['qty']} • ${shop.money(item['total_paise'] as int)}',
                ),
              const Divider(),
              amountSummary(c, quote),
              const Text(
                'Review copy • combined tax estimate only. Not a GST tax invoice; no payment is processed.',
              ),
            ],
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(c, false),
            child: Text(kpLabel(context, 'Cancel')),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(c, true),
            child: Text(kpLabel(context, 'Record cash sale')),
          ),
        ],
      ),
    ) ??
    false;

Future<bool> setProductTaxDialog(
  BuildContext context,
  shop.ShopApi api,
  shop.Row product,
) async {
  final existing = (product['tax_rate_bp'] as int?) ?? 0;
  final rate = TextEditingController(
    text: '${existing ~/ 100}.${(existing % 100).toString().padLeft(2, '0')}',
  );
  var mode = (product['tax_mode'] as String?) ?? 'NONE';
  bool busy = false;
  String? error;
  try {
    return await showManagedDialog<bool>(
          context: context,
          builder: (c) => StatefulBuilder(
            builder: (c, update) => PopScope(
              canPop: !busy,
              child: AlertDialog(
                title: Text(kpText(context, 'tax_policy_sku', {'sku': product['sku']})),
                content: SingleChildScrollView(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      const Text(
                        'Configure aggregate tax arithmetic only. Rate/classification must be independently reviewed.',
                      ),
                      DropdownButton<String>(
                        value: mode,
                        isExpanded: true,
                        items: [
                          DropdownMenuItem(
                            value: 'NONE',
                            child: Text(kpLabel(context, 'No tax (0%)')),
                          ),
                          DropdownMenuItem(
                            value: 'INCLUSIVE',
                            child: Text(kpLabel(context, 'Price includes tax')),
                          ),
                          DropdownMenuItem(
                            value: 'EXCLUSIVE',
                            child: Text(kpLabel(context, 'Add tax to price')),
                          ),
                        ],
                        onChanged: busy
                            ? null
                            : (v) {
                                if (v != null) update(() => mode = v);
                              },
                      ),
                      TextField(
                        controller: rate,
                        enabled: !busy,
                        keyboardType: const TextInputType.numberWithOptions(
                          decimal: true,
                        ),
                        decoration: InputDecoration(
                          labelText: kpLabel(context, 'Tax rate (%)'),
                        ),
                      ),
                      if (error != null)
                        Text(
                          error!,
                          style: TextStyle(
                            color: Theme.of(c).colorScheme.error,
                          ),
                        ),
                    ],
                  ),
                ),
                actions: [
                  TextButton(
                    onPressed: busy ? null : () => Navigator.pop(c, false),
                    child: Text(kpLabel(context, 'Cancel')),
                  ),
                  FilledButton(
                    onPressed: busy
                        ? null
                        : () async {
                            update(() {
                              busy = true;
                              error = null;
                            });
                            try {
                              final bp = shop.paise(rate.text);
                              if (bp > 10000)
                                throw const FormatException(
                                  'Rate exceeds supported range.',
                                );
                              if ((mode == 'NONE' && bp != 0) ||
                                  (mode != 'NONE' && bp == 0))
                                throw const FormatException(
                                  'Choose zero rate with No tax, or positive rate with inclusive/exclusive.',
                                );
                              await api.call('setProductTax', {
                                'id': product['id'],
                                'tax_mode': mode,
                                'tax_rate_bp': bp,
                              });
                              if (c.mounted) {
                                update(() => busy = false);
                                Navigator.pop(c, true);
                              }
                            } catch (e) {
                              if (c.mounted)
                                update(() {
                                  busy = false;
                                  error = shop.messageFor(e);
                                });
                            }
                          },
                    child: Text(kpLabel(context, busy ? 'Saving…' : 'Save tax policy')),
                  ),
                ],
              ),
            ),
          ),
        ) ??
        false;
  } finally {
    rate.dispose();
  }
}

Future<void> showReturnReceipt(
  BuildContext context,
  shop.Row receipt,
) => showDialog<void>(
  context: context,
  builder: (c) => AlertDialog(
    title: Text(kpText(context, 'return_id', {'id': receipt['id']})),
    content: SingleChildScrollView(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(
            'Original receipt #${receipt['original_sale']} • ${receipt['sku']} • ${receipt['qty']} units',
          ),
          Text('Stock: ${receipt['before_qty']} → ${receipt['after_qty']}'),
          amountSummary(c, receipt),
          if (receipt['valuation_status'] != null)
            Text('Valuation: ${receipt['valuation_status']}'),
          if (receipt['cogs_reversed_paise'] is int)
            Text(
              'Original cost restored: ${shop.money(receipt['cogs_reversed_paise'] as int)}',
            ),
          const Text(
            'Recorded cash refund only; aggregate tax reversal. No actual money transfer or statutory credit note.',
          ),
        ],
      ),
    ),
    actions: [
      TextButton(
        onPressed: () => Navigator.pop(c),
        child: Text(kpLabel(context, 'Done')),
      ),
    ],
  ),
);

Future<void> returnLineDialog(
  BuildContext context,
  shop.ShopApi api,
  shop.Row sale,
) async {
  final items = shop.rows(sale['items']);
  if (items.isEmpty) return;
  var product = items.first['product'] as int;
  final quantity = TextEditingController(text: '1'),
      reason = TextEditingController();
  shop.Row? preview, pending;
  String? error;
  bool busy = false;
  try {
    final receipt = await showManagedDialog<shop.Row>(
      context: context,
      builder: (c) => StatefulBuilder(
        builder: (c, update) => PopScope(
          canPop: !busy,
          child: AlertDialog(
            title: Text(kpText(context, 'return_line_id', {'id': sale['id']})),
            content: SingleChildScrollView(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                mainAxisSize: MainAxisSize.min,
                children: [
                  const Text(
                    'One original product line, cash refund. A reviewed snapshot is required.',
                  ),
                  DropdownButton<int>(
                    value: product,
                    isExpanded: true,
                    items: [
                      for (final item in items)
                        DropdownMenuItem(
                          value: item['product'] as int,
                          child: Text(
                            '${item['sku']} • ${item['qty']} original units',
                            overflow: TextOverflow.ellipsis,
                          ),
                        ),
                    ],
                    onChanged: busy || preview != null
                        ? null
                        : (v) {
                            if (v != null) update(() => product = v);
                          },
                  ),
                  TextField(
                    controller: quantity,
                    enabled: !busy && preview == null,
                    keyboardType: TextInputType.number,
                    decoration: InputDecoration(
                      labelText: kpLabel(context, 'Return quantity'),
                    ),
                  ),
                  const SizedBox(height: 8),
                  TextField(
                    controller: reason,
                    enabled: !busy && pending == null,
                    decoration: InputDecoration(
                      labelText: kpLabel(context, 'Reason'),
                    ),
                  ),
                  if (preview != null) ...[
                    const Divider(),
                    amountSummary(c, preview!),
                    Text(
                      'Stock: ${preview!['before_qty']} → ${preview!['after_qty']}',
                    ),
                  ],
                  if (error != null)
                    Text(
                      error!,
                      style: TextStyle(color: Theme.of(c).colorScheme.error),
                    ),
                ],
              ),
            ),
            actions: [
              TextButton(
                onPressed: busy
                    ? null
                    : () async {
                        if (pending != null) {
                          final ok = await showDialog<bool>(
                            context: c,
                            builder: (inner) => AlertDialog(
                              title: const Text('Close pending return?'),
                              content: const Text(
                                'Review return history before retrying a different request. A refund already recorded is not reversed.',
                              ),
                              actions: [
                                TextButton(
                                  onPressed: () => Navigator.pop(inner, false),
                                  child: Text(kpLabel(context, 'Keep')),
                                ),
                                TextButton(
                                  onPressed: () => Navigator.pop(inner, true),
                                  child: Text(kpLabel(context, 'Close')),
                                ),
                              ],
                            ),
                          );
                          if (ok != true) return;
                        }
                        if (c.mounted) Navigator.pop(c);
                      },
                child: Text(kpLabel(context, 'Close')),
              ),
              if (preview != null && pending == null)
                TextButton(
                  onPressed: busy
                      ? null
                      : () => update(() {
                          preview = null;
                          error = null;
                        }),
                  child: Text(kpLabel(context, 'Edit quote')),
                ),
              FilledButton(
                onPressed: busy
                    ? null
                    : () async {
                        update(() {
                          busy = true;
                          error = null;
                        });
                        try {
                          if (preview == null) {
                            final q = shop.whole(
                              quantity.text,
                              label: 'Return quantity',
                              min: 1,
                            );
                            final result = shop.row(
                              await api.call('previewReturn', {
                                'sale_id': sale['id'],
                                'product_id': product,
                                'qty': q,
                              }),
                            );
                            if (c.mounted) update(() => preview = result);
                          } else {
                            if (reason.text.trim().length < 4)
                              throw const FormatException(
                                'Enter a reason of at least 4 characters.',
                              );
                            pending ??= {
                              'sale_id': sale['id'],
                              'product_id': product,
                              'qty': preview!['qty'],
                              'reason': reason.text,
                              'request': newRequestId(),
                              'quote_key': preview!['quote_key'],
                            };
                            final result = shop.row(
                              await api.call('returnSale', pending!),
                            );
                            if (c.mounted) {
                              update(() => busy = false);
                              Navigator.pop(c, result);
                            }
                          }
                        } catch (e) {
                          if (c.mounted)
                            update(() => error = shop.messageFor(e));
                        } finally {
                          if (c.mounted) update(() => busy = false);
                        }
                      },
                child: Text(
                  busy
                      ? 'Working…'
                      : preview == null
                      ? 'Preview refund'
                      : pending == null
                      ? 'Record reviewed refund'
                      : 'Retry same return',
                ),
              ),
            ],
          ),
        ),
      ),
    );
    if (receipt != null && context.mounted)
      await showReturnReceipt(context, receipt);
  } finally {
    quantity.dispose();
    reason.dispose();
  }
}

Future<void> returnHistoryDialog(BuildContext context, shop.ShopApi api) async {
  final entries = shop.rows(await api.call('returns'));
  if (!context.mounted) return;
  await showDialog<void>(
    context: context,
    builder: (c) => AlertDialog(
      title: Text(kpLabel(context, 'Recent returns')),
      content: SizedBox(
        width: 380,
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              if (entries.isEmpty) Text(kpLabel(context, 'No returns yet.')),
              for (final entry in entries)
                ListTile(
                  title: Text(
                    'Return #${entry['id']} • Sale #${entry['original_sale']}',
                  ),
                  subtitle: Text(shop.money(entry['total_paise'] as int)),
                  onTap: () async {
                    try {
                      final r = shop.row(
                        await api.call('returnReceipt', {'id': entry['id']}),
                      );
                      if (c.mounted) await showReturnReceipt(c, r);
                    } catch (e) {
                      if (c.mounted)
                        ScaffoldMessenger.of(c).showSnackBar(
                          SnackBar(content: Text(kpLabel(context, shop.messageFor(e)))),
                        );
                    }
                  },
                ),
            ],
          ),
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(c),
          child: Text(kpLabel(context, 'Done')),
        ),
      ],
    ),
  );
}
