"""Optional lot and serial stock. All writes use the caller's transaction."""


def initialize(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS stock_manager_actions (
        request_id TEXT PRIMARY KEY, actor_id INTEGER NOT NULL, operation TEXT NOT NULL,
        payload_hash TEXT NOT NULL, result TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS tracking_modes (
        product_id INTEGER PRIMARY KEY, mode TEXT NOT NULL
        CHECK(mode IN ('batch','serial')))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS stock_lots (
        id INTEGER PRIMARY KEY, product_id INTEGER NOT NULL,
        label TEXT NOT NULL COLLATE NOCASE, quantity INTEGER NOT NULL CHECK(quantity>=0),
        UNIQUE(product_id,label))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS stock_lot_expiry (
        lot_id INTEGER PRIMARY KEY REFERENCES stock_lots(id) ON DELETE CASCADE,
        expiry_date TEXT NOT NULL)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS lot_movements (
        id INTEGER PRIMARY KEY, lot_id INTEGER NOT NULL, delta INTEGER NOT NULL,
        reference_type TEXT NOT NULL, reference_id INTEGER NOT NULL)""")
    conn.execute("""CREATE TRIGGER IF NOT EXISTS tracked_product_balance
        AFTER UPDATE OF quantity ON products
        WHEN EXISTS(SELECT 1 FROM tracking_modes WHERE product_id=NEW.id)
        AND NEW.quantity != (SELECT COALESCE(SUM(quantity),0) FROM stock_lots
                             WHERE product_id=NEW.id)
        BEGIN SELECT RAISE(ABORT,'Tracked stock must be updated through lot movements'); END""")
    conn.execute("""CREATE TRIGGER IF NOT EXISTS tracked_product_delete
        BEFORE DELETE ON products WHEN EXISTS(
            SELECT 1 FROM tracking_modes WHERE product_id=OLD.id)
        BEGIN SELECT RAISE(ABORT,'Tracked products cannot be deleted'); END""")


def mode(conn, product_id):
    row = conn.execute("SELECT mode FROM tracking_modes WHERE product_id=?",
                       (product_id,)).fetchone()
    return row[0] if row else None


def configure(conn, product_id, tracking_mode, opening_lots=()):
    """Enable tracking with an explicit opening breakdown matching current stock."""
    if tracking_mode not in ("batch", "serial") or mode(conn, product_id):
        raise ValueError("Invalid or already configured tracking mode.")
    product = conn.execute("SELECT quantity FROM products WHERE id=?", (product_id,)).fetchone()
    if not product:
        raise ValueError("Product not found.")
    lots = list(opening_lots)
    if any(not isinstance(q, int) or isinstance(q, bool) or q <= 0
           or not str(label).strip() or (tracking_mode == "serial" and q != 1)
           for label, q in lots):
        raise ValueError("Invalid opening lot or serial quantity.")
    if sum(q for _, q in lots) != product[0]:
        raise ValueError("Opening lots must equal current product stock.")
    labels = [str(label).strip().casefold() for label, _ in lots]
    if len(labels) != len(set(labels)):
        raise ValueError("Duplicate lot or serial.")
    conn.execute("INSERT INTO tracking_modes VALUES(?,?)", (product_id, tracking_mode))
    for label, qty in lots:
        cur = conn.execute("INSERT INTO stock_lots(product_id,label,quantity) VALUES(?,?,?)",
                           (product_id, str(label).strip(), qty))
        _movement(conn, cur.lastrowid, qty, "opening", product_id)


def _movement(conn, lot_id, delta, reference_type, reference_id):
    conn.execute("INSERT INTO lot_movements(lot_id,delta,reference_type,reference_id) VALUES(?,?,?,?)",
                 (lot_id, delta, reference_type, reference_id))


def receive(conn, product_id, label, qty, reference_type, reference_id):
    tracking_mode = mode(conn, product_id)
    if not tracking_mode:
        return
    if not isinstance(qty, int) or isinstance(qty, bool) or qty <= 0 or not str(label or "").strip():
        raise ValueError("A lot label and positive whole quantity are required.")
    label = str(label).strip()
    row = conn.execute("SELECT id,quantity FROM stock_lots WHERE product_id=? AND label=?",
                       (product_id, label)).fetchone()
    if tracking_mode == "serial" and (qty != 1 or row):
        raise ValueError("Serial numbers must be unique and received individually.")
    if row:
        lot_id = row[0]
        conn.execute("UPDATE stock_lots SET quantity=quantity+? WHERE id=?", (qty, lot_id))
    else:
        lot_id = conn.execute("INSERT INTO stock_lots(product_id,label,quantity) VALUES(?,?,?)",
                              (product_id, label, qty)).lastrowid
    _movement(conn, lot_id, qty, reference_type, reference_id)


def issue(conn, product_id, lot_id, qty, reference_type, reference_id):
    if not mode(conn, product_id):
        return
    if not isinstance(qty, int) or isinstance(qty, bool) or qty <= 0:
        raise ValueError("Invalid tracked quantity.")
    row = conn.execute("SELECT id,quantity FROM stock_lots WHERE id=? AND product_id=?",
                       (lot_id, product_id)).fetchone()
    if not row or row[1] < qty:
        raise ValueError("Select a lot with sufficient stock.")
    conn.execute("UPDATE stock_lots SET quantity=quantity-? WHERE id=?", (qty, row[0]))
    _movement(conn, row[0], -qty, reference_type, reference_id)


def restore_sale(conn, product_id, bill_item_id, qty, reference_id):
    if not mode(conn, product_id):
        return
    rows = conn.execute("""SELECT lot_id,-delta FROM lot_movements
        WHERE reference_type='sale' AND reference_id=?""", (bill_item_id,)).fetchall()
    if len(rows) != 1:
        raise ValueError("Original tracked sale movement is missing or ambiguous.")
    lot_id, sold = rows[0]
    restored = conn.execute("""SELECT COALESCE(SUM(delta),0) FROM lot_movements
        WHERE lot_id=? AND reference_type='sale_return' AND reference_id=?""",
                            (lot_id, bill_item_id)).fetchone()[0]
    if not isinstance(qty, int) or qty <= 0 or restored + qty > sold:
        raise ValueError("Tracked return exceeds the original sale.")
    conn.execute("UPDATE stock_lots SET quantity=quantity+? WHERE id=?", (qty, lot_id))
    _movement(conn, lot_id, qty, "sale_return", bill_item_id)


def available(conn, product_id):
    return [dict(row) for row in conn.execute("""SELECT id,label,quantity FROM stock_lots
        WHERE product_id=? AND quantity>0 ORDER BY label""", (product_id,)).fetchall()]


def bill_has_tracking(conn, bill_id):
    return bool(conn.execute("""SELECT 1 FROM bill_items i JOIN tracking_modes t
        ON t.product_id=i.product_id WHERE i.bill_id=?
        AND COALESCE(i.item_type,'product')='product' LIMIT 1""", (bill_id,)).fetchone())


def return_purchase(conn, product_id, purchase_id, lot_id, qty):
    if not mode(conn, product_id):
        return
    received = conn.execute("""SELECT COALESCE(SUM(delta),0) FROM lot_movements
        WHERE lot_id=? AND reference_type='purchase' AND reference_id=?""",
                            (lot_id, purchase_id)).fetchone()[0]
    returned = conn.execute("""SELECT -COALESCE(SUM(delta),0) FROM lot_movements
        WHERE lot_id=? AND reference_type='purchase_return' AND reference_id=?""",
                            (lot_id, purchase_id)).fetchone()[0]
    if not received or qty > received - returned:
        raise ValueError("Select a lot from the original purchase with sufficient remaining quantity.")
    issue(conn, product_id, lot_id, qty, "purchase_return", purchase_id)


def purchase_lots(conn, purchase_id):
    """Available quantities from the original receipt, by lot."""
    return [dict(row) for row in conn.execute("""SELECT l.id,l.label,
        MIN(l.quantity,SUM(CASE WHEN m.reference_type='purchase' THEN m.delta
            ELSE m.delta END)) AS quantity
        FROM stock_lots l JOIN lot_movements m ON m.lot_id=l.id
        WHERE m.reference_id=? AND m.reference_type IN ('purchase','purchase_return')
        GROUP BY l.id HAVING quantity>0 ORDER BY l.label""", (purchase_id,)).fetchall()]
