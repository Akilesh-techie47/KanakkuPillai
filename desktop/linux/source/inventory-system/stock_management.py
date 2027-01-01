"""Local stock-only projections and atomic, audited count operations. No prices or sales."""
import csv
from datetime import date
import hashlib
import io
import json
import re

import authorization as auth
import database as db
import inventory_tracking as tracking


def _integer(value, minimum=0):
    if type(value) is not int or value < minimum or value > 2_000_000_000: raise ValueError('Invalid quantity or ID.')
    return value


def _reason(reason):
    if not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 200: raise ValueError('A reason is required.')
    return reason.strip()


def _read(session, capability, query):
    conn = db.get_readonly_connection()
    try:
        conn.execute('BEGIN'); auth.require(conn, session, capability)
        return query(conn)
    finally: conn.close()


def catalogue(session, search='', after=0, limit=200, low_only=False):
    _integer(after); _integer(limit, 1)
    if limit > 500 or not isinstance(search, str) or len(search) > 100: raise ValueError('Invalid filter.')
    def read(c):
        return [dict(r) for r in c.execute('''SELECT p.id,p.name,p.category,p.product_code,p.quantity,
            p.low_stock_threshold,p.status,t.mode AS tracking FROM products p
            LEFT JOIN tracking_modes t ON t.product_id=p.id WHERE p.id>?
            AND (instr(lower(p.name),lower(?))>0 OR instr(lower(coalesce(p.product_code,'')),lower(?))>0)
            AND (?=0 OR p.quantity<=p.low_stock_threshold) ORDER BY p.id LIMIT ?''',
            (after, search, search, int(bool(low_only)), limit))]
    return _read(session, 'stock.read', read)


def lots(session, product_id):
    _integer(product_id, 1)
    return _read(session, 'stock.read', lambda c: [dict(r) for r in c.execute('''SELECT l.id,l.label,
        l.quantity,t.mode,e.expiry_date FROM stock_lots l JOIN tracking_modes t ON t.product_id=l.product_id
        LEFT JOIN stock_lot_expiry e ON e.lot_id=l.id WHERE l.product_id=? ORDER BY l.id''', (product_id,))])


def movements(session, product_id, limit=100):
    _integer(product_id, 1); _integer(limit, 1)
    if limit > 500: raise ValueError('Invalid limit.')
    return _read(session, 'stock.read', lambda c: [dict(r) for r in c.execute('''SELECT change_qty,
        balance_before,balance_after,ref_type,created_at FROM stock_history
        WHERE source_table='products' AND source_id=? ORDER BY id DESC LIMIT ?''', (product_id, limit))])


def _action(session, capability, request_id, operation, payload, work):
    if not isinstance(request_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]{16,80}', request_id):
        raise ValueError('Invalid request identifier.')
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    conn = db.get_connection()
    try:
        conn.execute('BEGIN IMMEDIATE'); actor = auth.require(conn, session, capability)
        prior = conn.execute('SELECT * FROM stock_manager_actions WHERE request_id=?', (request_id,)).fetchone()
        if prior:
            if (prior['actor_id'], prior['operation'], prior['payload_hash']) != (actor['id'], operation, digest):
                raise ValueError('Request identifier was already used for different details.')
            conn.rollback(); return json.loads(prior['result'])
        result = work(conn, actor)
        conn.execute('INSERT INTO stock_manager_actions(request_id,actor_id,operation,payload_hash,result) VALUES(?,?,?,?,?)',
                     (request_id, actor['id'], operation, digest, json.dumps(result, sort_keys=True)))
        conn.commit(); return result
    except BaseException:
        conn.rollback(); raise
    finally: conn.close()


def _count(conn, actor, product_id, expected, counted, reason, lot_id=None, lot_label=None):
    _integer(product_id, 1); _integer(expected); _integer(counted); reason = _reason(reason)
    row = conn.execute('SELECT name,quantity FROM products WHERE id=?', (product_id,)).fetchone()
    if not row or row['quantity'] != expected: raise ValueError('Stock changed. Refresh and recount.')
    delta = counted - expected
    if not delta: raise ValueError('Count must differ from current stock.')
    mode = tracking.mode(conn, product_id)
    if mode:
        if delta < 0:
            _integer(lot_id, 1)
            if mode == 'serial' and delta != -1: raise ValueError('Adjust one serial at a time.')
            tracking.issue(conn, product_id, lot_id, -delta, 'stock_count', product_id)
        else:
            if not isinstance(lot_label, str) or not 1 <= len(lot_label.strip()) <= 100:
                raise ValueError('A lot or serial label is required.')
            tracking.receive(conn, product_id, lot_label, delta, 'stock_count', product_id)
    elif lot_id is not None or lot_label is not None: raise ValueError('Unexpected lot for untracked product.')
    conn.execute('UPDATE products SET quantity=?,updated_at=CURRENT_TIMESTAMP WHERE id=?', (counted, product_id))
    conn.execute('''INSERT INTO stock_history(item_type,source_table,source_id,product_name,change_qty,
        balance_before,balance_after,reason,ref_type,ref_id,created_by,created_at)
        VALUES('product','products',?,?,?,?,?,?,'stock_count',?,?,CURRENT_TIMESTAMP)''',
        (product_id, row['name'], delta, expected, counted, reason, product_id, actor['username']))
    return {'product_id': product_id, 'before': expected, 'after': counted}


