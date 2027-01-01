"""Local sales documents. Only invoice conversion moves stock."""
from contextlib import contextmanager
from datetime import date
from decimal import Decimal
from pathlib import Path
import json
import database as db
from authorization import check_legacy_transaction


def initialize(c):
    c.execute("""CREATE TABLE IF NOT EXISTS sales_orders(
        id INTEGER PRIMARY KEY AUTOINCREMENT, customer TEXT NOT NULL,
        phone TEXT NOT NULL, due TEXT NOT NULL, lines TEXT NOT NULL,
        stage TEXT NOT NULL, created TEXT NOT NULL, operator TEXT NOT NULL,
        invoice INTEGER UNIQUE, updated TEXT NOT NULL, note TEXT NOT NULL,
        revision INTEGER NOT NULL DEFAULT 1)""")
    c.execute("""CREATE TABLE IF NOT EXISTS sales_order_events(
        id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER NOT NULL,
        event TEXT NOT NULL, operator TEXT NOT NULL, happened TEXT NOT NULL,
        details TEXT NOT NULL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS sales_order_dispatches(
        id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER NOT NULL,
        bill_id INTEGER NOT NULL, operator TEXT NOT NULL, dispatched_at TEXT NOT NULL,
        note TEXT NOT NULL DEFAULT '', request_id TEXT UNIQUE,
        request_payload TEXT NOT NULL DEFAULT '')""")
    c.execute("""CREATE TABLE IF NOT EXISTS sales_order_dispatch_lines(
        dispatch_id INTEGER NOT NULL, product_id INTEGER NOT NULL,
        quantity INTEGER NOT NULL CHECK(quantity>0),
        PRIMARY KEY(dispatch_id,product_id))""")


@contextmanager
def transaction():
    c = db.get_connection()
    try:
        c.execute("BEGIN IMMEDIATE")
        check_legacy_transaction(c)
        yield c
        c.commit()
    except Exception:
        try:
            c.rollback()
        except Exception:
            pass
        raise
    finally:
        c.close()


def _normalize_quantities(quantities):
    if not isinstance(quantities, dict) or not quantities:
        raise ValueError("Enter at least one dispatch quantity.")
    result = {}
    for raw_pid, qty in quantities.items():
        if isinstance(raw_pid, bool):
            raise ValueError("Unknown product on this order.")
        try:
            pid = int(raw_pid)
        except (TypeError, ValueError):
            raise ValueError("Unknown product on this order.")
        if pid in result:
            raise ValueError("Duplicate product in dispatch quantities.")
        if type(qty) is not int or qty < 1:
            raise ValueError("Enter a positive whole dispatch quantity.")
        result[pid] = qty
    return result


def _request_key(request_id):
    if request_id is None:
        return None
    if not isinstance(request_id, str) or not request_id.strip() or len(request_id) > 128:
        raise ValueError("Invalid dispatch request identifier.")
    return request_id.strip()


