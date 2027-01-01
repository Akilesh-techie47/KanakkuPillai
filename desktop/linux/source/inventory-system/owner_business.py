"""Bounded, read-only owner views of desktop business records."""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Query

# Stored records only. These views do not compute live closing or tax figures.
RECORDS = {
    "expenses": ("expenses", "id,date,category,description,amount", "category || ' ' || description"),
    "income": ("extra_income", "id,date,source,amount,payment_mode", "source"),
    "bank": ("bank_transactions", "id,month,year,txn_type,amount", "txn_type"),
    "closings": ("daily_closings", "id,day,opening_cash,cash_in,cash_out,expected_cash,"
                 "counted_cash,difference,locked", "day"),
    "services": ("services", "id,date,status,amount,advance", "status"),
    "recharge": ("recharge_records", "id,date,provider,amount,commission", "provider"),
    "xerox": ("xerox_bills", "id,bill_date,service_name,service_type,quantity,rate,subtotal",
              "service_name"),
    "damage": ("damage_returns", "id,date,product_name,quantity,loss_amount,dtype", "product_name"),
    "sales-orders": ("sales_orders", "id,created,due,stage,invoice,revision", "stage"),
    "purchase-orders": ("purchase_orders", "id,created,due,vendor,closed", "vendor"),
}


@contextmanager
def snapshot(db):
    conn = None
    try:
        conn = db.get_readonly_connection()
        conn.execute("BEGIN")
        yield conn
    except (sqlite3.Error, ValueError, OverflowError, TypeError, KeyError, AttributeError):
        raise HTTPException(503, "Business evidence unavailable.")
    finally:
        if conn is not None:
            conn.rollback()
            conn.close()