def count(session, request_id, product_id, expected, counted, reason, *, lot_id=None, lot_label=None):
    payload = [product_id, expected, counted, reason, lot_id, lot_label]
    return _action(session, 'stock.adjust', request_id, 'count', payload,
                   lambda c,a: _count(c,a,product_id,expected,counted,reason,lot_id,lot_label))


def configure_tracking(session, request_id, product_id, expected, mode, opening_lots, reason):
    _integer(product_id, 1); _integer(expected); reason = _reason(reason)
    if not isinstance(opening_lots, list) or len(opening_lots) > 500:
        raise ValueError('Invalid opening lots.')
    for item in opening_lots:
        if (not isinstance(item, (tuple, list)) or len(item) != 2 or
            not isinstance(item[0], str) or not 1 <= len(item[0].strip()) <= 100):
            raise ValueError('Invalid opening lot label.')
        _integer(item[1], 1)
    def work(c, actor):
        row = c.execute('SELECT quantity FROM products WHERE id=?', (product_id,)).fetchone()
        if not row or row[0] != expected: raise ValueError('Stock changed. Refresh and retry.')
        tracking.configure(c, product_id, mode, opening_lots)
        return {'product_id': product_id, 'mode': mode, 'quantity': expected, 'reason': reason}
    return _action(session, 'stock.configure', request_id, 'configure_tracking',
                   [product_id, expected, mode, opening_lots, reason], work)


def set_alert(session, request_id, product_id, expected, threshold, reason):
    _integer(product_id, 1); _integer(expected); _integer(threshold); reason = _reason(reason)
    def work(c, actor):
        row = c.execute('SELECT low_stock_threshold FROM products WHERE id=?', (product_id,)).fetchone()
        if not row or row[0] != expected: raise ValueError('Alert threshold changed. Refresh and retry.')
        c.execute('UPDATE products SET low_stock_threshold=?,updated_at=CURRENT_TIMESTAMP WHERE id=?',
                  (threshold, product_id))
        return {'product_id': product_id, 'before': expected, 'after': threshold, 'reason': reason}
    return _action(session, 'stock.configure', request_id, 'stock_alert',
                   [product_id, expected, threshold, reason], work)


def set_expiry(session, request_id, product_id, lot_id, expiry):
    _integer(product_id, 1); _integer(lot_id, 1)
    if not isinstance(expiry, str) or date.fromisoformat(expiry).isoformat() != expiry: raise ValueError('Use YYYY-MM-DD.')
    def work(c, actor):
        if not c.execute('SELECT 1 FROM stock_lots WHERE id=? AND product_id=?', (lot_id, product_id)).fetchone():
            raise ValueError('Lot does not belong to this product.')
        c.execute('INSERT INTO stock_lot_expiry(lot_id,expiry_date) VALUES(?,?) '
                  'ON CONFLICT(lot_id) DO UPDATE SET expiry_date=excluded.expiry_date', (lot_id, expiry))
        return {'product_id': product_id, 'lot_id': lot_id, 'expiry': expiry}
    return _action(session, 'stock.expiry', request_id, 'expiry', [product_id, lot_id, expiry], work)


def export_csv(session):
    def read(c):
        out = io.StringIO(newline=''); writer = csv.writer(out)
        writer.writerow(['product_id','name','category','product_code','quantity','low_stock_threshold'])
        def safe(v):
            s = str(v or '')
            return "'" + s if s.lstrip().startswith(('=', '+', '-', '@', '\t', '\r')) else s
        for r in c.execute('SELECT id,name,category,product_code,quantity,low_stock_threshold FROM products ORDER BY id'):
            writer.writerow([r[0], safe(r[1]), safe(r[2]), safe(r[3]), r[4], r[5]])
        return out.getvalue()
    return _read(session, 'stock.export', read)


def import_counts(session, request_id, text):
    if not isinstance(text, str) or len(text.encode('utf-8')) > 1_000_000: raise ValueError('CSV too large.')
    reader = csv.DictReader(io.StringIO(text, newline=''))
    if reader.fieldnames != ['product_id','expected_quantity','counted_quantity','reason']:
        raise ValueError('Expected product_id,expected_quantity,counted_quantity,reason.')
    rows = list(reader)
    if not 1 <= len(rows) <= 500: raise ValueError('Import must contain 1–500 rows.')
    parsed = []
    for row in rows:
        if None in row or any(v is None for v in row.values()): raise ValueError('Invalid CSV row.')
        try: parsed.append([int(row[k]) for k in ('product_id','expected_quantity','counted_quantity')] + [_reason(row['reason'])])
        except (TypeError, ValueError): raise ValueError('Invalid CSV row.') from None
    if len({r[0] for r in parsed}) != len(parsed): raise ValueError('Duplicate product ID.')
    def work(c, actor):
        for product, _, _, _ in parsed:
            if tracking.mode(c, product): raise ValueError('Tracked products require individual lot counts.')
        return [_count(c, actor, *r) for r in parsed]
    return _action(session, 'stock.import', request_id, 'import_counts', parsed, work)