def _dispatch_payload(order_id, quantities, user, note):
    return json.dumps({
        "order_id": int(order_id),
        "operator": user or "",
        "quantities": {str(pid): qty for pid, qty in sorted(quantities.items())},
        "note": note or "",
    }, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _dispatch_map(c, order_id):
    rows = c.execute("""SELECT l.product_id, COALESCE(SUM(l.quantity),0) AS quantity
        FROM sales_order_dispatch_lines l
        JOIN sales_order_dispatches d ON d.id=l.dispatch_id
        WHERE d.order_id=? GROUP BY l.product_id""", (order_id,)).fetchall()
    return {int(r["product_id"]): int(r["quantity"] or 0) for r in rows}


def _decorate(doc, shipped, legacy_complete=False):
    ordered = dispatched = remaining = 0
    for line in doc["lines"]:
        qty = int(line.get("quantity") or 0)
        shipped_qty = (qty if legacy_complete and not shipped else
                       int(shipped.get(int(line["product_id"]), 0)))
        shipped_qty = max(0, min(qty, shipped_qty))
        line["dispatched"] = shipped_qty
        line["remaining"] = qty - shipped_qty
        ordered += qty
        dispatched += shipped_qty
        remaining += qty - shipped_qty
    doc["ordered_units"] = ordered
    doc["dispatched_units"] = dispatched
    doc["remaining_units"] = remaining
    doc["dispatch_status"] = ("Complete" if ordered and not remaining else
                              "Partial" if dispatched else "Pending")
    return doc


def event(c, number, action, user, extra=None):
    row = dict(c.execute("SELECT * FROM sales_orders WHERE id=?", (number,)).fetchone())
    if extra is not None:
        row["event"] = extra
    c.execute("INSERT INTO sales_order_events(order_id,event,operator,happened,details) VALUES(?,?,?,?,?)",
              (number, action, user, db._now(), json.dumps(row)))


def get(c, number):
    row = c.execute("SELECT * FROM sales_orders WHERE id=?", (number,)).fetchone()
    if not row:
        raise ValueError("Document not found.")
    result = dict(row)
    result["lines"] = json.loads(result["lines"])
    return _decorate(result, _dispatch_map(c, result["id"]), result["stage"] == "Dispatched")


def documents():
    c = db.get_connection()
    try:
        rows = c.execute("""SELECT o.*, b.bill_no,b.bill_status,b.deleted,b.bill_id AS linked
            FROM sales_orders o LEFT JOIN bills b ON b.bill_id=o.invoice ORDER BY o.id DESC""").fetchall()
        shipped = {}
        for row in c.execute("""SELECT d.order_id,l.product_id,COALESCE(SUM(l.quantity),0) AS quantity
                FROM sales_order_dispatch_lines l
                JOIN sales_order_dispatches d ON d.id=l.dispatch_id
                GROUP BY d.order_id,l.product_id"""):
            shipped.setdefault(int(row["order_id"]), {})[int(row["product_id"])] = int(row["quantity"] or 0)
        result = []
        for row in rows:
            doc = dict(row)
            stage = doc["stage"]
            doc["lines"] = json.loads(doc["lines"])
            _decorate(doc, shipped.get(int(doc["id"]), {}), stage == "Dispatched")
            if doc["invoice"] and (not doc["linked"] or doc["deleted"] or doc["bill_status"] == "Cancelled"):
                doc["stage"] = "Voided"
            result.append(doc)
        return result
    finally:
        c.close()


def total(lines):
    return sum(i["quantity"] * i["expected_paise"] for i in lines)


def save(customer, phone, due, quantities, user, note="", existing=None):
    if not customer.strip() or not quantities:
        raise ValueError("Enter a customer and add at least one product.")
    if due:
        due = date.fromisoformat(due).isoformat()
    with transaction() as c:
        lines = []
        for pid, qty in quantities.items():
            if type(qty) is not int or qty < 1:
                raise ValueError("Enter a positive whole quantity.")
            p = c.execute("SELECT * FROM products WHERE id=?", (pid,)).fetchone()
            if not p:
                raise ValueError("Product no longer exists. Reload the catalog.")
            price = Decimal(str(p["selling_price"])) * 100
            if not price.is_finite() or price < 0 or price != int(price):
                raise ValueError("Check the product price.")
            lines.append(dict(product_id=pid, product_name=p["name"], quantity=qty,
                              product_code=p["product_code"] or "", expected_paise=int(price),
                              hsn=p["hsn"] or "", tax_rate=float(p["tax_rate"] or 0)))
        data = (customer.strip(), phone.strip(), due, json.dumps(lines), note.strip(), db._now())
        if existing:
            number = existing["id"]
            changed = c.execute("""UPDATE sales_orders SET customer=?,phone=?,due=?,lines=?,note=?,
                updated=?,revision=revision+1 WHERE id=? AND revision=? AND stage='Quotation'""",
                (*data, number, existing["revision"]))
            if not changed.rowcount:
                raise ValueError("Quotation changed. Reopen it before editing.")
        else:
            number = c.execute("""INSERT INTO sales_orders
                (customer,phone,due,lines,note,updated,stage,created,operator)
                VALUES(?,?,?,?,?,?,'Quotation',?,?)""", (*data, db._now(), user)).lastrowid
        event(c, number, "Revised" if existing else "Quotation", user)
        return number


def _active_bill(c, bill_id):
    return bool(bill_id and c.execute(
        "SELECT 1 FROM bills WHERE bill_id=? AND COALESCE(deleted,0)=0 "
        "AND COALESCE(bill_status,'') NOT IN ('Cancelled','Return')",
        (bill_id,)).fetchone())


def _apply_dispatch(c, row, quantities, user, note, request_id):
    if not _active_bill(c, row["invoice"]):
        raise ValueError("Invoice is no longer available for dispatch.")
    lines = {int(line["product_id"]): line for line in row["lines"]}
    for pid, qty in quantities.items():
        line = lines.get(pid)
        if not line:
            raise ValueError("Product is not on this order.")
        remaining = int(line["remaining"])
        if qty > remaining:
            raise ValueError(f"Only {remaining} unit(s) of {line['product_name']} remain to dispatch.")
    now = db._now()
    payload = _dispatch_payload(row["id"], quantities, user, note) if request_id is not None else ""
    dispatch_id = c.execute("""INSERT INTO sales_order_dispatches
        (order_id,bill_id,operator,dispatched_at,note,request_id,request_payload)
        VALUES(?,?,?,?,?,?,?)""",
        (row["id"], row["invoice"], user, now, note, request_id, payload)).lastrowid
    for pid, qty in quantities.items():
        c.execute("INSERT INTO sales_order_dispatch_lines(dispatch_id,product_id,quantity) VALUES(?,?,?)",
                  (dispatch_id, pid, qty))
    remaining_after = row["remaining_units"] - sum(quantities.values())
    new_stage = "Dispatched" if remaining_after == 0 else "Partial"
    changed = c.execute("""UPDATE sales_orders SET stage=?,updated=?,revision=revision+1
        WHERE id=? AND revision=?""", (new_stage, now, row["id"], row["revision"]))
    if not changed.rowcount:
        raise ValueError("Action unavailable for this document. Refresh and check its status.")
    action = "Dispatched" if remaining_after == 0 else "Partial dispatch"
    event(c, row["id"], action, user, {
        "quantities": {str(pid): qty for pid, qty in sorted(quantities.items())},
        "request_id": request_id, "remaining_units": remaining_after})
    return get(c, row["id"])


def advance(doc, target, user):
    allowed = {"Quotation": ("Confirmed", "Cancelled"), "Confirmed": ("Cancelled",),
               "Invoiced": ("Dispatched",), "Partial": ("Dispatched",)}
    with transaction() as c:
        row = get(c, doc["id"])
        if row["revision"] != doc["revision"] or target not in allowed.get(row["stage"], ()):
            raise ValueError("Action unavailable for this document. Refresh and check its status.")
        if target == "Dispatched":
            if not _active_bill(c, row["invoice"]):
                raise ValueError("Invoice is no longer available for dispatch.")
            quantities = {int(line["product_id"]): int(line["remaining"])
                          for line in row["lines"] if int(line["remaining"]) > 0}
            if not quantities:
                raise ValueError("No remaining quantity to dispatch.")
            return _apply_dispatch(c, row, quantities, user, "", None)
        c.execute("UPDATE sales_orders SET stage=?,updated=?,revision=revision+1 WHERE id=?",
                  (target, db._now(), row["id"]))
        event(c, row["id"], target, user)


def dispatch(doc, quantities, user, note="", request_id=None):
    """Record a partial or complete dispatch against an already-invoiced order."""
    quantities = _normalize_quantities(quantities)
    if note is None:
        note = ""
    if not isinstance(note, str):
        raise ValueError("Dispatch note must be text.")
    note = note.strip()
    request_id = _request_key(request_id)
    if not isinstance(doc, dict) or "id" not in doc:
        raise ValueError("Select an order first.")
    try:
        order_id = int(doc["id"])
    except (TypeError, ValueError):
        raise ValueError("Select an order first.")
    payload = _dispatch_payload(order_id, quantities, user, note) if request_id is not None else None
    with transaction() as c:
        if request_id is not None:
            prior = c.execute("SELECT request_payload FROM sales_order_dispatches WHERE request_id=?",
                              (request_id,)).fetchone()
            if prior:
                if prior["request_payload"] != payload:
                    raise ValueError("Dispatch request identifier was already used for different details.")
                return get(c, order_id)
        row = get(c, order_id)
        if (doc.get("revision") is None or row["revision"] != doc["revision"]
                or row["stage"] not in ("Invoiced", "Partial")):
            raise ValueError("Action unavailable for this document. Refresh and check its status.")
        return _apply_dispatch(c, row, quantities, user, note, request_id)


def invoice(doc, mode, user):
    if mode not in ("Cash","UPI"):
        raise ValueError("Choose Cash or UPI.")
    with transaction() as c:
        row = get(c, doc["id"])
        if row["revision"] != doc["revision"] or row["stage"] != "Confirmed":
            raise ValueError("Refresh and select a confirmed order.")
        items = []
        for line in row["lines"]:
            p = c.execute("SELECT * FROM products WHERE id=?", (line["product_id"],)).fetchone()
            if not p:
                raise ValueError("Product no longer available.")
            items.append(dict(line, item_type="product", purchase_price=p["purchase_price"],
                              selling_price=line["expected_paise"]/100, mrp=p["mrp"] or p["selling_price"],
                              category=p["category"] or ""))
    amount = total(row["lines"])/100
    bill, error = db.create_bill(row["customer"], items, mode, row["phone"], created_by=user,
        cash_amount=amount if mode=="Cash" else 0, upi_amount=amount if mode=="UPI" else 0,
        request_id=f"order:{row['id']}", request_context={"order": row["id"], "mode": mode},
        order_ref=(row["id"], row["revision"]))
    if error:
        raise ValueError(error)
    return bill


def attach(c, ref, bill, user):
    changed = c.execute("""UPDATE sales_orders SET stage='Invoiced',invoice=?,updated=?,revision=revision+1
        WHERE id=? AND revision=? AND stage='Confirmed' AND invoice IS NULL""", (bill, db._now(), *ref))
    if not changed.rowcount:
        raise ValueError("Order already processed or changed.")
    event(c, ref[0], "Invoiced", user)


def _export_dispatch_summary(lines, stage):
    """Decorate copies for legacy dispatch documents without changing the caller."""
    copied = [dict(line) for line in lines]
    if stage not in ("Partial", "Dispatched"):
        return copied, 0, 0
    for line in copied:
        if "dispatched" not in line:
            line["dispatched"] = line["quantity"] if stage == "Dispatched" else 0
            line["remaining"] = max(0, line["quantity"] - line["dispatched"])
    return (copied, sum(int(line.get("dispatched") or 0) for line in copied),
            sum(int(line.get("remaining") or 0) for line in copied))


def export(doc, folder):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from datetime import datetime
    title = {"Quotation":"Quotation", "Confirmed":"Sales order", "Invoiced":"Order summary",
             "Partial":"Delivery challan", "Dispatched":"Delivery challan"}.get(doc["stage"])
    if not title:
        raise ValueError("Cannot issue a cancelled or voided document.")
    dispatch_stage = doc["stage"] in ("Partial", "Dispatched")
    lines, shipped_total, remaining_total = _export_dispatch_summary(doc["lines"], doc["stage"])
    book = Workbook()
    sheet = book.active
    sheet.title = title
    sheet.append([title, f"SO-{doc['id']:06d}", doc["updated"]])
    sheet.append(["Customer", doc["customer"], doc["phone"]])
    sheet.append(["Due", doc["due"], "Invoice", doc.get("bill_no") or "",
                  "Dispatch", f"{shipped_total}/{shipped_total+remaining_total}" if dispatch_stage else doc["stage"]])
    sheet.append(["Notes", doc["note"]])
    columns = ["Product", "Code", "HSN", "Qty", "Unit price", "Amount"]
    if dispatch_stage:
        columns += ["Dispatched", "Remaining"]
    sheet.append(columns)
    for line in lines:
        row = [line["product_name"], line["product_code"], line["hsn"], line["quantity"],
               line["expected_paise"]/100, total([line])/100]
        if dispatch_stage:
            row += [int(line.get("dispatched") or 0), int(line.get("remaining") or 0)]
        sheet.append(row)
    total_row = ["Total (INR)", None, None, None, None, total(doc["lines"])/100]
    if dispatch_stage:
        total_row += [shipped_total, remaining_total]
    sheet.append(total_row)
    sheet.append(["Received by (partial)" if doc["stage"] == "Partial"
                  else "Received by" if doc["stage"] == "Dispatched" else "Not a tax invoice"])
    for row in sheet:
        for cell in row:
            if isinstance(cell.value, str):
                cell.data_type = "s"
            if cell.row in (1,5):
                cell.font = Font(color="FFFFFF",bold=True)
                cell.fill = PatternFill("solid",fgColor="174365")
    for key, width in zip("ABCDEFGH",(34,24,24,14,16,18,14,14)):
        sheet.column_dimensions[key].width = width
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    path = Path(folder)/f"{title}_{doc['id']}_{datetime.now():%Y%m%d_%H%M%S_%f}.xlsx"
    book.save(path)
    return path


from authorization import protect_desktop_database as protect_desktop_service
protect_desktop_service(globals())
