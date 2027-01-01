"""Purchase commitments, incoming goods, bins and tax reconciliation."""
from datetime import date
from decimal import Decimal
from contextlib import closing
import json
import database as db
from sales_orders import transaction


def initialize(c):
    for sql in (
        """CREATE TABLE IF NOT EXISTS purchase_orders(
        id INTEGER PRIMARY KEY AUTOINCREMENT, supplier INTEGER NOT NULL,
        vendor TEXT NOT NULL, due TEXT NOT NULL, created TEXT NOT NULL,
        operator TEXT NOT NULL, closed INTEGER DEFAULT 0, note TEXT DEFAULT '')""",
        """CREATE TABLE IF NOT EXISTS purchase_order_lines(
        po INTEGER NOT NULL, product INTEGER NOT NULL, name TEXT NOT NULL, ordered INTEGER NOT NULL,
        received INTEGER NOT NULL DEFAULT 0, cost INTEGER NOT NULL,
        PRIMARY KEY(po,product), CHECK(received BETWEEN 0 AND ordered))""",
        """CREATE TABLE IF NOT EXISTS goods_receipts(
        purchase_id INTEGER PRIMARY KEY, po INTEGER, vendor INTEGER, ref TEXT COLLATE NOCASE,
        product INTEGER, operator TEXT, UNIQUE(vendor,ref,product))""",
        """CREATE TABLE IF NOT EXISTS purchase_receipt_requests(
        request_id TEXT PRIMARY KEY, payload TEXT NOT NULL, purchase_ids TEXT NOT NULL)""",
        """CREATE TABLE IF NOT EXISTS purchase_tax(
        purchase_id INTEGER PRIMARY KEY, central INTEGER, state INTEGER, integrated INTEGER,
        operator TEXT, updated TEXT, derived_from INTEGER DEFAULT 0)""",
        """CREATE TABLE IF NOT EXISTS warehouse_balances(
        product INTEGER REFERENCES products(id) ON DELETE RESTRICT, location TEXT COLLATE NOCASE,
        units INTEGER NOT NULL CHECK(units>0), PRIMARY KEY(product,location))""",
        """CREATE TABLE IF NOT EXISTS warehouse_moves(
        id INTEGER PRIMARY KEY AUTOINCREMENT, product INTEGER, name TEXT, source TEXT,
        destination TEXT, units INTEGER, operator TEXT, created TEXT, note TEXT)"""):
        c.execute(sql)
    _ensure_column(c, "purchase_returns", "return_purchase_id", "INTEGER DEFAULT 0")
    _ensure_column(c, "purchase_tax", "derived_from", "INTEGER DEFAULT 0")
    _backfill_return_links(c)