def envelope(rows, limit, key="id"):
    if len({r[key] for r in rows}) != len(rows):
        raise ValueError("Duplicate record identifiers.")
    more = len(rows) > limit
    rows = rows[:limit]
    encoded = json.dumps(rows, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return {"rows": rows, "next_before": rows[-1][key] if more else None,
            "version": hashlib.sha256(encoded.encode()).hexdigest(),
            "captured_at": datetime.now(timezone.utc).isoformat()}


def _order_entries(conn, record_id, before, limit):
    """Project one stored order and its dispatch evidence within the snapshot."""
    import sales_orders
    parent = conn.execute("SELECT length(lines) AS size FROM sales_orders WHERE id=?",
                          (record_id,)).fetchone()
    if not parent:
        raise HTTPException(404)
    if parent["size"] > 1048576:
        raise ValueError("Order detail exceeds the supported size.")
    doc = sales_orders.get(conn, record_id)
    lines = doc["lines"]
    if not isinstance(lines, list) or len(lines) > 10000:
        raise ValueError("Invalid order lines.")
    shipped = sales_orders._dispatch_map(conn, record_id)
    ordered = {int(line["product_id"]): int(line["quantity"]) for line in lines}
    if (any(q <= 0 for q in ordered.values()) or
            any(q < 0 or q > ordered.get(pid, 0) for pid, q in shipped.items())):
        raise ValueError("Dispatch quantities require review.")
    basis = ("Recorded dispatch" if shipped else
             "Legacy stage" if doc["stage"] == "Dispatched" else "No dispatch recorded")
    rows = []
    for line in lines:
        pid = int(line["product_id"])
        if pid < 1:
            raise ValueError("Invalid product reference.")
        rows.append({"id": pid, "product_name": line["product_name"],
                     "quantity": line["quantity"], "dispatched": line["dispatched"],
                     "remaining": line["remaining"],
                     "unit_price_paise": line["expected_paise"],
                     "tax_rate": line.get("tax_rate"), "dispatch_basis": basis})
    rows.sort(key=lambda r: r["id"], reverse=True)
    if len({r["id"] for r in rows}) != len(rows):
        raise ValueError("Duplicate order product.")
    return {**envelope([r for r in rows if before is None or r["id"] < before][:limit+1], limit),
            "scope": "Desktop order dispatch quantities. Legacy stage inference is labelled."}


def business_routes(db, authorize):
    router = APIRouter(prefix="/business")

    @router.get("/{domain}")
    def browse(domain: str, q: str = Query("", max_length=100),
               before: int | None = Query(None, gt=0),
               limit: int = Query(25, ge=1, le=50), session=Depends(authorize)):
        if domain not in ("purchases", "stock", "customers", "suppliers", "purchase-tax") and domain not in RECORDS:
            raise HTTPException(404)
        with snapshot(db) as conn:
            if domain == "purchase-tax":
                # Same source fields and review rules as the desktop inward report.
                sql = """SELECT p.id,p.purchase_date,p.invoice_ref,p.product_name,
                    p.total_amount,p.quantity,t.central,t.state,t.integrated,t.updated,
                    t.derived_from,pr.purchase_id AS return_of,ot.updated AS original_tax_updated
                    FROM purchases p LEFT JOIN purchase_tax t ON t.purchase_id=p.id
                    LEFT JOIN purchase_returns pr ON pr.return_purchase_id=p.id
                    LEFT JOIN purchase_tax ot ON ot.purchase_id=pr.purchase_id
                    WHERE (? IS NULL OR p.id<?) AND (?='' OR
                    instr(lower(coalesce(p.product_name,'')),lower(?))>0 OR
                    instr(lower(coalesce(p.invoice_ref,'')),lower(?))>0)
                    ORDER BY p.id DESC LIMIT ?"""
                args = (before, before, q, q, q, limit + 1)
            elif domain in RECORDS:
                table, columns, search = RECORDS[domain]
                sql = f"""SELECT {columns} FROM {table} WHERE (? IS NULL OR id<?)
                    AND (?='' OR instr(lower(coalesce({search},'')),lower(?))>0)
                    ORDER BY id DESC LIMIT ?"""
                args = (before, before, q, q, limit + 1)
            elif domain == "purchases":
                sql = """SELECT p.id,p.purchase_date,p.supplier_name,p.supplier_id,
                    p.product_name,p.quantity,p.free_qty,p.purchase_price,p.discount,
                    p.total_amount,p.invoice_ref,
                    COALESCE((SELECT SUM(r.quantity) FROM purchase_returns r
                              WHERE r.purchase_id=p.id),0) AS returned_quantity,
                    COALESCE((SELECT SUM(r.refund_amount) FROM purchase_returns r
                              WHERE r.purchase_id=p.id),0) AS returned_amount
                    FROM purchases p WHERE p.quantity>0 AND (? IS NULL OR p.id<?)
                    AND (?='' OR instr(lower(coalesce(p.product_name,'')),lower(?))>0
                      OR instr(lower(coalesce(p.supplier_name,'')),lower(?))>0
                      OR instr(lower(coalesce(p.invoice_ref,'')),lower(?))>0)
                    ORDER BY p.id DESC LIMIT ?"""
                args = (before, before, q, q, q, q, limit + 1)
            elif domain == "stock":
                sql = """SELECT p.id,p.name,p.category,p.quantity,t.mode AS tracking_mode,
                    CASE WHEN t.mode IS NULL THEN NULL ELSE
                    (SELECT COALESCE(SUM(l.quantity),0) FROM stock_lots l
                     WHERE l.product_id=p.id) END AS lot_quantity
                    FROM products p LEFT JOIN tracking_modes t ON t.product_id=p.id
                    WHERE (? IS NULL OR p.id<?) AND
                    (?='' OR instr(lower(p.name),lower(?))>0)
                    ORDER BY p.id DESC LIMIT ?"""
                args = (before, before, q, q, limit + 1)
            else:
                # Table names come exclusively from the fixed domain allowlist.
                sql = f"""SELECT id,name FROM {domain} WHERE (? IS NULL OR id<?)
                    AND (?='' OR instr(lower(name),lower(?))>0) ORDER BY id DESC LIMIT ?"""
                args = (before, before, q, q, limit + 1)
            rows = [dict(r) for r in conn.execute(sql, args)]
            if domain == "purchase-tax":
                import operations
                for row in rows:
                    row["tax_status"] = operations.tax_status(row)
                    row["review_reasons"] = operations.tax_review_reasons(row)
                scope = "Stored inward tax in paise. Review signals only. No filing validation."
            elif domain in ("customers", "suppliers"):
                kind = "customer" if domain == "customers" else "supplier"
                for row in rows:
                    net = db._posted_party_net_paise(conn, kind, row["id"])
                    row["signed_journal_paise"] = net
                    row["dues_paise"] = max(0, net)
                scope = "Posted AR/AP journal only. Dues clamp negative balances to zero."
            elif domain in RECORDS:
                scope = "Stored records only. No live totals or tax reconciliation are implied."
            elif domain == "purchases":
                scope = "Positive purchase lines with linked return totals."
            else:
                scope = "Product stock only. Lot totals are unknown for untracked products."
            return {**envelope(rows, limit), "scope": scope}

    @router.get("/{domain}/{record_id}/entries")
    def entries(domain: str, record_id: int, before: int | None = Query(None, gt=0),
                limit: int = Query(25, ge=1, le=50), session=Depends(authorize)):
        if record_id < 1:
            raise HTTPException(404)
        with snapshot(db) as conn:
            if domain == "sales-orders":
                return _order_entries(conn, record_id, before, limit)
            if domain == "purchase-orders":
                parent = conn.execute("SELECT 1 FROM purchase_orders WHERE id=?", (record_id,)).fetchone()
                sql = """SELECT l.product AS id,l.name AS product_name,l.ordered,l.received,
                    l.cost AS unit_cost_paise,CASE WHEN p.closed THEN 0 ELSE l.ordered-l.received END AS remaining,
                    CASE WHEN l.received=l.ordered THEN 'Received' WHEN p.closed THEN 'Closed'
                    WHEN l.received>0 THEN 'Partial' ELSE 'Open' END AS status
                    FROM purchase_order_lines l JOIN purchase_orders p ON p.id=l.po
                    WHERE l.po=? AND (? IS NULL OR l.product<?) ORDER BY l.product DESC LIMIT ?"""
            elif domain == "services":
                parent = conn.execute("SELECT 1 FROM services WHERE id=?", (record_id,)).fetchone()
                sql = """SELECT sp.id,p.name AS product_name,sp.quantity,sp.unit_price
                    FROM service_parts sp LEFT JOIN products p ON p.id=sp.product_id
                    WHERE sp.service_id=? AND (? IS NULL OR sp.id<?) ORDER BY sp.id DESC LIMIT ?"""
            elif domain == "purchases":
                parent = conn.execute("SELECT 1 FROM purchases WHERE id=? AND quantity>0",
                                      (record_id,)).fetchone()
                sql = """SELECT return_id AS id,return_date AS date,quantity,refund_amount,reason
                    FROM purchase_returns WHERE purchase_id=? AND (? IS NULL OR return_id<?)
                    ORDER BY return_id DESC LIMIT ?"""
            elif domain == "stock":
                parent = conn.execute("SELECT 1 FROM products WHERE id=?", (record_id,)).fetchone()
                sql = """SELECT id,label,quantity FROM stock_lots WHERE product_id=?
                    AND (? IS NULL OR id<?) ORDER BY id DESC LIMIT ?"""
            elif domain in ("customers", "suppliers"):
                customer = domain == "customers"
                parent = conn.execute(f"SELECT 1 FROM {domain} WHERE id=?", (record_id,)).fetchone()
                sql = ("""SELECT id,receipt_date AS date,amount,payment_mode,ref
                    FROM customer_receipts WHERE customer_id=? AND (? IS NULL OR id<?)
                    ORDER BY id DESC LIMIT ?""" if customer else
                       """SELECT id,payment_date AS date,amount,payment_mode,ref
                    FROM supplier_payments WHERE supplier_id=? AND (? IS NULL OR id<?)
                    ORDER BY id DESC LIMIT ?""")
            else:
                raise HTTPException(404)
            if not parent:
                raise HTTPException(404, "Record not found.")
            rows = [dict(r) for r in conn.execute(sql, (record_id, before, before, limit + 1))]
            return envelope(rows, limit)

    return router


from authorization import protect_desktop_database as protect_desktop_service
protect_desktop_service(globals())