def _ensure_column(conn, table, column, definition):
    existing = {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in existing:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def _backfill_return_links(conn):
    """Link legacy return headers to their negative purchase row when unambiguous."""
    rows = conn.execute("""SELECT pr.return_id, pr.purchase_id, p.invoice_ref
        FROM purchase_returns pr JOIN purchases p ON p.id=pr.purchase_id
        WHERE COALESCE(pr.return_purchase_id,0)=0""").fetchall()
    for row in rows:
        base = (row["invoice_ref"] or "").strip()
        neg_ref = f"{base}-R{row['return_id']}" if base else f"PR-{row['return_id']}"
        neg = conn.execute(
            "SELECT id FROM purchases WHERE invoice_ref=? AND quantity<0 ORDER BY id DESC LIMIT 1",
            (neg_ref,)).fetchone()
        if neg:
            conn.execute("UPDATE purchase_returns SET return_purchase_id=? WHERE return_id=?",
                         (neg["id"], row["return_id"]))


def _sync_return_taxes_on(conn, original_purchase_id, operator=""):
    """Derive each linked return line's tax from the original purchase tax.

    Cumulative quantities and half-up paise allocation make the final return
    close the original tax exactly. Runs on the caller's open transaction.
    """
    orig = conn.execute(
        "SELECT id, quantity FROM purchases WHERE id=?",
        (original_purchase_id,)).fetchone()
    if not orig or int(orig["quantity"] or 0) <= 0:
        return 0
    tax = conn.execute(
        "SELECT central, state, integrated FROM purchase_tax WHERE purchase_id=?",
        (original_purchase_id,)).fetchone()
    returns = conn.execute(
        """SELECT pr.quantity, pr.return_purchase_id
           FROM purchase_returns pr JOIN purchases p ON p.id=pr.return_purchase_id
           WHERE pr.purchase_id=? ORDER BY pr.return_id""",
        (original_purchase_id,)).fetchall()
    if not tax or not returns:
        return 0
    whole = int(orig["quantity"])
    components = ("central", "state", "integrated")
    previous = [0, 0, 0]
    cumulative = 0
    now = db._now()
    for ret in returns:
        cumulative += int(ret["quantity"] or 0)
        if cumulative > whole:
            cumulative = whole
        shares = []
        for index, name in enumerate(components):
            target = db._allocate_paise(int(tax[name] or 0), cumulative, whole)
            shares.append(max(0, target - previous[index]))
            previous[index] = target
        conn.execute(
            """INSERT INTO purchase_tax
               (purchase_id,central,state,integrated,operator,updated,derived_from)
               VALUES(?,?,?,?,?,?,?)
               ON CONFLICT(purchase_id) DO UPDATE SET
                 central=excluded.central, state=excluded.state,
                 integrated=excluded.integrated, operator=excluded.operator,
                 updated=excluded.updated, derived_from=excluded.derived_from""",
            (ret["return_purchase_id"], *shares, operator or "", now,
             original_purchase_id))
    return len(returns)


def rows(sql, args=()):
    with closing(db.get_connection()) as c:
        return [dict(x) for x in c.execute(sql,args)]


def amount(value):
    try:
        scaled=Decimal(str(value))*100
        if scaled.is_finite() and 0<=scaled<=10**14 and int(scaled)==scaled:
            return int(scaled)
    except ArithmeticError:
        pass
    raise ValueError("Enter a nonnegative amount with at most two decimals.")


def positive(q):
    if type(q) is not int or not 1<=q<=10000000:
        raise ValueError("Enter a positive whole quantity.")


def _receipt_request_key(request_id):
    if request_id is None:
        return None
    if not isinstance(request_id, str) or not request_id.strip() or len(request_id) > 128:
        raise ValueError("Invalid receipt request identifier.")
    return request_id.strip()


def _receipt_payload(po, quantities, ref, mode, operator):
    return json.dumps({
        "po": int(po), "ref": ref, "mode": mode, "operator": operator or "",
        "quantities": {str(pid): qty for pid, qty in sorted(quantities.items())},
    }, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _receipt_quantities(quantities):
    normalized = {}
    for raw_pid, qty in quantities.items():
        if isinstance(raw_pid, bool):
            raise ValueError("Unknown product.")
        try:
            pid = int(raw_pid)
        except (TypeError, ValueError):
            raise ValueError("Unknown product.")
        if pid in normalized:
            raise ValueError("Duplicate product in receipt quantities.")
        positive(qty)
        normalized[pid] = qty
    return normalized


def create_order(supplier, due, lines, operator, note=""):
    if not lines:
        raise ValueError("Add a product first.")
    due=date.fromisoformat(due).isoformat() if due else ""
    with transaction() as c:
        vendor=c.execute("SELECT name FROM suppliers WHERE id=?",(supplier,)).fetchone()
        if not vendor:
            raise ValueError("Choose a supplier.")
        po=c.execute("""INSERT INTO purchase_orders(supplier,vendor,due,created,operator,note)
            VALUES(?,?,?,?,?,?)""",(supplier,vendor[0],due,db._now(),operator,note)).lastrowid
        for pid,(qty,cost) in lines.items():
            positive(qty)
            product=c.execute("SELECT name FROM products WHERE id=?",(pid,)).fetchone()
            if not product:
                raise ValueError("Unknown product.")
            c.execute("INSERT INTO purchase_order_lines(po,product,name,ordered,cost) VALUES(?,?,?,?,?)",
                      (po,pid,product[0],qty,amount(cost)))
        return po


def outstanding():
    return rows("""SELECT p.id,p.vendor,p.due,p.created,p.note,l.product,l.name,l.ordered,
        l.received,l.cost,CASE WHEN p.closed THEN 0 ELSE l.ordered-l.received END AS remaining,
        CASE WHEN l.received=l.ordered THEN 'Received' WHEN p.closed THEN 'Closed'
        WHEN l.received>0 THEN 'Partial' ELSE 'Open' END AS status
        FROM purchase_orders p JOIN purchase_order_lines l ON l.po=p.id
        ORDER BY p.id DESC,l.name""")


def close_order(po, operator):
    with transaction() as c:
        updated=c.execute("""UPDATE purchase_orders SET closed=1,note=note||? WHERE id=? AND closed=0
            AND EXISTS(SELECT 1 FROM purchase_order_lines WHERE po=? AND ordered>received)""",
            (" | Balance closed by "+operator+" "+db._now(),po,po))
        if not updated.rowcount:
            raise ValueError("There is no open balance.")


def receipts(po):
    """Posted partial/full receipt lines for one purchase order, oldest first."""
    try:
        po_id = int(po)
    except (TypeError, ValueError):
        return []
    return rows("""SELECT p.id AS purchase_id,p.purchase_date,p.invoice_ref,p.payment_mode,
        p.product_name,p.quantity,p.total_amount,l.name AS order_name,gr.operator
        FROM goods_receipts gr
        JOIN purchases p ON p.id=gr.purchase_id
        JOIN purchase_order_lines l ON l.po=gr.po AND l.product=gr.product
        WHERE gr.po=? ORDER BY p.id""", (po_id,))


def receive(po, quantities, ref, mode, operator, request_id=None):
    ref=ref.strip()
    if not quantities or not ref or mode not in ("Cash","UPI"):
        raise ValueError("Enter the supplier invoice and quantities, then choose Cash or UPI.")
    quantities=_receipt_quantities(quantities)
    request_id=_receipt_request_key(request_id)
    try:
        po_id=int(po)
    except (TypeError, ValueError):
        raise ValueError("Order unavailable or closed.")
    payload=(_receipt_payload(po_id,quantities,ref,mode,operator)
             if request_id is not None else None)
    with transaction() as c:
        if request_id is not None:
            prior=c.execute("SELECT payload,purchase_ids FROM purchase_receipt_requests WHERE request_id=?",
                            (request_id,)).fetchone()
            if prior:
                if prior["payload"]!=payload:
                    raise ValueError("Receipt request identifier was already used for different details.")
                return json.loads(prior["purchase_ids"])
        order=c.execute("SELECT * FROM purchase_orders WHERE id=? AND closed=0",(po_id,)).fetchone()
        if not order:
            raise ValueError("Order unavailable or closed.")
        sid=order["supplier"]
        if not c.execute("SELECT 1 FROM suppliers WHERE id=?",(sid,)).fetchone():
            raise ValueError("Supplier no longer exists.")
        if c.execute("SELECT 1 FROM purchases WHERE supplier_id=? AND lower(trim(invoice_ref))=lower(?)",(sid,ref)).fetchone():
            raise ValueError("Duplicate supplier invoice. Include all delivered lines in one receipt.")
        now=db._now()
        ids=[]
        for pid,qty in quantities.items():
            line=c.execute("""SELECT l.*,p.category,p.quantity,p.name AS current_name
                FROM purchase_order_lines l JOIN products p ON p.id=l.product
                WHERE po=? AND product=?""",(po_id,pid)).fetchone()
            if not line or line["current_name"]!=line["name"] or qty>line["ordered"]-line["received"]:
                raise ValueError("Check the product and remaining order quantity.")
            total=line["cost"]*qty/100
            purchase=c.execute("""INSERT INTO purchases(supplier_name,supplier_id,product_id,product_name,
                category,quantity,free_qty,purchase_price,discount,total_amount,invoice_ref,purchase_date,remarks,payment_mode)
                VALUES(?,?,?,?,?,?,0,?,0,?,?,?,?,?)""",(order["vendor"],sid,pid,line["name"],line["category"],
                qty,line["cost"]/100,total,ref,now,f"PO-{po_id}",mode)).lastrowid
            c.execute("UPDATE products SET quantity=quantity+?,updated_at=? WHERE id=?",(qty,now,pid))
            c.execute("""INSERT INTO stock_history(item_type,source_table,source_id,product_name,change_qty,
                balance_after,reason,ref_type,ref_id,created_at,created_by)
                VALUES('product','products',?,?,?,?,'Purchase','purchase',?,?,?)""",
                (pid,line["name"],qty,line["quantity"]+qty,purchase,now,operator))
            db._post_purchase_ledger(c,purchase,sid,total,mode,ref,now,operator)
            c.execute("UPDATE purchase_order_lines SET received=received+? WHERE po=? AND product=?",(qty,po_id,pid))
            c.execute("INSERT INTO goods_receipts VALUES(?,?,?,?,?,?)",(purchase,po_id,sid,ref,pid,operator))
            ids.append(purchase)
        if request_id is not None:
            c.execute("INSERT INTO purchase_receipt_requests(request_id,payload,purchase_ids) VALUES(?,?,?)",
                      (request_id,payload,json.dumps(ids)))
        return ids


def transfer(pid, source, destination, qty, operator, note=""):
    positive(qty)
    source,destination=(s.strip().upper() for s in (source,destination))
    if not source or not destination or source==destination:
        raise ValueError("Choose two different locations.")
    with transaction() as c:
        product=c.execute("SELECT name,quantity FROM products WHERE id=?",(pid,)).fetchone()
        if not product:
            raise ValueError("Product unavailable.")
        now=db._now()
        move=c.execute("INSERT INTO warehouse_moves(product,name,source,destination,units,operator,created,note) VALUES(?,?,?,?,?,?,?,?)",
                       (pid,product[0],source,destination,qty,operator,now,note)).lastrowid
        for location,delta in [(source,-qty),(destination,qty)]:
            if location=="SHOP":
                balance=product[1]+delta
                if balance<0:
                    raise ValueError("Insufficient shop stock.")
                c.execute("UPDATE products SET quantity=?,updated_at=? WHERE id=?",(balance,now,pid))
                c.execute("""INSERT INTO stock_history(item_type,source_table,source_id,product_name,change_qty,
                    balance_after,reason,ref_type,ref_id,created_at,created_by)
                    VALUES('product','products',?,?,?,?,?,'transfer',?,?,?)""",
                    (pid,product[0],delta,balance,source+" to "+destination,move,now,operator))
            else:
                row=c.execute("SELECT units FROM warehouse_balances WHERE product=? AND location=?",(pid,location)).fetchone()
                balance=(row[0] if row else 0)+delta
                if balance<0:
                    raise ValueError("Insufficient stock at "+location)
                if balance:
                    c.execute("INSERT OR REPLACE INTO warehouse_balances VALUES(?,?,?)",(pid,location,balance))
                else:
                    c.execute("DELETE FROM warehouse_balances WHERE product=? AND location=?",(pid,location))
        return move


def record_tax(purchase, cgst, sgst, igst, operator):
    values=[amount(x) for x in (cgst,sgst,igst)]
    if values[2] and sum(values[:2]):
        raise ValueError("Choose integrated tax or central and state tax.")
    with transaction() as c:
        row=c.execute("SELECT quantity,total_amount FROM purchases WHERE id=?",(purchase,)).fetchone()
        if not row or sum(values)>abs(db._paise(row["total_amount"])):
            raise ValueError("Tax exceeds the recorded line amount.")
        if (row["quantity"] or 0) < 0 or c.execute(
                "SELECT 1 FROM purchase_returns WHERE return_purchase_id=?", (purchase,)).fetchone():
            raise ValueError("Tax on a purchase return is derived from the original purchase.")
        c.execute("""INSERT INTO purchase_tax
            (purchase_id,central,state,integrated,operator,updated,derived_from)
            VALUES(?,?,?,?,?,?,0)
            ON CONFLICT(purchase_id) DO UPDATE SET
              central=excluded.central, state=excluded.state,
              integrated=excluded.integrated, operator=excluded.operator,
              updated=excluded.updated, derived_from=0""",
            (purchase, *values, operator, db._now()))
        _sync_return_taxes_on(c, purchase, operator)


def inward(start,end):
    if date.fromisoformat(start)>date.fromisoformat(end):
        raise ValueError("Check the date range.")
    return rows("""SELECT p.id,p.purchase_date,p.supplier_name,p.invoice_ref,p.product_name,
        p.total_amount,p.quantity,t.central,t.state,t.integrated,t.updated,
        t.derived_from,pr.purchase_id AS return_of,ot.updated AS original_tax_updated
        FROM purchases p
        LEFT JOIN purchase_tax t ON t.purchase_id=p.id
        LEFT JOIN purchase_returns pr ON pr.return_purchase_id=p.id
        LEFT JOIN purchase_tax ot ON ot.purchase_id=pr.purchase_id
        WHERE substr(p.purchase_date,1,10) BETWEEN ? AND ? ORDER BY p.id DESC""",(start,end))


def tax_status(row):
    """Operator-facing label explaining how a purchase line's tax was set."""
    return_of = row.get("return_of")
    if return_of:
        if row.get("derived_from"):
            return f"Derived from purchase #{return_of}"
        if row.get("updated") is not None:
            return f"Return tax entered (legacy) #{return_of}"
        if row.get("original_tax_updated") is None:
            return f"Awaiting original tax (#{return_of})"
        return f"Derived tax missing (#{return_of})"
    if (row.get("quantity") or 0) < 0:
        return "Return not linked"
    return "Entered" if row.get("updated") is not None else "Missing tax breakdown"


def tax_review_reasons(row):
    """Clear discrepancy signals for purchase-tax reconciliation."""
    reasons = []
    return_of = row.get("return_of")
    if return_of:
        if row.get("original_tax_updated") is None:
            if row.get("updated") is None:
                reasons.append(f"Return awaits original purchase tax (#{return_of})")
            else:
                reasons.append(
                    f"Return tax recorded but original purchase #{return_of} has no tax")
        elif not row.get("derived_from"):
            reasons.append(
                f"Return tax is not derived from original purchase #{return_of}")
    elif (row.get("quantity") or 0) < 0:
        reasons.append("Return entry is not linked to a purchase return")
    elif row.get("updated") is None:
        reasons.append("Missing tax breakdown")
    if row.get("updated") is not None:
        values = [int(row.get(k) or 0) for k in ("central", "state", "integrated")]
        if sum(values) > abs(db._paise(row.get("total_amount") or 0)):
            reasons.append("Recorded tax exceeds line amount")
        if values[0] != values[1]:
            reasons.append("CGST and SGST amounts differ")
        if values[2] and (values[0] or values[1]):
            reasons.append("IGST recorded with CGST/SGST")
    return reasons


def summarize_inward(line_rows):
    """Aggregate purchase/return tax lines without hiding review signals."""
    summary = {
        "lines": len(line_rows), "pending": 0, "entered": 0, "derived": 0,
        "awaiting": 0, "manual_returns": 0, "returns": 0, "flagged": 0,
        "purchase_gross_paise": 0, "return_gross_paise": 0,
        "totals_paise": [0, 0, 0], "return_totals_paise": [0, 0, 0],
    }
    for row in line_rows:
        gross = db._paise(row.get("total_amount") or 0)
        return_of = row.get("return_of")
        is_return = bool(return_of) or (row.get("quantity") or 0) < 0 or gross < 0
        if is_return:
            summary["returns"] += 1
            summary["return_gross_paise"] += abs(gross)
        else:
            summary["purchase_gross_paise"] += gross
        if return_of:
            if row.get("derived_from"):
                summary["derived"] += 1
            elif row.get("updated") is not None:
                summary["manual_returns"] += 1
            if row.get("original_tax_updated") is None:
                summary["awaiting"] += 1
        if row.get("updated") is None:
            summary["pending"] += 1
        elif not is_return:
            summary["entered"] += 1
        if row.get("updated") is not None:
            sign = -1 if is_return else 1
            values = [sign * int(row.get(k) or 0)
                      for k in ("central", "state", "integrated")]
            for index, value in enumerate(values):
                summary["totals_paise"][index] += value
                if is_return:
                    summary["return_totals_paise"][index] += value
        if tax_review_reasons(row):
            summary["flagged"] += 1
    return summary


def purchase_tax_summary(start, end):
    return summarize_inward(inward(start, end))


from authorization import protect_desktop_database as protect_desktop_service
protect_desktop_service(globals())


