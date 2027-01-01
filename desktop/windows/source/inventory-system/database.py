"""
database.py  —  Yuva Inventory System v3.1
==========================================
* ALL row-returning functions return plain dict / list[dict]
* Full schema with all tables
* Compatibility wrappers for older page code
* Proper transactions, WAL mode, foreign keys
* Migration helpers for in-place upgrades
"""

import sqlite3, os, shutil, logging, sys
from datetime import datetime
from math import isfinite
from constants import CANDIDATE_DATA_DIR

# ── PATHS ─────────────────────────────────────────────────────────────────────
# Dev/unfrozen: runtime files live next to the source (tests and tooling rely
# on ./inventory.db). Frozen (PyInstaller EXE): the app may be installed
# under Program Files (read-only for standard users), so the database,
# backups and log MUST live in per-user %APPDATA% — matching the layout
# already promised by README/USER_MANUAL (%APPDATA%\YuvaInventory\...).
if getattr(sys, "frozen", False):
    BASE_DIR   = os.path.join(
        os.environ.get("APPDATA", os.path.expanduser("~")), CANDIDATE_DATA_DIR)
else:
    BASE_DIR   = os.path.dirname(os.path.abspath(__file__))
DB_PATH    = os.path.join(BASE_DIR, "inventory.db")
BACKUP_DIR = os.path.join(BASE_DIR, "backups")
LOG_PATH   = os.path.join(BASE_DIR, "app.log")

os.makedirs(BASE_DIR, exist_ok=True)
os.makedirs(BACKUP_DIR, exist_ok=True)

logging.basicConfig(
    filename=LOG_PATH, level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)

# ── CONNECTION ────────────────────────────────────────────────────────────────

def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def get_readonly_connection() -> sqlite3.Connection:
    """Open an existing database without creating it or changing journal mode."""
    from pathlib import Path
    uri = Path(DB_PATH).resolve().as_uri() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only=ON")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def _rows(conn, sql, params=()):
    """Execute SELECT → list[dict]."""
    c = conn.cursor()
    c.execute(sql, params)
    return [dict(r) for r in c.fetchall()]


def _one(conn, sql, params=()):
    """Execute SELECT → dict | None."""
    c = conn.cursor()
    c.execute(sql, params)
    r = c.fetchone()
    return dict(r) if r else None


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _today_str():
    """Local business date (YYYY-MM-DD) for 'today' comparisons.

    Uses the same OS-local clock as _now(), which stamps bill_date and
    every other transaction row, so the calendar day always matches how
    rows are stored (Asia/Kolkata on the shop machine). Never compare
    against SQLite date('now') — that is UTC and drops sales made
    between 00:00 and 05:30 IST.
    """
    return datetime.now().strftime("%Y-%m-%d")


class LockedDayError(ValueError):
    """Raised when a voucher targets a locked (closed) accounting day."""


def _locked_day_error(conn, date_str):
    """Return an actionable error when ``date_str`` is in a locked period.

    The ``daily_closings`` read runs on the caller's own connection, inside
    the caller's write transaction. Day closing/locking also takes a write
    lock, so a concurrent close and posting serialize: either the posting
    commits before the close (and is included in the closing figures) or it
    sees the committed lock and is refused.

    Same-day activity stays allowed, matching the established policy used by
    bills, receipts, payments and transfers.
    """
    if not date_str:
        return None
    try:
        day = str(date_str)[:10]
        if day >= _today_str():
            return None
        row = _one(conn, "SELECT MAX(day) AS d FROM daily_closings WHERE locked=1")
        last = (row or {}).get("d")
        if last and day <= str(last)[:10]:
            return (f"Date {day} falls in a locked closing period. "
                    "Reopen the day from Daily Closing before posting.")
        return None
    except Exception as e:
        logging.error(f"_locked_day_error: {e}")
        # Fail closed: never post into a day whose lock cannot be verified.
        return "Unable to verify the day lock; transaction refused for safety."


# ── SCHEMA ────────────────────────────────────────────────────────────────────

def initialize_database():
    try:
        conn = get_connection()
        c = conn.cursor()

        # ── users ──────────────────────────────────────────────────────────
        c.execute("""CREATE TABLE IF NOT EXISTS users (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            username      TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            role          TEXT DEFAULT 'admin',
            created_at    TEXT DEFAULT CURRENT_TIMESTAMP)""")
        # Additive migration. Existing identities and roles are preserved.
        if "auth_version" not in {r[1] for r in c.execute("PRAGMA table_info(users)")}:
            c.execute("ALTER TABLE users ADD COLUMN auth_version INTEGER NOT NULL DEFAULT 0")
        c.execute("""CREATE TRIGGER IF NOT EXISTS users_auth_version_changed
            AFTER UPDATE OF role,password_hash,username ON users
            WHEN OLD.role IS NOT NEW.role OR OLD.password_hash IS NOT NEW.password_hash
                 OR OLD.username IS NOT NEW.username
            BEGIN UPDATE users SET auth_version=OLD.auth_version+1 WHERE id=NEW.id; END""")

        # ── products ───────────────────────────────────────────────────────
        c.execute("""CREATE TABLE IF NOT EXISTS products (
            id                      INTEGER PRIMARY KEY AUTOINCREMENT,
            name                    TEXT NOT NULL,
            category                TEXT NOT NULL DEFAULT 'Other',
            company_name            TEXT DEFAULT '',
            quantity                INTEGER DEFAULT 0,
            purchase_quantity       INTEGER DEFAULT 0,
            free_quantity           INTEGER DEFAULT 0,
            purchase_price          REAL DEFAULT 0.0,
            selling_price           REAL DEFAULT 0.0,
            mrp                     REAL DEFAULT 0.0,
            company_discount        REAL DEFAULT 0.0,
            effective_purchase_price REAL DEFAULT 0.0,
            supplier                TEXT DEFAULT '',
            low_stock_threshold     INTEGER DEFAULT 5,
            created_at              TEXT DEFAULT CURRENT_TIMESTAMP)""")

        # ── services ───────────────────────────────────────────────────────
        c.execute("""CREATE TABLE IF NOT EXISTS services (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_name TEXT NOT NULL,
            mobile_number TEXT DEFAULT '',
            device_name   TEXT DEFAULT '',
            issue         TEXT DEFAULT '',
            status        TEXT DEFAULT 'Pending',
            amount        REAL DEFAULT 0.0,
            advance       REAL DEFAULT 0.0,
            date          TEXT DEFAULT CURRENT_TIMESTAMP,
            remarks       TEXT DEFAULT '')""")

        # bills
        c.execute("""CREATE TABLE IF NOT EXISTS bills (
            bill_id        INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_name  TEXT DEFAULT 'Walk-in Customer',
            total_amount   REAL DEFAULT 0.0,
            total_profit   REAL DEFAULT 0.0,
            total_savings  REAL DEFAULT 0.0,
            payment_mode   TEXT DEFAULT 'Cash',
            bill_date      TEXT DEFAULT CURRENT_TIMESTAMP)""")

        # ── bill_items ─────────────────────────────────────────────────────
        c.execute("""CREATE TABLE IF NOT EXISTS bill_items (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            bill_id        INTEGER NOT NULL,
            product_id     INTEGER DEFAULT 0,
            product_name   TEXT NOT NULL,
            quantity       INTEGER NOT NULL,
            mrp            REAL DEFAULT 0.0,
            purchase_price REAL DEFAULT 0.0,
            selling_price  REAL NOT NULL,
            subtotal       REAL NOT NULL,
            profit         REAL DEFAULT 0.0,
            FOREIGN KEY(bill_id) REFERENCES bills(bill_id) ON DELETE CASCADE)""")

        # ── sales (daily log) ──────────────────────────────────────────────
        c.execute("""CREATE TABLE IF NOT EXISTS sales (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            product_name TEXT NOT NULL,
            quantity     INTEGER NOT NULL,
            total_amount REAL NOT NULL,
            sales_date   TEXT DEFAULT CURRENT_TIMESTAMP)""")

        c.execute("""CREATE TABLE IF NOT EXISTS stock_history (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            item_type     TEXT DEFAULT 'product',
            source_table  TEXT DEFAULT 'products',
            source_id     INTEGER DEFAULT 0,
            product_name  TEXT NOT NULL,
            change_qty    INTEGER NOT NULL,
            balance_before INTEGER,
            balance_after INTEGER DEFAULT 0,
            reason        TEXT DEFAULT '',
            ref_type      TEXT DEFAULT '',
            ref_id        INTEGER DEFAULT 0,
            reference     TEXT DEFAULT '',
            created_at    TEXT DEFAULT CURRENT_TIMESTAMP)""")

        # ── tempered_glass ─────────────────────────────────────────────────
        c.execute("""CREATE TABLE IF NOT EXISTS tempered_glass (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            glass_name     TEXT NOT NULL,
            glass_number   TEXT DEFAULT '',
            quantity       INTEGER DEFAULT 0,
            purchase_price REAL DEFAULT 0.0,
            selling_price  REAL DEFAULT 0.0,
            supplier       TEXT DEFAULT '',
            created_at     TEXT DEFAULT CURRENT_TIMESTAMP)""")

        # ── glass_compatibility ────────────────────────────────────────────
        c.execute("""CREATE TABLE IF NOT EXISTS glass_compatibility (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            glass_id   INTEGER NOT NULL,
            model_name TEXT NOT NULL,
            FOREIGN KEY(glass_id) REFERENCES tempered_glass(id) ON DELETE CASCADE)""")

        # ── customers ──────────────────────────────────────────────────────
        c.execute("""CREATE TABLE IF NOT EXISTS customers (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            name        TEXT NOT NULL,
            phone       TEXT DEFAULT '',
            email       TEXT DEFAULT '',
            address     TEXT DEFAULT '',
            due_amount  REAL DEFAULT 0.0,
            created_at  TEXT DEFAULT CURRENT_TIMESTAMP)""")

        # ── suppliers ──────────────────────────────────────────────────────
        c.execute("""CREATE TABLE IF NOT EXISTS suppliers (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            name        TEXT NOT NULL,
            phone       TEXT DEFAULT '',
            email       TEXT DEFAULT '',
            address     TEXT DEFAULT '',
            gst_number  TEXT DEFAULT '',
            outstanding REAL DEFAULT 0.0,
            created_at  TEXT DEFAULT CURRENT_TIMESTAMP)""")

        # ── purchases ──────────────────────────────────────────────────────
        c.execute("""CREATE TABLE IF NOT EXISTS purchases (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            supplier_name  TEXT DEFAULT '',
            supplier_id    INTEGER DEFAULT 0,
            product_id     INTEGER DEFAULT 0,
            product_name   TEXT NOT NULL,
            category       TEXT DEFAULT '',
            quantity       INTEGER NOT NULL,
            free_qty       INTEGER DEFAULT 0,
            purchase_price REAL DEFAULT 0.0,
            discount       REAL DEFAULT 0.0,
            total_amount   REAL DEFAULT 0.0,
            invoice_ref    TEXT DEFAULT '',
            purchase_date  TEXT DEFAULT CURRENT_TIMESTAMP,
            remarks        TEXT DEFAULT '')""")

        # ── recharge_records ───────────────────────────────────────────────
        c.execute("""CREATE TABLE IF NOT EXISTS recharge_records (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            customer    TEXT DEFAULT '',
            phone       TEXT DEFAULT '',
            provider    TEXT DEFAULT '',
            amount      REAL DEFAULT 0.0,
            commission  REAL DEFAULT 0.0,
            date        TEXT DEFAULT CURRENT_TIMESTAMP,
            remarks     TEXT DEFAULT '')""")

        # ── expenses ───────────────────────────────────────────────────────
        c.execute("""CREATE TABLE IF NOT EXISTS expenses (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            category    TEXT DEFAULT 'General',
            description TEXT NOT NULL,
            amount      REAL DEFAULT 0.0,
            date        TEXT DEFAULT CURRENT_TIMESTAMP,
            remarks     TEXT DEFAULT '')""")

        # ── damage_returns ─────────────────────────────────────────────────
        c.execute("""CREATE TABLE IF NOT EXISTS damage_returns (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id   INTEGER DEFAULT 0,
            product_name TEXT NOT NULL,
            quantity     INTEGER DEFAULT 1,
            reason       TEXT DEFAULT '',
            loss_amount  REAL DEFAULT 0.0,
            dtype        TEXT DEFAULT 'Damage',
            date         TEXT DEFAULT CURRENT_TIMESTAMP)""")

        # ── monthly_accounts ───────────────────────────────────────────────
        c.execute("""CREATE TABLE IF NOT EXISTS monthly_accounts (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            month        TEXT NOT NULL UNIQUE,
            income       REAL DEFAULT 0.0,
            expenses     REAL DEFAULT 0.0,
            savings      REAL DEFAULT 0.0,
            bank_balance REAL DEFAULT 0.0,
            notes        TEXT DEFAULT '',
            created_at   TEXT DEFAULT CURRENT_TIMESTAMP)""")

        # ── xerox_services ─────────────────────────────────────────────────
        c.execute("""CREATE TABLE IF NOT EXISTS xerox_services (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            service_name TEXT NOT NULL,
            service_type TEXT DEFAULT 'Xerox',
            rate         REAL DEFAULT 0.0,
            unit         TEXT DEFAULT 'per page')""")

        # ── xerox_bills ────────────────────────────────────────────────────
        c.execute("""CREATE TABLE IF NOT EXISTS xerox_bills (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            service_name TEXT NOT NULL,
            service_type TEXT DEFAULT '',
            quantity     INTEGER DEFAULT 1,
            rate         REAL DEFAULT 0.0,
            subtotal     REAL DEFAULT 0.0,
            customer     TEXT DEFAULT '',
            bill_date    TEXT DEFAULT CURRENT_TIMESTAMP)""")

        # ── INDEXES ────────────────────────────────────────────────────────
        _normalize_legacy_schema(c)

        for sql in [
            "CREATE INDEX IF NOT EXISTS idx_products_name     ON products(name)",
            "CREATE INDEX IF NOT EXISTS idx_products_cat      ON products(category)",
            "CREATE INDEX IF NOT EXISTS idx_bills_date        ON bills(bill_date)",
            "CREATE INDEX IF NOT EXISTS idx_bill_items_bill   ON bill_items(bill_id)",
            "CREATE INDEX IF NOT EXISTS idx_sales_date        ON sales(sales_date)",
            "CREATE INDEX IF NOT EXISTS idx_glass_compat      ON glass_compatibility(glass_id)",
            "CREATE INDEX IF NOT EXISTS idx_glass_model       ON glass_compatibility(model_name)",
            "CREATE INDEX IF NOT EXISTS idx_purchases_date    ON purchases(purchase_date)",
            "CREATE INDEX IF NOT EXISTS idx_recharge_date     ON recharge_records(date)",
            "CREATE INDEX IF NOT EXISTS idx_expenses_date     ON expenses(date)",
        ]:
            c.execute(sql)

        # ── migration: add missing columns safely ──────────────────────────
        _add_col(c, "products",  "company_name",             "TEXT DEFAULT ''")
        _add_col(c, "products",  "display_id",               "INTEGER")
        _add_col(c, "products",  "product_code",             "TEXT DEFAULT ''")
        _add_col(c, "products",  "item_type",                "TEXT DEFAULT 'product'")
        _add_col(c, "products",  "sub_category",             "TEXT DEFAULT ''")
        _add_col(c, "products",  "is_service",               "INTEGER DEFAULT 0")
        _add_col(c, "products",  "is_product",               "INTEGER DEFAULT 1")
        _add_col(c, "products",  "updated_at",               "TEXT DEFAULT ''")
        _add_col(c, "products",  "status",                   "TEXT DEFAULT 'Active'")
        _add_col(c, "products",  "purchase_quantity",        "INTEGER DEFAULT 0")
        _add_col(c, "products",  "free_quantity",            "INTEGER DEFAULT 0")
        _add_col(c, "products",  "mrp",                      "REAL DEFAULT 0.0")
        _add_col(c, "products",  "company_discount",         "REAL DEFAULT 0.0")
        _add_col(c, "products",  "effective_purchase_price", "REAL DEFAULT 0.0")
        _add_col(c, "services",  "advance",                  "REAL DEFAULT 0.0")
        _add_col(c, "services",  "job_no",                   "TEXT DEFAULT ''")
        _add_col(c, "services",  "estimate_amount",          "REAL DEFAULT 0.0")
        _add_col(c, "services",  "labour_charge",            "REAL DEFAULT 0.0")
        _add_col(c, "services",  "parts_cost",               "REAL DEFAULT 0.0")
        _add_col(c, "services",  "payment_mode",             "TEXT DEFAULT ''")
        _add_col(c, "services",  "paid_amount",              "REAL DEFAULT 0.0")
        _add_col(c, "services",  "technician",               "TEXT DEFAULT ''")
        _add_col(c, "services",  "promised_date",            "TEXT DEFAULT ''")
        _add_col(c, "services",  "delivered_date",           "TEXT DEFAULT ''")
        _add_col(c, "services",  "bill_id",                  "INTEGER DEFAULT 0")
        _add_col(c, "services",  "customer_id",              "INTEGER DEFAULT 0")
        _add_col(c, "bills",     "discount",                 "REAL DEFAULT 0.0")
        _add_col(c, "bill_items", "mrp",                     "REAL DEFAULT 0.0")
        _add_col(c, "bill_items", "item_type",               "TEXT DEFAULT 'product'")
        _add_col(c, "bill_items", "source_table",            "TEXT DEFAULT 'products'")
        _add_col(c, "bill_items", "source_id",               "INTEGER DEFAULT 0")
        _add_col(c, "bill_items", "product_code",            "TEXT DEFAULT ''")
        _add_col(c, "bill_items", "category",                "TEXT DEFAULT ''")
        _add_col(c, "tempered_glass", "product_code",        "TEXT DEFAULT ''")
        _add_col(c, "tempered_glass", "updated_at",          "TEXT DEFAULT ''")
        _add_col(c, "tempered_glass", "status",              "TEXT DEFAULT 'Active'")
        _add_col(c, "suppliers", "gst_number",               "TEXT DEFAULT ''")
        _add_col(c, "suppliers", "outstanding",              "REAL DEFAULT 0.0")
        _add_col(c, "purchases", "supplier_id",              "INTEGER DEFAULT 0")
        _add_col(c, "purchases", "product_id",               "INTEGER DEFAULT 0")
        _add_col(c, "purchases", "category",                 "TEXT DEFAULT ''")
        _add_col(c, "purchases", "discount",                 "REAL DEFAULT 0.0")
        _add_col(c, "damage_returns", "dtype",               "TEXT DEFAULT 'Damage'")
        _add_col(c, "monthly_accounts", "income",            "REAL DEFAULT 0.0")
        _add_col(c, "monthly_accounts", "expenses",          "REAL DEFAULT 0.0")
        _add_col(c, "monthly_accounts", "bank_balance",      "REAL DEFAULT 0.0")
        _add_col(c, "monthly_accounts", "notes",             "TEXT DEFAULT ''")
        _add_col(c, "bills",          "payment_mode",        "TEXT DEFAULT 'Cash'")
        if "status" in _table_cols(c, "damage_returns"):
            c.execute("UPDATE damage_returns SET dtype=status WHERE dtype='Damage' AND COALESCE(status,'')<>''")
        c.execute("UPDATE products SET item_type='product' WHERE COALESCE(item_type,'')=''")
        for row in c.execute("SELECT id, display_id, product_code, category FROM products").fetchall():
            display = "" if row["display_id"] is None else str(row["display_id"]).strip()
            code = "" if row["product_code"] is None else str(row["product_code"]).strip()
            if not display or display.isdigit():
                display = f"{_category_prefix(row['category'])}-{row['id']}"
                c.execute("UPDATE products SET display_id=? WHERE id=?", (display, row["id"]))
            if not code or code.startswith("P"):
                c.execute("UPDATE products SET product_code=? WHERE id=?", (display, row["id"]))
        c.execute("UPDATE products SET is_product=1 WHERE is_product IS NULL")
        c.execute("UPDATE products SET is_service=0 WHERE is_service IS NULL")
        c.execute("UPDATE products SET status='Active' WHERE COALESCE(status,'')=''")
        c.execute("UPDATE tempered_glass SET product_code='TG-' || id WHERE COALESCE(product_code,'')=''")
        c.execute("UPDATE tempered_glass SET status='Active' WHERE COALESCE(status,'')=''")

        for sql in [
            "CREATE INDEX IF NOT EXISTS idx_products_display_id ON products(display_id)",
            "CREATE INDEX IF NOT EXISTS idx_products_code       ON products(product_code)",
            "CREATE INDEX IF NOT EXISTS idx_products_type_cat   ON products(item_type,category,sub_category)",
            "CREATE INDEX IF NOT EXISTS idx_products_status     ON products(status)",
            "CREATE INDEX IF NOT EXISTS idx_bill_items_type     ON bill_items(item_type,source_id)",
            "CREATE INDEX IF NOT EXISTS idx_glass_code          ON tempered_glass(product_code)",
            "CREATE INDEX IF NOT EXISTS idx_glass_name_num      ON tempered_glass(glass_name,glass_number)",
            "CREATE INDEX IF NOT EXISTS idx_stock_history_item  ON stock_history(item_type,source_id,created_at)",
        ]:
            c.execute(sql)

        # ── default admin ──────────────────────────────────────────────────
        # NOTE: Admin user is no longer created automatically.
        # First-run setup will prompt the user to create their own admin account.
        # This prevents shipping with default credentials.
        pass

        # ── default xerox rate card ────────────────────────────────────────
        c.execute("SELECT COUNT(*) FROM xerox_services")
        if c.fetchone()[0] == 0:
            c.executemany(
                "INSERT INTO xerox_services(service_name,service_type,rate,unit) VALUES(?,?,?,?)",
                [
                    ("B&W Xerox (Single)",  "Xerox",   1.0,  "per page"),
                    ("B&W Xerox (Double)",  "Xerox",   1.5,  "per page"),
                    ("Colour Xerox",        "Xerox",   5.0,  "per page"),
                    ("B&W Print",           "Print",   2.0,  "per page"),
                    ("Colour Print",        "Print",  10.0,  "per page"),
                    ("Photo Print (4x6)",   "Print",  15.0,  "per photo"),
                    ("Lamination A4",       "Lam",    20.0,  "per sheet"),
                    ("Lamination A3",       "Lam",    35.0,  "per sheet"),
                    ("Spiral Binding",      "Binding",30.0,  "per copy"),
                    ("Tamil Typing",        "Typing", 30.0,  "per page"),
                    ("English Typing",      "Typing", 20.0,  "per page"),
                    ("Govt Agreement",      "Typing", 50.0,  "per page"),
                    ("ID Card Print",       "Print",  50.0,  "per set"),
                ])
        
        # Migrate: add payment_mode to bills if not present
        try:
            c.execute("ALTER TABLE bills ADD COLUMN payment_mode TEXT DEFAULT 'Cash'")
            conn.commit()
        except: pass

        # Migrate: create opening_balance table
        c.execute("""CREATE TABLE IF NOT EXISTS opening_balance (
            id     INTEGER PRIMARY KEY AUTOINCREMENT,
            month  TEXT NOT NULL,
            year   TEXT NOT NULL,
            cash_in_hand REAL DEFAULT 0.0,
            UNIQUE(month, year))""")
        try:
            c.execute("ALTER TABLE opening_balance ADD COLUMN cash_in_bank REAL DEFAULT 0.0")
            conn.commit()
        except: pass
        try:
            c.execute("ALTER TABLE opening_balance ADD COLUMN stock_value REAL DEFAULT 0.0")
            conn.commit()
        except: pass
        try:
            c.execute("ALTER TABLE opening_balance ADD COLUMN extra_income REAL DEFAULT 0.0")
            conn.commit()
        except: pass
        
        # Migrate: payment_mode on purchases and expenses (so we know Cash vs Bank outflow)
        try:
            c.execute("ALTER TABLE purchases ADD COLUMN payment_mode TEXT DEFAULT 'Cash'")
            conn.commit()
        except: pass
        try:
            c.execute("ALTER TABLE expenses ADD COLUMN payment_mode TEXT DEFAULT 'Cash'")
            conn.commit()
        except: pass
        
        # New table: bank_transactions (deposits / withdrawals not tied to a bill)
        c.execute("""CREATE TABLE IF NOT EXISTS bank_transactions (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            month       TEXT NOT NULL,
            year        TEXT NOT NULL,
            txn_type    TEXT NOT NULL,
            amount      REAL DEFAULT 0.0,
            remarks     TEXT DEFAULT '',
            created_at  TEXT DEFAULT CURRENT_TIMESTAMP)""")
        
        # New table: extra_income (owner investment, loan, interest, other income)
        c.execute("""CREATE TABLE IF NOT EXISTS extra_income (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            date         TEXT DEFAULT CURRENT_TIMESTAMP,
            amount       REAL DEFAULT 0.0,
            payment_mode TEXT DEFAULT 'Cash',
            source       TEXT DEFAULT '',
            remarks      TEXT DEFAULT '')""")
        
        # New table: monthly_financials (one summary row per month)
        c.execute("""CREATE TABLE IF NOT EXISTS monthly_financials (
            id                   INTEGER PRIMARY KEY AUTOINCREMENT,
            month                TEXT NOT NULL,
            year                 TEXT NOT NULL,
            opening_cash         REAL DEFAULT 0.0,
            opening_bank         REAL DEFAULT 0.0,
            opening_stock        REAL DEFAULT 0.0,
            opening_extra_income REAL DEFAULT 0.0,
            cash_sales           REAL DEFAULT 0.0,
            upi_sales            REAL DEFAULT 0.0,
            purchase_total       REAL DEFAULT 0.0,
            expense_total        REAL DEFAULT 0.0,
            cash_balance         REAL DEFAULT 0.0,
            bank_balance         REAL DEFAULT 0.0,
            stock_value          REAL DEFAULT 0.0,
            net_worth            REAL DEFAULT 0.0,
            created_at           TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(month, year))""")

        # New tables for enhancements
        c.execute("""CREATE TABLE IF NOT EXISTS bill_returns (
            return_id INTEGER PRIMARY KEY AUTOINCREMENT,
            original_bill_id INTEGER NOT NULL,
            return_date TEXT DEFAULT CURRENT_TIMESTAMP,
            reason TEXT DEFAULT '',
            refund_amount REAL DEFAULT 0.0,
            FOREIGN KEY(original_bill_id) REFERENCES bills(bill_id) ON DELETE CASCADE)""")

        # Purchase returns (v3.3): header per return; stock/financial effect
        # lives in negative purchases rows (mirrors bill_returns pattern).
        c.execute("""CREATE TABLE IF NOT EXISTS purchase_returns (
            return_id INTEGER PRIMARY KEY AUTOINCREMENT,
            purchase_id INTEGER NOT NULL,
            quantity INTEGER NOT NULL,
            refund_amount REAL DEFAULT 0.0,
            reason TEXT DEFAULT '',
            return_date TEXT DEFAULT CURRENT_TIMESTAMP,
            created_by TEXT DEFAULT '',
            return_purchase_id INTEGER DEFAULT 0)""")
        c.execute("""CREATE INDEX IF NOT EXISTS idx_purchase_returns_pid
            ON purchase_returns(purchase_id)""")

        c.execute("""CREATE TABLE IF NOT EXISTS bill_counters (
            year TEXT PRIMARY KEY,
            last_number INTEGER DEFAULT 0)""")

        # Unified party ledger (v3.3): single money-movement truth for
        # receivables/payables. Historical v3.2 rows are NOT backfilled.
        c.execute("""CREATE TABLE IF NOT EXISTS party_transactions (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            party_type   TEXT NOT NULL,
            party_id     INTEGER DEFAULT 0,
            voucher_type TEXT NOT NULL,
            voucher_id   INTEGER DEFAULT 0,
            debit        REAL DEFAULT 0.0,
            credit       REAL DEFAULT 0.0,
            payment_mode TEXT DEFAULT '',
            account      TEXT DEFAULT '',
            txn_date     TEXT DEFAULT CURRENT_TIMESTAMP,
            created_by   TEXT DEFAULT '',
            ref          TEXT DEFAULT '',
            created_at   TEXT DEFAULT CURRENT_TIMESTAMP)""")
        c.execute("""CREATE INDEX IF NOT EXISTS idx_party_txn_party
            ON party_transactions(party_type, party_id, txn_date)""")
        c.execute("""CREATE INDEX IF NOT EXISTS idx_party_txn_voucher
            ON party_transactions(voucher_type, voucher_id)""")

        # Payment-In/Out headers (v3.3): standalone receipts and supplier
        # payments. Each header posts exactly one ledger leg in its own
        # transaction (credit = dues down, debit = payable down).
        c.execute("""CREATE TABLE IF NOT EXISTS customer_receipts (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id  INTEGER DEFAULT 0,
            amount       REAL DEFAULT 0.0,
            payment_mode TEXT DEFAULT 'Cash',
            account      TEXT DEFAULT 'cash',
            receipt_date TEXT DEFAULT CURRENT_TIMESTAMP,
            ref          TEXT DEFAULT '',
            remarks      TEXT DEFAULT '',
            created_by   TEXT DEFAULT '',
            created_at   TEXT DEFAULT CURRENT_TIMESTAMP)""")
        c.execute("""CREATE INDEX IF NOT EXISTS idx_cust_receipts_cust
            ON customer_receipts(customer_id, receipt_date)""")
        c.execute("""CREATE TABLE IF NOT EXISTS supplier_payments (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            supplier_id  INTEGER DEFAULT 0,
            amount       REAL DEFAULT 0.0,
            payment_mode TEXT DEFAULT 'Cash',
            account      TEXT DEFAULT 'cash',
            payment_date TEXT DEFAULT CURRENT_TIMESTAMP,
            ref          TEXT DEFAULT '',
            remarks      TEXT DEFAULT '',
            created_by   TEXT DEFAULT '',
            created_at   TEXT DEFAULT CURRENT_TIMESTAMP)""")
        c.execute("""CREATE INDEX IF NOT EXISTS idx_supp_payments_supp
            ON supplier_payments(supplier_id, payment_date)""")

        # Service parts linkage (v3.3): parts used on a job deduct inventory.
        c.execute("""CREATE TABLE IF NOT EXISTS service_parts (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            service_id INTEGER NOT NULL,
            product_id INTEGER DEFAULT 0,
            quantity   INTEGER DEFAULT 1,
            unit_price REAL DEFAULT 0.0,
            added_at   TEXT DEFAULT CURRENT_TIMESTAMP)""")
        c.execute("""CREATE INDEX IF NOT EXISTS idx_service_parts_job
            ON service_parts(service_id)""")

        # Activity audit log (v3.3): who did what, when. Best-effort writer
        # (log_activity never raises) so auditing can never break business ops.
        c.execute("""CREATE TABLE IF NOT EXISTS activity_log (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            ts         TEXT DEFAULT CURRENT_TIMESTAMP,
            username   TEXT DEFAULT '',
            action     TEXT NOT NULL,
            ref_type   TEXT DEFAULT '',
            ref_id     INTEGER DEFAULT 0,
            details    TEXT DEFAULT '')""")
        c.execute("""CREATE INDEX IF NOT EXISTS idx_activity_log_ts
            ON activity_log(ts)""")
        c.execute("""CREATE INDEX IF NOT EXISTS idx_activity_log_user
            ON activity_log(username, ts)""")

        # Safe migrations for bills
        _add_col(c, "bills", "customer_phone", "TEXT DEFAULT ''")
        _add_col(c, "bills", "customer_address", "TEXT DEFAULT ''")
        _add_col(c, "bills", "cash_amount", "REAL DEFAULT 0.0")
        _add_col(c, "bills", "upi_amount", "REAL DEFAULT 0.0")
        _add_col(c, "bills", "change_given", "REAL DEFAULT 0.0")
        _add_col(c, "bills", "discount_amount", "REAL DEFAULT 0.0")
        _add_col(c, "bills", "discount_type", "TEXT DEFAULT 'Fixed'")
        _add_col(c, "bills", "bill_status", "TEXT DEFAULT 'Normal'")
        _add_col(c, "bills", "original_bill_id", "INTEGER")
        _add_col(c, "bills", "is_edited", "BOOLEAN DEFAULT 0")
        _add_col(c, "bills", "edited_on", "TEXT")
        _add_col(c, "bills", "edited_by", "TEXT")
        _add_col(c, "bills", "bill_no", "TEXT DEFAULT ''")
        _add_col(c, "bills", "deleted", "INTEGER DEFAULT 0")
        _add_col(c, "bills", "cancel_reason", "TEXT DEFAULT ''")
        _add_col(c, "stock_history", "created_by", "TEXT DEFAULT ''")
        _add_col(c, "stock_history", "balance_before", "INTEGER")
        _add_col(c, "stock_history", "reference", "TEXT DEFAULT ''")
        _add_col(c, "products", "tax_rate", "REAL DEFAULT 0.0")
        _add_col(c, "products", "hsn", "TEXT DEFAULT ''")
        _add_col(c, "tempered_glass", "tax_rate", "REAL DEFAULT 0.0")
        _add_col(c, "tempered_glass", "hsn", "TEXT DEFAULT ''")
        _add_col(c, "bill_items", "tax_rate", "REAL DEFAULT 0.0")
        _add_col(c, "bill_items", "hsn_snapshot", "TEXT")
        _add_col(c, "bill_items", "discount_share", "REAL")
        _add_col(c, "bill_items", "net_subtotal", "REAL")
        _add_col(c, "bill_items", "original_item_id", "INTEGER DEFAULT 0")
        import sales_orders
        sales_orders.initialize(c)
        import operations
        operations.initialize(c)
        import inventory_tracking
        inventory_tracking.initialize(c)
        c.execute("""CREATE TRIGGER IF NOT EXISTS record_sale_hsn
            AFTER INSERT ON bill_items WHEN NEW.hsn_snapshot IS NULL AND NEW.quantity > 0
            BEGIN
            UPDATE bill_items SET hsn_snapshot=CASE
              WHEN NEW.item_type='tempered_glass' THEN (SELECT hsn FROM tempered_glass WHERE id=NEW.product_id)
              WHEN COALESCE(NEW.item_type,'product')='product' THEN (SELECT hsn FROM products WHERE id=NEW.product_id)
              ELSE '' END WHERE id=NEW.id;
            END""")
        _add_col(c, "bill_items", "gst_amount", "REAL DEFAULT 0.0")
        _add_col(c, "xerox_bills", "payment_mode", "TEXT DEFAULT 'Cash'")
        _add_col(c, "xerox_bills", "bill_id", "INTEGER DEFAULT 0")
        _add_col(c, "recharge_records", "payment_mode", "TEXT DEFAULT 'Cash'")
        _add_col(c, "recharge_records", "bill_id", "INTEGER DEFAULT 0")

        # Safe migration for sales table
        _add_col(c, "sales", "bill_id", "INTEGER")

        _ensure_opening_balance_table()
        # Daily closings (v3.3): one finalized row per business day.
        c.execute("""CREATE TABLE IF NOT EXISTS daily_closings (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            day          TEXT NOT NULL UNIQUE,
            opening_cash REAL DEFAULT 0.0,
            cash_in      REAL DEFAULT 0.0,
            cash_out     REAL DEFAULT 0.0,
            expected_cash REAL DEFAULT 0.0,
            counted_cash REAL,
            difference   REAL DEFAULT 0.0,
            notes        TEXT DEFAULT '',
            created_by   TEXT DEFAULT '',
            locked       INTEGER DEFAULT 0,
            created_at   TEXT DEFAULT CURRENT_TIMESTAMP)""")
        # P2 accounting foundation: chart of accounts, journal engine
        # tables and additive daily-closing columns. Idempotent and safe
        # on existing databases (no destructive migration).
        _ensure_journal_tables(conn)
        conn.commit()
        conn.close()
        logging.info("Database initialized.")
    except Exception as e:
        logging.error(f"DB init error: {e}", exc_info=True)
        raise


def _add_col(cursor, table, column, definition):
    """Add column if it doesn't exist (safe migration helper)."""
    try:
        cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
    except Exception:
        pass


def _table_cols(cursor, table):
    return {row[1] for row in cursor.execute(f"PRAGMA table_info({table})").fetchall()}


def _rename_col(cursor, table, old, new):
    cols = _table_cols(cursor, table)
    if old in cols and new not in cols:
        cursor.execute(f"ALTER TABLE {table} RENAME COLUMN {old} TO {new}")


def _normalize_legacy_schema(cursor):
    """Bring older database files up to the column names used by v3.1 code."""
    for table, old, new in [
        ("tempered_glass", "glass_id", "id"),
        ("tempered_glass", "stock", "quantity"),
        ("glass_compatibility", "mobile_model", "model_name"),
        ("customers", "customer_id", "id"),
        ("suppliers", "supplier_id", "id"),
        ("purchases", "purchase_id", "id"),
        ("purchases", "free_quantity", "free_qty"),
        ("purchases", "total_amount", "total_amount"),
        ("purchases", "invoice_number", "invoice_ref"),
        ("expenses", "expense_id", "id"),
        ("expenses", "date", "date"),
        ("damage_returns", "damage_id", "id"),
        ("xerox_services", "service_id", "id"),
    ]:
        try:
            _rename_col(cursor, table, old, new)
        except Exception as e:
            logging.warning(f"Schema rename skipped: {table}.{old}->{new}: {e}")


# ── AUTH ──────────────────────────────────────────────────────────────────────

def validate_user(username, password):
    try:
        conn = get_connection()
        try:
            user = _one(conn, "SELECT * FROM users WHERE username=?", (username,))
            if not user:
                matches = conn.execute(
                    "SELECT * FROM users WHERE lower(trim(username))=lower(trim(?))", (username,)
                ).fetchall()
                user = dict(matches[0]) if len(matches) == 1 else None
        finally:
            conn.close()
        if not user:
            return None
        # S10 fix: reject disabled accounts (role NULL means disabled)
        if user.get("role") is None:
            return None
        stored = user["password_hash"]
        try:
            import bcrypt
        except ImportError:
            # SECURITY: never fall back to plaintext comparison.
            logging.error("Auth: bcrypt unavailable; login refused")
            return None
        return user if bcrypt.checkpw(password.encode(), stored.encode()) else None
    except Exception as e:
        logging.error("Authentication failed (%s)", type(e).__name__)
        return None


def change_password(username, new_password):
    try:
        import bcrypt
        hashed = bcrypt.hashpw(new_password.encode(), bcrypt.gensalt()).decode()
    except ImportError:
        # SECURITY: refuse to store a plaintext password.
        logging.error("change_password: bcrypt unavailable; password NOT changed")
        return
    conn = get_connection()
    conn.execute("UPDATE users SET password_hash=? WHERE username=?", (hashed, username))
    conn.commit(); conn.close()


def change_password_with_verification(username, current_password, new_password):
    """Change an active account password after verifying its current credential."""
    if not new_password.strip() or not 8 <= len(new_password.encode("utf-8")) <= 72:
        return False
    user = validate_user(username, current_password)
    if not user:
        return False
    try:
        import bcrypt
        hashed = bcrypt.hashpw(new_password.encode("utf-8"), bcrypt.gensalt()).decode()
        conn = get_connection()
        try:
            cursor = conn.execute(
                "UPDATE users SET password_hash=? WHERE id=? AND password_hash=? AND role IS NOT NULL",
                (hashed, user["id"], user["password_hash"]),
            )
            changed = cursor.rowcount == 1
            conn.commit()
            return changed
        finally:
            conn.close()
    except Exception:
        logging.error("Password change failed")
        return False


def change_username(old_name, new_name):
    conn = get_connection()
    conn.execute("UPDATE users SET username=? WHERE username=?", (new_name, old_name))
    conn.commit(); conn.close()


def create_first_admin(username, password):
    """Create the first admin user during first-run setup.
    Returns True on success, False if admin already exists or error."""
    conn = None
    try:
        conn = get_connection()
        conn.execute("BEGIN IMMEDIATE")
        # A missing or disabled administrator does not make a staffed shop new.
        existing = conn.execute("SELECT 1 FROM users LIMIT 1").fetchone()
        if (existing or not isinstance(username, str) or not 1 <= len(username.strip()) <= 128
                or not isinstance(password, str) or not password.strip()
                or not 8 <= len(password.encode()) <= 72):
            conn.close()
            return False
        
        # Hash password — bcrypt is a hard requirement; refuse without it.
        try:
            import bcrypt
        except ImportError:
            logging.error("create_first_admin: bcrypt unavailable; admin NOT created")
            conn.close()
            return False
        hashed = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
        
        conn.execute(
            "INSERT INTO users(username,password_hash,role) VALUES(?,?,'admin')",
            (username, hashed))
        conn.commit()
        conn.close()
        return True
    except Exception as e:
        logging.error(f"create_first_admin: {e}")
        return False
    finally:
        if conn is not None:
            conn.close()


def is_first_run():
    """Offer setup only after a successful read of an empty account table."""
    conn = None
    try:
        conn = get_readonly_connection()
        return conn.execute("SELECT 1 FROM users LIMIT 1").fetchone() is None
    except Exception:
        logging.error("Unable to verify first-run account state")
        return False
    finally:
        if conn is not None:
            conn.close()


# ── PRODUCTS ──────────────────────────────────────────────────────────────────

DEFAULT_CATEGORY_PREFIXES = {
    "Stationery": "SR",
    "Accessories": "AC",
    "Mobile Spares": "MS",
    "Tempered Glass": "TG",
    "Services": "SV",
    "Recharge": "RC",
    "Xerox/Print": "XR",
    "Remote": "RM",
    "Chocolates": "CH",
    "Forms": "FM",
    "Other": "OT",
}


def _category_prefix(category):
    category = (category or "Other").strip()
    return DEFAULT_CATEGORY_PREFIXES.get(category, "".join(ch for ch in category.upper() if ch.isalnum())[:2] or "OT")


def _normalize_display_search(value):
    value = (value or "").strip().upper()
    compact = value.replace("-", "").replace(" ", "")
    digits = "".join(ch for ch in compact if ch.isdigit())
    return value, compact, digits


def get_all_products(search="", category="", search_id="", *, strict=False):
    try:
        conn = get_connection()
        sql = "SELECT * FROM products WHERE 1=1"
        params = []
        if search_id:
            sql += " AND (CAST(id AS TEXT) LIKE ? OR display_id LIKE ?)"
            params.extend([f"%{search_id}%", f"%{search_id}%"])
        if search:
            raw, compact, digits = _normalize_display_search(search)
            sql += """ AND (
                name LIKE ? OR product_code LIKE ? OR display_id LIKE ?
                OR REPLACE(product_code,'-','') LIKE ?
                OR REPLACE(CAST(display_id AS TEXT),'-','') LIKE ?
                OR CAST(id AS TEXT)=?
            )"""
            params.extend([f"%{search}%", f"%{raw}%", f"%{raw}%",
                           f"%{compact}%", f"%{compact}%", digits or search])
        if category and category not in ("", "All"):
            sql += " AND category=?"
            params.append(category)
        sql += " ORDER BY name"
        rows = _rows(conn, sql, params)
        conn.close()
        return rows
    except Exception as e:
        logging.error(f"get_all_products: {e}")
        if strict:
            raise
        return []


def get_product_by_id(pid):
    conn = get_connection()
    row = _one(conn, "SELECT * FROM products WHERE id=?", (pid,))
    conn.close()
    return row


def get_product_by_name(name, company_name=""):
    conn = get_connection()

    if company_name:
        row = _one(
            conn,
            """
            SELECT *
            FROM products
            WHERE LOWER(name)=LOWER(?)
              AND LOWER(COALESCE(company_name,''))=LOWER(?)
            """,
            (name, company_name),
        )
    else:
        row = _one(
            conn,
            "SELECT * FROM products WHERE LOWER(name)=LOWER(?)",
            (name,),
        )

    conn.close()
    return row


def _normalize_identifier(value):
    return str(value or "").strip()


def _identifier_conflict(conn, code, exclude_product_id=None,
                         exclude_glass_id=None):
    """Return a description of the row already owning ``code``.

    Product codes and tempered-glass identifiers share one case-insensitive
    namespace so a scanned or printed label never resolves to two items.
    """
    code = _normalize_identifier(code)
    if not code:
        return ""
    row = _one(
        conn,
        """SELECT id, name FROM products
           WHERE TRIM(COALESCE(product_code,'')) <> ''
             AND LOWER(TRIM(product_code))=LOWER(?)
             AND id<>? ORDER BY id LIMIT 1""",
        (code, int(exclude_product_id or 0)),
    )
    if row:
        return f"product #{row['id']} '{row['name']}'"
    row = _one(
        conn,
        """SELECT id, glass_name FROM tempered_glass
           WHERE id<>?
             AND ((TRIM(COALESCE(glass_number,'')) <> ''
                   AND LOWER(TRIM(glass_number))=LOWER(?))
               OR (TRIM(COALESCE(product_code,'')) <> ''
                   AND LOWER(TRIM(product_code))=LOWER(?)))
           ORDER BY id LIMIT 1""",
        (int(exclude_glass_id or 0), code, code),
    )
    if row:
        return f"tempered glass #{row['id']} '{row['glass_name']}'"
    return ""


def _assert_unique_identifier(conn, code, exclude_product_id=None,
                              exclude_glass_id=None, label="Identifier"):
    code = _normalize_identifier(code)
    if not code:
        return ""
    owner = _identifier_conflict(
        conn, code, exclude_product_id=exclude_product_id,
        exclude_glass_id=exclude_glass_id)
    if owner:
        raise ValueError(
            f"{label} '{code}' is already used by {owner}. "
            "Use a unique barcode/identifier.")
    return code


def _next_glass_product_code(conn, gid):
    """Auto product code for tempered glass; never collides with another row."""
    base = f"TG-{int(gid)}"
    candidate = base
    suffix = 2
    while _identifier_conflict(conn, candidate, exclude_glass_id=gid):
        candidate = f"{base}-{suffix}"
        suffix += 1
    return candidate


def _next_display_id(conn, category):
    prefix = _category_prefix(category)
    rows = _rows(conn, "SELECT display_id, product_code FROM products")
    rows += _rows(conn,
        "SELECT glass_number AS display_id, product_code FROM tempered_glass")
    max_num = 0
    for row in rows:
        for value in (row.get("display_id"), row.get("product_code")):
            text = str(value or "").strip().upper()
            compact = text.replace("-", "")
            if compact.startswith(prefix):
                suffix = compact[len(prefix):]
                if suffix.isdigit():
                    max_num = max(max_num, int(suffix))
            elif text.isdigit():
                max_num = max(max_num, int(text))
    next_num = max_num + 1
    while next_num <= 99999:
        candidate = f"{prefix}-{next_num}"
        if not _identifier_conflict(conn, candidate):
            return candidate
        next_num += 1
    raise ValueError("Product ID limit reached. Maximum allowed display ID is 99999.")


def add_product(name, category, quantity, purchase_price, selling_price,
                supplier="", threshold=5, mrp=0.0, company_name="",
                free_qty=0, company_discount=0.0, product_code="",
                 item_type="product", sub_category="", status="Active", product_id=None,
                 tax_rate=0.0, hsn="", created_by=""):
    product_code = _normalize_identifier(product_code)
    eff = purchase_price * (1 - company_discount / 100) if company_discount else purchase_price
    mrp = mrp or selling_price
    conn = get_connection()
    try:
        conn.execute("BEGIN")
        display_id = _next_display_id(conn, category)
        if not product_code:
            product_code = display_id
        else:
            product_code = _assert_unique_identifier(
                conn, product_code, exclude_product_id=product_id,
                label="Product code")
        if product_id is not None:
            c = conn.execute(
                """INSERT INTO products
                   (id, display_id,product_code,item_type,category,sub_category,is_service,is_product,
                    name,company_name,quantity,purchase_quantity,free_quantity,
                    purchase_price,selling_price,mrp,company_discount,effective_purchase_price,
                    supplier,low_stock_threshold,created_at,updated_at,status,tax_rate,hsn)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (product_id, display_id, product_code, item_type, category, sub_category, 0, 1,
                 name, company_name, quantity + free_qty, quantity, free_qty,
                 purchase_price, selling_price, mrp, company_discount, eff, supplier, threshold,
                 _now(), _now(), status, float(tax_rate or 0), hsn or ""))
            new_id = product_id
        else:
            c = conn.execute(
                """INSERT INTO products
                   (display_id,product_code,item_type,category,sub_category,is_service,is_product,
                    name,company_name,quantity,purchase_quantity,free_quantity,
                    purchase_price,selling_price,mrp,company_discount,effective_purchase_price,
                    supplier,low_stock_threshold,created_at,updated_at,status,tax_rate,hsn)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (display_id, product_code, item_type, category, sub_category, 0, 1,
                 name, company_name, quantity + free_qty, quantity, free_qty,
                 purchase_price, selling_price, mrp, company_discount, eff, supplier, threshold,
                 _now(), _now(), status, float(tax_rate or 0), hsn or ""))
            new_id = c.lastrowid
        
        # Record initial stock in history
        conn.execute(
            """INSERT INTO stock_history
               (item_type,source_table,source_id,product_name,change_qty,
                balance_after,reason,ref_type,ref_id,created_at)
               VALUES('product','products',?,?,?,?,'Initial Stock','product_add',?,?)""",
            (new_id, name, quantity + free_qty, quantity + free_qty, new_id, _now()))
        
        conn.commit()
        if created_by:
            _audit(created_by, "product_create", "product", new_id,
                         f"{name} x{quantity + free_qty}")
        return new_id
    except Exception as e:
        conn.rollback()
        raise
    finally:
        conn.close()


def update_product(pid, name, category, quantity, purchase_price, selling_price,
                 supplier="", threshold=5, mrp=0.0, company_name="",
                 free_qty=0, company_discount=0.0, product_code=None,
                 item_type=None, sub_category=None, status=None,
                 reason="Manual Adjustment", created_by="",
                 tax_rate=None, hsn=None):
    eff = purchase_price * (1 - company_discount / 100) if company_discount else purchase_price
    mrp = mrp or selling_price
    conn = get_connection()
    try:
        conn.execute("BEGIN")
        existing = _one(conn, "SELECT * FROM products WHERE id=?", (pid,)) or {}
        old_qty = existing.get("quantity", 0)
        product_code = existing.get("product_code", "") if product_code is None else product_code
        product_code = _normalize_identifier(product_code)
        if product_code:
            product_code = _assert_unique_identifier(
                conn, product_code, exclude_product_id=pid,
                label="Product code")
        item_type = existing.get("item_type", "product") if item_type is None else item_type
        sub_category = existing.get("sub_category", "") if sub_category is None else sub_category
        status = existing.get("status", "Active") if status is None else status
        tax_rate = existing.get("tax_rate", 0) if tax_rate is None else tax_rate
        hsn = existing.get("hsn", "") if hsn is None else hsn
        conn.execute(
            """UPDATE products SET
               name=?,category=?,product_code=?,item_type=?,sub_category=?,company_name=?,
               quantity=?,purchase_quantity=?,free_quantity=?,
               purchase_price=?,selling_price=?,mrp=?,company_discount=?,effective_purchase_price=?,
               supplier=?,low_stock_threshold=?,updated_at=?,status=?,tax_rate=?,hsn=? WHERE id=?""",
            (name, category, product_code, item_type, sub_category, company_name,
             quantity + free_qty, quantity, free_qty,
             purchase_price, selling_price, mrp, company_discount, eff,
             supplier, threshold, _now(), status, float(tax_rate or 0), hsn or "", pid))
        
        # Record stock change in history if quantity changed
        new_qty = quantity + free_qty
        if new_qty != old_qty:
            change = new_qty - old_qty
            conn.execute(
                """INSERT INTO stock_history
                   (item_type,source_table,source_id,product_name,change_qty,
                    balance_after,reason,ref_type,ref_id,created_by,created_at)
                   VALUES('product','products',?,?,?, ?,?,?, ?,?,?)""",
                (pid, name, change, new_qty, reason or "Manual Adjustment",
                 'product_edit', pid, created_by or "", _now()))

        conn.commit()
    except Exception as e:
        conn.rollback()
        raise
    finally:
        conn.close()
    if created_by:
        _audit(created_by, "product_update", "product", pid,
                     f"{name} qty={quantity}")


def delete_product(pid, created_by=""):
    conn = get_connection()
    try:
        conn.execute("BEGIN")
        old = _one(conn, "SELECT name, quantity FROM products WHERE id=?", (pid,))
        if old and int(old.get("quantity", 0) or 0) != 0:
            conn.execute(
                """INSERT INTO stock_history
                   (item_type,source_table,source_id,product_name,change_qty,
                    balance_after,reason,ref_type,ref_id,created_at)
                   VALUES('product','products',?,?,?,?,'Deleted','product_delete',?,?)""",
                (pid, old.get("name", ""), -int(old.get("quantity", 0) or 0),
                 0, pid, _now()))
        conn.execute("DELETE FROM products WHERE id=?", (pid,))
        conn.commit()
    except Exception:
        try: conn.rollback()
        except Exception: pass
        raise
    finally:
        conn.close()
    if created_by:
        _audit(created_by, "product_delete", "product", pid, "")


def update_stock_by_name(name, qty_add, reason="Bulk Update", ref_type="import",
                         ref_id=0, created_by=""):
    conn = get_connection()
    try:
        conn.execute("BEGIN")
        delta = int(qty_add or 0)
        rows = _rows(
            conn,
            """SELECT id, name, quantity FROM products
               WHERE LOWER(TRIM(name))=LOWER(?) ORDER BY id""",
            (_normalize_identifier(name),))
        now = _now()
        for row in rows:
            old_qty = int(row.get("quantity", 0) or 0)
            new_qty = old_qty + delta
            conn.execute(
                "UPDATE products SET quantity=?, updated_at=? WHERE id=?",
                (new_qty, now, row["id"]))
            if delta:
                conn.execute(
                    """INSERT INTO stock_history
                       (item_type,source_table,source_id,product_name,change_qty,
                        balance_before,balance_after,reason,ref_type,ref_id,
                        created_by,created_at)
                       VALUES('product','products',?,?,?,?,?,?,?,?,?,?)""",
                    (row["id"], row.get("name", ""), delta, old_qty, new_qty,
                     reason or "Bulk Update", ref_type or "import",
                     int(ref_id or 0), created_by or "", now))
        conn.commit()
    except Exception:
        try: conn.rollback()
        except Exception: pass
        raise
    finally:
        conn.close()


def upsert_product_import(row, duplicate_mode="merge"):
    """Insert or update one imported product. duplicate_mode: merge, replace, skip."""
    name = (row.get("name") or row.get("product_name") or "").strip()
    if not name:
        return "skipped"
    category = row.get("category") or "Other"
    qty = int(row.get("quantity", 0) or 0)
    buy = float(row.get("purchase_price", 0) or 0)
    sell = float(row.get("selling_price", 0) or 0)
    supplier = row.get("supplier", "") or ""
    threshold = int(row.get("low_stock_threshold", 5) or 5)
    mrp = float(row.get("mrp", sell) or sell)
    company = row.get("company_name", "") or ""
    sub_category = row.get("sub_category", "") or ""
    product_code = row.get("product_code", "") or ""

    product_id = row.get("id") or row.get("product_id")
    if product_id is not None:
        try:
            product_id = int(product_id)
        except ValueError:
            product_id = None

    existing = None
    if product_id:
        existing = get_product_by_id(product_id)
    if not existing:
        existing = get_product_by_name(name, company_name=company)

    if existing:
        if duplicate_mode == "skip":
            return "skipped"
        new_qty = qty if duplicate_mode == "replace" else int(existing.get("quantity", 0)) + qty
        update_product(
            existing["id"],
            name,
            category,
            new_qty,
            buy,    
            sell,
            supplier=supplier,
            threshold=threshold,
            mrp=mrp,
            company_name=company,
            free_qty=int(row.get("free_qty", 0) or 0),
            company_discount=float(row.get("company_discount", 0) or 0),
            product_code=product_code or existing.get("product_code", ""),
            sub_category=sub_category or existing.get("sub_category", "")
        )
        return "updated"

    add_product(name, category, qty, buy, sell, supplier=supplier,
                threshold=threshold, mrp=mrp, company_name=company,
                product_code=product_code, sub_category=sub_category,
                product_id=product_id)
    return "added"


def deduct_stock(product_id, qty):
    """Returns True on success, False if insufficient stock."""
    conn = get_connection()
    row = _one(conn, "SELECT quantity FROM products WHERE id=?", (product_id,))
    if not row or row["quantity"] < qty:
        conn.close()
        return False
    conn.execute("UPDATE products SET quantity=quantity-? WHERE id=?", (qty, product_id))
    conn.commit(); conn.close()
    return True


def get_low_stock_products():
    try:
        conn = get_connection()
        rows = _rows(conn,
            "SELECT * FROM products WHERE quantity<=low_stock_threshold ORDER BY quantity")
        conn.close()
        return rows
    except Exception as e:
        logging.error(f"low_stock: {e}")
        return []


def get_product_summary():
    try:
        conn = get_connection()
        row = _one(conn,
            "SELECT COUNT(*) as total, COALESCE(SUM(quantity),0) as total_qty FROM products")
        conn.close()
        return row or {"total": 0, "total_qty": 0}
    except Exception as e:
        logging.error(f"product_summary: {e}")
        return {"total": 0, "total_qty": 0}


def get_category_distribution():
    try:
        conn = get_connection()
        rows = _rows(conn,
            "SELECT category, COUNT(*) as count FROM products GROUP BY category")
        conn.close()
        return [(r["category"], r["count"]) for r in rows]
    except Exception as e:
        logging.error(f"cat_dist: {e}")
        return []


def get_stock_by_category():
    try:
        conn = get_connection()
        rows = _rows(conn,
            "SELECT category, COALESCE(SUM(quantity),0) as qty FROM products GROUP BY category")
        conn.close()
        return [(r["category"], r["qty"]) for r in rows]
    except Exception as e:
        logging.error(f"stock_by_cat: {e}")
        return []


def get_categories():
    conn = get_connection()
    rows = _rows(conn, "SELECT DISTINCT category FROM products ORDER BY category")
    conn.close()
    return [r["category"] for r in rows]


# ── SERVICES ──────────────────────────────────────────────────────────────────

def get_all_services(search="", status=""):
    try:
        conn = get_connection()
        sql = "SELECT * FROM services WHERE 1=1"
        params = []
        if search:
            sql += " AND (customer_name LIKE ? OR device_name LIKE ? OR mobile_number LIKE ?)"
            params.extend([f"%{search}%"] * 3)
        if status and status not in ("", "All"):
            sql += " AND status=?"
            params.append(status)
        sql += " ORDER BY date DESC"
        rows = _rows(conn, sql, params)
        conn.close()
        return rows
    except Exception as e:
        logging.error(f"get_services: {e}")
        return []


def add_service(customer_name, mobile, device, issue, status, amount,
                advance=0.0, remarks="", estimate_amount=0.0, labour_charge=0.0,
                technician="", promised_date="", payment_mode="",
                customer_id=0, paid_amount=0.0, created_by=""):
    conn = get_connection()
    try:
        conn.execute("BEGIN")
        cur = conn.execute(
            """INSERT INTO services
               (customer_name,mobile_number,device_name,issue,status,amount,advance,date,remarks,
                estimate_amount,labour_charge,technician,promised_date,payment_mode,customer_id,paid_amount)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (customer_name, mobile, device, issue, status, amount, advance, _now(), remarks,
             float(estimate_amount or 0), float(labour_charge or 0), technician or "",
             promised_date or "", payment_mode or "", int(customer_id or 0),
             float(paid_amount or 0)))
        sid = cur.lastrowid
        conn.execute("UPDATE services SET job_no=? WHERE id=?", (f"JOB-{sid}", sid))
        conn.commit(); conn.close()
        if created_by:
            _audit(created_by, "service_create", "service", sid,
                         f"{customer_name} / {device}")
        return sid
    except Exception:
        try: conn.rollback()
        except Exception: pass
        conn.close()
        raise


def update_service(sid, customer_name, mobile, device, issue, status, amount,
                   advance=0.0, remarks="", estimate_amount=None, labour_charge=None,
                   technician=None, promised_date=None, payment_mode=None,
                   paid_amount=None, delivered_date=None, created_by=""):
    """Update a job. Extended fields default to None = keep existing value."""
    conn = get_connection()
    try:
        conn.execute("BEGIN")
        cur = _one(conn, "SELECT * FROM services WHERE id=?", (sid,))
        if not cur:
            conn.rollback(); conn.close()
            return False
        def keep(new, old):
            return old if new is None else new
        conn.execute(
            """UPDATE services SET customer_name=?,mobile_number=?,device_name=?,
               issue=?,status=?,amount=?,advance=?,remarks=?,
               estimate_amount=?,labour_charge=?,technician=?,promised_date=?,
               payment_mode=?,paid_amount=?,delivered_date=? WHERE id=?""",
            (customer_name, mobile, device, issue, status, amount, advance, remarks,
             float(keep(estimate_amount, cur.get("estimate_amount", 0)) or 0),
             float(keep(labour_charge, cur.get("labour_charge", 0)) or 0),
             keep(technician, cur.get("technician", "") or ""),
             keep(promised_date, cur.get("promised_date", "") or ""),
             keep(payment_mode, cur.get("payment_mode", "") or ""),
             float(keep(paid_amount, cur.get("paid_amount", 0)) or 0),
             keep(delivered_date, cur.get("delivered_date", "") or ""), sid))
        conn.commit(); conn.close()
        if created_by:
            _audit(created_by, "service_update", "service", sid,
                         f"{customer_name} / {device}")
        return True
    except Exception:
        try: conn.rollback()
        except Exception: pass
        conn.close()
        raise


def get_service_by_id(sid):
    try:
        conn = get_connection()
        row = _one(conn, "SELECT * FROM services WHERE id=?", (sid,))
        conn.close()
        return row
    except Exception as e:
        logging.error(f"get_service_by_id: {e}")
        return None


def get_service_balance(sid):
    """Amount still due on a job: amount - advance - paid (never negative)."""
    try:
        s = get_service_by_id(sid) or {}
        return max(0.0, float(s.get("amount", 0) or 0)
                   - float(s.get("advance", 0) or 0)
                   - float(s.get("paid_amount", 0) or 0))
    except Exception:
        return 0.0


def add_service_part(service_id, product_id, quantity, created_by=""):
    """Use a stocked part on a job: deduct inventory, log history, recalc cost."""
    try:
        quantity = int(quantity or 0)
    except (TypeError, ValueError):
        return None, "Invalid quantity."
    if quantity <= 0:
        return None, "Quantity must be greater than zero."
    conn = get_connection()
    try:
        conn.execute("BEGIN")
        job = _one(conn, "SELECT id FROM services WHERE id=?", (service_id,))
        if not job:
            conn.rollback(); conn.close()
            return None, "Service job not found."
        prod = _one(conn, "SELECT id, name, quantity, selling_price FROM products WHERE id=?",
                    (product_id,))
        if not prod:
            conn.rollback(); conn.close()
            return None, "Product not found."
        if int(prod.get("quantity", 0) or 0) < quantity:
            conn.rollback(); conn.close()
            return None, f"Only {prod.get('quantity', 0)} in stock."
        now = _now()
        unit = float(prod.get("selling_price", 0) or 0)
        cur = conn.execute(
            """INSERT INTO service_parts(service_id,product_id,quantity,unit_price,added_at)
               VALUES(?,?,?,?,?)""",
            (service_id, product_id, quantity, unit, now))
        partid = cur.lastrowid
        conn.execute("UPDATE products SET quantity=quantity-?, updated_at=? WHERE id=?",
                     (quantity, now, product_id))
        balance = _one(conn, "SELECT quantity FROM products WHERE id=?", (product_id,))
        conn.execute(
            """INSERT INTO stock_history
               (item_type,source_table,source_id,product_name,change_qty,
                balance_after,reason,ref_type,ref_id,created_by,created_at)
               VALUES('product','products',?,?,?, ?,?,?, ?,?,?)""",
            (product_id, prod.get("name", ""), -quantity,
             int((balance or {}).get("quantity", 0) or 0),
             f"Service job #{service_id}", "service", service_id,
             created_by or "", now))
        total = _one(conn, "SELECT COALESCE(SUM(quantity*unit_price),0) AS t FROM service_parts WHERE service_id=?",
                     (service_id,))
        conn.execute("UPDATE services SET parts_cost=? WHERE id=?",
                     (float((total or {}).get("t", 0) or 0), service_id))
        conn.commit(); conn.close()
        logging.info(f"Service #{service_id}: part {product_id} x{quantity}")
        if created_by:
            _audit(created_by, "service_part_add", "service", service_id,
                         f"product #{product_id} x{quantity}")
        return partid, None
    except Exception as e:
        try: conn.rollback()
        except Exception: pass
        conn.close()
        logging.error(f"add_service_part: {e}", exc_info=True)
        return None, str(e)


def remove_service_part(part_id):
    """Remove a part from a job: restore stock, recalc cost, log reversal."""
    conn = get_connection()
    try:
        conn.execute("BEGIN")
        part = _one(conn, "SELECT * FROM service_parts WHERE id=?", (part_id,))
        if not part:
            conn.rollback(); conn.close()
            return False, "Part entry not found."
        now = _now()
        conn.execute("UPDATE products SET quantity=quantity+?, updated_at=? WHERE id=?",
                     (int(part.get("quantity", 0) or 0), now, part.get("product_id", 0)))
        balance = _one(conn, "SELECT quantity FROM products WHERE id=?", (part.get("product_id", 0),))
        prod = _one(conn, "SELECT name FROM products WHERE id=?", (part.get("product_id", 0),))
        conn.execute(
            """INSERT INTO stock_history
               (item_type,source_table,source_id,product_name,change_qty,
                balance_after,reason,ref_type,ref_id,created_at)
               VALUES('product','products',?,?,?,?,'Service part removed','service',?,?)""",
            (part.get("product_id", 0), (prod or {}).get("name", ""),
             int(part.get("quantity", 0) or 0),
             int((balance or {}).get("quantity", 0) or 0),
             part.get("service_id", 0), now))
        conn.execute("DELETE FROM service_parts WHERE id=?", (part_id,))
        total = _one(conn, "SELECT COALESCE(SUM(quantity*unit_price),0) AS t FROM service_parts WHERE service_id=?",
                     (part.get("service_id", 0),))
        conn.execute("UPDATE services SET parts_cost=? WHERE id=?",
                     (float((total or {}).get("t", 0) or 0), part.get("service_id", 0)))
        conn.commit(); conn.close()
        return True, None
    except Exception as e:
        try: conn.rollback()
        except Exception: pass
        conn.close()
        logging.error(f"remove_service_part: {e}", exc_info=True)
        return False, str(e)


def get_service_parts(service_id):
    try:
        conn = get_connection()
        rows = _rows(conn, """SELECT sp.*, p.name AS product_name
            FROM service_parts sp LEFT JOIN products p ON p.id=sp.product_id
            WHERE sp.service_id=? ORDER BY sp.id""", (service_id,))
        conn.close()
        return rows
    except Exception as e:
        logging.error(f"get_service_parts: {e}")
        return []


def delete_service(sid, created_by=""):
    conn = get_connection()
    conn.execute("DELETE FROM services WHERE id=?", (sid,))
    conn.commit(); conn.close()
    if created_by:
        _audit(created_by, "service_delete", "service", sid, "")


def get_service_summary():
    try:
        conn = get_connection()
        row = _one(conn, """
            SELECT COUNT(*) as total,
                   COALESCE(SUM(CASE WHEN status='Pending'     THEN 1 ELSE 0 END),0) as pending,
                   COALESCE(SUM(CASE WHEN status='Completed'   THEN 1 ELSE 0 END),0) as completed,
                   COALESCE(SUM(CASE WHEN status='In Progress' THEN 1 ELSE 0 END),0) as in_progress,
                   COALESCE(SUM(CASE WHEN status='Delivered'   THEN 1 ELSE 0 END),0) as delivered,
                   COALESCE(SUM(CASE WHEN status='Cancelled'   THEN 1 ELSE 0 END),0) as cancelled,
                   COALESCE(SUM(CASE WHEN status='Completed' THEN amount ELSE 0 END),0) as total_revenue
            FROM services""")
        conn.close()
        return row or {"total":0,"pending":0,"completed":0,"in_progress":0,
                       "delivered":0,"cancelled":0,"total_revenue":0}
    except Exception as e:
        logging.error(f"svc_summary: {e}")
        return {"total":0,"pending":0,"completed":0,"in_progress":0,
                "delivered":0,"cancelled":0,"total_revenue":0}


# ── BILLING ───────────────────────────────────────────────────────────────────

def reset_bill_counter(year, custom_start=0):
    """Reset the yearly bill counter to a custom start number (default 0, so next starts at 1)."""
    conn = get_connection()
    try:
        conn.execute("INSERT OR REPLACE INTO bill_counters(year, last_number) VALUES(?, ?)", (str(year), custom_start))
        conn.commit()
        conn.close()
        return True
    except Exception as e:
        logging.error(f"reset_bill_counter: {e}")
        return False

def _bill_discount(total, amount, kind):
    import math
    amount = float(amount)
    if not math.isfinite(total) or not math.isfinite(amount) or amount < 0:
        raise ValueError("Bill total and discount must be finite nonnegative numbers.")
    if kind not in ("Fixed", "Percentage"):
        raise ValueError("Invalid discount type.")
    if kind == "Percentage" and amount > 100:
        raise ValueError("Percentage discount cannot exceed 100.")
    discount = total * amount / 100 if kind == "Percentage" else amount
    if discount > total:
        raise ValueError("Discount cannot exceed the bill total.")
    return _paise(discount) / 100.0


def _allocate_discount_shares(gross_amounts, discount_amount, discount_type):
    """Allocate a bill discount across its lines in integer paise.

    Cumulative half-up allocation is deterministic and returns exactly the
    bill's discount in paise even when several lines share a percentage or
    fixed discount. Legacy rows are not rewritten; callers may use this as a
    review-only derivation when the stored allocation columns are NULL.
    """
    gross_paise = [max(0, _paise(value)) for value in gross_amounts]
    total_paise = sum(gross_paise)
    if total_paise <= 0:
        return [0 for _ in gross_paise]
    try:
        discount = _bill_discount(total_paise / 100.0, discount_amount or 0,
                                  discount_type or "Fixed")
    except (TypeError, ValueError):
        discount = 0.0
    discount_paise = min(total_paise, max(0, _paise(discount)))
    shares = []
    previous = 0
    cumulative = 0
    for gross in gross_paise:
        cumulative += gross
        target = _allocate_paise(discount_paise, cumulative, total_paise)
        shares.append(target - previous)
        previous = target
    return shares


def _included_gst(amount, rate):
    """Tax-inclusive GST breakup for a taxable line amount."""
    import math
    try:
        amount = float(amount or 0)
        rate = float(rate or 0)
    except (TypeError, ValueError):
        return 0.0
    if not (math.isfinite(amount) and math.isfinite(rate)):
        return 0.0
    if rate > 0 and amount > 0:
        from decimal import Decimal
        value = Decimal(str(amount))
        percentage = Decimal(str(rate))
        return _paise(value * percentage / (Decimal(100) + percentage)) / 100.0
    return 0.0


def _request_payload(request_context, created_by, legacy_fields):
    import json
    return json.dumps(
        [created_by, request_context] if request_context is not None else legacy_fields,
        sort_keys=True, allow_nan=False)


def bill_request_receipt(request_id, created_by, request_context):
    """Read-only check for a recorded server request sharing create_bill's payload format."""
    if not isinstance(request_id, str) or not request_id.strip() or len(request_id) > 128:
        return None, "Invalid billing request identifier."
    try:
        payload = _request_payload(request_context, created_by, None)
    except (TypeError, ValueError):
        return None, "Invalid billing request details."
    conn = get_connection()
    try:
        tables = {row["name"] for row in _rows(
            conn, "SELECT name FROM sqlite_master WHERE type='table' "
                  "AND name IN ('bill_requests','stopped_bill_requests')")}
        if "stopped_bill_requests" in tables:
            stopped = _one(conn, "SELECT reason FROM stopped_bill_requests WHERE request_id=?",
                           (request_id,))
            if stopped:
                return None, "This billing request was cancelled or its sale was deleted."
        if "bill_requests" not in tables:
            return None, None
        prior = _one(conn, "SELECT payload,bill_id FROM bill_requests WHERE request_id=?",
                     (request_id,))
        if not prior:
            return None, None
        if prior["payload"] != payload:
            return None, "Billing request identifier was already used for different details."
        return prior["bill_id"], None
    finally:
        conn.close()


def _ensure_request_tables(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS bill_requests("
                 "request_id TEXT PRIMARY KEY, payload TEXT NOT NULL, "
                 "bill_id INTEGER NOT NULL REFERENCES bills(bill_id) ON DELETE CASCADE)")
    conn.execute("CREATE TABLE IF NOT EXISTS stopped_bill_requests("
                 "request_id TEXT PRIMARY KEY, reason TEXT NOT NULL, stopped_at TEXT NOT NULL)")


def settle_bill_request(request_id):
    """Return an existing receipt or permanently prevent this pending request from posting."""
    if not isinstance(request_id, str) or not request_id.strip() or len(request_id) > 128:
        raise ValueError("Invalid billing request identifier.")
    conn = get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        _ensure_request_tables(conn)
        receipt = _one(conn, "SELECT bill_id FROM bill_requests WHERE request_id=?", (request_id,))
        if receipt:
            return {"status": "accepted", "bill_id": receipt["bill_id"]}
        conn.execute("INSERT OR IGNORE INTO stopped_bill_requests VALUES(?,?,?)",
                     (request_id, "cancelled", _now()))
        stopped = _one(conn, "SELECT reason FROM stopped_bill_requests WHERE request_id=?", (request_id,))
        conn.commit()
        return {"status": stopped["reason"]}
    finally:
        conn.close()


def create_bill(customer_name, items, payment_mode="Cash", customer_phone="", customer_address="",
                cash_amount=0.0, upi_amount=0.0, change_given=0.0, discount_amount=0.0, discount_type="Fixed", date_str=None, created_by="", request_id=None, request_context=None, order_ref=None):
    """
    Creates a new bill, generates a sequential year-based bill number, and deducts inventory stock.
    Supports Cash, UPI, and split payment modes.
    """
    if date_str and _refuses_locked_date(date_str):
        return None, f"Date {str(date_str)[:10]} falls in a locked closing period."
    conn = get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        check_legacy_transaction(conn)
        locked = _locked_day_error(conn, date_str or _now())
        if locked:
            raise ValueError(locked)
        request_payload = None
        if request_id is not None:
            if not isinstance(request_id, str) or not request_id.strip() or len(request_id) > 128:
                raise ValueError("Invalid billing request identifier.")
            request_payload = _request_payload(
                request_context, created_by,
                [customer_name, items, payment_mode, customer_phone, customer_address,
                 cash_amount, upi_amount, change_given, discount_amount, discount_type,
                 date_str, created_by])
            _ensure_request_tables(conn)
            if _one(conn, "SELECT reason FROM stopped_bill_requests WHERE request_id=?", (request_id,)):
                raise ValueError("This billing request was cancelled or its sale was deleted.")
            prior = _one(conn, "SELECT payload,bill_id FROM bill_requests WHERE request_id=?",
                         (request_id,))
            if prior:
                if prior["payload"] != request_payload:
                    raise ValueError("Billing request identifier was already used for different details.")
                conn.rollback()
                conn.close()
                return prior["bill_id"], None
        total_amount = total_profit = 0.0
        validated = []
        reserved = {}
        import math
        if not items:
            raise ValueError("A bill must contain at least one item.")

        for item in items:
            item_type = (item.get("item_type") or "product").lower()
            pid = int(item.get("product_id") or item.get("source_id") or 0)
            raw_qty = float(item.get("quantity", 1))
            if not math.isfinite(raw_qty) or raw_qty <= 0 or not raw_qty.is_integer():
                raise ValueError("Invalid quantity. Enter a positive whole number.")
            qty = int(raw_qty)
            sell = float(item.get("selling_price", item.get("rate", 0)))
            buy = float(item.get("purchase_price", 0))
            mrp = float(item.get("mrp", sell))
            if any(not math.isfinite(value) or value < 0 for value in (sell, buy, mrp)):
                raise ValueError("Prices must be finite nonnegative numbers.")
            source_table = item.get("source_table", "")

            if qty <= 0:
                conn.rollback(); conn.close()
                return None, f"Invalid quantity for: {item.get('product_name','Item')}"

            if item_type == "product":
                row = _one(conn, "SELECT quantity,selling_price,hsn,tax_rate,name FROM products WHERE id=?", (pid,))
                required = reserved.get(("product", pid), 0) + qty
                reserved[("product", pid)] = required
                if not row or row["quantity"] < required:
                    conn.rollback(); conn.close()
                    return None, f"Insufficient stock for: {item['product_name']}"
                source_table = "products"
            elif item_type == "tempered_glass":
                row = _one(conn, "SELECT quantity,selling_price FROM tempered_glass WHERE id=?", (pid,))
                required = reserved.get(("tempered_glass", pid), 0) + qty
                reserved[("tempered_glass", pid)] = required
                if not row or row["quantity"] < required:
                    conn.rollback(); conn.close()
                    return None, f"Insufficient tempered glass stock for: {item['product_name']}"
                source_table = "tempered_glass"
            else:
                source_table = source_table or item_type

            if request_context is not None and item_type in ("product", "tempered_glass"):
                if order_ref and ((row["hsn"] or "") != item["hsn"] or
                                  float(row["tax_rate"] or 0) != item["tax_rate"] or
                                  row["name"] != item["product_name"]):
                    raise ValueError("Product or tax details changed. Create a revised quotation.")
                expected = item.get("expected_paise")
                if (_paise(row["selling_price"]) != _paise(sell) or
                        (expected is not None and expected != _paise(sell))):
                    raise ValueError("Price changed. Refresh the catalog and confirm the new total.")
            subtotal = sell * qty
            profit   = (sell - buy) * qty
            total_amount += subtotal
            total_profit += profit
            rate, gst = _line_tax(conn, item_type, pid, subtotal)
            if ("expected_tax_rate" in item and
                    float(item["expected_tax_rate"]) != rate):
                raise ValueError("Tax details changed. Refresh the quote.")
            validated.append((item_type, source_table, pid, qty, subtotal, profit, item, buy, sell, mrp, rate, gst))

        # Calculate discount
        discount_amount = float(discount_amount)
        if not math.isfinite(discount_amount) or discount_amount < 0:
            raise ValueError("Discount must be a finite nonnegative number.")
        if discount_type not in ("Fixed", "Percentage"):
            raise ValueError("Invalid discount type.")
        if discount_type == "Percentage" and discount_amount > 100:
            raise ValueError("Percentage discount cannot exceed 100.")
        discount_val = _bill_discount(total_amount, discount_amount, discount_type)

        # Allocate the bill discount to lines in paise and record tax on the
        # post-discount taxable value. Header totals and profit stay unchanged.
        discount_shares = _allocate_discount_shares(
            [row[4] for row in validated], discount_amount, discount_type)
        allocated = []
        for idx, row in enumerate(validated):
            item_type, source_table, pid, qty, subtotal, profit, item, buy, sell, mrp, rate, line_gst = row
            share = discount_shares[idx]
            net_paise = max(0, _paise(subtotal) - share)
            net = net_paise / 100.0
            gst = _included_gst(net, rate) if share else line_gst
            allocated.append((item_type, source_table, pid, qty, subtotal, profit,
                              item, buy, sell, mrp, rate, gst, share / 100.0, net))
        validated = allocated

        total_after_discount = max(0.0, total_amount - discount_val)
        total_savings = discount_val

# Yearly bill numbering sequence (atomic to prevent race conditions)
        dt_now = datetime.now()
        if date_str:
            try:
                dt_now = datetime.strptime(date_str, "%Y-%m-%d %H:%M:%S")
            except:
                pass
        year_str = dt_now.strftime("%Y")
        
        # Atomic insert-or-increment: if row exists, increment last_number; otherwise insert with 0
        conn.execute("INSERT INTO bill_counters(year, last_number) VALUES(?, 0) ON CONFLICT(year) DO UPDATE SET last_number = last_number + 1", (year_str,))
        last_row = _one(conn, "SELECT last_number FROM bill_counters WHERE year = ?", (year_str,))
        last_num = last_row["last_number"] if last_row else 1
        bill_no = f"{year_str}-{last_num}"

        # Adjust total_profit with the absolute discount
        total_profit = total_profit - discount_val

        cur = conn.execute(
            """INSERT INTO bills(customer_name, customer_phone, customer_address, total_amount, total_profit, 
                                 total_savings, bill_date, payment_mode, cash_amount, upi_amount, change_given, 
                                 discount_amount, discount_type, bill_status, bill_no, original_bill_id, is_edited)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0)""",
            (customer_name, customer_phone, customer_address, total_after_discount, total_profit, 
             total_savings, date_str or dt_now.strftime("%Y-%m-%d %H:%M:%S"), payment_mode, cash_amount, upi_amount, change_given, 
             discount_amount, discount_type, 'Normal', bill_no, None))
        bill_id = cur.lastrowid
        if order_ref:
            import sales_orders
            sales_orders.attach(conn, order_ref, bill_id, created_by)
        
        now = _now()
        for item_type, source_table, pid, qty, subtotal, profit, item, buy, sell, mrp, rate, gst, discount_share, net_subtotal in validated:
            item_cursor = conn.execute(
                """INSERT INTO bill_items
                   (bill_id,product_id,product_name,quantity,mrp,purchase_price,
                    selling_price,subtotal,profit,item_type,source_table,source_id,
                    product_code,category,tax_rate,gst_amount,discount_share,net_subtotal)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (bill_id, pid, item["product_name"], qty, mrp, buy, sell, subtotal, profit,
                 item_type, source_table, pid, item.get("product_code", ""),
                 item.get("category", ""), rate, gst, discount_share, net_subtotal))
            
            if item_type == "product":
                import inventory_tracking
                inventory_tracking.issue(conn, pid, item.get("lot_id"), qty,
                                         "sale", item_cursor.lastrowid)
                conn.execute(
                    "UPDATE products SET quantity=quantity-?, updated_at=? WHERE id=?",
                    (qty, now, pid))
                balance = _one(conn, "SELECT quantity FROM products WHERE id=?", (pid,))
            elif item_type == "tempered_glass":
                conn.execute(
                    "UPDATE tempered_glass SET quantity=quantity-?, updated_at=? WHERE id=?",
                    (qty, now, pid))
                balance = _one(conn, "SELECT quantity FROM tempered_glass WHERE id=?", (pid,))
            else:
                balance = {"quantity": 0}
                
            if item_type in ("product", "tempered_glass"):
                conn.execute(
                    """INSERT INTO stock_history
                       (item_type,source_table,source_id,product_name,change_qty,
                        balance_after,reason,ref_type,ref_id,created_at)
                       VALUES(?,?,?,?,?,?,?,?,?,?)""",
                    (item_type, source_table, pid, item["product_name"], -qty,
                     int((balance or {}).get("quantity", 0) or 0), "Bill sale", "bill", bill_id, now))
                     
            conn.execute(
                "INSERT INTO sales(product_name,quantity,total_amount,sales_date,bill_id) VALUES(?,?,?,?,?)",
                (item["product_name"], qty, subtotal, now, bill_id))

        # Ledger: receivable debit + collected-payment credits (same txn).
        _post_bill_ledger(conn, bill_id, customer_name, total_after_discount,
                          payment_mode, cash_amount, upi_amount, bill_no,
                          date_str or now, created_by)

        if request_id is not None:
            conn.execute("INSERT INTO bill_requests(request_id,payload,bill_id) VALUES(?,?,?)",
                         (request_id, request_payload, bill_id))

        conn.commit(); conn.close()
        logging.info("Bill #%s created", bill_id)
        if created_by:
            _audit(created_by, "bill_create", "bill", bill_id,
                         f"{bill_no} ₹{total_after_discount:.2f} {payment_mode}")
        return bill_id, None
    except Exception as e:
        try: conn.rollback()
        except: pass
        conn.close()
        logging.error(f"create_bill: {e}", exc_info=True)
        return None, str(e)


def delete_bill(bill_id, created_by=""):
    """Hard-delete bill and restore stock. Returns True/False."""
    conn = get_connection()
    try:
        conn.execute("BEGIN")
        check_legacy_transaction(conn)
        import inventory_tracking
        if inventory_tracking.bill_has_tracking(conn, bill_id):
            raise ValueError("Tracked bills must be cancelled instead of deleted.")
        now = _now()
        items = _rows(conn, "SELECT product_id, source_id, item_type, product_name, quantity FROM bill_items WHERE bill_id=?",
                      (bill_id,))
        for it in items:
            item_type = (it.get("item_type") or "product").lower()
            source_id = it.get("source_id") or it.get("product_id") or 0
            if item_type == "product" and source_id:
                conn.execute("UPDATE products SET quantity=quantity+? WHERE id=?",
                             (it["quantity"], source_id))
                balance = _one(conn, "SELECT quantity FROM products WHERE id=?", (source_id,))
                conn.execute(
                    """INSERT INTO stock_history
                       (item_type,source_table,source_id,product_name,change_qty,
                        balance_after,reason,ref_type,ref_id,created_at)
                       SELECT 'product','products',?,?,?,?,'Bill deleted','bill',?,?""",
                    (source_id, it.get("product_name", ""), it["quantity"],
                     int((balance or {}).get("quantity", 0) or 0), bill_id, _now()))
            elif item_type == "tempered_glass" and source_id:
                conn.execute("UPDATE tempered_glass SET quantity=quantity+? WHERE id=?",
                             (it["quantity"], source_id))
                balance = _one(conn, "SELECT quantity FROM tempered_glass WHERE id=?", (source_id,))
                conn.execute(
                    """INSERT INTO stock_history
                       (item_type,source_table,source_id,product_name,change_qty,
                        balance_after,reason,ref_type,ref_id,created_at)
                       SELECT 'tempered_glass','tempered_glass',?,?,?,?,'Bill deleted','bill',?,?""",
                    (source_id, it.get("product_name", ""), it["quantity"],
                     int((balance or {}).get("quantity", 0) or 0), bill_id, _now()))
        conn.execute("DELETE FROM bill_items WHERE bill_id=?", (bill_id,))
        conn.execute("DELETE FROM sales WHERE bill_id=?", (bill_id,))
        # Reduce active allocations on the bill proportionally (reverse fully,
        # reduce partially) instead of silently deleting them, preserving
        # allocation history.
        refund_paise = 0  # no refund on delete, just reverse allocations
        alloc_rows = conn.execute("""
            SELECT id, amount_paise FROM customer_receipt_allocations
            WHERE bill_id=? AND status='Active'
            ORDER BY allocated_at ASC
        """, (bill_id,)).fetchall()
        for alloc in alloc_rows:
            alloc_id = alloc["id"]
            orig_amt = int(alloc["amount_paise"] or 0)
            # Reverse entire allocation (no refund to distribute on delete)
            conn.execute(
                """UPDATE customer_receipt_allocations
                   SET status='Reversed', reversed_at=?,
                       reversed_by=?, reversal_reason=?
                   WHERE id=? AND status='Active'""",
                (now, created_by or "", "Bill deleted", alloc_id))
        _void_journal(conn, "sale", bill_id, "Bill deleted", created_by)
        # Preserve the retry barrier before foreign keys remove the receipt mapping.
        if _one(conn, "SELECT name FROM sqlite_master WHERE type='table' AND name='bill_requests'"):
            _ensure_request_tables(conn)
            conn.execute("INSERT OR IGNORE INTO stopped_bill_requests "
                         "SELECT request_id, 'deleted', ? FROM bill_requests WHERE bill_id=?",
                         (_now(), bill_id))
        conn.execute("DELETE FROM bills WHERE bill_id=?", (bill_id,))
        _clear_voucher_ledger(conn, "sale", bill_id)
        conn.commit(); conn.close()
        logging.info(f"Bill #{bill_id} deleted, stock restored.")
        if created_by:
            _audit(created_by, "bill_delete", "bill", bill_id,
                         "Hard delete; stock restored.")
        return True
    except Exception as e:
        try: conn.rollback()
        except: pass
        conn.close()
        logging.error(f"delete_bill: {e}")
        return False


def cancel_bill(bill_id, reason="", created_by="", *, action=None):
    """Soft-cancel a bill: restore stock, keep the header for audit.

    Unlike hard delete_bill(), the bill row survives with deleted=1 and
    bill_status='Cancelled' (plus cancel_reason). Items/sales/ledger legs
    are removed exactly like a hard delete so every aggregate that filters
    deleted=0 stays net-correct. Returns (True, None) or (False, err).
    """
    conn = get_connection()
    try:
        import reversal_evidence as evidence
        conn.execute("BEGIN IMMEDIATE")
        check_legacy_transaction(conn)
        prepared = evidence.prepare(conn, bill_id, "cancel", reason, created_by, {}, action)
        if "replay" in prepared:
            conn.rollback(); conn.close()
            return True, None
        evidence.verify_sale_journal(conn, prepared, _paise)
        locked = _locked_day_error(conn, prepared["before"]["header"]["bill_date"])
        if locked:
            raise ValueError(locked)
        evidence.confirm(prepared, _paise(prepared["before"]["header"]["total_amount"]))
        brow = _one(conn, "SELECT bill_status, COALESCE(deleted,0) AS deleted FROM bills WHERE bill_id=?",
                    (bill_id,))
        if not brow:
            conn.rollback(); conn.close()
            return False, "Bill not found."
        if brow.get("deleted") or (brow.get("bill_status") or "") in ("Cancelled", "Return"):
            conn.rollback(); conn.close()
            return False, "Only active Normal/Edited bills can be cancelled."
        items = _rows(conn, "SELECT id, product_id, source_id, item_type, product_name, quantity FROM bill_items WHERE bill_id=?",
                      (bill_id,))
        if not items:
            raise ValueError("Original invoice lines are unavailable. Cancellation requires review.")
        now = _now()
        for it in items:
            item_type = (it.get("item_type") or "product").lower()
            source_id = it.get("source_id") or it.get("product_id") or 0
            if item_type in ("product", "tempered_glass") and not source_id:
                raise ValueError("Original stock reference is missing.")
            if item_type == "product" and source_id:
                import inventory_tracking
                inventory_tracking.restore_sale(conn, source_id, it["id"], it["quantity"], bill_id)
                updated = conn.execute("UPDATE products SET quantity=quantity+? WHERE id=?",
                                       (it["quantity"], source_id))
                if updated.rowcount != 1:
                    raise ValueError("Original product is missing.")
                balance = _one(conn, "SELECT quantity FROM products WHERE id=?", (source_id,))
                conn.execute(
                    """INSERT INTO stock_history
                       (item_type,source_table,source_id,product_name,change_qty,
                        balance_after,reason,ref_type,ref_id,created_at)
                       VALUES('product','products',?,?,?,?,'Bill cancelled','bill',?,?)""",
                    (source_id, it.get("product_name", ""), it["quantity"],
                     int((balance or {}).get("quantity", 0) or 0), bill_id, now))
            elif item_type == "tempered_glass" and source_id:
                updated = conn.execute("UPDATE tempered_glass SET quantity=quantity+? WHERE id=?",
                                       (it["quantity"], source_id))
                if updated.rowcount != 1:
                    raise ValueError("Original glass item is missing.")
                balance = _one(conn, "SELECT quantity FROM tempered_glass WHERE id=?", (source_id,))
                conn.execute(
                    """INSERT INTO stock_history
                       (item_type,source_table,source_id,product_name,change_qty,
                        balance_after,reason,ref_type,ref_id,created_at)
                       VALUES('tempered_glass','tempered_glass',?,?,?,?,'Bill cancelled','bill',?,?)""",
                    (source_id, it.get("product_name", ""), it["quantity"],
                     int((balance or {}).get("quantity", 0) or 0), bill_id, now))
        conn.execute("DELETE FROM bill_items WHERE bill_id=?", (bill_id,))
        conn.execute("DELETE FROM sales WHERE bill_id=?", (bill_id,))
        _void_journal(conn, "sale", bill_id, "Bill cancelled", created_by)
        _clear_voucher_ledger(conn, "sale", bill_id)
        # Preserve allocation history but release the money: reversing the
        # link turns those receipt amounts back into unallocated advances.
        _ensure_journal_tables(conn)
        conn.execute(
            """UPDATE customer_receipt_allocations
               SET status='Reversed', reversed_at=?, reversed_by=?,
                   reversal_reason='Bill cancelled'
               WHERE bill_id=? AND status='Active'""",
            (now, created_by or "", bill_id))
        conn.execute("UPDATE bills SET deleted=1, bill_status='Cancelled', cancel_reason=? WHERE bill_id=?",
                     (reason or "", bill_id))
        if _one(conn, "SELECT name FROM sqlite_master WHERE type='table' AND name='bill_requests'"):
            _ensure_request_tables(conn)
            conn.execute("INSERT OR IGNORE INTO stopped_bill_requests "
                         "SELECT request_id, 'deleted', ? FROM bill_requests WHERE bill_id=?", (now,bill_id))
            conn.execute("DELETE FROM bill_requests WHERE bill_id=?", (bill_id,))
        evidence.finish(conn, prepared, {"bill_id": bill_id, "status": "Cancelled"}, now)
        conn.commit(); conn.close()
        logging.info(f"Bill #{bill_id} cancelled by {created_by or 'unknown'}: {reason}")
        _audit(created_by or "unknown", "bill_cancel", "bill", bill_id,
                     reason or "")
        return True, None
    except Exception as e:
        try: conn.rollback()
        except Exception: pass
        conn.close()
        logging.error(f"cancel_bill: {e}")
        message = str(e)
        return False, "Bill not found." if message == "Original bill not found." else message


def update_bill(bill_id, customer_name, customer_phone, customer_address, items, payment_mode="Cash",
                cash_amount=0.0, upi_amount=0.0, change_given=0.0, discount_amount=0.0, discount_type="Fixed", edited_by="Admin", created_by=""):
    """
    Updates an existing bill, corrects inventory differences, and saves new details.
    """
    conn = get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        check_legacy_transaction(conn)
        import inventory_tracking
        if inventory_tracking.bill_has_tracking(conn, bill_id):
            raise ValueError("Tracked bills must be cancelled and reissued.")
        now = _now()

        # Refuse to edit cancelled/deleted bills — cancel is terminal.
        if _one(conn, "SELECT id FROM sales_orders WHERE invoice=?", (bill_id,)):
            conn.rollback(); conn.close()
            return False, "This bill is linked to an order. Use a return or cancel and reissue."
        brow = _one(conn, "SELECT bill_status, bill_date, COALESCE(deleted,0) AS deleted FROM bills WHERE bill_id=?",
                    (bill_id,))
        if not brow:
            conn.rollback(); conn.close()
            return False, "Bill not found."
        if brow.get("deleted") or (brow.get("bill_status") or "") in ("Cancelled", "Return"):
            conn.rollback(); conn.close()
            return False, "Cancelled/returned bills cannot be edited."
        locked = _locked_day_error(conn, brow.get("bill_date"))
        if locked:
            raise ValueError(locked)
        
        # 1. Restore stock of all old bill items
        old_items = _rows(conn, "SELECT id, product_id, source_id, item_type, product_name, quantity FROM bill_items WHERE bill_id=?", (bill_id,))
        for it in old_items:
            item_type = (it.get("item_type") or "product").lower()
            source_id = it.get("source_id") or it.get("product_id") or 0
            qty = it["quantity"]
            if item_type == "product" and source_id:
                conn.execute("UPDATE products SET quantity=quantity+?, updated_at=? WHERE id=?", (qty, now, source_id))
                balance = _one(conn, "SELECT quantity FROM products WHERE id=?", (source_id,))
                conn.execute(
                    """INSERT INTO stock_history
                       (item_type,source_table,source_id,product_name,change_qty,
                        balance_after,reason,ref_type,ref_id,created_at)
                       VALUES('product','products',?,?,?,?,'Bill Edit Restore','bill',?,?)""",
                    (source_id, it.get("product_name", ""), qty, int((balance or {}).get("quantity", 0) or 0), bill_id, now))
            elif item_type == "tempered_glass" and source_id:
                conn.execute("UPDATE tempered_glass SET quantity=quantity+?, updated_at=? WHERE id=?", (qty, now, source_id))
                balance = _one(conn, "SELECT quantity FROM tempered_glass WHERE id=?", (source_id,))
                conn.execute(
                    """INSERT INTO stock_history
                       (item_type,source_table,source_id,product_name,change_qty,
                        balance_after,reason,ref_type,ref_id,created_at)
                       VALUES('tempered_glass','tempered_glass',?,?,?,?,'Bill Edit Restore','bill',?,?)""",
                    (source_id, it.get("product_name", ""), qty, int((balance or {}).get("quantity", 0) or 0), bill_id, now))

        # Delete old items from bill_items and sales logs
        conn.execute("DELETE FROM bill_items WHERE bill_id=?", (bill_id,))
        conn.execute("DELETE FROM sales WHERE bill_id=?", (bill_id,))

        # 2. Validate and deduct stock for new items
        total_amount = total_profit = 0.0
        validated = []
        reserved = {}
        import math
        if not items:
            raise ValueError("A bill must contain at least one item.")
        for item in items:
            item_type = (item.get("item_type") or "product").lower()
            pid = int(item.get("product_id") or item.get("source_id") or 0)
            raw_qty = float(item.get("quantity", 1))
            if not math.isfinite(raw_qty) or raw_qty <= 0 or not raw_qty.is_integer():
                raise ValueError("Invalid quantity. Enter a positive whole number.")
            qty = int(raw_qty)
            sell = float(item.get("selling_price", item.get("rate", 0)))
            buy = float(item.get("purchase_price", 0))
            mrp = float(item.get("mrp", sell))
            if any(not math.isfinite(value) or value < 0 for value in (sell, buy, mrp)):
                raise ValueError("Prices must be finite nonnegative numbers.")
            source_table = item.get("source_table", "")

            if qty <= 0:
                conn.rollback(); conn.close()
                return False, f"Invalid quantity for: {item.get('product_name','Item')}"

            if item_type == "product":
                row = _one(conn, "SELECT quantity FROM products WHERE id=?", (pid,))
                required = reserved.get(("product", pid), 0) + qty
                reserved[("product", pid)] = required
                if not row or row["quantity"] < required:
                    conn.rollback(); conn.close()
                    return False, f"Insufficient stock for: {item['product_name']}"
                source_table = "products"
            elif item_type == "tempered_glass":
                row = _one(conn, "SELECT quantity FROM tempered_glass WHERE id=?", (pid,))
                required = reserved.get(("tempered_glass", pid), 0) + qty
                reserved[("tempered_glass", pid)] = required
                if not row or row["quantity"] < required:
                    conn.rollback(); conn.close()
                    return False, f"Insufficient tempered glass stock for: {item['product_name']}"
                source_table = "tempered_glass"
            else:
                source_table = source_table or item_type

            subtotal = sell * qty
            profit   = (sell - buy) * qty
            total_amount += subtotal
            total_profit += profit
            rate, gst = _line_tax(conn, item_type, pid, subtotal)
            validated.append((item_type, source_table, pid, qty, subtotal, profit, item, buy, sell, mrp, rate, gst))

        # Recalculate discount and allocate it across lines in paise so the
        # line tax basis matches the discounted bill total.
        discount_val = _bill_discount(total_amount, discount_amount, discount_type)
        discount_shares = _allocate_discount_shares(
            [row[4] for row in validated], discount_amount, discount_type)
        allocated = []
        for idx, row in enumerate(validated):
            item_type, source_table, pid, qty, subtotal, profit, item, buy, sell, mrp, rate, line_gst = row
            share = discount_shares[idx]
            net_paise = max(0, _paise(subtotal) - share)
            net = net_paise / 100.0
            gst = _included_gst(net, rate) if share else line_gst
            allocated.append((item_type, source_table, pid, qty, subtotal, profit,
                              item, buy, sell, mrp, rate, gst, share / 100.0, net))
        validated = allocated

        total_after_discount = max(0.0, total_amount - discount_val)
        total_savings = discount_val
        total_profit = total_profit - discount_val

        # 3. Write new items and deduct stock
        for item_type, source_table, pid, qty, subtotal, profit, item, buy, sell, mrp, rate, gst, discount_share, net_subtotal in validated:
            conn.execute(
                """INSERT INTO bill_items
                   (bill_id,product_id,product_name,quantity,mrp,purchase_price,
                    selling_price,subtotal,profit,item_type,source_table,source_id,
                    product_code,category,tax_rate,gst_amount,discount_share,net_subtotal)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (bill_id, pid, item["product_name"], qty, mrp, buy, sell, subtotal, profit,
                 item_type, source_table, pid, item.get("product_code", ""),
                 item.get("category", ""), rate, gst, discount_share, net_subtotal))

            if item_type == "product":
                conn.execute("UPDATE products SET quantity=quantity-?, updated_at=? WHERE id=?", (qty, now, pid))
                balance = _one(conn, "SELECT quantity FROM products WHERE id=?", (pid,))
            elif item_type == "tempered_glass":
                conn.execute("UPDATE tempered_glass SET quantity=quantity-?, updated_at=? WHERE id=?", (qty, now, pid))
                balance = _one(conn, "SELECT quantity FROM tempered_glass WHERE id=?", (pid,))
            else:
                balance = {"quantity": 0}

            if item_type in ("product", "tempered_glass"):
                conn.execute(
                    """INSERT INTO stock_history
                       (item_type,source_table,source_id,product_name,change_qty,
                        balance_after,reason,ref_type,ref_id,created_at)
                       VALUES(?,?,?,?,?,?,?,?,?,?)""",
                    (item_type, source_table, pid, item["product_name"], -qty,
                     int((balance or {}).get("quantity", 0) or 0), "Bill edit sale", "bill", bill_id, now))

            conn.execute(
                "INSERT INTO sales(product_name,quantity,total_amount,sales_date,bill_id) VALUES(?,?,?,?,?)",
                (item["product_name"], qty, subtotal, now, bill_id))

        # 4. Update bill details in bills table
        conn.execute(
            """UPDATE bills SET customer_name=?, customer_phone=?, customer_address=?, total_amount=?, total_profit=?, 
                               total_savings=?, payment_mode=?, cash_amount=?, upi_amount=?, change_given=?, 
                               discount_amount=?, discount_type=?, is_edited=1, edited_on=?, edited_by=?, bill_status='Edited'
               WHERE bill_id=?""",
             (customer_name, customer_phone, customer_address, total_after_discount, total_profit, 
              total_savings, payment_mode, cash_amount, upi_amount, change_given, 
              discount_amount, discount_type, now, edited_by, bill_id))

        # Ledger: clear stale legs, re-post the edited bill (same txn).
        brow = _one(conn, "SELECT bill_no FROM bills WHERE bill_id=?", (bill_id,))
        _post_bill_ledger(conn, bill_id, customer_name, total_after_discount,
                          payment_mode, cash_amount, upi_amount,
                          (brow or {}).get("bill_no", ""), now, created_by)

        conn.commit(); conn.close()
        logging.info(f"Bill #{bill_id} updated successfully.")
        if created_by:
            _audit(created_by, "bill_update", "bill", bill_id,
                         f"₹{total_after_discount:.2f}")
        return True, None
    except Exception as e:
        try: conn.rollback()
        except: pass
        conn.close()
        logging.error(f"update_bill error: {e}", exc_info=True)
        return False, str(e)


def add_bill_return(original_bill_id, returned_items, reason, refund_amount, created_by="", preview=False, *, action=None):
    """
    Processes the return of items from a bill.
    Restores inventory, creates negative transaction details, and creates a return bill record.
    Multiple partial returns are cumulative; each return line allocates the
    original line's recorded discount and tax in paise so full returns close exactly.
    """
    conn = get_readonly_connection() if preview else get_connection()
    try:
        import reversal_evidence as evidence
        if preview and action is not None:
            raise ValueError("A preview cannot commit an action.")
        conn.execute("BEGIN" if preview else "BEGIN IMMEDIATE")
        check_legacy_transaction(conn)
        prepared = None if preview else evidence.prepare(
            conn, original_bill_id, "return", reason, created_by,
            [returned_items, refund_amount], action)
        if prepared and "replay" in prepared:
            conn.rollback(); conn.close()
            return prepared["replay"]["return_bill_id"], None
        if prepared:
            evidence.verify_sale_journal(conn, prepared, _paise)
        now = _now()
        locked = _locked_day_error(conn, now)
        if locked:
            raise ValueError(locked)

        # 1. Fetch original bill details
        orig = _one(conn, "SELECT * FROM bills WHERE bill_id=?", (original_bill_id,))
        if not orig:
            conn.rollback(); conn.close()
            return None, "Original bill not found."
        if (orig.get("deleted") or 0) or (orig.get("bill_status") or "") == "Cancelled":
            conn.rollback(); conn.close()
            return None, "Cancelled/returned bills cannot be returned."
        if orig.get("original_bill_id"):
            conn.rollback(); conn.close()
            return None, "Return bills cannot be returned."

        # 2. Validate refund and requested return lines before writing anything
        import math
        refund_amount = float(refund_amount or 0)
        if not math.isfinite(refund_amount) or refund_amount < 0:
            raise ValueError("Refund amount must be a finite nonnegative number.")
        if not returned_items:
            raise ValueError("Select at least one item to return.")
        requests = []
        for item in returned_items:
            raw_qty = float(item.get("quantity", 0))
            if not math.isfinite(raw_qty) or raw_qty <= 0 or not raw_qty.is_integer():
                raise ValueError("Return quantity must be a positive whole number.")
            kind = (item.get("item_type") or "product").lower()
            pid = int(item.get("product_id") or item.get("source_id") or 0)
            requests.append((item, kind, pid, int(raw_qty)))

        orig_line_rows = _rows(
            conn, "SELECT * FROM bill_items WHERE bill_id=? ORDER BY id",
            (original_bill_id,))
        if not orig_line_rows:
            raise ValueError("Original bill has no items to return.")

        # Effective discount/net amounts for this original bill. New rows carry
        # stored allocation columns; legacy rows are derived for return math
        # only (their stored tax is never rewritten).
        stored_complete = all(
            row.get("net_subtotal") is not None
            and row.get("discount_share") is not None
            for row in orig_line_rows)
        orig_lines = []
        if stored_complete:
            for row in orig_line_rows:
                line = dict(row)
                line["_discount_share_paise"] = _paise(line.get("discount_share") or 0)
                line["_net_paise"] = _paise(line.get("net_subtotal") or 0)
                orig_lines.append(line)
        else:
            shares = _allocate_discount_shares(
                [row["subtotal"] for row in orig_line_rows],
                orig.get("discount_amount") or 0,
                orig.get("discount_type") or "Fixed")
            for row, share in zip(orig_line_rows, shares):
                line = dict(row)
                line["_discount_share_paise"] = share
                line["_net_paise"] = max(0, _paise(line["subtotal"]) - share)
                line["discount_share"] = share / 100.0
                line["net_subtotal"] = line["_net_paise"] / 100.0
                orig_lines.append(line)

        by_id = {int(line["id"]): line for line in orig_lines}
        returned = {int(line["id"]): 0 for line in orig_lines}

        # 3. Count quantities already returned against each original line.
        return_rows = _rows(
            conn,
            """SELECT i.id,i.bill_id,i.product_id,i.item_type,i.quantity,
                      i.original_item_id
               FROM bill_items i JOIN bills b ON b.bill_id=i.bill_id
               WHERE b.original_bill_id=? AND COALESCE(b.deleted,0)=0
                 AND COALESCE(b.bill_status,'') != 'Cancelled'
                 AND i.quantity<0
               ORDER BY i.bill_id,i.id""",
            (original_bill_id,))
        for ret in return_rows:
            qty = -int(ret["quantity"] or 0)
            original_item_id = int(ret.get("original_item_id") or 0)
            if original_item_id in returned:
                returned[original_item_id] += qty
                continue
            # Legacy return rows had no original_item_id: match FIFO by product/type.
            for line in orig_lines:
                lid = int(line["id"])
                if (int(line.get("product_id") or 0) == int(ret.get("product_id") or 0)
                        and (line.get("item_type") or "product").lower()
                        == (ret.get("item_type") or "product").lower()
                        and returned[lid] < int(line.get("quantity") or 0)):
                    returned[lid] += qty
                    break

        remaining = {
            int(line["id"]): max(0, int(line.get("quantity") or 0)
                                  - returned[int(line["id"])])
            for line in orig_lines}

        # Resolve each requested item to one or more original lines (FIFO if no
        # line id was supplied and duplicate product lines exist).
        planned = []
        for item, kind, pid, qty in requests:
            wanted_id = item.get("id")
            if wanted_id not in (None, ""):
                try:
                    wanted_id = int(wanted_id)
                except (TypeError, ValueError):
                    raise ValueError("Invalid original invoice line identifier.")
                line = by_id.get(wanted_id)
                if (not line
                        or (line.get("item_type") or "product").lower() != kind
                        or int(line.get("product_id") or 0) != pid):
                    raise ValueError("Return item does not match an original invoice line.")
                if qty > remaining[wanted_id]:
                    raise ValueError("Return quantity exceeds the original invoice quantity.")
                remaining[wanted_id] -= qty
                planned.append((item, line, qty))
                continue
            left = qty
            for line in orig_lines:
                lid = int(line["id"])
                if ((line.get("item_type") or "product").lower() != kind
                        or int(line.get("product_id") or 0) != pid):
                    continue
                take = min(left, remaining[lid])
                if take > 0:
                    remaining[lid] -= take
                    left -= take
                    planned.append((item, line, take))
                if left == 0:
                    break
            if left > 0:
                raise ValueError("Return quantity exceeds the original invoice quantity.")

        # Quote against the same cumulative invoice allocations used below.
        quoted_quantities = dict(returned)
        refund_paise = 0
        for _item, line, qty in planned:
            lid = int(line["id"])
            previous = quoted_quantities[lid]
            whole = int(line["quantity"])
            current = previous + qty
            gross = _paise(line["subtotal"])
            discount = int(line["_discount_share_paise"])
            refund_paise += (
                _allocate_paise(gross, current, whole)
                - _allocate_paise(gross, previous, whole)
                - _allocate_paise(discount, current, whole)
                + _allocate_paise(discount, previous, whole))
            quoted_quantities[lid] = current
        if preview:
            conn.rollback()
            conn.close()
            return refund_paise / 100.0, None
        requested_paise = _paise(refund_amount)
        evidence.confirm(prepared, refund_paise)
        if action is not None:
            prior_ids = {r["bill_id"] for r in prepared["before"]["related"]
                         if not r["deleted"] and r["bill_status"] != "Cancelled"}
            receipts = conn.execute("""SELECT result_json FROM bill_reversal_evidence
                WHERE bill_id=? AND kind='return'""", (original_bill_id,)).fetchall()
            import json
            recorded_ids = {json.loads(r["result_json"])["return_bill_id"] for r in receipts}
            if not prior_ids.issubset(recorded_ids):
                raise ValueError("Earlier returns lack verified evidence. Review required.")
            prior_refunds = sum(-_paise(r["total_amount"]) for r in prepared["before"]["related"]
                                if r["bill_id"] in prior_ids)
            if prior_refunds < 0 or prior_refunds + requested_paise > _paise(orig["total_amount"]):
                raise ValueError("Refund exceeds the original invoice entitlement.")
            if requested_paise != refund_paise:
                raise ValueError("Confirmed refund must equal the current quote.")
            if orig.get("payment_mode") not in ("Cash", "UPI"):
                raise ValueError("This payment mode requires a separate refund review.")
        withheld_paise = refund_paise - requested_paise
        # Existing non-taxed workflows support a reduced refund. Record the
        # withheld amount as a return deduction so the line and header agree.
        if withheld_paise < 0 or (withheld_paise and any(
                float(line.get("tax_rate") or 0) for _, line, _ in planned)):
            raise ValueError("Refund differs from the original discounted invoice amount. Refresh the return quote.")
        refund_amount = requested_paise / 100.0
        withheld_so_far = 0
        quoted_so_far = 0

        # 4. Insert return header and link row
        cur = conn.execute(
            "INSERT INTO bill_returns(original_bill_id, reason, refund_amount, return_date) VALUES(?,?,?,?)",
            (original_bill_id, reason, refund_amount, now))
        return_id = cur.lastrowid

        # 5. Create negative bill in bills
        dt_now = datetime.now()
        year_str = dt_now.strftime("%Y")

        conn.execute("INSERT INTO bill_counters(year, last_number) VALUES(?, 0) ON CONFLICT(year) DO UPDATE SET last_number = last_number + 1", (year_str,))
        last_row = _one(conn, "SELECT last_number FROM bill_counters WHERE year = ?", (year_str,))
        last_num = last_row["last_number"] if last_row else 1
        bill_no = f"{year_str}-R-{last_num}"

        # Calculate return profit/loss from the original invoice snapshots.
        total_profit = 0.0
        for _item, line, qty in planned:
            sell = float(line.get("selling_price") or 0)
            buy = float(line.get("purchase_price") or 0)
            total_profit += (sell - buy) * qty

        conn.execute(
            """INSERT INTO bills(customer_name, customer_phone, customer_address, total_amount, total_profit, 
                                 total_savings, bill_date, payment_mode, cash_amount, upi_amount, change_given, 
                                 discount_amount, discount_type, bill_status, bill_no, original_bill_id, is_edited)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,'Return',?,?,0)""",
            (orig.get("customer_name"), orig.get("customer_phone"), orig.get("customer_address"), -refund_amount, -total_profit, 
             0.0, now, orig.get("payment_mode"),
             (-refund_amount if orig.get("payment_mode") == "Cash" else 0.0) if action is not None else
             (-orig.get("cash_amount", 0.0) if orig.get("payment_mode") in ("Cash", "Cash+UPI") else 0.0),
             (-refund_amount if orig.get("payment_mode") == "UPI" else 0.0) if action is not None else
             (-orig.get("upi_amount", 0.0) if orig.get("payment_mode") in ("UPI", "Cash+UPI") else 0.0),
             0.0, 0.0, 'Fixed', bill_no, original_bill_id))
        return_bill_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]

        # Release only allocations exceeding the remaining document balance.
        refund_amount_paise = _paise(refund_amount or 0)
        if refund_amount_paise > 0:
            alloc_rows = conn.execute("""
                SELECT id, amount_paise FROM customer_receipt_allocations
                WHERE bill_id = ? AND status = 'Active'
                ORDER BY allocated_at ASC
            """, (original_bill_id,)).fetchall()
            due = max(0, _paise(orig.get("total_amount")) - _bill_paid_at_sale_paise(orig)
                      - _customer_bill_returns_paise(conn, original_bill_id))
            remaining_refund = max(0, sum(int(r["amount_paise"]) for r in alloc_rows) - due)
            if alloc_rows:
                for alloc in alloc_rows:
                    if remaining_refund <= 0:
                        break
                    alloc_id = alloc["id"]
                    orig_amt = int(alloc["amount_paise"] or 0)
                    deduct = min(remaining_refund, orig_amt)
                    new_amt = orig_amt - deduct
                    remaining_refund -= deduct
                    _reduce_allocation_on(conn, "customer", alloc_id, new_amt,
                                          now, created_by, reason)

        # 7. Insert negative items, restore stock, insert negative sales.
        for item, orig_line, qty in planned:
            item_type = (orig_line.get("item_type") or "product").lower()
            pid = int(orig_line.get("product_id") or 0)
            sell = float(orig_line.get("selling_price") or 0)
            buy = float(orig_line.get("purchase_price") or 0)
            mrp = float(orig_line.get("mrp") or sell)
            profit = (sell - buy) * qty
            source_table = orig_line.get("source_table") or (
                "products" if item_type == "product" else "tempered_glass")

            # Use the rate and HSN recorded on the original invoice line, even
            # if the product's current values changed since the sale.
            lid = int(orig_line["id"])
            ret_rate = float(orig_line.get("tax_rate") or 0)
            whole = int(orig_line.get("quantity") or 0)
            prev_qty = returned[lid]
            new_qty = prev_qty + qty
            if whole <= 0 or new_qty > whole:
                raise ValueError("Return quantity exceeds the original invoice quantity.")

            # Cumulative half-up allocation of the original recorded tax and
            # discount share: the final return closes both exactly.
            orig_tax_paise = _paise(orig_line.get("gst_amount") or 0)
            prev_tax = _allocate_paise(orig_tax_paise, prev_qty, whole)
            target_tax = _allocate_paise(orig_tax_paise, new_qty, whole)
            ret_tax_paise = -(target_tax - prev_tax)

            orig_discount_paise = int(orig_line.get("_discount_share_paise") or 0)
            prev_discount = _allocate_paise(orig_discount_paise, prev_qty, whole)
            target_discount = _allocate_paise(orig_discount_paise, new_qty, whole)
            ret_discount_paise = -(target_discount - prev_discount)

            orig_gross_paise = _paise(orig_line.get("subtotal") or 0)
            gross_paise = (_allocate_paise(orig_gross_paise, new_qty, whole)
                           - _allocate_paise(orig_gross_paise, prev_qty, whole))
            gross = gross_paise / 100.0
            subtotal = -gross
            net_paise = -gross_paise - ret_discount_paise
            if withheld_paise and refund_paise:
                quoted_so_far += -net_paise
                target_withheld = _allocate_paise(withheld_paise, quoted_so_far, refund_paise)
                deduction = target_withheld - withheld_so_far
                withheld_so_far = target_withheld
                ret_discount_paise -= deduction
                net_paise += deduction
            returned[lid] = new_qty

            conn.execute(
                """INSERT INTO bill_items
                   (bill_id,product_id,product_name,quantity,mrp,purchase_price,
                    selling_price,subtotal,profit,item_type,source_table,source_id,
                    product_code,category,tax_rate,gst_amount,hsn_snapshot,
                    discount_share,net_subtotal,original_item_id)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (return_bill_id, pid, orig_line["product_name"], -qty, mrp, buy, sell,
                 subtotal, -profit, item_type, source_table, pid,
                 orig_line.get("product_code", ""), orig_line.get("category", ""),
                 ret_rate, ret_tax_paise / 100.0, orig_line.get("hsn_snapshot"),
                 ret_discount_paise / 100.0, net_paise / 100.0, lid))

            # Restore stock
            if item_type == "product":
                import inventory_tracking
                inventory_tracking.restore_sale(conn, pid, lid, qty, return_bill_id)
                updated = conn.execute("UPDATE products SET quantity=quantity+?, updated_at=? WHERE id=?", (qty, now, pid))
                if updated.rowcount != 1:
                    raise ValueError("Original product is missing.")
                balance = _one(conn, "SELECT quantity FROM products WHERE id=?", (pid,))
            elif item_type == "tempered_glass":
                updated = conn.execute("UPDATE tempered_glass SET quantity=quantity+?, updated_at=? WHERE id=?", (qty, now, pid))
                if updated.rowcount != 1:
                    raise ValueError("Original glass item is missing.")
                balance = _one(conn, "SELECT quantity FROM tempered_glass WHERE id=?", (pid,))
            else:
                balance = {"quantity": 0}

            if item_type in ("product", "tempered_glass"):
                conn.execute(
                    """INSERT INTO stock_history
                       (item_type,source_table,source_id,product_name,change_qty,
                        balance_after,reason,ref_type,ref_id,created_at)
                       VALUES(?,?,?,?,?,?,?,?,?,?)""",
                    (item_type, source_table, pid, orig_line["product_name"], qty,
                     int((balance or {}).get("quantity", 0) or 0), "Return Refund", "bill", return_bill_id, now))

            # Negative sale row
            conn.execute(
                "INSERT INTO sales(product_name,quantity,total_amount,sales_date,bill_id) VALUES(?,?,?,?,?)",
                (orig_line["product_name"], -qty, -gross, now, return_bill_id))

        # 8. Mark original bill as returned/partially returned (status Return).
        conn.execute("UPDATE bills SET bill_status='Return' WHERE bill_id=?", (original_bill_id,))

        # Ledger: return reduces the customer's receivable. The cash-refund
        # settlement (if any) is posted via Payment-Out (F4), not here, so
        # cash books stay consistent with the payments that created them.
        _post_party_txn(conn, "customer",
                        _resolve_customer_id(conn, orig.get("customer_name")),
                        "sale_return", return_bill_id,
                        credit=float(refund_amount or 0),
                        payment_mode=orig.get("payment_mode") or "",
                        txn_date=now, created_by=created_by, ref=bill_no)
        journal = _post_sale_return_journal(conn, return_bill_id,
                                  _resolve_customer_id(conn, orig.get("customer_name")),
                                  float(refund_amount or 0), now,
                                  created_by=created_by, ref=bill_no,
                                  payment_mode=orig.get("payment_mode") or "")
        if refund_amount > 0 and (not journal or journal[1] or not journal[0]):
            raise ValueError("Return journal could not be posted.")
        evidence.finish(conn, prepared, {"return_bill_id": return_bill_id,
            "refund_paise": requested_paise, "quantity": sum(q for _, _, q in planned)}, now)

        conn.commit(); conn.close()
        logging.info(f"Returned items for bill #{original_bill_id}. Return Bill #{return_bill_id} created.")
        if created_by:
            _audit(created_by, "bill_return", "bill", return_bill_id,
                         f"orig #{original_bill_id} refund ₹{refund_amount:.2f}")
        return return_bill_id, None
    except Exception as e:
        try: conn.rollback()
        except: pass
        conn.close()
        logging.error(f"add_bill_return error: {e}", exc_info=True)
        return None, str(e)


def get_all_bills(include_deleted=False, *, strict=False):
    try:
        conn = get_connection()
        if include_deleted:
            rows = _rows(conn, "SELECT * FROM bills ORDER BY bill_date DESC")
        else:
            rows = _rows(conn, "SELECT * FROM bills WHERE COALESCE(deleted,0)=0 ORDER BY bill_date DESC")
        conn.close()
        return rows
    except Exception as e:
        logging.error(f"get_bills: {e}")
        if strict:
            raise
        return []


def get_bill_items(bill_id):
    try:
        conn = get_connection()
        rows = _rows(conn, "SELECT * FROM bill_items WHERE bill_id=?", (bill_id,))
        conn.close()
        return rows
    except Exception as e:
        logging.error(f"get_bill_items: {e}")
        return []


def get_bill_summary(*, strict=False):
    try:
        conn = get_connection()
        row = _one(conn, """
            SELECT COUNT(*) as total_bills,
                   COALESCE(SUM(total_amount),0) as total_sales,
                   COALESCE(SUM(CASE WHEN total_profit>=0 THEN total_profit ELSE 0 END),0) as total_profit,
                   COALESCE(SUM(CASE WHEN total_profit<0  THEN total_profit ELSE 0 END),0) as total_loss
            FROM bills WHERE COALESCE(deleted,0)=0""")
        conn.close()
        return row or {"total_bills":0,"total_sales":0,"total_profit":0,"total_loss":0}
    except Exception as e:
        logging.error(f"bill_summary: {e}")
        if strict:
            raise
        return {"total_bills":0,"total_sales":0,"total_profit":0,"total_loss":0}


def get_today_sales(today=None):
    """Today's net sales (cancelled bills excluded).

    today: local business date 'YYYY-MM-DD'; defaults to _today_str().
    Bills are stamped in local wall-clock time (see _now()), so this
    must compare against the local business date. The previous
    date('now') was UTC and returned ₹0 for 00:00–05:30 IST sales.
    """
    try:
        day = str(today or _today_str())[:10]
        conn = get_connection()
        row = _one(conn, """SELECT COUNT(*) AS bills,
            COALESCE(SUM(total_amount),0) AS revenue
            FROM bills WHERE date(bill_date)=?
            AND COALESCE(deleted,0)=0""", (day,))
        conn.close()
        return {"bills": int((row or {}).get("bills", 0) or 0),
                "revenue": float((row or {}).get("revenue", 0) or 0)}
    except Exception as e:
        logging.error(f"today_sales: {e}")
        return {"bills": 0, "revenue": 0.0}


def get_monthly_sales():
    try:
        conn = get_connection()
        rows = _rows(conn, """
            SELECT strftime('%Y-%m',bill_date) as month,
                   COALESCE(SUM(total_amount),0) as revenue,
                   COALESCE(SUM(total_profit),0) as profit
            FROM bills WHERE COALESCE(deleted,0)=0 GROUP BY month ORDER BY month DESC LIMIT 6""")
        conn.close()
        return [(r["month"], r["revenue"], r["profit"]) for r in rows]
    except Exception as e:
        logging.error(f"monthly_sales: {e}")
        return []


def get_best_selling_products(limit=5):
    try:
        conn = get_connection()
        rows = _rows(conn, """
            SELECT product_name,
                   SUM(quantity) as total_qty,
                   SUM(subtotal) as total_amt
            FROM bill_items GROUP BY product_name
            ORDER BY total_qty DESC LIMIT ?""", (limit,))
        conn.close()
        return [(r["product_name"], r["total_qty"], r["total_amt"]) for r in rows]
    except Exception as e:
        logging.error(f"best_selling: {e}")
        return []


def get_all_sales():
    try:
        conn = get_connection()
        rows = _rows(conn, "SELECT * FROM sales ORDER BY sales_date DESC")
        conn.close()
        return rows
    except Exception as e:
        logging.error(f"get_sales: {e}")
        return []


# ── TEMPERED GLASS ────────────────────────────────────────────────────────────

def get_all_glass(search=""):
    """Search tempered glass by name, number, supplier, or compatible model."""
    try:
        conn = get_connection()
        sql = """
            SELECT tg.*, COALESCE(gc.model_name, '') as matched_model
            FROM tempered_glass tg
            LEFT JOIN glass_compatibility gc ON tg.id = gc.glass_id
            WHERE 1=1
        """
        params = []

        if search:
            s = search.strip().lower()
            sql += """
                AND (
                    LOWER(tg.glass_name) LIKE ?
                    OR LOWER(tg.glass_number) LIKE ?
                    OR LOWER(tg.supplier) LIKE ?
                    OR LOWER(gc.model_name) LIKE ?
                )
            """
            like_term = f"%{s}%"
            params = [like_term, like_term, like_term, like_term]

        sql += " ORDER BY tg.glass_name"
        rows = _rows(conn, sql, params)
        conn.close()
        return rows
    except Exception as e:
        logging.error(f"get_all_glass: {e}")
        return []


def get_glass_by_id(gid):
    conn = get_connection()
    row = _one(conn, "SELECT * FROM tempered_glass WHERE id=?", (gid,))
    conn.close()
    return row


def get_glass_by_number(glass_number):
    conn = get_connection()
    row = _one(conn, "SELECT * FROM tempered_glass WHERE LOWER(glass_number)=LOWER(?)",
               (glass_number,))
    conn.close()
    return row


def add_glass(glass_name, glass_number, quantity, purchase_price,
              selling_price, supplier="", tax_rate=0.0, hsn="", created_by=""):
    glass_number = _normalize_identifier(glass_number)
    conn = get_connection()
    try:
        conn.execute("BEGIN")
        if glass_number:
            glass_number = _assert_unique_identifier(
                conn, glass_number, label="Glass number")
        c = conn.execute(
            """INSERT INTO tempered_glass
               (glass_name,glass_number,quantity,purchase_price,selling_price,supplier,
                product_code,created_at,updated_at,status,tax_rate,hsn)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (glass_name, glass_number, quantity, purchase_price, selling_price, supplier,
             "", _now(), _now(), "Active", float(tax_rate or 0), hsn or ""))
        gid = c.lastrowid
        product_code = _next_glass_product_code(conn, gid)
        conn.execute("UPDATE tempered_glass SET product_code=? WHERE id=?",
                     (product_code, gid))
        conn.execute(
            """INSERT INTO stock_history
               (item_type,source_table,source_id,product_name,change_qty,
                balance_after,reason,ref_type,ref_id,created_by,created_at)
               VALUES('tempered_glass','tempered_glass',?,?,?,?,'Initial Stock','glass_add',?,?,?)""",
            (gid, glass_name, int(quantity or 0), int(quantity or 0), gid,
             created_by or "", _now()))
        conn.commit()
    except Exception:
        try: conn.rollback()
        except Exception: pass
        raise
    finally:
        conn.close()
    if created_by:
        _audit(created_by, "glass_create", "tempered_glass", gid,
                     f"{glass_name} ({glass_number})")
    return gid


def update_glass(gid, glass_name, glass_number, quantity,
                 purchase_price, selling_price, supplier="",
                 reason="Glass Edit", created_by="", tax_rate=None, hsn=None):
    conn = get_connection()
    try:
        conn.execute("BEGIN")
        old = _one(conn, "SELECT quantity, tax_rate, hsn FROM tempered_glass WHERE id=?", (gid,))
        old_qty = int((old or {}).get("quantity", 0) or 0)
        glass_number = _normalize_identifier(glass_number)
        if glass_number:
            glass_number = _assert_unique_identifier(
                conn, glass_number, exclude_glass_id=gid,
                label="Glass number")
        tax_rate = ((old or {}).get("tax_rate", 0)) if tax_rate is None else tax_rate
        hsn = ((old or {}).get("hsn", "")) if hsn is None else hsn
        conn.execute(
            """UPDATE tempered_glass SET glass_name=?,glass_number=?,quantity=?,
               purchase_price=?,selling_price=?,supplier=?,updated_at=?,tax_rate=?,hsn=? WHERE id=?""",
            (glass_name, glass_number, quantity, purchase_price, selling_price, supplier, _now(),
             float(tax_rate or 0), hsn or "", gid))
        if int(quantity or 0) != old_qty:
            conn.execute(
                """INSERT INTO stock_history
                   (item_type,source_table,source_id,product_name,change_qty,
                    balance_after,reason,ref_type,ref_id,created_by,created_at)
                   VALUES('tempered_glass','tempered_glass',?,?,?, ?,?,?, ?,?,?)""",
                (gid, glass_name, int(quantity or 0) - old_qty, int(quantity or 0),
                 reason or "Glass Edit", "glass_edit", gid, created_by or "", _now()))
        conn.commit()
    except Exception:
        try: conn.rollback()
        except Exception: pass
        raise
    finally:
        conn.close()
    if created_by:
        _audit(created_by, "glass_update", "tempered_glass", gid,
                     f"{glass_name} qty={quantity}")


def delete_glass(gid, created_by=""):
    conn = get_connection()
    try:
        conn.execute("BEGIN")
        old = _one(conn, "SELECT glass_name, quantity FROM tempered_glass WHERE id=?", (gid,))
        if old and int(old.get("quantity", 0) or 0) != 0:
            conn.execute(
                """INSERT INTO stock_history
                   (item_type,source_table,source_id,product_name,change_qty,
                    balance_after,reason,ref_type,ref_id,created_at)
                   VALUES('tempered_glass','tempered_glass',?,?,?,?,'Deleted','glass_delete',?,?)""",
                (gid, old.get("glass_name", ""), -int(old.get("quantity", 0) or 0),
                 0, gid, _now()))
        conn.execute("DELETE FROM glass_compatibility WHERE glass_id=?", (gid,))
        conn.execute("DELETE FROM tempered_glass WHERE id=?", (gid,))
        conn.commit()
    except Exception:
        try: conn.rollback()
        except Exception: pass
        raise
    finally:
        conn.close()
    if created_by:
        _audit(created_by, "glass_delete", "tempered_glass", gid, "")


def get_glass_compatibility(glass_id):
    try:
        conn = get_connection()
        rows = _rows(conn,
            "SELECT * FROM glass_compatibility WHERE glass_id=? ORDER BY model_name",
            (glass_id,))
        conn.close()
        return rows
    except Exception as e:
        logging.error(f"get_compat: {e}")
        return []


def add_glass_compatibility(glass_id, model_name):
    conn = get_connection()
    ex = _one(conn,
        "SELECT id FROM glass_compatibility WHERE glass_id=? AND LOWER(model_name)=LOWER(?)",
        (glass_id, model_name))
    if not ex:
        conn.execute(
            "INSERT INTO glass_compatibility(glass_id,model_name) VALUES(?,?)",
            (glass_id, model_name))
        conn.commit()
    conn.close()


def remove_glass_compatibility(compat_id):
    conn = get_connection()
    conn.execute("DELETE FROM glass_compatibility WHERE id=?", (compat_id,))
    conn.commit(); conn.close()


def find_glass_by_model(model_name):
    try:
        conn = get_connection()
        s = model_name.strip().lower()
        # Rule 1: Exact match (case-insensitive) — most precise
        exact_rows = _rows(conn, """
            SELECT tg.*, gc.model_name as matched_model
            FROM tempered_glass tg
            JOIN glass_compatibility gc ON tg.id=gc.glass_id
            WHERE LOWER(gc.model_name) = ?
            ORDER BY tg.glass_name""", (s,))
        if exact_rows:
            conn.close()
            return exact_rows
        # Rule 2: Starts-with match — e.g. "iPhone 13" matches "iPhone 13" only
        # (will NOT match "iPhone 13 Pro Max" unless explicitly mapped)
        startswith_rows = _rows(conn, """
            SELECT tg.*, gc.model_name as matched_model
            FROM tempered_glass tg
            JOIN glass_compatibility gc ON tg.id=gc.glass_id
            WHERE LOWER(gc.model_name) LIKE ?
            ORDER BY tg.glass_name""", (s + "%",))
        conn.close()
        return startswith_rows
    except Exception as e:
        logging.error(f"find_glass_by_model: {e}")
        return []


def get_glass_summary():
    try:
        conn = get_connection()
        row = _one(conn,
            "SELECT COUNT(*) as total, COALESCE(SUM(quantity),0) as total_stock FROM tempered_glass")
        conn.close()
        return row or {"total": 0, "total_stock": 0}
    except Exception:
        return {"total": 0, "total_stock": 0}


# ── CUSTOMERS ─────────────────────────────────────────────────────────────────

def get_all_customers(search=""):
    try:
        conn = get_connection()
        sql = "SELECT * FROM customers WHERE 1=1"
        params = []
        if search:
            sql += " AND (name LIKE ? OR phone LIKE ?)"
            params.extend([f"%{search}%"] * 2)
        sql += " ORDER BY name"
        rows = _rows(conn, sql, params)
        conn.close()
        return rows
    except Exception as e:
        logging.error(f"get_customers: {e}")
        return []


def add_customer(name, phone="", email="", address="", due_amount=0.0, created_by=""):
    conn = get_connection()
    c = conn.execute(
        "INSERT INTO customers(name,phone,email,address,due_amount) VALUES(?,?,?,?,?)",
        (name, phone, email, address, due_amount))
    cid = c.lastrowid
    conn.commit(); conn.close()
    if created_by:
        _audit(created_by, "customer_create", "customer", cid, name)
    return cid


def update_customer(cid, name, phone="", email="", address="", due_amount=0.0, created_by=""):
    conn = get_connection()
    conn.execute(
        "UPDATE customers SET name=?,phone=?,email=?,address=?,due_amount=? WHERE id=?",
        (name, phone, email, address, due_amount, cid))
    conn.commit(); conn.close()
    if created_by:
        _audit(created_by, "customer_update", "customer", cid, name)


def delete_customer(cid, created_by=""):
    conn = get_connection()
    conn.execute("DELETE FROM customers WHERE id=?", (cid,))
    conn.commit(); conn.close()
    if created_by:
        _audit(created_by, "customer_delete", "customer", cid, "")


def get_customer_by_id(cid):
    try:
        conn = get_connection()
        row = _one(conn, "SELECT * FROM customers WHERE id=?", (cid,))
        conn.close()
        return row
    except Exception as e:
        logging.error(f"get_customer_by_id: {e}")
        return None


def get_supplier_by_id(sid):
    try:
        conn = get_connection()
        row = _one(conn, "SELECT * FROM suppliers WHERE id=?", (sid,))
        conn.close()
        return row
    except Exception as e:
        logging.error(f"get_supplier_by_id: {e}")
        return None


# ── CUSTOMER 360 (v3.3 unified party history) ───────────────────────────────
# Bills/services/xerox/recharge store free-text party names (no FKs), so the
# union matches on normalized name, falling back to phone. Receipts join by
# customer_id. Cancelled bills stay visible flagged, excluded from totals.

def get_customer_history(customer_id, limit=200):
    """Union of bills + service jobs + xerox + recharges + receipts.

    Returns {"records": [{date, kind, ref, detail, amount}], "summary": {...}}.
    Amount sign convention: money the customer owes us is positive
    (bills, jobs, xerox, recharges); money received is negative (receipts,
    shown with a minus in the UI via the raw value).
    """
    try:
        conn = get_connection()
        cust = _one(conn, "SELECT * FROM customers WHERE id=?", (customer_id,))
        if not cust:
            conn.close()
            return {"records": [], "summary": {
                "sales": 0.0, "services": 0.0, "xerox": 0.0,
                "recharge": 0.0, "received": 0.0,
                "due": get_customer_dues(int(customer_id or 0))}}
        name = (cust.get("name") or "").strip().lower()
        phone = (cust.get("phone") or "").strip()
        records = []

        def _match_name(col):
            return f"LOWER(TRIM({col}))=LOWER(?)"

        bills = _rows(conn, f"""SELECT bill_id, bill_no, total_amount,
            bill_date, bill_status, COALESCE(deleted,0) AS deleted
            FROM bills WHERE {_match_name('customer_name')}
            ORDER BY bill_date DESC LIMIT ?""", (name, int(limit or 200)))
        for b in bills:
            cancelled = bool(b.get("deleted")) or \
                (b.get("bill_status") or "") == "Cancelled"
            records.append({
                "date": (b.get("bill_date") or "")[:16],
                "kind": "Bill (cancelled)" if cancelled else "Bill",
                "ref": b.get("bill_no") or f"#{b['bill_id']}",
                "detail": "",
                "amount": 0.0 if cancelled else float(b.get("total_amount", 0) or 0),
                "cancelled": cancelled,
            })

        jobs = _rows(conn, f"""SELECT id, job_no, device_name, issue, status,
            amount, date FROM services
            WHERE {_match_name('customer_name')}""" +
            (" OR TRIM(mobile_number)=?" if phone else "") +
            " ORDER BY date DESC LIMIT ?",
            ([name] + ([phone] if phone else []) + [int(limit or 200)]))
        for j in jobs:
            records.append({
                "date": (j.get("date") or "")[:16],
                "kind": f"Service [{j.get('status', '')}]",
                "ref": j.get("job_no") or f"JOB-{j['id']}",
                "detail": ((j.get("device_name") or "") + " " +
                           (j.get("issue") or ""))[:40].strip(),
                "amount": float(j.get("amount", 0) or 0),
                "cancelled": (j.get("status") or "") == "Cancelled",
            })

        xbills = _rows(conn, f"""SELECT id, service_name, quantity, subtotal,
            customer, bill_date FROM xerox_bills
            WHERE {_match_name('customer')} ORDER BY bill_date DESC LIMIT ?""",
            (name, int(limit or 200)))
        for x in xbills:
            records.append({
                "date": (x.get("bill_date") or "")[:16],
                "kind": "Xerox",
                "ref": f"X-{x['id']}",
                "detail": (x.get("service_name", "") or "")[:40],
                "amount": float(x.get("subtotal", 0) or 0),
                "cancelled": False,
            })

        rrows = _rows(conn, f"""SELECT id, provider, amount, date FROM
            recharge_records WHERE {_match_name('customer')}""" +
            (" OR TRIM(phone)=?" if phone else "") +
            " ORDER BY date DESC LIMIT ?",
            ([name] + ([phone] if phone else []) + [int(limit or 200)]))
        for r in rrows:
            records.append({
                "date": (r.get("date") or "")[:16],
                "kind": "Recharge",
                "ref": f"R-{r['id']}",
                "detail": (r.get("provider", "") or "")[:40],
                "amount": float(r.get("amount", 0) or 0),
                "cancelled": False,
            })

        receipts = _rows(conn, """SELECT id, amount, payment_mode, ref,
            receipt_date FROM customer_receipts WHERE customer_id=?
            ORDER BY receipt_date DESC LIMIT ?""",
            (customer_id, int(limit or 200)))
        for r in receipts:
            records.append({
                "date": (r.get("receipt_date") or "")[:16],
                "kind": "Receipt",
                "ref": r.get("ref") or f"RCPT-{r['id']}",
                "detail": r.get("payment_mode", ""),
                "amount": -float(r.get("amount", 0) or 0),
                "cancelled": False,
            })

        conn.close()
        records.sort(key=lambda r: r["date"], reverse=True)
        records = records[:int(limit or 200)]
        summary = {
            "sales": round(sum(r["amount"] for r in records
                               if r["kind"] == "Bill"), 2),
            "services": round(sum(r["amount"] for r in records
                                  if r["kind"].startswith("Service")), 2),
            "xerox": round(sum(r["amount"] for r in records
                               if r["kind"] == "Xerox"), 2),
            "recharge": round(sum(r["amount"] for r in records
                                  if r["kind"] == "Recharge"), 2),
            "received": round(-sum(r["amount"] for r in records
                                   if r["kind"] == "Receipt"), 2),
            "due": get_customer_dues(int(customer_id or 0)),
        }
        return {"records": records, "summary": summary}
    except Exception as e:
        logging.error(f"get_customer_history: {e}", exc_info=True)
        return {"records": [], "summary": {
            "sales": 0.0, "services": 0.0, "xerox": 0.0,
            "recharge": 0.0, "received": 0.0, "due": 0.0}}


# ── SUPPLIERS ─────────────────────────────────────────────────────────────────

def get_all_suppliers(search=""):
    try:
        conn = get_connection()
        sql = "SELECT * FROM suppliers WHERE 1=1"
        params = []
        if search:
            sql += " AND (name LIKE ? OR phone LIKE ?)"
            params.extend([f"%{search}%"] * 2)
        sql += " ORDER BY name"
        rows = _rows(conn, sql, params)
        conn.close()
        return rows
    except Exception as e:
        logging.error(f"get_suppliers: {e}")
        return []


def add_supplier(name, phone="", email="", address="", gst_number="", outstanding=0.0, created_by=""):
    conn = get_connection()
    c = conn.execute(
        "INSERT INTO suppliers(name,phone,email,address,gst_number,outstanding) VALUES(?,?,?,?,?,?)",
        (name, phone, email, address, gst_number, outstanding))
    sid = c.lastrowid
    conn.commit(); conn.close()
    if created_by:
        _audit(created_by, "supplier_create", "supplier", sid, name)
    return sid


def update_supplier(sid, name, phone="", email="", address="",
                    gst_number="", outstanding=0.0, created_by=""):
    conn = get_connection()
    conn.execute(
        """UPDATE suppliers SET name=?,phone=?,email=?,address=?,
           gst_number=?,outstanding=? WHERE id=?""",
        (name, phone, email, address, gst_number, outstanding, sid))
    conn.commit(); conn.close()
    if created_by:
        _audit(created_by, "supplier_update", "supplier", sid, name)


def delete_supplier(sid, created_by=""):
    conn = get_connection()
    conn.execute("DELETE FROM suppliers WHERE id=?", (sid,))
    conn.commit(); conn.close()
    if created_by:
        _audit(created_by, "supplier_delete", "supplier", sid, "")


# ── PURCHASES ─────────────────────────────────────────────────────────────────

def get_all_purchases(search="", *, strict=False):
    try:
        conn = get_connection()
        sql = "SELECT * FROM purchases WHERE 1=1"
        params = []
        if search:
            sql += " AND (product_name LIKE ? OR supplier_name LIKE ? OR invoice_ref LIKE ?)"
            params.extend([f"%{search}%"] * 3)
        sql += " ORDER BY purchase_date DESC"
        rows = _rows(conn, sql, params)
        conn.close()
        return rows
    except Exception as e:
        logging.error(f"get_purchases: {e}")
        if strict:
            raise
        return []


def add_purchase(supplier_name, supplier_id, product_id, product_name,
                   category, quantity, free_qty=0, purchase_price=0.0,
                   discount=0.0, invoice_ref="", remarks="", payment_mode="Cash", created_by="",
                   tracking_labels=None):
    total = quantity * purchase_price * (1 - discount / 100)
    invoice_ref = (invoice_ref or "").strip()
    conn = get_connection()
    try:
        conn.execute("BEGIN")
        check_legacy_transaction(conn)
        # Check for duplicate invoice (per supplier), ignoring case/edge spaces.
        if invoice_ref:
            existing = _one(conn,
                "SELECT id FROM purchases WHERE supplier_id = ? "
                "AND lower(trim(invoice_ref)) = lower(?)",
                (supplier_id, invoice_ref))
            if existing:
                conn.rollback()
                return None, f"Duplicate invoice '{invoice_ref}' for this supplier"
        
        c = conn.execute(
            """INSERT INTO purchases
            (supplier_name,supplier_id,product_id,product_name,category,quantity,
                free_qty,purchase_price,discount,total_amount,invoice_ref,purchase_date,remarks,payment_mode)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (supplier_name, supplier_id, product_id, product_name, category,
            quantity, free_qty, purchase_price, discount, total,
            invoice_ref, _now(), remarks, payment_mode))
        pid = c.lastrowid
        # Update stock
        total_qty = quantity + free_qty
        import inventory_tracking
        if product_id and inventory_tracking.mode(conn, product_id):
            labels = list(tracking_labels or [])
            if sum(q for _, q in labels) != total_qty:
                raise ValueError("Tracked purchase quantities must match the received quantity.")
            for label, lot_qty in labels:
                inventory_tracking.receive(conn, product_id, label, lot_qty, "purchase", pid)
        if product_id:
            conn.execute("UPDATE products SET quantity=quantity+?, updated_at=? WHERE id=?",
                         (total_qty, _now(), product_id))
            # Get new balance for history
            balance_row = _one(conn, "SELECT quantity FROM products WHERE id=?", (product_id,))
            new_balance = balance_row["quantity"] if balance_row else total_qty
            # Record in stock history
            conn.execute(
                """INSERT INTO stock_history
                   (item_type,source_table,source_id,product_name,change_qty,
                    balance_after,reason,ref_type,ref_id,created_at)
                   VALUES('product','products',?,?,?,?,'Purchase','purchase',?,?)""",
                (product_id, product_name, total_qty, new_balance, pid, _now()))
        else:
            # Try by name
            conn.execute("UPDATE products SET quantity=quantity+?, updated_at=? WHERE LOWER(name)=LOWER(?)",
                         (total_qty, _now(), product_name))
            # Get new balance for history
            balance_row = _one(conn, "SELECT quantity FROM products WHERE LOWER(name)=LOWER(?)", (product_name,))
            new_balance = balance_row["quantity"] if balance_row else total_qty
            # Find product_id for history
            prod_row = _one(conn, "SELECT id FROM products WHERE LOWER(name)=LOWER(?)", (product_name,))
            hist_pid = prod_row["id"] if prod_row else 0
            conn.execute(
                """INSERT INTO stock_history
                   (item_type,source_table,source_id,product_name,change_qty,
                    balance_after,reason,ref_type,ref_id,created_at)
                   VALUES('product','products',?,?,?,?,'Purchase','purchase',?,?)""",
                (hist_pid, product_name, total_qty, new_balance, pid, _now()))
        # NOTE (v3.3 cleanup): purchase outflows used to be mirrored into the
        # dead bank_transactions table here. Nothing ever read that table and
        # the extra connection caused lock contention, so the mirror write
        # (and its in-transaction _ensure call) was removed. Outflows are
        # traced via party_transactions purchase legs instead.
        # Ledger: payable credit + paid-out debit (same txn).
        _post_purchase_ledger(conn, pid, supplier_id, total, payment_mode,
                              invoice_ref, _now(), created_by)
        conn.commit()
        logging.info(f"Purchase #{pid}: {product_name} qty={quantity} supplier={supplier_name}")
        if created_by:
            _audit(created_by, "purchase_create", "purchase", pid,
                         f"{product_name} x{quantity}")
        return pid, None
    except Exception as e:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_purchase_returned(purchase_id):
    """Total quantity already returned against a purchase line."""
    try:
        conn = get_connection()
        row = _one(conn, "SELECT COALESCE(SUM(quantity),0) AS q FROM purchase_returns WHERE purchase_id=?",
                   (purchase_id,))
        conn.close()
        return int((row or {}).get("q", 0) or 0)
    except Exception as e:
        logging.error(f"get_purchase_returned: {e}")
        return 0


def add_purchase_return(purchase_id, quantity, reason="", created_by="", lot_id=None):
    """Return purchased stock to the supplier (mirrors bill_returns).

    Caps at the un-returned remainder, inserts a purchase_returns header
    plus a negative purchases row (so history totals stay net-correct),
    decrements stock with history, and posts a payable-reducing ledger
    debit leg — all atomically. Returns (neg_purchase_id, None)|(None, err).
    """
    from decimal import Decimal, InvalidOperation
    try:
        value = Decimal(str(quantity))
        if (not value.is_finite() or value != value.to_integral_value()
                or value <= 0 or value > 9223372036854775807):
            return None, "Quantity must be a positive whole number."
        quantity = int(value)
    except (TypeError, ValueError, InvalidOperation):
        return None, "Invalid quantity."
    conn = get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        check_legacy_transaction(conn)
        now = _now()
        orig = _one(conn, "SELECT * FROM purchases WHERE id=?", (purchase_id,))
        if not orig:
            conn.rollback(); conn.close()
            return None, "Original purchase not found."
        if (orig.get("quantity") or 0) < 0:
            conn.rollback(); conn.close()
            return None, "Cannot return a return entry."
        orig_qty = int(orig.get("quantity") or 0)
        returned = int(conn.execute(
            "SELECT COALESCE(SUM(quantity),0) FROM purchase_returns WHERE purchase_id=?",
            (purchase_id,)).fetchone()[0] or 0)
        remaining = orig_qty - returned
        if quantity > remaining:
            conn.rollback(); conn.close()
            return None, f"Only {remaining} unit(s) left to return."
        # Resolve legacy name-only purchases to exactly one product. Never
        # decrement multiple matches or return stock that has already sold.
        pid = orig.get("product_id") or 0
        if pid:
            product = _one(conn, "SELECT id,quantity FROM products WHERE id=?", (pid,))
        else:
            matches = _rows(conn, "SELECT id,quantity FROM products WHERE LOWER(name)=LOWER(?)",
                            (orig.get("product_name") or "",))
            if len(matches) != 1:
                raise ValueError("Original product is missing or ambiguous. Review the purchase.")
            product = matches[0]
            pid = product["id"]
        if not product or (product.get("quantity") or 0) < quantity:
            raise ValueError("Insufficient available stock for this purchase return.")
        # Refund the net paid line value (after purchase discount), split across
        # partial returns in cumulative paise so the final return closes exactly.
        total_paise = max(0, _paise(orig.get("total_amount") or 0))
        unit_price = float(orig.get("purchase_price") or 0)
        prior_refund_paise = sum(
            _paise(r[0]) for r in conn.execute(
                "SELECT refund_amount FROM purchase_returns WHERE purchase_id=?",
                (purchase_id,)).fetchall())
        cumulative_refund = _allocate_paise(total_paise, returned + quantity, orig_qty)
        refund = max(0, cumulative_refund - prior_refund_paise) / 100.0

        cur = conn.execute(
            """INSERT INTO purchase_returns
               (purchase_id,quantity,refund_amount,reason,return_date,created_by)
               VALUES(?,?,?,?,?,?)""",
            (purchase_id, quantity, refund, reason or "", now, created_by or ""))
        ret_id = cur.lastrowid
        base_ref = (orig.get("invoice_ref") or "").strip()
        neg_ref = f"{base_ref}-R{ret_id}" if base_ref else f"PR-{ret_id}"

        # Negative purchase row keeps purchase history net-correct.
        neg = conn.execute(
            """INSERT INTO purchases
               (supplier_name,supplier_id,product_id,product_name,category,
                quantity,free_qty,purchase_price,discount,total_amount,
                invoice_ref,purchase_date,remarks,payment_mode)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (orig.get("supplier_name", ""), orig.get("supplier_id", 0),
             orig.get("product_id", 0), orig.get("product_name", ""),
             orig.get("category", ""), -quantity, 0, unit_price, 0.0,
             -refund, neg_ref, now,
             f"Return of purchase #{purchase_id}: {reason or ''}",
             orig.get("payment_mode", "Cash") or "Cash"))
        neg_id = neg.lastrowid
        conn.execute("UPDATE purchase_returns SET return_purchase_id=? WHERE return_id=?",
                     (neg_id, ret_id))
        import operations
        operations._sync_return_taxes_on(conn, purchase_id, created_by or "")

        # Decrement stock (resolve product by id, else by name).
        import inventory_tracking
        if inventory_tracking.mode(conn, pid):
            if lot_id is None:
                lots = conn.execute("""SELECT DISTINCT lot_id FROM lot_movements
                    WHERE reference_type='purchase' AND reference_id=?""",
                                    (purchase_id,)).fetchall()
                if len(lots) != 1:
                    raise ValueError("Select the original lot for this purchase return.")
                lot_id = lots[0][0]
            inventory_tracking.return_purchase(conn, pid, purchase_id, lot_id, quantity)
        changed = conn.execute(
            "UPDATE products SET quantity=quantity-?, updated_at=? WHERE id=? AND quantity>=?",
            (quantity, now, pid, quantity))
        if changed.rowcount != 1:
            raise ValueError("Insufficient available stock for this purchase return.")
        balance = _one(conn, "SELECT quantity FROM products WHERE id=?", (pid,))
        hist_pid = pid
        conn.execute(
            """INSERT INTO stock_history
               (item_type,source_table,source_id,product_name,change_qty,
                balance_after,reason,ref_type,ref_id,created_at)
               VALUES('product','products',?,?,?,?,'Purchase Return','purchase',?,?)""",
            (hist_pid, orig.get("product_name", ""), -quantity,
             int((balance or {}).get("quantity", 0) or 0), neg_id, now))

        # Ledger: return reduces what we owe the supplier.
        _ensure_party_ledger_table(conn)
        _post_party_txn(conn, "supplier", orig.get("supplier_id", 0),
                        "purchase_return", neg_id, debit=refund,
                        payment_mode=orig.get("payment_mode", "Cash") or "Cash",
                        account=_account_for_mode(orig.get("payment_mode", "Cash")),
                        txn_date=now, created_by=created_by, ref=neg_ref)
        _post_purchase_return_journal(conn, neg_id, orig.get("supplier_id", 0),
                                      refund, now, created_by=created_by,
                                      ref=neg_ref)
        # Release only allocations exceeding the remaining purchase balance.
        refund_paise = _paise(refund or 0)
        if refund_paise > 0:
            alloc_rows = conn.execute("""
                SELECT id, amount_paise FROM supplier_payment_allocations
                WHERE purchase_id=? AND status='Active'
                ORDER BY allocated_at ASC
            """, (purchase_id,)).fetchall()
            due = max(0, _paise(orig.get("total_amount")) - _purchase_paid_at_purchase_paise(orig)
                      - _supplier_purchase_returns_paise(conn, purchase_id))
            remaining_refund = max(0, sum(int(r["amount_paise"]) for r in alloc_rows) - due)
            for alloc in alloc_rows:
                if remaining_refund <= 0:
                    break
                alloc_id = alloc["id"]
                orig_amt = int(alloc["amount_paise"] or 0)
                deduct = min(remaining_refund, orig_amt)
                new_amt = orig_amt - deduct
                remaining_refund -= deduct
                _reduce_allocation_on(conn, "supplier", alloc_id, new_amt,
                                      now, created_by, reason)
        conn.commit()
        logging.info(f"Purchase return #{ret_id}: purchase #{purchase_id} qty={quantity} refund={refund}")
        if created_by:
            _audit(created_by, "purchase_return", "purchase", neg_id,
                         f"orig #{purchase_id} refund ₹{refund:.2f}")
        return neg_id, None
    except Exception as e:
        try: conn.rollback()
        except Exception: pass
        conn.close()
        logging.error(f"add_purchase_return: {e}", exc_info=True)
        return None, str(e)


def get_purchase_summary(*, strict=False):
    try:
        conn = get_connection()
        row = _one(conn, """
            SELECT COUNT(*) as total,
                   COALESCE(SUM(total_amount),0) as total_spent,
                   COALESCE(SUM(quantity),0) as total_qty
            FROM purchases""")
        conn.close()
        return row or {"total":0,"total_spent":0,"total_qty":0}
    except Exception as e:
        logging.error(f"purchase_summary: {e}")
        if strict:
            raise
        return {"total":0,"total_spent":0,"total_qty":0}


# ── RECHARGE ──────────────────────────────────────────────────────────────────

def get_all_recharge(search="", provider=""):
    try:
        conn = get_connection()
        sql = "SELECT * FROM recharge_records WHERE 1=1"
        params = []
        if search:
            sql += " AND (customer LIKE ? OR phone LIKE ? OR provider LIKE ?)"
            params.extend([f"%{search}%"] * 3)
        if provider and provider not in ("", "All"):
            sql += " AND provider=?"
            params.append(provider)
        sql += " ORDER BY date DESC"
        rows = _rows(conn, sql, params)
        conn.close()
        return rows
    except Exception as e:
        logging.error(f"get_recharge: {e}")
        return []


def add_recharge(customer, phone, provider, amount, commission=0.0, remarks="",
                 payment_mode="Cash", bill_id=0, created_by=""):
    conn = get_connection()
    c = conn.execute(
        """INSERT INTO recharge_records
           (customer,phone,provider,amount,commission,date,remarks,payment_mode,bill_id)
           VALUES(?,?,?,?,?,?,?,?,?)""",
        (customer, phone, provider, amount, commission, _now(), remarks,
         payment_mode, int(bill_id or 0)))
    rid = c.lastrowid
    conn.commit(); conn.close()
    if created_by:
        _audit(created_by, "recharge_create", "recharge", rid,
                     f"{provider} {amount}")
    return rid


def delete_recharge(rid):
    conn = get_connection()
    conn.execute("DELETE FROM recharge_records WHERE id=?", (rid,))
    conn.commit(); conn.close()


def get_recharge_summary():
    try:
        conn = get_connection()
        row = _one(conn, """
            SELECT COUNT(*) as total,
                   COALESCE(SUM(amount),0) as total_amount,
                   COALESCE(SUM(commission),0) as total_commission
            FROM recharge_records""")
        conn.close()
        return row or {"total":0,"total_amount":0,"total_commission":0}
    except Exception as e:
        logging.error(f"recharge_summary: {e}")
        return {"total":0,"total_amount":0,"total_commission":0}


def get_monthly_recharge():
    try:
        conn = get_connection()
        rows = _rows(conn, """
            SELECT strftime('%Y-%m',date) as month,
                   COALESCE(SUM(amount),0) as total,
                   COALESCE(SUM(commission),0) as commission
            FROM recharge_records GROUP BY month ORDER BY month DESC LIMIT 6""")
        conn.close()
        return [(r["month"], r["total"], r["commission"]) for r in rows]
    except Exception as e:
        logging.error(f"monthly_recharge: {e}")
        return []


# ── EXPENSES ──────────────────────────────────────────────────────────────────

def get_all_expenses(search="", category=""):
    try:
        conn = get_connection()
        sql = "SELECT * FROM expenses WHERE 1=1"
        params = []
        if search:
            sql += " AND description LIKE ?"
            params.append(f"%{search}%")
        if category and category not in ("", "All"):
            sql += " AND category=?"
            params.append(category)
        sql += " ORDER BY date DESC"
        rows = _rows(conn, sql, params)
        conn.close()
        return rows
    except Exception as e:
        logging.error(f"get_expenses: {e}")
        return []


def add_expense(category, description, amount, remarks="", payment_mode="Cash", created_by="", date_str=None):
    """Record an expense with validation of input amount.
    
    Rejects invalid amounts: None, non-numeric, zero, or negative.
    Returns (expense_id, None) on success or (None, error) on failure.
    """
    # Validate amount before any database operation
    try:
        amt = float(amount)
    except (TypeError, ValueError):
        return None, "Invalid amount."
    if amt <= 0:
        return None, "Amount must be greater than zero."
    _ensure_daily_closings_table()
    conn = get_connection()
    try:
        # IMMEDIATE takes the write lock before the lock check, so a
        # concurrent close_day()/lock_daily_closing() cannot slip in between
        # the check and the insert.
        conn.execute("BEGIN IMMEDIATE")
        check_legacy_transaction(conn)
        now = date_str or _now()
        locked = _locked_day_error(conn, now)
        if locked:
            conn.rollback()
            raise LockedDayError(locked)
        if payment_mode not in ("Cash", "UPI", "Bank", "Card"):
            payment_mode = "Cash"
        c = conn.execute(
            "INSERT INTO expenses(category,description,amount,date,remarks,payment_mode) VALUES(?,?,?,?,?,?)",
            (category, description, amt, now, remarks, payment_mode))
        eid = c.lastrowid
        _ensure_party_ledger_table(conn)
        _post_party_txn(conn, "expense", 0, "expense", eid,
                        debit=amt, payment_mode=payment_mode,
                        account=_account_for_mode(payment_mode),
                        txn_date=now, created_by=created_by or "",
                        ref=f"{category} - {description}"[:80])
        _post_expense_journal(conn, eid, category, description, amt,
                              payment_mode, now, created_by=created_by or "")
        conn.commit(); conn.close()
        if created_by:
            _audit(created_by, "expense_create", "expense", eid,
                         f"{category} {amt}")
        return eid
    except LockedDayError:
        try: conn.close()
        except Exception: pass
        raise
    except Exception:
        try: conn.rollback()
        except Exception: pass
        conn.close()
        raise


def update_expense(eid, category, description, amount, remarks="", payment_mode="Cash", created_by="", date_str=None):
    _ensure_daily_closings_table()
    conn = get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        check_legacy_transaction(conn)
        target_date = date_str or _now()
        existing = _one(conn, "SELECT date FROM expenses WHERE id=?", (eid,))
        for check_date in ((existing or {}).get("date"), target_date):
            locked = _locked_day_error(conn, check_date)
            if locked:
                conn.rollback()
                raise LockedDayError(locked)
        if payment_mode not in ("Cash", "UPI", "Bank", "Card"):
            payment_mode = "Cash"
        conn.execute(
            """UPDATE expenses
               SET category=?,description=?,amount=?,remarks=?,payment_mode=?
               WHERE id=?""",
            (category, description, amount, remarks, payment_mode, eid))
        _clear_voucher_ledger(conn, "expense", eid)
        _ensure_party_ledger_table(conn)
        _post_party_txn(conn, "expense", 0, "expense", eid,
                        debit=float(amount or 0), payment_mode=payment_mode,
                        account=_account_for_mode(payment_mode),
                        txn_date=target_date, created_by=created_by or "",
                        ref=f"{category} - {description}"[:80])
        # Journal: reverse the previous expense entry, then post the new one.
        _post_expense_journal(conn, eid, category, description, amount,
                              payment_mode, target_date,
                              created_by=created_by or "")
        conn.commit(); conn.close()
    except Exception:
        try: conn.rollback()
        except Exception: pass
        conn.close()
        raise
    if created_by:
        _audit(created_by, "expense_update", "expense", eid,
                     f"{category} {amount}")


def delete_expense(eid, created_by=""):
    _ensure_daily_closings_table()
    conn = get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        check_legacy_transaction(conn)
        row = _one(conn, "SELECT date FROM expenses WHERE id=?", (eid,))
        locked = _locked_day_error(conn, (row or {}).get("date"))
        if locked:
            conn.rollback()
            raise LockedDayError(locked)
        _void_journal(conn, "expense", eid, "Expense deleted", created_by)
        conn.execute("DELETE FROM expenses WHERE id=?", (eid,))
        _clear_voucher_ledger(conn, "expense", eid)
        conn.commit(); conn.close()
    except Exception:
        try: conn.rollback()
        except Exception: pass
        conn.close()
        raise
    if created_by:
        _audit(created_by, "expense_delete", "expense", eid, "")


def get_expense_by_id(eid):
    try:
        conn = get_connection()
        row = _one(conn, "SELECT * FROM expenses WHERE id=?", (eid,))
        conn.close()
        return row
    except Exception as e:
        logging.error(f"get_expense_by_id: {e}")
        return None

def get_expense_by_category():
    """Returns [(category, count, total)]."""
    try:
        conn = get_connection(); c = conn.cursor()
        c.execute("""SELECT category,
            COUNT(*) AS count,
            COALESCE(SUM(amount),0) AS total
            FROM expenses GROUP BY category ORDER BY total DESC""")
        rows = c.fetchall(); conn.close()
        return [(r["category"], int(r["count"]), float(r["total"])) for r in rows]
    except Exception as e:
        logging.error(f"get_expense_by_category: {e}"); return []

def get_expense_summary():
    """Return expense summary for reports page."""
    conn = get_connection()
    c = conn.cursor()

    c.execute("""
        SELECT
            COUNT(*) AS total,
            COALESCE(SUM(amount), 0) AS total_amount
        FROM expenses
    """)

    row = c.fetchone()
    conn.close()

    if row:
        return {
            "total": row["total"],
            "total_amount": float(row["total_amount"])
        }

    return {
        "total": 0,
        "total_amount": 0.0
    }

# ── DAMAGE / RETURNS ──────────────────────────────────────────────────────────

def get_all_damage(search=""):
    try:
        conn = get_connection()
        sql = "SELECT * FROM damage_returns WHERE 1=1"
        params = []
        if search:
            sql += " AND product_name LIKE ?"
            params.append(f"%{search}%")
        sql += " ORDER BY date DESC"
        rows = _rows(conn, sql, params)
        conn.close()
        return rows
    except Exception as e:
        logging.error(f"get_damage: {e}")
        return []


def add_damage(product_id, product_name, quantity, reason, loss_amount=0.0, dtype="Damage", created_by=""):
    conn = get_connection()
    try:
        conn.execute("BEGIN")
        check_legacy_transaction(conn)
        c = conn.execute(
            """INSERT INTO damage_returns
               (product_id,product_name,quantity,reason,loss_amount,dtype,date)
               VALUES(?,?,?,?,?,?,?)""",
            (product_id, product_name, quantity, reason, loss_amount, dtype, _now()))
        did = c.lastrowid
        if product_id:
            old = _one(conn, "SELECT quantity FROM products WHERE id=?", (product_id,))
            old_qty = int((old or {}).get("quantity", 0) or 0)
            actual = min(int(quantity or 0), old_qty)
            conn.execute("UPDATE products SET quantity=MAX(0,quantity-?) WHERE id=?",
                         (quantity, product_id))
            if actual:
                conn.execute(
                    """INSERT INTO stock_history
                       (item_type,source_table,source_id,product_name,change_qty,
                        balance_after,reason,ref_type,ref_id,created_by,created_at)
                       VALUES('product','products',?,?,?, ?,?,?, ?,?,?)""",
                    (product_id, product_name, -actual, old_qty - actual,
                     f"{dtype}: {reason}" if reason else dtype,
                     "damage", did, created_by or "", _now()))
        conn.commit()
    except Exception:
        try: conn.rollback()
        except Exception: pass
        raise
    finally:
        conn.close()
    if created_by:
        _audit(created_by, "damage_create", "damage", did,
                     f"{product_name} x{quantity} ({dtype})")


# ── STOCK ADJUSTMENT JOURNAL (v3.3 single writer) ────────────────────────────
# Every manual stock change outside bills/purchases/imports MUST go through
# adjust_stock() so that product, quantity delta, previous/new balance,
# reason, operator, timestamp and reference are always captured together.

ADJUST_REASONS = ("Damage", "Expired", "Lost", "Found", "Correction",
                  "Opening Stock", "Purchase Return", "Manual Adjustment",
                  "Other")


def adjust_stock(source_table, source_id, delta_qty, reason,
                 ref_type="adjustment", ref_id=0, created_by="",
                 reference=""):
    """Apply a signed quantity delta with full audit trail.

    Returns (new_balance, None) on success, (None, err) on failure.
    Refuses unknown tables/ids and any move that would drive stock negative.
    """
    if source_table not in ("products", "tempered_glass"):
        return None, f"Unknown stock table: {source_table}."
    try:
        delta_qty = int(delta_qty or 0)
    except (TypeError, ValueError):
        return None, "Invalid quantity."
    if delta_qty == 0:
        return None, "Quantity change cannot be zero."
    reason_text = str(reason or "").strip()
    if not reason_text:
        return None, "A reason is required for every adjustment."
    reference_text = str(reference or "").strip()
    conn = get_connection()
    try:
        conn.execute("BEGIN")
        check_legacy_transaction(conn)
        if source_table == "products":
            row = _one(conn, "SELECT id, name, quantity FROM products WHERE id=?",
                       (source_id,))
            label = (row or {}).get("name", "")
        else:
            row = _one(conn, "SELECT id, glass_name, quantity FROM tempered_glass WHERE id=?",
                       (source_id,))
            label = (row or {}).get("glass_name", "")
        if not row:
            conn.rollback(); conn.close()
            return None, "Item not found."
        old_qty = int(row.get("quantity", 0) or 0)
        new_qty = old_qty + delta_qty
        if new_qty < 0:
            conn.rollback(); conn.close()
            return None, f"Adjustment would drive stock negative ({old_qty} {delta_qty:+d})."
        item_type = "product" if source_table == "products" else "tempered_glass"
        conn.execute(f"UPDATE {source_table} SET quantity=?, updated_at=? WHERE id=?",
                     (new_qty, _now(), row["id"]))
        conn.execute(
            """INSERT INTO stock_history
               (item_type,source_table,source_id,product_name,change_qty,
                balance_before,balance_after,reason,ref_type,ref_id,
                created_by,reference,created_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (item_type, source_table, row["id"], label, delta_qty,
             old_qty, new_qty, reason_text, ref_type or "adjustment",
             int(ref_id or 0), created_by or "", reference_text, _now()))
        conn.commit(); conn.close()
        logging.info(f"Stock adjust {source_table}#{row['id']}: {old_qty}->{new_qty} ({reason_text})")
        if created_by:
            _audit(created_by, "stock_adjust", source_table, row["id"],
                         f"{old_qty}->{new_qty} ({reason_text})")
        return new_qty, None
    except Exception as e:
        try: conn.rollback()
        except Exception: pass
        conn.close()
        logging.error(f"adjust_stock: {e}", exc_info=True)
        return None, str(e)


def get_stock_history(source_table=None, source_id=None, ref_type=None,
                      search="", limit=200):
    """Filtered stock-movement journal, newest first (for the viewer UI)."""
    try:
        conn = get_connection()
        sql = "SELECT * FROM stock_history WHERE 1=1"
        params = []
        if source_table:
            sql += " AND source_table=?"
            params.append(source_table)
        if source_id:
            sql += " AND source_id=?"
            params.append(int(source_id))
        if ref_type:
            sql += " AND ref_type=?"
            params.append(ref_type)
        if (search or "").strip():
            sql += (" AND (product_name LIKE ? OR reason LIKE ? "
                    "OR ref_type LIKE ? OR COALESCE(reference,'') LIKE ? "
                    "OR COALESCE(created_by,'') LIKE ?)")
            params.extend([f"%{search.strip()}%"] * 5)
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(int(limit or 200))
        rows = _rows(conn, sql, params)
        conn.close()
        return rows
    except Exception as e:
        logging.error(f"get_stock_history: {e}")
        return []


def delete_damage(did, created_by=""):
    conn = get_connection()
    try:
        conn.execute("BEGIN")
        check_legacy_transaction(conn)
        row = _one(conn, "SELECT * FROM damage_returns WHERE id=?", (did,))
        if row and (row.get("product_id") or 0):
            old = _one(conn, "SELECT quantity FROM products WHERE id=?",
                       (row["product_id"],))
            old_qty = int((old or {}).get("quantity", 0) or 0)
            conn.execute("UPDATE products SET quantity=quantity+? WHERE id=?",
                         (int(row.get("quantity", 0) or 0), row["product_id"]))
            conn.execute(
                """INSERT INTO stock_history
                   (item_type,source_table,source_id,product_name,change_qty,
                    balance_after,reason,ref_type,ref_id,created_at)
                   VALUES('product','products',?,?,?,?,'Damage Reversal','damage',?,?)""",
                (row["product_id"], row.get("product_name", ""),
                 int(row.get("quantity", 0) or 0),
                 old_qty + int(row.get("quantity", 0) or 0), did, _now()))
        conn.execute("DELETE FROM damage_returns WHERE id=?", (did,))
        conn.commit()
    except Exception:
        try: conn.rollback()
        except Exception: pass
        raise
    finally:
        conn.close()
    if created_by:
        _audit(created_by, "damage_delete", "damage", did, "")


def get_damage_summary():
    try:
        conn = get_connection()
        row = _one(conn, """
            SELECT COUNT(*) as total,
                   COALESCE(SUM(loss_amount),0) as total_loss
            FROM damage_returns""")
        conn.close()
        return row or {"total":0,"total_loss":0}
    except Exception as e:
        logging.error(f"damage_summary: {e}")
        return {"total":0,"total_loss":0}


# ── XEROX ─────────────────────────────────────────────────────────────────────

def get_all_xerox_services(service_type=""):
    try:
        conn = get_connection()
        sql = "SELECT * FROM xerox_services WHERE 1=1"
        params = []
        if service_type and service_type not in ("", "All"):
            sql += " AND service_type=?"
            params.append(service_type)
        sql += " ORDER BY service_type, service_name"
        rows = _rows(conn, sql, params)
        conn.close()
        return rows
    except Exception as e:
        logging.error(f"get_xerox: {e}")
        return []


def add_xerox_service(service_name, service_type, rate, unit="per page"):
    conn = get_connection()
    conn.execute(
        "INSERT INTO xerox_services(service_name,service_type,rate,unit) VALUES(?,?,?,?)",
        (service_name, service_type, rate, unit))
    conn.commit(); conn.close()


def update_xerox_rate(service_id, rate):
    conn = get_connection()
    conn.execute("UPDATE xerox_services SET rate=? WHERE id=?", (rate, service_id))
    conn.commit(); conn.close()


def delete_xerox_service(service_id):
    conn = get_connection()
    conn.execute("DELETE FROM xerox_services WHERE id=?", (service_id,))
    conn.commit(); conn.close()


def add_xerox_bill(items, customer="", payment_mode="Cash", bill_id=0, created_by=""):
    """items: list[dict] with service_name, service_type, quantity, rate"""
    conn = get_connection()
    try:
        conn.execute("BEGIN")
        total = 0.0
        now = _now()
        for it in items:
            sub = it["quantity"] * it["rate"]
            total += sub
            conn.execute(
                """INSERT INTO xerox_bills
                   (service_name,service_type,quantity,rate,subtotal,customer,bill_date,payment_mode,bill_id)
                   VALUES(?,?,?,?,?,?,?,?,?)""",
                (it["service_name"], it.get("service_type",""), it["quantity"],
                 it["rate"], sub, customer, now, payment_mode, bill_id))
        conn.commit(); conn.close()
        if created_by:
            _audit(created_by, "xerox_bill_create", "xerox", bill_id,
                         f"{customer} {total:.2f}")
        return True, total
    except Exception as e:
        try: conn.rollback()
        except: pass
        conn.close()
        logging.error(f"add_xerox_bill: {e}")
        return False, 0.0


def create_xerox_bill(items, customer="", payment_mode="Cash", created_by=""):
    return add_xerox_bill(items, customer, payment_mode=payment_mode,
                          created_by=created_by)


def get_all_xerox_bills(search="", date_from="", date_to="", limit=300):
    """Xerox history across BOTH paths: standalone xerox page (bill_id=0)
    and POS-synced lines (bill_id>0). Newest first."""
    try:
        conn = get_connection()
        sql = "SELECT * FROM xerox_bills WHERE 1=1"
        params = []
        if (search or "").strip():
            sql += " AND (service_name LIKE ? OR customer LIKE ?)"
            params.extend([f"%{search.strip()}%"] * 2)
        if date_from:
            sql += " AND date(bill_date) >= date(?)"
            params.append(date_from)
        if date_to:
            sql += " AND date(bill_date) <= date(?)"
            params.append(date_to)
        sql += " ORDER BY bill_date DESC, id DESC LIMIT ?"
        params.append(int(limit or 300))
        rows = _rows(conn, sql, params)
        conn.close()
        return rows
    except Exception as e:
        logging.error(f"get_all_xerox_bills: {e}")
        return []


def sync_pos_service_lines(bill_id, cart_items, customer, payment_mode):
    """Mirror a saved bill's xerox/recharge lines into their own history
    tables so xerox history and recharge totals are complete regardless of
    which path (dedicated page vs POS terminal) recorded the sale.

    Idempotent per bill: clears prior synced rows for the bill first, so
    bill edits re-sync without duplicates. Never raises — billing must not
    fail because of history sync.
    """
    try:
        conn = get_connection()
        try:
            conn.execute("BEGIN")
            conn.execute("DELETE FROM xerox_bills WHERE bill_id=?", (bill_id,))
            conn.execute("DELETE FROM recharge_records WHERE bill_id=?", (bill_id,))
            now = _now()
            for it in cart_items or []:
                itype = (it.get("item_type") or "").lower()
                if itype == "xerox":
                    qty = int(it.get("quantity", 0) or 0)
                    rate = float(it.get("selling_price", 0) or 0)
                    if qty <= 0:
                        continue
                    conn.execute(
                        """INSERT INTO xerox_bills
                           (service_name,service_type,quantity,rate,subtotal,
                            customer,bill_date,payment_mode,bill_id)
                           VALUES(?,?,?,?,?,?,?,?,?)""",
                        (it.get("product_name", "Xerox/Print"),
                         it.get("category", "Xerox/Print"), qty, rate,
                         round(qty * rate, 2), customer, now,
                         payment_mode, bill_id))
                elif itype == "recharge":
                    amount = float(it.get("selling_price", 0) or 0)
                    buy = float(it.get("purchase_price", 0) or 0)
                    if amount <= 0:
                        continue
                    conn.execute(
                        """INSERT INTO recharge_records
                           (customer,phone,provider,amount,commission,date,
                            remarks,payment_mode,bill_id)
                           VALUES(?,?,?,?,?,?,?,?,?)""",
                        (customer, it.get("mobile", ""),
                         it.get("provider", ""), amount,
                         round(amount - buy, 2), now,
                         f"POS bill #{bill_id}", payment_mode, bill_id))
            conn.commit(); conn.close()
        except Exception:
            try: conn.rollback()
            except Exception: pass
            conn.close()
            raise
    except Exception as e:
        logging.error(f"sync_pos_service_lines bill #{bill_id}: {e}")


def get_xerox_revenue():
    try:
        conn = get_connection()
        rows = _rows(conn, """
            SELECT service_type,
                   COALESCE(SUM(subtotal),0) as revenue,
                   COALESCE(SUM(quantity),0) as qty
            FROM xerox_bills GROUP BY service_type""")
        conn.close()
        return [(r["service_type"], r["revenue"], r["qty"]) for r in rows]
    except Exception as e:
        logging.error(f"xerox_revenue: {e}")
        return []


# ── MONTHLY ACCOUNTS ──────────────────────────────────────────────────────────

def get_all_monthly_accounts():
    try:
        conn = get_connection()
        rows = _rows(conn, "SELECT * FROM monthly_accounts ORDER BY month DESC")
        conn.close()
        return rows
    except Exception as e:
        logging.error(f"monthly_accounts: {e}")
        return []


def upsert_monthly_account(month, income, expenses, savings, bank_balance, notes=""):
    conn = get_connection()
    conn.execute(
        """INSERT OR REPLACE INTO monthly_accounts
           (month,income,expenses,savings,bank_balance,notes)
           VALUES(?,?,?,?,?,?)""",
        (month, income, expenses, savings, bank_balance, notes))
    conn.commit(); conn.close()


def get_monthly_account(month):
    conn = get_connection()
    row = _one(conn, "SELECT * FROM monthly_accounts WHERE month=?", (month,))
    conn.close()
    return row


# ── REPORTS ───────────────────────────────────────────────────────────────────

def get_sales_by_category():
    try:
        conn = get_connection()
        rows = _rows(conn, """
            SELECT p.category,
                   COALESCE(SUM(bi.quantity),0) as total_qty,
                   COALESCE(SUM(bi.subtotal),0) as total_revenue
            FROM bill_items bi
            JOIN products p ON bi.product_id=p.id
            GROUP BY p.category ORDER BY total_revenue DESC""")
        conn.close()
        return rows
    except Exception as e:
        logging.error(f"sales_by_cat: {e}")
        return []


# ── BACKUP ────────────────────────────────────────────────────────────────────

def create_backup(dest_dir=None, created_by=""):
    """One-click timestamped backup. Honors a custom directory when given."""
    from contextlib import closing
    from pathlib import Path
    from tempfile import TemporaryDirectory
    try:
        target = dest_dir or BACKUP_DIR
        os.makedirs(target, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        with TemporaryDirectory(dir=target, prefix="yuva_snapshot_") as staging:
            partial = Path(staging) / "snapshot.db"
            dest = os.path.join(target, f"inventory_backup_{stamp}_{Path(staging).name[-8:]}.db")
            # SQLite reads the committed WAL pages even while another till holds a reader.
            uri = Path(DB_PATH).resolve().as_uri() + "?mode=ro"
            with closing(sqlite3.connect(uri, uri=True)) as source:
                with closing(sqlite3.connect(partial)) as snapshot:
                    source.backup(snapshot)
                    if snapshot.execute("PRAGMA journal_mode=DELETE").fetchone()[0] != "delete":
                        raise RuntimeError("Could not create a standalone backup.")
            valid, error = verify_backup_integrity(partial)
            if not valid:
                raise RuntimeError(error)
            partial.rename(dest)
        logging.info(f"Backup: {dest}")
        # S17 fix: prune only the app's own backup files — never arbitrary
        # *.db files that may belong to the user in a custom backup folder.
        backups = sorted(
            [f for f in os.listdir(target)
             if f.startswith("inventory_backup_") and f.endswith(".db")],
            reverse=True)
        for old in backups[10:]:
            try:
                os.remove(os.path.join(target, old))
            except OSError:
                pass
        if created_by:
            _audit(created_by, "backup_create", "", 0,
                         os.path.basename(dest))
        return dest
    except Exception as e:
        logging.error(f"Backup error: {e}")
        return None


def backup_due(backup_dir=None, interval_days=1):
    """True when no backup exists yet, or the newest is older than the
    interval. Honors the Settings backup-interval instead of backing up
    on literally every exit."""
    try:
        target = backup_dir or BACKUP_DIR
        if not os.path.isdir(target):
            return True
        newest = 0.0
        for f in os.listdir(target):
            if f.endswith(".db"):
                try:
                    newest = max(newest, os.stat(os.path.join(target, f)).st_mtime)
                except OSError:
                    continue
        if not newest:
            return True
        age_days = (datetime.now().timestamp() - newest) / 86400.0
        return age_days >= max(0, int(interval_days or 0))
    except Exception as e:
        logging.error(f"backup_due: {e}")
        return True


def list_backups(backup_dir=None):
    """Newest-first list of {name, path, size, mtime} backup files."""
    try:
        target = backup_dir or BACKUP_DIR
        if not os.path.isdir(target):
            return []
        out = []
        for f in sorted((f for f in os.listdir(target) if f.endswith(".db")),
                        reverse=True):
            p = os.path.join(target, f)
            try:
                st = os.stat(p)
                out.append({"name": f, "path": p, "size": st.st_size,
                            "mtime": datetime.fromtimestamp(
                                st.st_mtime).strftime("%Y-%m-%d %H:%M:%S")})
            except OSError:
                continue
        return out
    except Exception as e:
        logging.error(f"list_backups: {e}")
        return []


def verify_backup_integrity(path):
    """PRAGMA integrity_check on a candidate file. Returns (True, None)."""
    try:
        if not path or not os.path.isfile(path):
            return False, "Backup file not found."
        from pathlib import Path
        conn = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
        try:
            row = conn.execute("PRAGMA integrity_check").fetchone()
            required = {
                "users": {"id", "username", "password_hash", "role"},
                "products": {"id", "name", "quantity", "selling_price"},
                "bills": {"bill_id", "customer_name", "total_amount"},
                "bill_items": {"id", "bill_id", "product_id", "quantity"},
                "sales": {"id", "product_name", "quantity", "total_amount"},
            }
            for table, columns in required.items():
                actual = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
                if not columns <= actual:
                    return False, f"Not a compatible Yuva database (invalid {table} schema)."
        finally:
            conn.close()
        if (row or [""])[0] != "ok":
            return False, f"Integrity check failed: {(row or ['?'])[0]}."
        return True, None
    except Exception as e:
        logging.error(f"verify_backup_integrity: {e}")
        return False, str(e)


def restore_backup(path, created_by=""):
    """Restore a backup over the live database — safely.

    Pipeline: verify candidate → snapshot live DB → transactional backup
    into live DB → re-initialize + verify. The live DB is never
    overwritten blindly. Returns (True, safety_copy_path) or (False, err).
    The app MUST restart after a successful restore (open connections and
    in-memory state still reference the old file generation).
    """
    try:
        ok, err = verify_backup_integrity(path)
        if not ok:
            return False, err
        if os.path.abspath(path) == os.path.abspath(DB_PATH):
            return False, "That file IS the live database."
        # 1. Safety copy of the live database first.
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        safety = os.path.join(BACKUP_DIR, f"pre_restore_{stamp}.db")
        os.makedirs(BACKUP_DIR, exist_ok=True)
        from contextlib import closing
        from pathlib import Path
        with closing(get_connection()) as live:
            with closing(sqlite3.connect(safety)) as snapshot:
                live.backup(snapshot)
            with closing(sqlite3.connect(
                    Path(path).resolve().as_uri() + "?mode=ro", uri=True)) as source:
                source.backup(live)
        ok2, err2 = verify_backup_integrity(DB_PATH)
        if not ok2:
            with closing(sqlite3.connect(safety)) as snapshot:
                with closing(get_connection()) as live:
                    snapshot.backup(live)
            return False, f"Restored file failed verification ({err2}); live DB rolled back to safety copy."
        try:
            initialize_database()
        except Exception as e:
            logging.exception("Restore initialization failed, reverting to safety copy")
            with closing(sqlite3.connect(safety)) as snapshot:
                with closing(get_connection()) as live:
                    snapshot.backup(live)
            return False, f"Restore initialization failed ({e}). Reverted to the safety copy."
        logging.info(f"Database restored from {path} by {created_by or 'unknown'}; safety copy {safety}")
        _audit(created_by or "unknown", "backup_restore", "", 0,
                     f"from {os.path.basename(path)}")
        return True, safety
    except Exception as e:
        logging.error(f"restore_backup: {e}", exc_info=True)
        return False, str(e)


# ── COMPATIBILITY WRAPPERS (for pages that use old API names) ─────────────────

# products
def get_product(pid):                     return get_product_by_id(pid)

# glass
def get_all_tempered_glass(search=""):    return get_all_glass(search)
def add_tempered_glass(*a, **k):          return add_glass(*a, **k)
def update_tempered_glass(*a, **k):       return update_glass(*a, **k)
def delete_tempered_glass(gid):           return delete_glass(gid)
def search_glass_by_model(m):             return find_glass_by_model(m)
def get_compatible_models(gid):           return get_glass_compatibility(gid)
def add_compatibility(gid, m):            return add_glass_compatibility(gid, m)
def delete_compatibility(cid):            return remove_glass_compatibility(cid)

# recharge
def get_all_recharges(search="", provider=""):  return get_all_recharge(search, provider)
def add_recharge_record(*a, **k):              return add_recharge(*a, **k)

# damage
def get_all_damages(search=""):           return get_all_damage(search)
def add_damage_record(*a, **k):           return add_damage(*a, **k)

# suppliers - old pages used supplier_name field on purchases
def get_supplier_names():
    s = get_all_suppliers()
    return [x["name"] for x in s] if s else ["Default Supplier"]
# ── BULK DELETE ───────────────────────────────────────────────────────────────

def get_product_count(category=""):
    """Count products, optionally filtered by category."""
    try:
        conn = get_connection()
        c    = conn.cursor()
        if category and category not in ("", "All"):
            c.execute("SELECT COUNT(*) FROM products WHERE category=?", (category,))
        else:
            c.execute("SELECT COUNT(*) FROM products")
        count = c.fetchone()[0]
        conn.close()
        return count
    except Exception as e:
        logging.error(f"get_product_count: {e}")
        return 0


def delete_category_products(category):
    """
    Delete all products in a given category.
    Detaches bill_items first so bill history stays intact.
    Returns (count_deleted, None) or (0, error_str).
    """
    try:
        conn = get_connection()
        c    = conn.cursor()
        # Count first
        c.execute("SELECT COUNT(*) FROM products WHERE category=?", (category,))
        count = c.fetchone()[0]
        # Detach bill_items so bill history is not broken
        c.execute(
            "SELECT id FROM products WHERE category=?", (category,))
        ids = [str(r[0]) for r in c.fetchall()]
        if ids:
            conn.execute(
                f"UPDATE bill_items SET product_id=0"
                f" WHERE product_id IN ({','.join(ids)})")
        conn.execute("DELETE FROM products WHERE category=?", (category,))
        conn.commit()
        conn.close()
        logging.warning(f"Bulk delete: {count} products removed from '{category}'.")
        return count, None
    except Exception as e:
        logging.error(f"delete_category_products({category}): {e}")
        try: conn.close()
        except Exception: pass
        return 0, str(e)


def delete_all_products():
    """
    Delete ALL products from every category.
    Detaches bill_items first so bill history stays intact.
    Returns (count_deleted, None) or (0, error_str).
    """
    try:
        conn  = get_connection()
        c     = conn.cursor()
        c.execute("SELECT COUNT(*) FROM products")
        count = c.fetchone()[0]
        conn.execute("UPDATE bill_items SET product_id=0")
        conn.execute("DELETE FROM products")
        conn.commit()
        conn.close()
        logging.warning(f"Bulk delete: ALL {count} products wiped.")
        return count, None
    except Exception as e:
        logging.error(f"delete_all_products: {e}")
        try: conn.close()
        except Exception: pass
        return 0, str(e)
# ── OPENING BALANCE ───────────────────────────────────────────────────────────

def get_all_bills_summary_by_payment():
    """Revenue breakdown by payment mode."""
    try:
        conn = get_connection()
        c    = conn.cursor()
        c.execute("""
            SELECT payment_mode,
                   COUNT(*) as count,
                   COALESCE(SUM(total_amount),0) as total
            FROM bills
            GROUP BY payment_mode""")
        rows = [dict(r) for r in c.fetchall()]
        conn.close()
        return rows
    except Exception as e:
        logging.error(f"get_all_bills_summary_by_payment: {e}")
        return []

# ── STOCK VALUE ───────────────────────────────────────────────────────────────
def get_stock_value():
    """Real-time total stock value = SUM(quantity * purchase_price)."""
    try:
        conn = get_connection(); c = conn.cursor()
        c.execute("SELECT COALESCE(SUM(quantity * purchase_price),0) AS val FROM products")
        row = c.fetchone(); conn.close()
        return float(row["val"]) if row else 0.0
    except Exception as e:
        logging.error(f"get_stock_value: {e}"); return 0.0

def get_stock_value_by_category():
    """Returns [(category, stock_value, total_qty)]."""
    try:
        conn = get_connection(); c = conn.cursor()
        c.execute("""SELECT category,
            COALESCE(SUM(quantity * purchase_price),0) AS val,
            COALESCE(SUM(quantity),0) AS qty
            FROM products GROUP BY category ORDER BY val DESC""")
        rows = c.fetchall(); conn.close()
        return [(r["category"], float(r["val"]), int(r["qty"])) for r in rows]
    except Exception as e:
        logging.error(f"get_stock_value_by_category: {e}"); return []

# ── MONTHLY SALES BY CATEGORY ────────────────────────────────────────────────
def get_monthly_sales_by_category(month, year):
    """Returns [(category, revenue, qty)] for given month."""
    try:
        conn = get_connection(); c = conn.cursor()
        period = f"{year}-{str(month).zfill(2)}"
        c.execute("""SELECT p.category,
            COALESCE(SUM(bi.subtotal),0) AS revenue,
            COALESCE(SUM(bi.quantity),0) AS qty
            FROM bill_items bi
            JOIN bills    b ON bi.bill_id    = b.bill_id
            JOIN products p ON bi.product_id = p.id
            WHERE strftime('%Y-%m', b.bill_date)=?
            GROUP BY p.category ORDER BY revenue DESC""", (period,))
        rows = c.fetchall(); conn.close()
        return [(r["category"], float(r["revenue"]), int(r["qty"])) for r in rows]
    except Exception as e:
        logging.error(f"get_monthly_sales_by_category: {e}"); return []

# ── PROFIT REPORT (daily, last 30 days) ──────────────────────────────────────
def get_profit_report():
    """Returns list of dicts: {day, bills, revenue, profit}."""
    try:
        conn = get_connection(); c = conn.cursor()
        c.execute("""SELECT date(bill_date) AS day,
            COUNT(*) AS bills,
            COALESCE(SUM(total_amount),0) AS revenue,
            COALESCE(SUM(total_profit),0) AS profit
            FROM bills WHERE COALESCE(deleted,0)=0 GROUP BY day ORDER BY day DESC LIMIT 30""")
        rows = c.fetchall(); conn.close()
        return [{"day": r["day"], "bills": int(r["bills"]),
                 "revenue": float(r["revenue"]), "profit": float(r["profit"])}
                for r in rows]
    except Exception as e:
        logging.error(f"get_profit_report: {e}"); return []
def get_bills_by_payment_mode(month, year):
    """
    Returns:
    [
        ("Cash", 15, 25000.0),
        ("UPI", 22, 41000.0)
    ]
    """
    conn = get_connection()
    c = conn.cursor()

    period = f"{year}-{str(month).zfill(2)}"

    c.execute("""
        SELECT
            COALESCE(payment_mode, 'Cash') AS payment_mode,
            COUNT(*) AS bill_count,
            COALESCE(SUM(total_amount),0) AS total
        FROM bills
        WHERE strftime('%Y-%m', bill_date)=? AND COALESCE(deleted,0)=0
        GROUP BY payment_mode
        ORDER BY total DESC
    """, (period,))

    rows = c.fetchall()
    conn.close()

    return [
        (
            row["payment_mode"],
            row["bill_count"],
            float(row["total"])
        )
        for row in rows
    ]


def _ensure_financial_tables():
    """Idempotent — safe to call every time. Creates/upgrades all new tables."""
    try:
        conn = get_connection()
        c = conn.cursor()

        # Extend opening_balance with new columns (safe no-op if they exist)
        for col, ddl in [
            ("cash_in_bank", "REAL DEFAULT 0.0"),
            ("stock_value",  "REAL DEFAULT 0.0"),
            ("extra_income", "REAL DEFAULT 0.0"),
        ]:
            try:
                c.execute(f"ALTER TABLE opening_balance ADD COLUMN {col} {ddl}")
            except Exception:
                pass

        for table, col, ddl in [
            ("purchases", "payment_mode", "TEXT DEFAULT 'Cash'"),
            ("expenses",  "payment_mode", "TEXT DEFAULT 'Cash'"),
        ]:
            try:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")
            except Exception:
                pass

        c.execute("""CREATE TABLE IF NOT EXISTS bank_transactions (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            month      TEXT NOT NULL,
            year       TEXT NOT NULL,
            txn_type   TEXT NOT NULL,
            amount     REAL DEFAULT 0.0,
            remarks    TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")

        c.execute("""CREATE TABLE IF NOT EXISTS extra_income (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            date         TEXT DEFAULT CURRENT_TIMESTAMP,
            amount       REAL DEFAULT 0.0,
            payment_mode TEXT DEFAULT 'Cash',
            source       TEXT DEFAULT '',
            remarks      TEXT DEFAULT '')""")

        c.execute("""CREATE TABLE IF NOT EXISTS monthly_financials (
            id                   INTEGER PRIMARY KEY AUTOINCREMENT,
            month                TEXT NOT NULL,
            year                 TEXT NOT NULL,
            opening_cash         REAL DEFAULT 0.0,
            opening_bank         REAL DEFAULT 0.0,
            opening_stock        REAL DEFAULT 0.0,
            opening_extra_income REAL DEFAULT 0.0,
            cash_sales           REAL DEFAULT 0.0,
            upi_sales            REAL DEFAULT 0.0,
            purchase_total       REAL DEFAULT 0.0,
            expense_total        REAL DEFAULT 0.0,
            cash_balance         REAL DEFAULT 0.0,
            bank_balance         REAL DEFAULT 0.0,
            stock_value          REAL DEFAULT 0.0,
            net_worth            REAL DEFAULT 0.0,
            created_at           TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(month, year))""")

        # ── Unified party ledger (v3.3): single money-movement truth for
        # receivables/payables. Every row captures party, voucher, direction,
        # mode, account, amount, date, operator and reference. Historical
        # v3.2 rows are NOT backfilled — the ledger starts at v3.3.
        c.execute("""CREATE TABLE IF NOT EXISTS party_transactions (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            party_type   TEXT NOT NULL,
            party_id     INTEGER DEFAULT 0,
            voucher_type TEXT NOT NULL,
            voucher_id   INTEGER DEFAULT 0,
            debit        REAL DEFAULT 0.0,
            credit       REAL DEFAULT 0.0,
            payment_mode TEXT DEFAULT '',
            account      TEXT DEFAULT '',
            txn_date     TEXT DEFAULT CURRENT_TIMESTAMP,
            created_by   TEXT DEFAULT '',
            ref          TEXT DEFAULT '',
            created_at   TEXT DEFAULT CURRENT_TIMESTAMP)""")
        c.execute("""CREATE INDEX IF NOT EXISTS idx_party_txn_party
            ON party_transactions(party_type, party_id, txn_date)""")
        c.execute("""CREATE INDEX IF NOT EXISTS idx_party_txn_voucher
            ON party_transactions(voucher_type, voucher_id)""")

        # Payment-In/Out headers (v3.3): standalone receipts and supplier
        # payments. Each header posts exactly one ledger leg in its own
        # transaction (credit = dues down, debit = payable down).
        c.execute("""CREATE TABLE IF NOT EXISTS customer_receipts (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id  INTEGER DEFAULT 0,
            amount       REAL DEFAULT 0.0,
            payment_mode TEXT DEFAULT 'Cash',
            account      TEXT DEFAULT 'cash',
            receipt_date TEXT DEFAULT CURRENT_TIMESTAMP,
            ref          TEXT DEFAULT '',
            remarks      TEXT DEFAULT '',
            created_by   TEXT DEFAULT '',
            created_at   TEXT DEFAULT CURRENT_TIMESTAMP)""")
        c.execute("""CREATE INDEX IF NOT EXISTS idx_cust_receipts_cust
            ON customer_receipts(customer_id, receipt_date)""")
        c.execute("""CREATE TABLE IF NOT EXISTS supplier_payments (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            supplier_id  INTEGER DEFAULT 0,
            amount       REAL DEFAULT 0.0,
            payment_mode TEXT DEFAULT 'Cash',
            account      TEXT DEFAULT 'cash',
            payment_date TEXT DEFAULT CURRENT_TIMESTAMP,
            ref          TEXT DEFAULT '',
            remarks      TEXT DEFAULT '',
            created_by   TEXT DEFAULT '',
            created_at   TEXT DEFAULT CURRENT_TIMESTAMP)""")
        c.execute("""CREATE INDEX IF NOT EXISTS idx_supp_payments_supp
            ON supplier_payments(supplier_id, payment_date)""")

        conn.commit()
        conn.close()
    except Exception as e:
        logging.error(f"_ensure_financial_tables: {e}")


# ── PARTY LEDGER (v3.3 unified money-movement truth) ─────────────────────────
# Direction convention:
#   customer: debit  = receivable+ (sale), credit = receivable- (receipt/return)
#   supplier: credit = payable+    (purchase), debit  = payable- (payment)
# Balance helpers return the outstanding amount (>= 0 in normal flow).

def _ensure_party_ledger_table(conn):
    """Idempotent CREATE on the CALLER's connection (no new connection, no
    lock contention with the open transaction that is about to post)."""
    conn.execute("""CREATE TABLE IF NOT EXISTS party_transactions (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        party_type   TEXT NOT NULL,
        party_id     INTEGER DEFAULT 0,
        voucher_type TEXT NOT NULL,
        voucher_id   INTEGER DEFAULT 0,
        debit        REAL DEFAULT 0.0,
        credit       REAL DEFAULT 0.0,
        payment_mode TEXT DEFAULT '',
        account      TEXT DEFAULT '',
        txn_date     TEXT DEFAULT CURRENT_TIMESTAMP,
        created_by   TEXT DEFAULT '',
        ref          TEXT DEFAULT '',
        created_at   TEXT DEFAULT CURRENT_TIMESTAMP)""")
    conn.execute("""CREATE INDEX IF NOT EXISTS idx_party_txn_party
        ON party_transactions(party_type, party_id, txn_date)""")
    conn.execute("""CREATE INDEX IF NOT EXISTS idx_party_txn_voucher
        ON party_transactions(voucher_type, voucher_id)""")


def _post_party_txn(conn, party_type, party_id, voucher_type, voucher_id,
                    debit=0.0, credit=0.0, payment_mode="", account="",
                    txn_date=None, created_by="", ref=""):
    """Write one ledger leg on an OPEN connection (caller owns commit)."""
    _ensure_party_ledger_table(conn)
    conn.execute(
        """INSERT INTO party_transactions
           (party_type,party_id,voucher_type,voucher_id,debit,credit,
            payment_mode,account,txn_date,created_by,ref,created_at)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
        (party_type, int(party_id or 0), voucher_type, int(voucher_id or 0),
         float(debit or 0), float(credit or 0), payment_mode or "",
         account or "", txn_date or _now(), created_by or "", ref or "",
         _now()))


def _clear_voucher_ledger(conn, voucher_type, voucher_id):
    """Remove all ledger legs for a voucher (edit re-post / hard delete)."""
    _ensure_party_ledger_table(conn)
    conn.execute("DELETE FROM party_transactions WHERE voucher_type=? AND voucher_id=?",
                 (voucher_type, voucher_id))


def _resolve_customer_id(conn, customer_name):
    """Match a bill's free-text customer to the master; 0 = walk-in/unknown."""
    if not (customer_name or "").strip():
        return 0
    rows = conn.execute("SELECT id FROM customers WHERE LOWER(TRIM(name))=LOWER(TRIM(?)) LIMIT 2",
                        (customer_name,)).fetchall()
    if len(rows) > 1:
        raise ValueError("Customer name is ambiguous. Resolve duplicate customer records first.")
    return int(rows[0]["id"]) if rows else 0


def _account_for_mode(payment_mode):
    """Default cash/bank account for a payment mode (split handled by caller)."""
    return "bank" if (payment_mode or "") in ("UPI", "Bank", "Card") else "cash"


# ── DOUBLE-ENTRY JOURNAL ENGINE (P2 accounting foundation) ──────────────
# All journal amounts are integer paise. Accounts are ALWAYS resolved by
# account_code, never by a hard-coded numeric id. (The earlier Task 7
# report claimed id 3 was an expense account; in the canonical chart id 3
# is ASSETS:Accounts Receivable, so that mapping is deliberately not used.)

ACC_CASH = "ASSETS:Cash"
ACC_BANK = "ASSETS:Bank"
ACC_AR = "ASSETS:Accounts Receivable"
ACC_INVENTORY = "ASSETS:Inventory"
ACC_AP = "LIABILITIES:Accounts Payable"
ACC_GST = "LIABILITIES:GST Payable"
ACC_LOANS = "LIABILITIES:Loans"
ACC_CAPITAL = "EQUITY:Owner Capital"
ACC_RETAINED = "EQUITY:Retained Earnings"
ACC_SALES = "INCOME:Sales Revenue"
ACC_OTHER_INCOME = "INCOME:Other"
ACC_COGS = "EXPENSES:COGS"
ACC_OPEX = "EXPENSES:Operating Expenses"
ACC_RENT = "EXPENSES:Rent"
ACC_ELECTRICITY = "EXPENSES:Electricity"
ACC_OTHER_EXPENSE = "EXPENSES:Other Expenses"

_DEFAULT_ACCOUNTS = [
    (ACC_CASH, "Cash in Hand", "Asset"),
    (ACC_BANK, "Bank Account", "Asset"),
    (ACC_AR, "Accounts Receivable", "Asset"),
    (ACC_INVENTORY, "Inventory", "Asset"),
    (ACC_AP, "Accounts Payable", "Liability"),
    (ACC_GST, "GST Payable", "Liability"),
    (ACC_LOANS, "Loans Payable", "Liability"),
    (ACC_CAPITAL, "Owner Capital", "Equity"),
    (ACC_RETAINED, "Retained Earnings", "Equity"),
    (ACC_SALES, "Sales Revenue", "Income"),
    (ACC_OTHER_INCOME, "Other Income", "Income"),
    (ACC_COGS, "Cost of Goods Sold", "Expense"),
    (ACC_OPEX, "Operating Expenses", "Expense"),
    (ACC_RENT, "Rent Expense", "Expense"),
    (ACC_ELECTRICITY, "Electricity Expense", "Expense"),
    (ACC_OTHER_EXPENSE, "Other Expenses", "Expense"),
]

_DAILY_CLOSING_EXTRA_COLUMNS = [
    ("bank_opening", "REAL DEFAULT 0.0"),
    ("bank_closing", "REAL DEFAULT 0.0"),
    ("total_debit", "REAL DEFAULT 0.0"),
    ("total_credit", "REAL DEFAULT 0.0"),
    ("txn_count", "INTEGER DEFAULT 0"),
    ("closing_status", "TEXT DEFAULT 'Open'"),
    ("closed_by", "TEXT DEFAULT ''"),
    ("closed_at", "TEXT DEFAULT ''"),
    ("reopened_by", "TEXT DEFAULT ''"),
    ("reopened_at", "TEXT DEFAULT ''"),
    ("reopen_reason", "TEXT DEFAULT ''"),
]


def _paise(amount):
    """Convert a currency amount to integer paise (round half away from 0)."""
    from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
    try:
        value = Decimal(str(amount or 0))
        if not value.is_finite():
            return 0
        return int((value * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    except (TypeError, ValueError, InvalidOperation):
        return 0


def _allocate_paise(total_paise, part, whole):
    """Proportional paise share, rounded half-up, for cumulative allocations."""
    try:
        total = int(total_paise or 0)
        part = int(part or 0)
        whole = int(whole or 0)
    except (TypeError, ValueError):
        return 0
    if total <= 0 or part <= 0 or whole <= 0:
        return 0
    if part >= whole:
        return total
    return (total * part + whole // 2) // whole


def _paise_to_amount(paise):
    try:
        return float(paise or 0) / 100.0
    except (TypeError, ValueError):
        return 0.0


def _ensure_journal_tables(conn=None):
    """Create/upgrade the chart of accounts and journal tables.

    Safe to call on the caller's open transaction (``conn``) or standalone
    (``conn=None``). Seeds the canonical chart with INSERT OR IGNORE and
    never deletes or rewrites existing rows.
    """
    own = conn is None
    if own:
        conn = get_connection()
    try:
        conn.execute("""CREATE TABLE IF NOT EXISTS accounts (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            account_code    TEXT UNIQUE NOT NULL,
            account_name    TEXT NOT NULL,
            account_type    TEXT NOT NULL,
            is_active       INTEGER DEFAULT 1)""")
        for col, ddl in (("parent_account_id", "INTEGER"),
                         ("description", "TEXT DEFAULT ''"),
                         ("created_at", "TEXT DEFAULT ''")):
            try:
                conn.execute(f"ALTER TABLE accounts ADD COLUMN {col} {ddl}")
            except Exception:
                pass
        conn.execute("""CREATE TABLE IF NOT EXISTS journal_entries (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            journal_number  TEXT UNIQUE NOT NULL,
            transaction_date TEXT NOT NULL,
            narration       TEXT DEFAULT '',
            reference_type  TEXT DEFAULT '',
            reference_id    INTEGER DEFAULT 0,
            status          TEXT DEFAULT 'Posted',
            created_by      TEXT DEFAULT '',
            created_at      TEXT DEFAULT CURRENT_TIMESTAMP,
            posted_at       TEXT)""")
        for col, ddl in (("reversal_of_id", "INTEGER"),
                         ("entry_time", "TEXT DEFAULT ''")):
            try:
                conn.execute(f"ALTER TABLE journal_entries ADD COLUMN {col} {ddl}")
            except Exception:
                pass
        conn.execute("""CREATE TABLE IF NOT EXISTS journal_lines (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            journal_entry_id INTEGER NOT NULL,
            account_id      INTEGER NOT NULL,
            debit_amount    INTEGER DEFAULT 0,
            credit_amount   INTEGER DEFAULT 0,
            party_type      TEXT DEFAULT '',
            party_id        INTEGER DEFAULT 0,
            description     TEXT DEFAULT '')""")
        try:
            conn.execute("ALTER TABLE journal_lines ADD COLUMN source_ref TEXT DEFAULT ''")
        except Exception:
            pass
        conn.execute("CREATE INDEX IF NOT EXISTS idx_journal_number ON journal_entries(journal_number)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_journal_ref ON journal_entries(reference_type, reference_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_journal_status ON journal_entries(status)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_journal_lines_entry ON journal_lines(journal_entry_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_journal_lines_account ON journal_lines(account_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_accounts_code ON accounts(account_code)")

        # ── Bill-wise payment allocations (P2 Task 11) ───────────────────
        # Purely additive: receipts/payments and their journal entries stay
        # exactly as posted. An allocation row only links a receipt/payment
        # to one source document. Reversal keeps the row (status='Reversed')
        # so history is never destroyed. Amounts are integer paise.
        conn.execute("""CREATE TABLE IF NOT EXISTS customer_receipt_allocations (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            receipt_id      INTEGER NOT NULL,
            bill_id         INTEGER NOT NULL,
            amount_paise    INTEGER NOT NULL CHECK(amount_paise > 0),
            status          TEXT DEFAULT 'Active',
            allocated_at    TEXT DEFAULT CURRENT_TIMESTAMP,
            allocated_by    TEXT DEFAULT '',
            reversed_at     TEXT DEFAULT '',
            reversed_by     TEXT DEFAULT '',
            reversal_reason TEXT DEFAULT '')""")
        conn.execute("""CREATE UNIQUE INDEX IF NOT EXISTS
            idx_cust_alloc_active_unique
            ON customer_receipt_allocations(receipt_id, bill_id, amount_paise)
            WHERE status='Active'""")
        conn.execute("""CREATE INDEX IF NOT EXISTS idx_cust_alloc_receipt
            ON customer_receipt_allocations(receipt_id, status)""")
        conn.execute("""CREATE INDEX IF NOT EXISTS idx_cust_alloc_bill
            ON customer_receipt_allocations(bill_id, status)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS supplier_payment_allocations (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            payment_id      INTEGER NOT NULL,
            purchase_id     INTEGER NOT NULL,
            amount_paise    INTEGER NOT NULL CHECK(amount_paise > 0),
            status          TEXT DEFAULT 'Active',
            allocated_at    TEXT DEFAULT CURRENT_TIMESTAMP,
            allocated_by    TEXT DEFAULT '',
            reversed_at     TEXT DEFAULT '',
            reversed_by     TEXT DEFAULT '',
            reversal_reason TEXT DEFAULT '')""")
        conn.execute("""CREATE UNIQUE INDEX IF NOT EXISTS
            idx_supp_alloc_active_unique
            ON supplier_payment_allocations(payment_id, purchase_id, amount_paise)
            WHERE status='Active'""")
        conn.execute("""CREATE INDEX IF NOT EXISTS idx_supp_alloc_payment
            ON supplier_payment_allocations(payment_id, status)""")
        conn.execute("""CREATE INDEX IF NOT EXISTS idx_supp_alloc_purchase
            ON supplier_payment_allocations(purchase_id, status)""")

        for code, name, atype in _DEFAULT_ACCOUNTS:
            conn.execute(
                """INSERT OR IGNORE INTO accounts
                   (account_code, account_name, account_type, is_active)
                   VALUES(?,?,?,1)""",
                (code, name, atype))

        # Normalise previously mis-seeded rows without deleting them.
        # ASSETS:Accounts Receivable must always be an Asset, never an
        # expense/income target.
        conn.execute("""UPDATE accounts SET account_type='Asset'
                        WHERE account_code=? AND COALESCE(account_type,'')<>'Asset'""",
                     (ACC_AR,))
        conn.execute("""UPDATE accounts SET is_active=1
                        WHERE account_code IN ('ASSETS:Cash','ASSETS:Bank')""")

        # daily_closings additive columns (legacy table preserved).
        for col, ddl in _DAILY_CLOSING_EXTRA_COLUMNS:
            try:
                conn.execute(f"ALTER TABLE daily_closings ADD COLUMN {col} {ddl}")
            except Exception:
                pass

        if own:
            conn.commit()
    finally:
        if own:
            conn.close()


def _account_id(conn, account_code):
    """Resolve an account id by code (never by numeric assumption)."""
    if not account_code:
        return None
    row = _one(conn, "SELECT id FROM accounts WHERE account_code=?", (account_code,))
    return int(row["id"]) if row else None


def _cash_bank_code(payment_mode):
    return ACC_BANK if (payment_mode or "") in ("UPI", "Bank", "Card") else ACC_CASH


def _expense_account_code(category):
    c = (category or "").strip().lower()
    if "rent" in c:
        return ACC_RENT
    if "electric" in c or "utility" in c or "utilities" in c or "power" in c:
        return ACC_ELECTRICITY
    if "salary" in c or "wage" in c or "staff" in c:
        return ACC_OPEX
    return ACC_OTHER_EXPENSE


def _income_account_code(source):
    s = (source or "").strip().lower()
    if any(k in s for k in ("owner", "capital", "investment", "introduced")):
        return ACC_CAPITAL
    if any(k in s for k in ("loan", "borrow", "borrowed", "debt")):
        return ACC_LOANS
    return ACC_OTHER_INCOME


def _post_journal(conn, journal_number, transaction_date, narration, lines,
                  reference_type="", reference_id=0, created_by="",
                  idempotent=True, reversal_of_id=None):
    """Insert a balanced, posted journal entry on the caller's transaction.

    Returns (entry_id, None) or (None, error). Amounts in ``lines`` are
    integer paise. Zero-value lines are ignored; at least two must remain.
    """
    _ensure_journal_tables(conn)
    existing = _one(conn,
                    "SELECT id, status FROM journal_entries WHERE journal_number=?",
                    (journal_number,))
    if existing:
        if idempotent:
            return int(existing["id"]), None
        return None, f"Journal number '{journal_number}' already exists."

    if not transaction_date:
        transaction_date = _now()
    normalised = []
    total_debit = 0
    total_credit = 0
    for line in lines or []:
        aid = line.get("account_id")
        if not aid:
            aid = _account_id(conn, line.get("account_code"))
        if not aid:
            return None, f"Unknown account for line: {line.get('account_code')!r}"
        acct = _one(conn, "SELECT is_active FROM accounts WHERE id=?", (aid,))
        if not acct:
            return None, f"Account ID {aid} does not exist."
        if int(acct.get("is_active") or 0) != 1:
            return None, f"Account ID {aid} is inactive."
        debit = int(line.get("debit_amount_paise", line.get("debit", 0)) or 0)
        credit = int(line.get("credit_amount_paise", line.get("credit", 0)) or 0)
        if debit < 0 or credit < 0:
            return None, "Journal amounts must be non-negative."
        if debit > 0 and credit > 0:
            return None, "A journal line cannot have both debit and credit."
        if debit == 0 and credit == 0:
            continue
        total_debit += debit
        total_credit += credit
        normalised.append({
            "account_id": aid,
            "debit": debit,
            "credit": credit,
            "party_type": line.get("party_type", "") or "",
            "party_id": int(line.get("party_id", 0) or 0),
            "description": (line.get("description", "") or "")[:200],
            "source_ref": (line.get("source_ref", "") or journal_number or "")[:120],
        })

    if len(normalised) < 2:
        return None, "A journal entry must have at least two non-zero lines."
    if total_debit != total_credit:
        return None, (f"Journal entry unbalanced: debit={total_debit} "
                      f"paise, credit={total_credit} paise.")

    now = _now()
    cur = conn.execute(
        """INSERT INTO journal_entries
           (journal_number, transaction_date, narration, reference_type,
            reference_id, status, created_by, created_at, posted_at,
            reversal_of_id, entry_time)
           VALUES(?,?,?,?,?,'Posted',?,?,?,?,?)""",
        (journal_number, transaction_date, narration or "", reference_type or "",
         int(reference_id or 0), created_by or "", now, now,
         reversal_of_id, now))
    entry_id = cur.lastrowid
    for ln in normalised:
        conn.execute(
            """INSERT INTO journal_lines
               (journal_entry_id, account_id, debit_amount, credit_amount,
                party_type, party_id, description, source_ref)
               VALUES(?,?,?,?,?,?,?,?)""",
            (entry_id, ln["account_id"], ln["debit"], ln["credit"],
             ln["party_type"], ln["party_id"], ln["description"],
             ln["source_ref"]))
    return entry_id, None


def _next_journal_number(conn, base, reference_type, reference_id):
    row = _one(conn,
               """SELECT COUNT(*) AS n FROM journal_entries
                  WHERE reference_type=? AND reference_id=?""",
               (reference_type, int(reference_id or 0)))
    n = int((row or {}).get("n", 0) or 0)
    return base if n == 0 else f"{base}-R{n + 1}"


def _reverse_journal(conn, journal_entry_id, reason, reversed_by):
    """Create a genuine reversal entry on the caller's transaction."""
    orig = _one(conn, "SELECT * FROM journal_entries WHERE id=?",
                (int(journal_entry_id or 0),))
    if not orig:
        return None, f"Journal entry {journal_entry_id} does not exist."
    if orig.get("reversal_of_id"):
        return None, "A reversal entry cannot itself be reversed."
    if (orig.get("status") or "") != "Posted":
        return None, "Only a Posted journal entry can be reversed."
    lines = _rows(conn,
                  """SELECT account_id, debit_amount, credit_amount,
                            party_type, party_id, description, source_ref
                     FROM journal_lines WHERE journal_entry_id=? ORDER BY id""",
                  (orig["id"],))
    if not lines:
        return None, "Original journal entry has no lines."
    rev_lines = [{
        "account_id": l["account_id"],
        "debit_amount_paise": int(l["credit_amount"] or 0),
        "credit_amount_paise": int(l["debit_amount"] or 0),
        "party_type": l.get("party_type", "") or "",
        "party_id": l.get("party_id", 0) or 0,
        "description": l.get("description", "") or "",
        "source_ref": l.get("source_ref", "") or "",
    } for l in lines]
    jn = f"REV-{orig['id']}"
    narr = f"{reason or 'Reversal'} (reversal of {orig['journal_number']})"
    rev_id, err = _post_journal(
        conn, jn, orig.get("transaction_date") or _now(), narr, rev_lines,
        reference_type="reversal", reference_id=orig["id"],
        created_by=reversed_by or "", idempotent=True,
        reversal_of_id=orig["id"])
    if err:
        return None, err
    conn.execute(
        "UPDATE journal_entries SET status='Reversed' WHERE id=? AND status='Posted'",
        (orig["id"],))
    return rev_id, None


def _void_journal(conn, reference_type, reference_id, reason, user=""):
    """Reverse every posted (non-reversal) journal for a voucher."""
    rows = _rows(conn,
                 """SELECT id FROM journal_entries
                    WHERE reference_type=? AND reference_id=?
                      AND status='Posted' AND reversal_of_id IS NULL
                    ORDER BY id""",
                 (reference_type, int(reference_id or 0)))
    for row in rows:
        reversal_id, error = _reverse_journal(conn, row["id"], reason, user)
        if error or not reversal_id:
            raise ValueError("Journal reversal failed.")
    return len(rows)


# ── transaction-specific posting helpers ────────────────────────────────

def _post_sale_journal(conn, bill_id, bill_no, total, payment_mode,
                       cash_amount, upi_amount, txn_date, created_by="",
                       party_id=0):
    total = float(total or 0)
    if total <= 0:
        return None
    _void_journal(conn, "sale", bill_id, "Sale re-posted", created_by)
    cash = float(cash_amount or 0)
    upi = float(upi_amount or 0)
    if cash <= 0 and upi <= 0:
        if payment_mode in ("UPI", "Bank", "Card"):
            upi = total
        elif payment_mode in ("Credit", "Payable", "Unpaid"):
            pass
        else:
            cash = total
    if cash + upi > total:
        over = cash + upi - total
        if cash >= over:
            cash -= over
        else:
            upi = max(0.0, upi - (over - cash))
            cash = 0.0
    remainder = max(0.0, total - cash - upi)
    desc = f"Sale {bill_no}".strip()
    lines = []
    if cash > 0:
        lines.append({"account_code": ACC_CASH,
                      "debit_amount_paise": _paise(cash),
                      "party_type": "customer", "party_id": party_id,
                      "description": desc})
    if upi > 0:
        lines.append({"account_code": ACC_BANK,
                      "debit_amount_paise": _paise(upi),
                      "party_type": "customer", "party_id": party_id,
                      "description": desc})
    if remainder > 0:
        lines.append({"account_code": ACC_AR,
                      "debit_amount_paise": _paise(remainder),
                      "party_type": "customer", "party_id": party_id,
                      "description": desc})
    lines.append({"account_code": ACC_SALES,
                  "credit_amount_paise": _paise(total),
                  "party_type": "customer", "party_id": party_id,
                  "description": desc})
    jn = _next_journal_number(conn, f"SALE-{bill_id}", "sale", bill_id)
    return _post_journal(
        conn, jn, txn_date, f"Sale {bill_no} ({payment_mode})", lines,
        reference_type="sale", reference_id=bill_id,
        created_by=created_by, idempotent=True)


def _post_purchase_journal(conn, purchase_id, supplier_id, total,
                           payment_mode, invoice_ref, txn_date, created_by=""):
    total = float(total or 0)
    if total <= 0:
        return None
    _void_journal(conn, "purchase", purchase_id, "Purchase re-posted", created_by)
    ref = invoice_ref or f"PUR-{purchase_id}"
    credit_code = ACC_AP if payment_mode in ("Credit", "Payable", "Unpaid") \
        else _cash_bank_code(payment_mode)
    lines = [
        {"account_code": ACC_INVENTORY, "debit_amount_paise": _paise(total),
         "party_type": "supplier", "party_id": supplier_id,
         "description": f"Purchase {ref}"},
        {"account_code": credit_code, "credit_amount_paise": _paise(total),
         "party_type": "supplier", "party_id": supplier_id,
         "description": f"Purchase {ref}"},
    ]
    jn = _next_journal_number(conn, f"PUR-{purchase_id}", "purchase", purchase_id)
    return _post_journal(
        conn, jn, txn_date, f"Purchase {ref} ({payment_mode})", lines,
        reference_type="purchase", reference_id=purchase_id,
        created_by=created_by, idempotent=True)


def _post_receipt_journal(conn, receipt_id, customer_id, amount,
                          payment_mode, txn_date, created_by="", ref=""):
    amount = float(amount or 0)
    if amount <= 0:
        return None
    lines = [
        {"account_code": _cash_bank_code(payment_mode),
         "debit_amount_paise": _paise(amount),
         "party_type": "customer", "party_id": customer_id,
         "description": f"Receipt {ref}".strip()},
        {"account_code": ACC_AR, "credit_amount_paise": _paise(amount),
         "party_type": "customer", "party_id": customer_id,
         "description": f"Receipt {ref}".strip()},
    ]
    return _post_journal(
        conn, f"RCPT-{receipt_id}", txn_date,
        f"Customer receipt {ref}".strip(), lines,
        reference_type="payment_in", reference_id=receipt_id,
        created_by=created_by, idempotent=True)


def _post_supplier_payment_journal(conn, payment_id, supplier_id, amount,
                                   payment_mode, txn_date, created_by="",
                                   ref=""):
    amount = float(amount or 0)
    if amount <= 0:
        return None
    lines = [
        {"account_code": ACC_AP, "debit_amount_paise": _paise(amount),
         "party_type": "supplier", "party_id": supplier_id,
         "description": f"Payment {ref}".strip()},
        {"account_code": _cash_bank_code(payment_mode),
         "credit_amount_paise": _paise(amount),
         "party_type": "supplier", "party_id": supplier_id,
         "description": f"Payment {ref}".strip()},
    ]
    return _post_journal(
        conn, f"PAY-{payment_id}", txn_date,
        f"Supplier payment {ref}".strip(), lines,
        reference_type="payment_out", reference_id=payment_id,
        created_by=created_by, idempotent=True)


def _post_expense_journal(conn, expense_id, category, description, amount,
                          payment_mode, txn_date, created_by=""):
    amount = float(amount or 0)
    if amount <= 0:
        return None
    _void_journal(conn, "expense", expense_id, "Expense re-posted", created_by)
    desc = f"{category}: {description}"[:180]
    lines = [
        {"account_code": _expense_account_code(category),
         "debit_amount_paise": _paise(amount), "description": desc},
        {"account_code": _cash_bank_code(payment_mode),
         "credit_amount_paise": _paise(amount), "description": desc},
    ]
    jn = _next_journal_number(conn, f"EXP-{expense_id}", "expense", expense_id)
    return _post_journal(
        conn, jn, txn_date, f"Expense ({payment_mode}) - {desc}", lines,
        reference_type="expense", reference_id=expense_id,
        created_by=created_by, idempotent=True)


def _post_income_journal(conn, income_id, amount, payment_mode, source,
                         txn_date, created_by=""):
    amount = float(amount or 0)
    if amount <= 0:
        return None
    desc = f"{source or 'Other income'}"[:180]
    lines = [
        {"account_code": _cash_bank_code(payment_mode),
         "debit_amount_paise": _paise(amount), "description": desc},
        {"account_code": _income_account_code(source),
         "credit_amount_paise": _paise(amount), "description": desc},
    ]
    return _post_journal(
        conn, f"INC-{income_id}", txn_date,
        f"Other income ({payment_mode}) - {desc}", lines,
        reference_type="extra_income", reference_id=income_id,
        created_by=created_by, idempotent=True)


def _post_sale_return_journal(conn, return_bill_id, party_id, amount,
                              txn_date, created_by="", ref="",
                              payment_mode=""):
    amount = float(amount or 0)
    if amount <= 0:
        return None
    desc = f"Sale return {ref}".strip()
    # For cash/bank payments, credit Cash/Bank instead of AR
    credit_account = _cash_bank_code(payment_mode) if payment_mode and payment_mode != "Credit" else ACC_AR
    lines = [
        {"account_code": ACC_SALES, "debit_amount_paise": _paise(amount),
         "party_type": "customer", "party_id": party_id, "description": desc},
        {"account_code": credit_account, "credit_amount_paise": _paise(amount),
         "party_type": "customer", "party_id": party_id, "description": desc},
    ]
    return _post_journal(
        conn, f"SRET-{return_bill_id}", txn_date, desc, lines,
        reference_type="sale_return", reference_id=return_bill_id,
        created_by=created_by, idempotent=True)


def _post_purchase_return_journal(conn, neg_purchase_id, supplier_id, amount,
                                  txn_date, created_by="", ref=""):
    amount = float(amount or 0)
    if amount <= 0:
        return None
    desc = f"Purchase return {ref}".strip()
    lines = [
        {"account_code": ACC_AP, "debit_amount_paise": _paise(amount),
         "party_type": "supplier", "party_id": supplier_id, "description": desc},
        {"account_code": ACC_INVENTORY, "credit_amount_paise": _paise(amount),
         "party_type": "supplier", "party_id": supplier_id, "description": desc},
    ]
    return _post_journal(
        conn, f"PRET-{neg_purchase_id}", txn_date, desc, lines,
        reference_type="purchase_return", reference_id=neg_purchase_id,
        created_by=created_by, idempotent=True)


def _post_bill_ledger(conn, bill_id, customer_name, total, payment_mode,
                      cash_amount, upi_amount, bill_no, txn_date, created_by=""):
    """(Re)post a bill's legs: receivable debit + collected-payment credits.

    Deletes any existing legs for the bill first, so edits re-post cleanly.
    A bill recorded without split amounts is treated as fully collected via
    its payment mode. Called inside the bill's own transaction.
    """
    _clear_voucher_ledger(conn, "sale", bill_id)
    party_id = _resolve_customer_id(conn, customer_name)
    _post_party_txn(conn, "customer", party_id, "sale", bill_id,
                    debit=total, payment_mode=payment_mode,
                    txn_date=txn_date, created_by=created_by, ref=bill_no)
    cash_amount = float(cash_amount or 0)
    upi_amount = float(upi_amount or 0)
    if cash_amount > 0:
        _post_party_txn(conn, "customer", party_id, "sale", bill_id,
                        credit=cash_amount, payment_mode=payment_mode,
                        account="cash", txn_date=txn_date,
                        created_by=created_by, ref=bill_no)
    if upi_amount > 0:
        _post_party_txn(conn, "customer", party_id, "sale", bill_id,
                        credit=upi_amount, payment_mode=payment_mode,
                        account="bank", txn_date=txn_date,
                        created_by=created_by, ref=bill_no)
    if cash_amount <= 0 and upi_amount <= 0 and float(total or 0) > 0:
        _post_party_txn(conn, "customer", party_id, "sale", bill_id,
                        credit=float(total), payment_mode=payment_mode,
                        account=_account_for_mode(payment_mode),
                        txn_date=txn_date, created_by=created_by, ref=bill_no)
    # Double-entry journal: Dr Cash/Bank/Receivable, Cr Sales Revenue.
    _post_sale_journal(conn, bill_id, bill_no, total, payment_mode,
                       cash_amount, upi_amount, txn_date,
                       created_by=created_by, party_id=party_id)


def _post_purchase_ledger(conn, purchase_id, supplier_id, total, payment_mode,
                          invoice_ref, txn_date, created_by=""):
    """Post a purchase's legs: payable credit + paid-out debit (same txn)."""
    _clear_voucher_ledger(conn, "purchase", purchase_id)
    ref = invoice_ref or f"PUR-{purchase_id}"
    _post_party_txn(conn, "supplier", supplier_id, "purchase", purchase_id,
                    credit=float(total or 0), payment_mode=payment_mode,
                    txn_date=txn_date, created_by=created_by, ref=ref)
    if float(total or 0) > 0:
        _post_party_txn(conn, "supplier", supplier_id, "purchase",
                        purchase_id, debit=float(total),
                        payment_mode=payment_mode,
                        account=_account_for_mode(payment_mode),
                        txn_date=txn_date, created_by=created_by, ref=ref)
    # Double-entry journal: Dr Inventory, Cr Cash/Bank or Accounts Payable.
    _post_purchase_journal(conn, purchase_id, supplier_id, total,
                           payment_mode, invoice_ref, txn_date,
                           created_by=created_by)


def get_customer_balance(customer_id):
    """Outstanding receivable for a customer (ledger debits minus credits)."""
    return max(0.0, _ledger_net("customer", int(customer_id or 0)))


def get_supplier_balance(supplier_id):
    """Outstanding payable for a supplier (ledger credits minus debits)."""
    return max(0.0, -_ledger_net("supplier", int(supplier_id or 0)))


def get_party_ledger(party_type, party_id, limit=200):
    """Ledger legs for a party, newest first (for statements/ageing)."""
    try:
        _ensure_financial_tables()
        conn = get_connection()
        rows = _rows(conn, """SELECT * FROM party_transactions
            WHERE party_type=? AND party_id=? ORDER BY id DESC LIMIT ?""",
            (party_type, party_id, int(limit or 200)))
        conn.close()
        return rows
    except Exception as e:
        logging.error(f"get_party_ledger: {e}")
        return []


# ── PAYMENT-IN / PAYMENT-OUT (v3.3) ─────────────────────────────────────────
# Receipts reduce customer dues; supplier payments reduce payables. Each call
# is atomic: header row + exactly one ledger leg, or nothing at all.

def _allocation_items(allocations):
    """Yield (document_id, amount_paise) from a caller-supplied list.

    Accepts dicts ({bill_id|purchase_id, amount|amount_paise}) or
    (document_id, amount) tuples. Validation/insertion stays centralised.
    """
    for item in allocations or []:
        if isinstance(item, dict):
            doc_id = int(item.get("bill_id") or item.get("purchase_id") or 0)
            if "amount_paise" in item and item.get("amount_paise") is not None:
                paise = int(item.get("amount_paise") or 0)
            else:
                paise = _paise(item.get("amount"))
            yield doc_id, paise
        else:
            yield int(item[0] or 0), _paise(item[1])


def record_customer_receipt(customer_id, amount, payment_mode="Cash",
                            ref="", remarks="", created_by="", date_str=None,
                            allocations=None):
    """Record money received from a customer against their dues.

    Optional ``allocations`` links part/all of the receipt to bills in the
    same transaction. Any invalid allocation rolls the whole receipt back.
    """
    try:
        amount = float(amount or 0)
    except (TypeError, ValueError, OverflowError):
        return None, "Invalid amount."
    if not isfinite(amount):
        return None, "Invalid amount."
    if amount <= 0:
        return None, "Amount must be greater than zero."
    if payment_mode not in ("Cash", "UPI", "Bank", "Card"):
        return None, f"Invalid payment mode: {payment_mode}."
    if date_str and _refuses_locked_date(date_str):
        return None, f"Date {str(date_str)[:10]} falls in a locked closing period."
    conn = get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        check_legacy_transaction(conn)
        lock_error = _locked_day_error(conn, date_str or _now())
        if lock_error:
            conn.rollback(); conn.close()
            return None, lock_error
        cust = _one(conn, "SELECT id FROM customers WHERE id=?",
                    (int(customer_id or 0),))
        if not cust:
            conn.rollback(); conn.close()
            return None, "Customer not found."
        now = date_str or _now()
        account = _account_for_mode(payment_mode)
        cur = conn.execute(
            """INSERT INTO customer_receipts
               (customer_id,amount,payment_mode,account,receipt_date,ref,
                remarks,created_by,created_at)
               VALUES(?,?,?,?,?,?,?,?,?)""",
            (cust["id"], amount, payment_mode, account, now, ref or "",
             remarks or "", created_by or "", _now()))
        rid = cur.lastrowid
        _ensure_party_ledger_table(conn)
        _post_party_txn(conn, "customer", cust["id"], "payment_in", rid,
                        credit=amount, payment_mode=payment_mode,
                        account=account, txn_date=now,
                        created_by=created_by, ref=ref or f"RCPT-{rid}")
        _post_receipt_journal(conn, rid, cust["id"], amount, payment_mode,
                              now, created_by=created_by,
                              ref=ref or f"RCPT-{rid}")
        for bill_id, alloc_paise in _allocation_items(allocations):
            _aid, aerr = _insert_customer_allocation_on(
                conn, rid, bill_id, alloc_paise, created_by=created_by,
                when=now)
            if aerr:
                conn.rollback(); conn.close()
                return None, aerr
        conn.commit(); conn.close()
        logging.info(f"Receipt #{rid}: customer {cust['id']} ₹{amount:.2f} via {payment_mode}")
        if created_by:
            _audit(created_by, "receipt_create", "receipt", rid,
                         f"customer #{cust['id']} ₹{amount:.2f} {payment_mode}")
        return rid, None
    except Exception as e:
        try: conn.rollback()
        except Exception: pass
        conn.close()
        logging.error(f"record_customer_receipt: {e}", exc_info=True)
        return None, str(e)


def record_supplier_payment(supplier_id, amount, payment_mode="Cash",
                            ref="", remarks="", created_by="", date_str=None,
                            allocations=None):
    """Record money paid to a supplier against their payable.

    Optional ``allocations`` links part/all of the payment to purchases in
    the same transaction. Any invalid allocation rolls everything back.
    """
    try:
        amount = float(amount or 0)
    except (TypeError, ValueError, OverflowError):
        return None, "Invalid amount."
    if not isfinite(amount):
        return None, "Invalid amount."
    if amount <= 0:
        return None, "Amount must be greater than zero."
    if payment_mode not in ("Cash", "UPI", "Bank", "Card"):
        return None, f"Invalid payment mode: {payment_mode}."
    if date_str and _refuses_locked_date(date_str):
        return None, f"Date {str(date_str)[:10]} falls in a locked closing period."
    conn = get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        check_legacy_transaction(conn)
        lock_error = _locked_day_error(conn, date_str or _now())
        if lock_error:
            conn.rollback(); conn.close()
            return None, lock_error
        supp = _one(conn, "SELECT id FROM suppliers WHERE id=?",
                    (int(supplier_id or 0),))
        if not supp:
            conn.rollback(); conn.close()
            return None, "Supplier not found."
        now = date_str or _now()
        account = _account_for_mode(payment_mode)
        cur = conn.execute(
            """INSERT INTO supplier_payments
               (supplier_id,amount,payment_mode,account,payment_date,ref,
                remarks,created_by,created_at)
               VALUES(?,?,?,?,?,?,?,?,?)""",
            (supp["id"], amount, payment_mode, account, now, ref or "",
             remarks or "", created_by or "", _now()))
        pid = cur.lastrowid
        _ensure_party_ledger_table(conn)
        _post_party_txn(conn, "supplier", supp["id"], "payment_out", pid,
                        debit=amount, payment_mode=payment_mode,
                        account=account, txn_date=now,
                        created_by=created_by, ref=ref or f"PAY-{pid}")
        _post_supplier_payment_journal(conn, pid, supp["id"], amount,
                                       payment_mode, now,
                                       created_by=created_by,
                                       ref=ref or f"PAY-{pid}")
        for purchase_id, alloc_paise in _allocation_items(allocations):
            _aid, aerr = _insert_supplier_allocation_on(
                conn, pid, purchase_id, alloc_paise, created_by=created_by,
                when=now)
            if aerr:
                conn.rollback(); conn.close()
                return None, aerr
        conn.commit(); conn.close()
        logging.info(f"Supplier payment #{pid}: supplier {supp['id']} ₹{amount:.2f} via {payment_mode}")
        if created_by:
            _audit(created_by, "supplier_payment_create", "supplier_payment", pid,
                         f"supplier #{supp['id']} ₹{amount:.2f} {payment_mode}")
        return pid, None
    except Exception as e:
        try: conn.rollback()
        except Exception: pass
        conn.close()
        logging.error(f"record_supplier_payment: {e}", exc_info=True)
        return None, str(e)


# ── BILL-WISE ALLOCATIONS (P2 Task 11) ──────────────────────────────────
# Existing receipts/payments remain party-level vouchers. These helpers add
# an optional, reversible link from a voucher to a source document without
# changing the posted header, party ledger leg or journal entry.

def _bill_paid_at_sale_paise(bill):
    """Cash/UPI collected at sale time, matching _post_sale_journal.

    A bill with no split amount is treated exactly like the journal treats
    it: fully paid for Cash/UPI/Bank/Card, unpaid for Credit/Payable/Unpaid.
    Split amounts are capped at the bill total (over-tender is change).
    """
    total = _paise((bill or {}).get("total_amount"))
    cash = _paise((bill or {}).get("cash_amount"))
    upi = _paise((bill or {}).get("upi_amount"))
    mode = (bill or {}).get("payment_mode") or "Cash"
    if cash <= 0 and upi <= 0:
        return 0 if mode in ("Credit", "Payable", "Unpaid") else total
    return min(total, cash + upi)


def _purchase_paid_at_purchase_paise(purchase):
    """Amount settled immediately with the supplier (journal-consistent)."""
    total = _paise((purchase or {}).get("total_amount"))
    mode = (purchase or {}).get("payment_mode") or "Cash"
    return 0 if mode in ("Credit", "Payable", "Unpaid") else total


def _customer_bill_returns_paise(conn, bill_id, as_of=None):
    sql = """SELECT COALESCE(SUM(total_amount),0) AS t FROM bills
             WHERE original_bill_id=? AND COALESCE(deleted,0)=0"""
    params = [int(bill_id or 0)]
    if as_of:
        sql += " AND substr(bill_date,1,10)<=?"
        params.append(str(as_of)[:10])
    row = _one(conn, sql, tuple(params))
    # Return bills carry negative totals; report the positive reduction.
    return -_paise((row or {}).get("t"))


def _customer_bill_allocated_paise(conn, bill_id, as_of=None):
    sql = """SELECT COALESCE(SUM(amount_paise),0) AS p
             FROM customer_receipt_allocations
             WHERE bill_id=?"""
    params = [int(bill_id or 0)]
    if as_of:
        sql += """ AND substr(allocated_at,1,10)<=?
                   AND (status='Active' OR (status='Reversed' AND substr(reversed_at,1,10)>?))"""
        params.extend([str(as_of)[:10]] * 2)
    else:
        sql += " AND status='Active'"
    row = _one(conn, sql, tuple(params))
    return int((row or {}).get("p") or 0)


def _supplier_purchase_returns_paise(conn, purchase_id, as_of=None):
    sql = """SELECT COALESCE(SUM(refund_amount),0) AS t
             FROM purchase_returns WHERE purchase_id=?"""
    params = [int(purchase_id or 0)]
    if as_of:
        sql += " AND substr(return_date,1,10)<=?"
        params.append(str(as_of)[:10])
    row = _one(conn, sql, tuple(params))
    return _paise((row or {}).get("t"))


def _supplier_purchase_allocated_paise(conn, purchase_id, as_of=None):
    sql = """SELECT COALESCE(SUM(amount_paise),0) AS p
             FROM supplier_payment_allocations
             WHERE purchase_id=?"""
    params = [int(purchase_id or 0)]
    if as_of:
        sql += """ AND substr(allocated_at,1,10)<=?
                   AND (status='Active' OR (status='Reversed' AND substr(reversed_at,1,10)>?))"""
        params.extend([str(as_of)[:10]] * 2)
    else:
        sql += " AND status='Active'"
    row = _one(conn, sql, tuple(params))
    return int((row or {}).get("p") or 0)


def _reduce_allocation_on(conn, kind, allocation_id, remaining, when, actor, reason):
    """Preserve the original allocation and record any active remainder."""
    table, columns = {
        "customer": ("customer_receipt_allocations", "receipt_id,bill_id"),
        "supplier": ("supplier_payment_allocations", "payment_id,purchase_id"),
    }[kind]
    changed = conn.execute(
        f"""UPDATE {table} SET status='Reversed',reversed_at=?,reversed_by=?,
            reversal_reason=? WHERE id=? AND status='Active'""",
        (when, actor or "", reason or "", allocation_id))
    if changed.rowcount != 1:
        raise ValueError("Allocation changed. Refresh before retrying.")
    if remaining > 0:
        conn.execute(
            f"""INSERT INTO {table} ({columns},amount_paise,status,allocated_at,
                allocated_by,reversed_at,reversed_by,reversal_reason)
                SELECT {columns},?,'Active',?,?,'','','' FROM {table} WHERE id=?""",
            (remaining, when, actor or "", allocation_id))


def _customer_bill_outstanding_paise(conn, bill, as_of=None):
    total = _paise((bill or {}).get("total_amount"))
    return (total - _bill_paid_at_sale_paise(bill)
            - _customer_bill_returns_paise(conn, bill.get("bill_id"), as_of)
            - _customer_bill_allocated_paise(conn, bill.get("bill_id"), as_of))


def _supplier_purchase_outstanding_paise(conn, purchase, as_of=None):
    total = _paise((purchase or {}).get("total_amount"))
    return (total - _purchase_paid_at_purchase_paise(purchase)
            - _supplier_purchase_returns_paise(conn, purchase.get("id"), as_of)
            - _supplier_purchase_allocated_paise(conn, purchase.get("id"), as_of))


def _insert_customer_allocation_on(conn, receipt_id, bill_id, amount_paise,
                                   created_by="", when=None):
    """Validate + insert one allocation on an open transaction.

    Returns (allocation_id, None) or (None, error). Never mutates the
    receipt, bill, party ledger or journal.
    """
    amount_paise = int(amount_paise or 0)
    if amount_paise <= 0:
        return None, "Allocation amount must be greater than zero."
    receipt = _one(conn, "SELECT * FROM customer_receipts WHERE id=?",
                   (int(receipt_id or 0),))
    if not receipt:
        return None, "Receipt not found."
    bill = _one(conn, "SELECT * FROM bills WHERE bill_id=?",
                (int(bill_id or 0),))
    if not bill:
        return None, "Bill not found."
    if int(bill.get("deleted") or 0) or \
            (bill.get("bill_status") or "") == "Cancelled":
        return None, "Cannot allocate to a cancelled/deleted bill."
    if bill.get("original_bill_id"):
        return None, "Cannot allocate to a return bill."
    bill_customer = _resolve_customer_id(conn, bill.get("customer_name"))
    if bill_customer != int(receipt.get("customer_id") or 0):
        return None, "Bill does not belong to the receipt's customer."

    dup = _one(conn, """SELECT id FROM customer_receipt_allocations
                        WHERE receipt_id=? AND bill_id=? AND amount_paise=?
                          AND status='Active'""",
               (int(receipt_id), int(bill_id), amount_paise))
    if dup:
        return None, "Duplicate active allocation for this receipt and bill."

    receipt_used_row = _one(conn, """SELECT COALESCE(SUM(amount_paise),0) AS p
                                     FROM customer_receipt_allocations
                                     WHERE receipt_id=? AND status='Active'""",
                            (int(receipt_id),))
    receipt_avail = _paise(receipt.get("amount")) - int(
        (receipt_used_row or {}).get("p") or 0)
    receipt_avail = max(0, receipt_avail)
    if amount_paise > receipt_avail:
        return None, ("Allocation exceeds the unallocated receipt amount "
                      f"(Rs {_paise_to_amount(receipt_avail):.2f} available).")

    bill_avail = _customer_bill_outstanding_paise(conn, bill)
    if amount_paise > bill_avail:
        return None, ("Allocation exceeds the bill's outstanding amount "
                      f"(Rs {_paise_to_amount(max(0, bill_avail)):.2f} available).")

    now = when or _now()
    cur = conn.execute(
        """INSERT INTO customer_receipt_allocations
           (receipt_id,bill_id,amount_paise,status,allocated_at,
            allocated_by,reversed_at,reversed_by,reversal_reason)
           VALUES(?,?,?,'Active',?,?,'','','')""",
        (int(receipt_id), int(bill_id), amount_paise, now, created_by or ""))
    return cur.lastrowid, None


def allocate_customer_receipt(receipt_id, bill_id, amount,
                              created_by="", date_str=None):
    """Atomically allocate a customer receipt to one bill.

    Rejects over-allocation (receipt or bill), duplicate active rows,
    cross-customer bills, cancelled bills and return bills. Returns
    (allocation_id, None) or (None, error).
    """
    try:
        amount_paise = _paise(amount)
    except (TypeError, ValueError):
        return None, "Invalid amount."
    if amount_paise <= 0:
        return None, "Allocation amount must be greater than zero."
    if date_str and _refuses_locked_date(date_str):
        return None, f"Date {str(date_str)[:10]} falls in a locked closing period."
    conn = get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        check_legacy_transaction(conn)
        lock_error = _locked_day_error(conn, date_str or _now())
        if lock_error:
            conn.rollback(); conn.close()
            return None, lock_error
        _ensure_journal_tables(conn)
        aid, err = _insert_customer_allocation_on(
            conn, receipt_id, bill_id, amount_paise,
            created_by=created_by, when=date_str or _now())
        if err:
            conn.rollback(); conn.close()
            return None, err
        conn.commit(); conn.close()
        return aid, None
    except Exception as e:
        try: conn.rollback()
        except Exception: pass
        conn.close()
        logging.error(f"allocate_customer_receipt: {e}", exc_info=True)
        return None, str(e)


def reverse_customer_allocation(allocation_id, reason="", reversed_by=""):
    """Reverse an active allocation without deleting it or touching money."""
    conn = get_connection()
    try:
        conn.execute("BEGIN")
        _ensure_journal_tables(conn)
        row = _one(conn, """SELECT id,status FROM customer_receipt_allocations
                            WHERE id=?""", (int(allocation_id or 0),))
        if not row:
            conn.rollback(); conn.close()
            return False, "Allocation not found."
        if (row.get("status") or "") != "Active":
            conn.rollback(); conn.close()
            return False, "Only an Active allocation can be reversed."
        conn.execute(
            """UPDATE customer_receipt_allocations
               SET status='Reversed', reversed_at=?, reversed_by=?,
                   reversal_reason=?
               WHERE id=? AND status='Active'""",
            (_now(), reversed_by or "", reason or "", int(allocation_id)))
        conn.commit(); conn.close()
        return True, None
    except Exception as e:
        try: conn.rollback()
        except Exception: pass
        conn.close()
        logging.error(f"reverse_customer_allocation: {e}", exc_info=True)
        return False, str(e)


def get_customer_allocations(receipt_id=None, bill_id=None, customer_id=None,
                             status=None):
    """List allocation rows (newest first) with receipt/bill references."""
    try:
        _ensure_journal_tables()
        sql = """SELECT a.*, r.ref AS receipt_ref, r.receipt_date,
                        r.customer_id, b.bill_no, b.customer_name
                 FROM customer_receipt_allocations a
                 JOIN customer_receipts r ON r.id=a.receipt_id
                 JOIN bills b ON b.bill_id=a.bill_id WHERE 1=1"""
        params = []
        if receipt_id is not None:
            sql += " AND a.receipt_id=?"; params.append(int(receipt_id))
        if bill_id is not None:
            sql += " AND a.bill_id=?"; params.append(int(bill_id))
        if customer_id is not None:
            sql += " AND r.customer_id=?"; params.append(int(customer_id))
        if status:
            sql += " AND a.status=?"; params.append(status)
        sql += " ORDER BY a.id DESC"
        conn = get_connection()
        rows = _rows(conn, sql, tuple(params))
        conn.close()
        for r in rows:
            r["amount"] = _paise_to_amount(r.get("amount_paise"))
        return rows
    except Exception as e:
        logging.error(f"get_customer_allocations: {e}")
        return []


def _insert_supplier_allocation_on(conn, payment_id, purchase_id, amount_paise,
                                   created_by="", when=None):
    amount_paise = int(amount_paise or 0)
    if amount_paise <= 0:
        return None, "Allocation amount must be greater than zero."
    payment = _one(conn, "SELECT * FROM supplier_payments WHERE id=?",
                   (int(payment_id or 0),))
    if not payment:
        return None, "Payment not found."
    purchase = _one(conn, "SELECT * FROM purchases WHERE id=?",
                    (int(purchase_id or 0),))
    if not purchase:
        return None, "Purchase not found."
    if int(purchase.get("quantity") or 0) < 0:
        return None, "Cannot allocate to a purchase-return row."
    if int(purchase.get("total_amount") or 0) <= 0:
        return None, "Cannot allocate to a zero/negative purchase."
    if int(purchase.get("supplier_id") or 0) != int(payment.get("supplier_id") or 0):
        return None, "Purchase does not belong to the payment's supplier."

    dup = _one(conn, """SELECT id FROM supplier_payment_allocations
                        WHERE payment_id=? AND purchase_id=? AND amount_paise=?
                          AND status='Active'""",
               (int(payment_id), int(purchase_id), amount_paise))
    if dup:
        return None, "Duplicate active allocation for this payment and purchase."

    used = _one(conn, """SELECT COALESCE(SUM(amount_paise),0) AS p
                         FROM supplier_payment_allocations
                         WHERE payment_id=? AND status='Active'""",
                (int(payment_id),))
    payment_avail = _paise(payment.get("amount")) - int(
        (used or {}).get("p") or 0)
    payment_avail = max(0, payment_avail)
    if amount_paise > payment_avail:
        return None, ("Allocation exceeds the unallocated payment amount "
                      f"(Rs {_paise_to_amount(payment_avail):.2f} available).")

    purchase_avail = _supplier_purchase_outstanding_paise(conn, purchase)
    if amount_paise > purchase_avail:
        return None, ("Allocation exceeds the purchase's outstanding amount "
                      f"(Rs {_paise_to_amount(max(0, purchase_avail)):.2f} available).")

    now = when or _now()
    cur = conn.execute(
        """INSERT INTO supplier_payment_allocations
           (payment_id,purchase_id,amount_paise,status,allocated_at,
            allocated_by,reversed_at,reversed_by,reversal_reason)
           VALUES(?,?,?,'Active',?,?,'','','')""",
        (int(payment_id), int(purchase_id), amount_paise, now, created_by or ""))
    return cur.lastrowid, None


def allocate_supplier_payment(payment_id, purchase_id, amount,
                              created_by="", date_str=None):
    """Atomically allocate a supplier payment to one purchase."""
    try:
        amount_paise = _paise(amount)
    except (TypeError, ValueError):
        return None, "Invalid amount."
    if amount_paise <= 0:
        return None, "Allocation amount must be greater than zero."
    if date_str and _refuses_locked_date(date_str):
        return None, f"Date {str(date_str)[:10]} falls in a locked closing period."
    conn = get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        check_legacy_transaction(conn)
        lock_error = _locked_day_error(conn, date_str or _now())
        if lock_error:
            conn.rollback(); conn.close()
            return None, lock_error
        _ensure_journal_tables(conn)
        aid, err = _insert_supplier_allocation_on(
            conn, payment_id, purchase_id, amount_paise,
            created_by=created_by, when=date_str or _now())
        if err:
            conn.rollback(); conn.close()
            return None, err
        conn.commit(); conn.close()
        return aid, None
    except Exception as e:
        try: conn.rollback()
        except Exception: pass
        conn.close()
        logging.error(f"allocate_supplier_payment: {e}", exc_info=True)
        return None, str(e)


def reverse_supplier_allocation(allocation_id, reason="", reversed_by=""):
    """Reverse an active supplier allocation, preserving the row."""
    conn = get_connection()
    try:
        conn.execute("BEGIN")
        _ensure_journal_tables(conn)
        row = _one(conn, """SELECT id,status FROM supplier_payment_allocations
                            WHERE id=?""", (int(allocation_id or 0),))
        if not row:
            conn.rollback(); conn.close()
            return False, "Allocation not found."
        if (row.get("status") or "") != "Active":
            conn.rollback(); conn.close()
            return False, "Only an Active allocation can be reversed."
        conn.execute(
            """UPDATE supplier_payment_allocations
               SET status='Reversed', reversed_at=?, reversed_by=?,
                   reversal_reason=?
               WHERE id=? AND status='Active'""",
            (_now(), reversed_by or "", reason or "", int(allocation_id)))
        conn.commit(); conn.close()
        return True, None
    except Exception as e:
        try: conn.rollback()
        except Exception: pass
        conn.close()
        logging.error(f"reverse_supplier_allocation: {e}", exc_info=True)
        return False, str(e)


def get_supplier_allocations(payment_id=None, purchase_id=None,
                             supplier_id=None, status=None):
    try:
        _ensure_journal_tables()
        sql = """SELECT a.*, p.ref AS payment_ref, p.payment_date,
                        p.supplier_id, pu.invoice_ref, pu.supplier_name
                 FROM supplier_payment_allocations a
                 JOIN supplier_payments p ON p.id=a.payment_id
                 JOIN purchases pu ON pu.id=a.purchase_id WHERE 1=1"""
        params = []
        if payment_id is not None:
            sql += " AND a.payment_id=?"; params.append(int(payment_id))
        if purchase_id is not None:
            sql += " AND a.purchase_id=?"; params.append(int(purchase_id))
        if supplier_id is not None:
            sql += " AND p.supplier_id=?"; params.append(int(supplier_id))
        if status:
            sql += " AND a.status=?"; params.append(status)
        sql += " ORDER BY a.id DESC"
        conn = get_connection()
        rows = _rows(conn, sql, tuple(params))
        conn.close()
        for r in rows:
            r["amount"] = _paise_to_amount(r.get("amount_paise"))
        return rows
    except Exception as e:
        logging.error(f"get_supplier_allocations: {e}")
        return []


def _posted_party_net_paise(conn, party_type, party_id):
    """Signed posted AR/AP net used by the desktop dues display."""
    if party_type not in ("customer", "supplier"):
        raise ValueError("Invalid party type.")
    code = ACC_AR if party_type == "customer" else ACC_AP
    account = conn.execute("SELECT id FROM accounts WHERE account_code=?", (code,)).fetchone()
    if account is None:
        raise ValueError("Required journal account is missing.")
    direction = ("jl.debit_amount-jl.credit_amount" if party_type == "customer"
                 else "jl.credit_amount-jl.debit_amount")
    row = conn.execute(f"""
        SELECT COALESCE(SUM({direction}),0)
        FROM journal_lines jl JOIN journal_entries je ON je.id=jl.journal_entry_id
        WHERE jl.party_type=? AND jl.party_id=? AND jl.account_id=? AND je.status='Posted'
    """, (party_type, int(party_id or 0), account["id"])).fetchone()
    net = row[0] or 0
    if not isinstance(net, int):
        raise ValueError("Journal amounts must be integer paise.")
    return net


def get_customer_dues(customer_id):
    """Canonical customer outstanding from posted journal lines.
    
    Returns the net outstanding amount in rupees based on posted journal entries.
    The opening balance from customers table is read for reference but the
    canonical journal-based calculation is authoritative.
    
    Uses integer paise throughout; never returns negative.
    """
    try:
        conn = get_connection()
        
        # Canonical calculation from posted journal lines
        # Only AR account lines count toward customer outstanding
        net_paise = _posted_party_net_paise(conn, "customer", customer_id)
        net_rupees = net_paise / 100.0  # Convert paise to rupees
        
        # Read opening balance from customers table for reference/information
        # (not used in canonical calculation; preserved for history)
        try:
            cust = _one(conn, "SELECT due_amount FROM customers WHERE id=?",
                        (int(customer_id or 0),))
            opening = float(cust.get("due_amount") or 0) if cust else 0.0
        except Exception:
            opening = 0.0
        conn.close()
        
        # Canonical calculation is authoritative; opening balance is informational
        result = net_rupees
        
        # Never return negative; if result is negative due to accounting
        # semantics (e.g. overpayments), return 0
        return max(0.0, result)
        
    except Exception as e:
        logging.error(f"get_customer_dues: {e}")
        return 0.0


def get_supplier_dues(supplier_id):
    """Canonical supplier payable from posted journal lines.
    
    Returns the net payable amount in rupees based on posted journal entries.
    The opening balance from suppliers table is read for reference but the
    canonical journal-based calculation is authoritative.
    
    For suppliers: credits increase payable, debits decrease it.
    Uses integer paise throughout; never returns negative.
    """
    try:
        conn = get_connection()
        
        # Canonical calculation from posted journal lines
        # Supplier direction: credits (debt increase) minus debits (payment)
        net_paise = _posted_party_net_paise(conn, "supplier", supplier_id)
        net_rupees = net_paise / 100.0  # Convert paise to rupees
        
        # Read opening balance from suppliers table for reference/information
        try:
            supp = _one(conn, "SELECT outstanding FROM suppliers WHERE id=?",
                        (int(supplier_id or 0),))
            opening = float(supp.get("outstanding") or 0) if supp else 0.0
        except Exception:
            opening = 0.0
        conn.close()
        
        # Canonical calculation is authoritative; opening balance is informational
        result = net_rupees
        
        # Never return negative; if result is negative due to accounting
        # semantics (e.g. overpayments), return 0
        return max(0.0, result)
        
    except Exception as e:
        logging.error(f"get_supplier_dues: {e}")
        return 0.0


def _ledger_net(party_type, party_id):
    """Signed ledger net: debits minus credits (callers apply direction)."""
    try:
        _ensure_financial_tables()
        conn = get_connection()
        row = _one(conn, """SELECT COALESCE(SUM(debit),0) AS d,
            COALESCE(SUM(credit),0) AS c FROM party_transactions
            WHERE party_type=? AND party_id=?""", (party_type, party_id))
        conn.close()
        return float((row or {}).get("d", 0) or 0) - float((row or {}).get("c", 0) or 0)
    except Exception as e:
        logging.error(f"_ledger_net: {e}")
        return 0.0


# ── OUTSTANDING + JOURNAL RECONCILIATION (P2 Task 11) ───────────────────
# Operational balances come ONLY from source documents (bills, returns,
# receipts, allocations, purchases, payments). Journal balances come ONLY
# from posted journal lines whose account_id resolves through account_code.
# The two sides are reported independently; nothing is rewritten or forced
# to agree. All report amounts are integer paise.

def _report_day(value):
    return str(value)[:10] if value else ""


def _outstanding_totals():
    return {
        "parties": 0, "bills": 0, "original_paise": 0,
        "paid_at_sale_paise": 0, "returned_paise": 0,
        "allocated_paise": 0, "bill_outstanding_paise": 0,
        "payment_total_paise": 0, "advance_paise": 0,
        "net_outstanding_paise": 0, "journal_paise": 0,
        "difference_paise": 0, "reconciled_parties": 0,
        "discrepancy_parties": 0, "unmatched_journal_paise": 0,
    }


def _empty_outstanding_report(kind, d_from, d_to, view):
    return {
        "kind": kind, "view": view or "bill",
        "date_from": d_from, "date_to": d_to,
        "bills": [], "purchases": [], "parties": [], "advances": [],
        "unmatched_journal": [], "duplicates": [], "issues": [],
        "totals": _outstanding_totals(),
        "reconciliation": {"basis": "as-of date_to, full history",
                           "parties": 0, "reconciled": 0,
                           "discrepancies": 0},
        "notes": [], "error": None,
    }


def _journal_party_activity(conn, account_code, party_type, date_to=None):
    """Return journal AR/AP activity per party id, plus integrity issues.

    ``by_party`` uses Posted and Reversed entries (the same basis as the
    trial balance, so gross debit/credit include both sides while the net
    correctly reflects reversals). Unmatched/duplicate detection uses only
    effective Posted entries.
    """
    out = {"by_party": {}, "unmatched": [], "duplicates": [],
           "account_code": account_code}
    aid = _account_id(conn, account_code)
    if not aid:
        return out
    params = [aid, party_type]
    dsql = ""
    if date_to:
        dsql = " AND date(je.transaction_date)<=date(?)"
        params.append(date_to)
    rows = _rows(conn, f"""
        SELECT jl.party_id AS pid,
               COALESCE(SUM(jl.debit_amount),0) AS d,
               COALESCE(SUM(jl.credit_amount),0) AS c,
               COUNT(*) AS n
        FROM journal_entries je
        JOIN journal_lines jl ON jl.journal_entry_id=je.id
        WHERE je.status IN ('Posted','Reversed') AND jl.account_id=?
          AND jl.party_type=?{dsql}
        GROUP BY jl.party_id
    """, tuple(params))
    for r in rows:
        pid = int(r.get("pid") or 0)
        out["by_party"][pid] = {
            "debit_paise": int(r.get("d") or 0),
            "credit_paise": int(r.get("c") or 0),
            "lines": int(r.get("n") or 0),
        }

    params = [aid, party_type]
    dsql = ""
    if date_to:
        dsql = " AND date(je.transaction_date)<=date(?)"
        params.append(date_to)
    unmatched = _rows(conn, f"""
        SELECT je.id AS entry_id, je.journal_number, je.transaction_date,
               je.reference_type, je.reference_id, jl.party_type,
               jl.party_id, jl.debit_amount, jl.credit_amount,
               jl.description
        FROM journal_entries je
        JOIN journal_lines jl ON jl.journal_entry_id=je.id
        WHERE je.status='Posted' AND jl.account_id=?
          AND (COALESCE(jl.party_type,'')<>? OR COALESCE(jl.party_id,0)<=0){dsql}
        ORDER BY je.id, jl.id
    """, tuple(params))
    out["unmatched"] = [{
        "entry_id": int(r.get("entry_id") or 0),
        "journal_number": r.get("journal_number") or "",
        "transaction_date": r.get("transaction_date") or "",
        "reference_type": r.get("reference_type") or "",
        "reference_id": int(r.get("reference_id") or 0),
        "party_type": r.get("party_type") or "",
        "party_id": int(r.get("party_id") or 0),
        "debit_paise": int(r.get("debit_amount") or 0),
        "credit_paise": int(r.get("credit_amount") or 0),
        "description": r.get("description") or "",
    } for r in unmatched]

    dsql = ""
    if date_to:
        dsql = " AND date(transaction_date)<=date(?)"
    dup = _rows(conn, f"""
        SELECT reference_type, reference_id, COUNT(*) AS c,
               GROUP_CONCAT(id) AS ids
        FROM journal_entries
        WHERE status='Posted' AND reference_id>0
          AND reference_type NOT IN ('','reversal'){dsql}
        GROUP BY reference_type, reference_id
        HAVING COUNT(*) > 1
    """, ((date_to,) if date_to else ()))
    out["duplicates"] = [{
        "reference_type": r.get("reference_type") or "",
        "reference_id": int(r.get("reference_id") or 0),
        "count": int(r.get("c") or 0),
        "entry_ids": [int(x) for x in str(r.get("ids") or "").split(",")
                      if x.strip().isdigit()],
    } for r in dup]
    return out


def _party_issue(party_type, party_id, party_name, code, message,
                 severity="warning", amount_paise=0, source="operational"):
    return {
        "party_type": party_type, "party_id": int(party_id or 0),
        "party_name": party_name or "", "code": code,
        "message": message, "severity": severity,
        "amount_paise": int(amount_paise or 0), "source": source,
    }


def _reconcile_party(party_type, party, journal_row, opening_paise=0):
    """Attach journal, difference, status and issues to one party bucket."""
    journal_net = 0
    journal_lines = 0
    if journal_row:
        if party_type == "customer":
            journal_net = journal_row["debit_paise"] - journal_row["credit_paise"]
        else:
            journal_net = journal_row["credit_paise"] - journal_row["debit_paise"]
        journal_lines = int(journal_row.get("lines") or 0)
    operational = int(party.get("net_outstanding_paise") or 0)
    diff = operational - journal_net
    issues = list(party.get("issues") or [])

    if operational != 0 and journal_lines == 0:
        issues.append(_party_issue(
            party_type, party.get("party_id"), party.get("party_name"),
            "missing_journal",
            "Operational balance has no matching AR/AP journal posting.",
            amount_paise=operational))
    elif journal_net != 0 and party.get("source_activity", 0) == 0:
        issues.append(_party_issue(
            party_type, party.get("party_id"), party.get("party_name"),
            "missing_operational",
            "Journal balance has no matching bill/purchase or payment activity.",
            amount_paise=journal_net, source="journal"))
    if diff != 0:
        issues.append(_party_issue(
            party_type, party.get("party_id"), party.get("party_name"),
            "amount_mismatch",
            "Operational and journal balances differ; neither side was forced.",
            amount_paise=diff))
    if opening_paise:
        issues.append(_party_issue(
            party_type, party.get("party_id"), party.get("party_name"),
            "manual_opening_balance",
            "Manual opening balance is outside both operational documents and "
            "the journal; it is shown separately and not forced into either.",
            severity="info", amount_paise=opening_paise, source="manual"))

    errors = [i for i in issues if i.get("severity") != "info"]
    party["journal_debit_paise"] = int((journal_row or {}).get("debit_paise") or 0)
    party["journal_credit_paise"] = int((journal_row or {}).get("credit_paise") or 0)
    party["journal_paise"] = journal_net
    party["journal_lines"] = journal_lines
    party["difference_paise"] = diff
    party["issues"] = issues
    party["reconciliation_status"] = "Reconciled" if (diff == 0 and not errors) \
        else "Discrepancy"
    return party


def _new_party_bucket(party_type, key, party_id, name, phone="", contact="",
                      opening_paise=0):
    return {
        "party_type": party_type, "party_key": key,
        "party_id": int(party_id or 0), "party_name": name or "",
        "phone": phone or "", "contact": contact or phone or "",
        "customer_id": int(party_id or 0) if party_type == "customer" else 0,
        "supplier_id": int(party_id or 0) if party_type == "supplier" else 0,
        "bills": 0, "documents": 0,
        "original_paise": 0, "paid_at_sale_paise": 0, "returned_paise": 0,
        "allocated_paise": 0, "bill_outstanding_paise": 0,
        "payment_total_paise": 0, "advance_paise": 0,
        "net_outstanding_paise": 0, "opening_balance_paise": int(opening_paise or 0),
        "journal_debit_paise": 0, "journal_credit_paise": 0,
        "journal_paise": 0, "journal_lines": 0, "difference_paise": 0,
        "reconciliation_status": "Reconciled", "source_activity": 0,
        "issues": [],
    }


def get_customer_outstanding(customer_id=None, date_from=None, date_to=None,
                             search="", view="bill"):
    """Bill-wise and customer-wise receivables reconciled to AR journals.

    Display rows honour ``date_from``/``date_to`` (bill date). Reconciliation
    is always the full operational balance as of ``date_to`` compared with
    posted AR journal lines through ``date_to``; ``date_from`` never hides
    older unsettled bills from the reconciliation. Integers are paise.
    """
    d_from = _report_day(date_from)
    d_to = _report_day(date_to)
    out = _empty_outstanding_report("customer", d_from, d_to, view)
    if d_from and d_to and d_from > d_to:
        out["error"] = "Start date must be on or before end date."
        return out
    try:
        _ensure_financial_tables()
        _ensure_journal_tables()
        conn = get_connection()
        try:
            conn.execute("BEGIN")
            customers = _rows(conn, "SELECT *,LOWER(TRIM(name)) AS name_key FROM customers ORDER BY name")
            by_id = {int(c["id"]): c for c in customers}
            by_name = {}
            for customer in customers:
                by_name.setdefault(customer["name_key"], []).append(customer)

            sql = """SELECT *,LOWER(TRIM(customer_name)) AS customer_name_key FROM bills
                     WHERE COALESCE(deleted,0)=0
                       AND COALESCE(original_bill_id,0)=0
                       AND COALESCE(bill_status,'Normal')<>'Cancelled'"""
            params = []
            if d_to:
                sql += " AND substr(bill_date,1,10)<=?"
                params.append(d_to)
            bills = _rows(conn, sql, tuple(params))

            rsql = """SELECT original_bill_id AS oid,
                             COALESCE(SUM(total_amount),0) AS t,
                             COUNT(*) AS n
                      FROM bills
                      WHERE COALESCE(deleted,0)=0
                        AND COALESCE(original_bill_id,0)>0"""
            rparams = []
            if d_to:
                rsql += " AND substr(bill_date,1,10)<=?"
                rparams.append(d_to)
            rsql += " GROUP BY original_bill_id"
            returns = {}
            for r in _rows(conn, rsql, tuple(rparams)):
                returns[int(r["oid"])] = {
                    "returned_paise": -_paise(r.get("t")),
                    "count": int(r.get("n") or 0)}

            asql = """SELECT a.bill_id, a.receipt_id, a.amount_paise,
                             r.customer_id, r.receipt_date
                      FROM customer_receipt_allocations a
                      JOIN customer_receipts r ON r.id=a.receipt_id
                      JOIN bills b ON b.bill_id=a.bill_id
                      WHERE COALESCE(b.deleted,0)=0
                        AND COALESCE(b.original_bill_id,0)=0
                        AND COALESCE(b.bill_status,'')<>'Cancelled'"""
            aparams = []
            if d_to:
                asql += """ AND substr(a.allocated_at,1,10)<=?
                    AND (a.status='Active' OR (a.status='Reversed' AND substr(a.reversed_at,1,10)>?))"""
                aparams.extend((d_to, d_to))
            else:
                asql += " AND a.status='Active'"
            alloc_by_bill, alloc_by_receipt = {}, {}
            for r in _rows(conn, asql, tuple(aparams)):
                bid = int(r["bill_id"])
                rid = int(r["receipt_id"])
                amt = int(r.get("amount_paise") or 0)
                alloc_by_bill[bid] = alloc_by_bill.get(bid, 0) + amt
                alloc_by_receipt[rid] = alloc_by_receipt.get(rid, 0) + amt

            rsql = "SELECT * FROM customer_receipts"
            rparams = []
            if d_to:
                rsql += " WHERE substr(receipt_date,1,10)<=?"
                rparams.append(d_to)
            rsql += " ORDER BY receipt_date, id"
            receipts = _rows(conn, rsql, tuple(rparams))

            journal = _journal_party_activity(conn, ACC_AR, "customer", d_to)
        finally:
            conn.close()

        parties = {}

        def bucket_for_bill(bill):
            name = (bill.get("customer_name") or "Walk-in Customer").strip()
            name_key = bill.get("customer_name_key") or name.lower()
            matches = by_name.get(name_key, [])
            master = matches[0] if len(matches) == 1 else None
            if master:
                key = f"id:{int(master['id'])}"
                if key not in parties:
                    parties[key] = _new_party_bucket(
                        "customer", key, master["id"], master.get("name") or name,
                        phone=master.get("phone") or "",
                        contact=bill.get("customer_phone") or master.get("phone") or "",
                        opening_paise=_paise(master.get("due_amount")))
                return parties[key], int(master["id"])
            key = f"name:{name_key}"
            if key not in parties:
                parties[key] = _new_party_bucket(
                    "customer", key, 0, name,
                    phone=bill.get("customer_phone") or "",
                    contact=bill.get("customer_phone") or "")
                if len(matches) > 1:
                    parties[key]["issues"].append(_party_issue(
                        "customer", 0, name, "ambiguous_customer_name",
                        "Multiple customer records match this bill name. Review the account link."))
            return parties[key], 0

        def receipt_bucket(receipt):
            cid = int(receipt.get("customer_id") or 0)
            master = by_id.get(cid)
            if master:
                key = f"id:{cid}"
                if key not in parties:
                    parties[key] = _new_party_bucket(
                        "customer", key, cid, master.get("name") or f"#{cid}",
                        phone=master.get("phone") or "",
                        opening_paise=_paise(master.get("due_amount")))
                return parties[key]
            key = f"id:{cid}"
            if key not in parties:
                parties[key] = _new_party_bucket(
                    "customer", key, cid, f"[Missing customer #{cid}]")
            return parties[key]

        bill_rows = []
        for bill in bills:
            p, _cid = bucket_for_bill(bill)
            ret = returns.get(int(bill["bill_id"]), {})
            paid = _bill_paid_at_sale_paise(bill)
            orig = _paise(bill.get("total_amount"))
            returned = int(ret.get("returned_paise") or 0)
            allocated = int(alloc_by_bill.get(int(bill["bill_id"]), 0))
            outstanding = orig - paid - returned - allocated
            p["bills"] += 1
            p["documents"] += 1
            p["source_activity"] += 1
            p["original_paise"] += orig
            p["paid_at_sale_paise"] += paid
            p["returned_paise"] += returned
            p["allocated_paise"] += allocated
            p["bill_outstanding_paise"] += outstanding
            bill_rows.append({
                "kind": "bill", "party_type": "customer",
                "party_key": p["party_key"], "party_id": p["party_id"],
                "party_name": p["party_name"], "phone": p["contact"],
                "bill_id": int(bill["bill_id"]),
                "bill_no": bill.get("bill_no") or f"#{bill['bill_id']}",
                "bill_date": bill.get("bill_date") or "",
                "bill_status": bill.get("bill_status") or "Normal",
                "payment_mode": bill.get("payment_mode") or "",
                "original_paise": orig, "paid_at_sale_paise": paid,
                "returned_paise": returned, "allocated_paise": allocated,
                "outstanding_paise": outstanding,
                "advance_paise": 0, "due_date": None,
                "status": ("Settled" if outstanding == 0 else
                           "Over-settled" if outstanding < 0 else "Outstanding"),
            })

        for receipt in receipts:
            p = receipt_bucket(receipt)
            amount = _paise(receipt.get("amount"))
            allocated = int(alloc_by_receipt.get(int(receipt["id"]), 0))
            advance = amount - allocated
            p["source_activity"] += 1
            p["payment_total_paise"] += amount
            p["advance_paise"] += advance
            if advance != 0:
                out["advances"].append({
                    "party_type": "customer", "party_key": p["party_key"],
                    "party_id": p["party_id"], "party_name": p["party_name"],
                    "phone": p["contact"], "receipt_id": int(receipt["id"]),
                    "date": receipt.get("receipt_date") or "",
                    "ref": receipt.get("ref") or f"RCPT-{receipt['id']}",
                    "payment_mode": receipt.get("payment_mode") or "",
                    "amount_paise": amount, "allocated_paise": allocated,
                    "unallocated_paise": advance})

        # Journal-only parties become visible as missing-operational rows.
        for pid, row in (journal.get("by_party") or {}).items():
            if pid <= 0:
                continue
            key = f"id:{pid}"
            if key not in parties:
                master = by_id.get(pid)
                parties[key] = _new_party_bucket(
                    "customer", key, pid,
                    (master or {}).get("name") or f"[Missing customer #{pid}]",
                    phone=(master or {}).get("phone") or "",
                    opening_paise=_paise((master or {}).get("due_amount")))

        for p in parties.values():
            p["net_outstanding_paise"] = (p["bill_outstanding_paise"]
                                          - p["advance_paise"])
            journal_row = (journal.get("by_party") or {}).get(p["party_id"]) \
                if p["party_id"] else None
            _reconcile_party("customer", p, journal_row,
                             opening_paise=p.get("opening_balance_paise", 0))

        issues = []
        for pid, row in (journal.get("by_party") or {}).items():
            if pid > 0 and pid not in by_id:
                issues.append(_party_issue(
                    "customer", pid, f"[Missing customer #{pid}]",
                    "journal_party_without_master",
                    "AR journal references a party id with no customer master.",
                    amount_paise=row["debit_paise"] - row["credit_paise"],
                    source="journal"))
        for line in journal.get("unmatched") or []:
            issues.append(_party_issue(
                "customer", line.get("party_id"), "[Unmatched AR journal line]",
                "unmatched_journal",
                f"Journal {line.get('journal_number')} posts to AR without a "
                "valid customer link.",
                amount_paise=line["debit_paise"] - line["credit_paise"],
                source="journal"))
        for dup in journal.get("duplicates") or []:
            issues.append(_party_issue(
                "customer", 0, "[Duplicate journal postings]",
                "duplicate_postings",
                (f"{dup['count']} Posted entries share reference "
                 f"{dup['reference_type']}#{dup['reference_id']}."),
                source="journal"))

        search_l = (search or "").strip().lower()
        cid_filter = int(customer_id) if customer_id not in (None, "", 0) else None

        def keep_party(p):
            if cid_filter is not None and p.get("party_id") != cid_filter:
                return False
            if search_l:
                hay = f"{p['party_name']} {p['contact']}".lower()
                if search_l not in hay:
                    return False
            return True

        party_rows = sorted(
            [p for p in parties.values() if keep_party(p)],
            key=lambda p: (-p["net_outstanding_paise"], p["party_name"].lower()))
        bills_out = [b for b in bill_rows if keep_party(
            {"party_id": b["party_id"], "party_name": b["party_name"],
             "contact": b["phone"]}) and (not cid_filter or
                                          b["party_id"] == cid_filter)]
        if search_l:
            bills_out = [b for b in bills_out
                         if search_l in f"{b['party_name']} {b['phone']} {b['bill_no']}".lower()]
        if d_from:
            bills_out = [b for b in bills_out
                         if str(b["bill_date"])[:10] >= d_from]
        for b in bills_out:
            p = parties.get(f"id:{b['party_id']}" if b["party_id"] else "") or \
                next((x for x in parties.values()
                      if x["party_key"] == b["party_key"]), None)
            if p:
                b["journal_paise"] = p["journal_paise"]
                b["difference_paise"] = p["difference_paise"]
                b["reconciliation_status"] = p["reconciliation_status"]
                b["party_advance_paise"] = p["advance_paise"]

        out["bills"] = bills_out
        out["parties"] = party_rows
        out["advances"] = [a for a in out["advances"]
                           if keep_party({"party_id": a["party_id"],
                                          "party_name": a["party_name"],
                                          "contact": a["phone"]})]
        out["unmatched_journal"] = journal.get("unmatched") or []
        out["duplicates"] = journal.get("duplicates") or []
        out["issues"] = issues
        for p in party_rows:
            out["issues"].extend(p.get("issues") or [])

        t = out["totals"]
        t["parties"] = len(party_rows)
        t["bills"] = len(bills_out)
        for p in party_rows:
            for k in ("original_paise", "paid_at_sale_paise", "returned_paise",
                      "allocated_paise", "bill_outstanding_paise",
                      "payment_total_paise", "advance_paise",
                      "net_outstanding_paise", "journal_paise",
                      "difference_paise"):
                t[k] += int(p.get(k) or 0)
            if p["reconciliation_status"] == "Reconciled":
                t["reconciled_parties"] += 1
            else:
                t["discrepancy_parties"] += 1
        t["unmatched_journal_paise"] = sum(
            (l["debit_paise"] - l["credit_paise"])
            for l in out["unmatched_journal"])
        out["reconciliation"] = {
            "basis": "as-of date_to, full history",
            "parties": len(party_rows),
            "reconciled": t["reconciled_parties"],
            "discrepancies": t["discrepancy_parties"],
            "journal_paise": t["journal_paise"],
            "operational_paise": t["net_outstanding_paise"],
            "difference_paise": t["difference_paise"],
        }
        out["notes"] = [
            "Due dates are not stored on bills, so none are invented.",
            "Manual customer opening balances are shown separately and are "
            "outside both operational documents and the journal.",
        ]
        if d_to:
            out["notes"].append(
                "Historical figures use stored posting dates and allocation history. "
                "Legacy edits that overwrote earlier values cannot be reconstructed.")
        return out
    except Exception as e:
        logging.error(f"get_customer_outstanding: {e}", exc_info=True)
        out["error"] = str(e)
        return out


def get_supplier_outstanding(supplier_id=None, date_from=None, date_to=None,
                             search="", view="bill"):
    """Purchase-wise and supplier-wise payables reconciled to AP journals."""
    d_from = _report_day(date_from)
    d_to = _report_day(date_to)
    out = _empty_outstanding_report("supplier", d_from, d_to, view)
    if d_from and d_to and d_from > d_to:
        out["error"] = "Start date must be on or before end date."
        return out
    try:
        _ensure_financial_tables()
        _ensure_journal_tables()
        conn = get_connection()
        try:
            conn.execute("BEGIN")
            suppliers = _rows(conn, "SELECT * FROM suppliers ORDER BY name")
            by_id = {int(s["id"]): s for s in suppliers}

            sql = """SELECT * FROM purchases
                     WHERE COALESCE(quantity,0)>0
                       AND COALESCE(total_amount,0)>0"""
            params = []
            if d_to:
                sql += " AND substr(purchase_date,1,10)<=?"
                params.append(d_to)
            sql += " ORDER BY purchase_date, id"
            purchases = _rows(conn, sql, tuple(params))

            rsql = """SELECT purchase_id AS pid,
                             COALESCE(SUM(refund_amount),0) AS t,
                             COUNT(*) AS n
                      FROM purchase_returns"""
            rparams = []
            if d_to:
                rsql += " WHERE substr(return_date,1,10)<=?"
                rparams.append(d_to)
            rsql += " GROUP BY purchase_id"
            returns = {int(r["pid"]): {"returned_paise": _paise(r.get("t")),
                                       "count": int(r.get("n") or 0)}
                       for r in _rows(conn, rsql, tuple(rparams))}

            asql = """SELECT a.purchase_id, a.payment_id, a.amount_paise,
                             p.supplier_id, p.payment_date
                      FROM supplier_payment_allocations a
                      JOIN supplier_payments p ON p.id=a.payment_id
                      JOIN purchases pu ON pu.id=a.purchase_id
                      WHERE 1=1
                        AND COALESCE(pu.quantity,0)>0
                        AND COALESCE(pu.total_amount,0)>0"""
            aparams = []
            if d_to:
                asql += """ AND substr(a.allocated_at,1,10)<=?
                    AND (a.status='Active' OR (a.status='Reversed' AND substr(a.reversed_at,1,10)>?))"""
                aparams.extend((d_to, d_to))
            else:
                asql += " AND a.status='Active'"
            alloc_by_purchase, alloc_by_payment = {}, {}
            for r in _rows(conn, asql, tuple(aparams)):
                pid = int(r["purchase_id"])
                payid = int(r["payment_id"])
                amt = int(r.get("amount_paise") or 0)
                alloc_by_purchase[pid] = alloc_by_purchase.get(pid, 0) + amt
                alloc_by_payment[payid] = alloc_by_payment.get(payid, 0) + amt

            psql = "SELECT * FROM supplier_payments"
            pparams = []
            if d_to:
                psql += " WHERE substr(payment_date,1,10)<=?"
                pparams.append(d_to)
            psql += " ORDER BY payment_date, id"
            payments = _rows(conn, psql, tuple(pparams))

            journal = _journal_party_activity(conn, ACC_AP, "supplier", d_to)
        finally:
            conn.close()

        parties = {}

        def bucket_for_purchase(purchase):
            sid = int(purchase.get("supplier_id") or 0)
            master = by_id.get(sid)
            name = (master or {}).get("name") or \
                (purchase.get("supplier_name") or "").strip() or f"#{sid}"
            if sid > 0:
                key = f"id:{sid}"
                if key not in parties:
                    parties[key] = _new_party_bucket(
                        "supplier", key, sid, name,
                        phone=(master or {}).get("phone") or "",
                        opening_paise=_paise((master or {}).get("outstanding")))
                return parties[key]
            key = f"name:{name.lower()}"
            if key not in parties:
                parties[key] = _new_party_bucket("supplier", key, 0, name)
            return parties[key]

        def payment_bucket(payment):
            sid = int(payment.get("supplier_id") or 0)
            master = by_id.get(sid)
            if master:
                key = f"id:{sid}"
                if key not in parties:
                    parties[key] = _new_party_bucket(
                        "supplier", key, sid,
                        master.get("name") or f"#{sid}",
                        phone=master.get("phone") or "",
                        opening_paise=_paise(master.get("outstanding")))
                return parties[key]
            key = f"id:{sid}"
            if key not in parties:
                parties[key] = _new_party_bucket(
                    "supplier", key, sid, f"[Missing supplier #{sid}]")
            return parties[key]

        purchase_rows = []
        for purchase in purchases:
            p = bucket_for_purchase(purchase)
            ret = returns.get(int(purchase["id"]), {})
            orig = _paise(purchase.get("total_amount"))
            paid = _purchase_paid_at_purchase_paise(purchase)
            returned = int(ret.get("returned_paise") or 0)
            allocated = int(alloc_by_purchase.get(int(purchase["id"]), 0))
            outstanding = orig - paid - returned - allocated
            p["bills"] += 1
            p["documents"] += 1
            p["source_activity"] += 1
            p["original_paise"] += orig
            p["paid_at_sale_paise"] += paid
            p["returned_paise"] += returned
            p["allocated_paise"] += allocated
            p["bill_outstanding_paise"] += outstanding
            purchase_rows.append({
                "kind": "purchase", "party_type": "supplier",
                "party_key": p["party_key"], "party_id": p["party_id"],
                "party_name": p["party_name"], "phone": p["contact"],
                "purchase_id": int(purchase["id"]),
                "invoice_ref": purchase.get("invoice_ref") or
                               f"PUR-{purchase['id']}",
                "purchase_date": purchase.get("purchase_date") or "",
                "product_name": purchase.get("product_name") or "",
                "payment_mode": purchase.get("payment_mode") or "",
                "original_paise": orig, "paid_at_sale_paise": paid,
                "returned_paise": returned, "allocated_paise": allocated,
                "outstanding_paise": outstanding,
                "advance_paise": 0, "due_date": None,
                "status": ("Settled" if outstanding == 0 else
                           "Over-settled" if outstanding < 0 else "Outstanding"),
            })

        for payment in payments:
            p = payment_bucket(payment)
            amount = _paise(payment.get("amount"))
            allocated = int(alloc_by_payment.get(int(payment["id"]), 0))
            advance = amount - allocated
            p["source_activity"] += 1
            p["payment_total_paise"] += amount
            p["advance_paise"] += advance
            if advance != 0:
                out["advances"].append({
                    "party_type": "supplier", "party_key": p["party_key"],
                    "party_id": p["party_id"], "party_name": p["party_name"],
                    "phone": p["contact"], "payment_id": int(payment["id"]),
                    "date": payment.get("payment_date") or "",
                    "ref": payment.get("ref") or f"PAY-{payment['id']}",
                    "payment_mode": payment.get("payment_mode") or "",
                    "amount_paise": amount, "allocated_paise": allocated,
                    "unallocated_paise": advance})

        for pid, row in (journal.get("by_party") or {}).items():
            if pid <= 0:
                continue
            key = f"id:{pid}"
            if key not in parties:
                master = by_id.get(pid)
                parties[key] = _new_party_bucket(
                    "supplier", key, pid,
                    (master or {}).get("name") or f"[Missing supplier #{pid}]",
                    phone=(master or {}).get("phone") or "",
                    opening_paise=_paise((master or {}).get("outstanding")))

        for p in parties.values():
            p["net_outstanding_paise"] = (p["bill_outstanding_paise"]
                                          - p["advance_paise"])
            journal_row = (journal.get("by_party") or {}).get(p["party_id"]) \
                if p["party_id"] else None
            _reconcile_party("supplier", p, journal_row,
                             opening_paise=p.get("opening_balance_paise", 0))

        issues = []
        for pid, row in (journal.get("by_party") or {}).items():
            if pid > 0 and pid not in by_id:
                issues.append(_party_issue(
                    "supplier", pid, f"[Missing supplier #{pid}]",
                    "journal_party_without_master",
                    "AP journal references a party id with no supplier master.",
                    amount_paise=row["credit_paise"] - row["debit_paise"],
                    source="journal"))
        for line in journal.get("unmatched") or []:
            issues.append(_party_issue(
                "supplier", line.get("party_id"), "[Unmatched AP journal line]",
                "unmatched_journal",
                f"Journal {line.get('journal_number')} posts to AP without a "
                "valid supplier link.",
                amount_paise=line["credit_paise"] - line["debit_paise"],
                source="journal"))
        for dup in journal.get("duplicates") or []:
            issues.append(_party_issue(
                "supplier", 0, "[Duplicate journal postings]",
                "duplicate_postings",
                (f"{dup['count']} Posted entries share reference "
                 f"{dup['reference_type']}#{dup['reference_id']}."),
                source="journal"))

        search_l = (search or "").strip().lower()
        sid_filter = int(supplier_id) if supplier_id not in (None, "", 0) else None

        def keep_party(p):
            if sid_filter is not None and p.get("party_id") != sid_filter:
                return False
            if search_l and search_l not in \
                    f"{p['party_name']} {p['contact']}".lower():
                return False
            return True

        party_rows = sorted(
            [p for p in parties.values() if keep_party(p)],
            key=lambda p: (-p["net_outstanding_paise"], p["party_name"].lower()))
        purchases_out = [b for b in purchase_rows if keep_party(
            {"party_id": b["party_id"], "party_name": b["party_name"],
             "contact": b["phone"]})]
        if search_l:
            purchases_out = [b for b in purchases_out
                             if search_l in f"{b['party_name']} {b['phone']} {b['invoice_ref']}".lower()]
        if d_from:
            purchases_out = [b for b in purchases_out
                             if str(b["purchase_date"])[:10] >= d_from]
        for b in purchases_out:
            p = next((x for x in parties.values()
                      if x["party_key"] == b["party_key"]), None)
            if p:
                b["journal_paise"] = p["journal_paise"]
                b["difference_paise"] = p["difference_paise"]
                b["reconciliation_status"] = p["reconciliation_status"]
                b["party_advance_paise"] = p["advance_paise"]

        out["purchases"] = purchases_out
        out["parties"] = party_rows
        out["advances"] = [a for a in out["advances"]
                           if keep_party({"party_id": a["party_id"],
                                          "party_name": a["party_name"],
                                          "contact": a["phone"]})]
        out["unmatched_journal"] = journal.get("unmatched") or []
        out["duplicates"] = journal.get("duplicates") or []
        out["issues"] = issues
        for p in party_rows:
            out["issues"].extend(p.get("issues") or [])

        t = out["totals"]
        t["parties"] = len(party_rows)
        t["bills"] = len(purchases_out)
        for p in party_rows:
            for k in ("original_paise", "paid_at_sale_paise", "returned_paise",
                      "allocated_paise", "bill_outstanding_paise",
                      "payment_total_paise", "advance_paise",
                      "net_outstanding_paise", "journal_paise",
                      "difference_paise"):
                t[k] += int(p.get(k) or 0)
            if p["reconciliation_status"] == "Reconciled":
                t["reconciled_parties"] += 1
            else:
                t["discrepancy_parties"] += 1
        t["unmatched_journal_paise"] = sum(
            (l["credit_paise"] - l["debit_paise"])
            for l in out["unmatched_journal"])
        out["reconciliation"] = {
            "basis": "as-of date_to, full history",
            "parties": len(party_rows),
            "reconciled": t["reconciled_parties"],
            "discrepancies": t["discrepancy_parties"],
            "journal_paise": t["journal_paise"],
            "operational_paise": t["net_outstanding_paise"],
            "difference_paise": t["difference_paise"],
        }
        out["notes"] = [
            "Purchases store no due date, so none are invented.",
            "Manual supplier opening balances are shown separately and are "
            "outside both operational documents and the journal.",
        ]
        if d_to:
            out["notes"].append(
                "Historical figures use stored posting dates and allocation history. "
                "Legacy edits that overwrote earlier values cannot be reconstructed.")
        return out
    except Exception as e:
        logging.error(f"get_supplier_outstanding: {e}", exc_info=True)
        out["error"] = str(e)
        return out


# ── CASH/BANK BOOKS + DAILY CLOSING (v3.3) ─────────────────────────────────
# Books derive ONLY from mode-attributed ledger legs, so every line is
# traceable to a voucher. Non-cash legs (sale debits, purchase credits,
# return adjustments) are excluded by construction. Services / Xerox /
# Recharge takings have no payment mode yet (F10) and are therefore NOT in
# the books — the closing screen states this boundary explicitly.

_BOOK_INFLOW = {"sale": "credit", "payment_in": "credit",
                "extra_income": "credit"}
_BOOK_OUTFLOW = {"purchase": "debit", "payment_out": "debit",
                 "expense": "debit"}

_VOUCHER_LABELS = {"sale": "Sale", "payment_in": "Receipt",
                   "extra_income": "Extra income", "purchase": "Purchase",
                   "payment_out": "Supplier payment", "expense": "Expense",
                   "sale_return": "Sale return", "purchase_return": "P.Return"}


def _party_display_name(conn, party_type, party_id, *, strict=False):
    try:
        if party_type == "customer" and party_id:
            r = _one(conn, "SELECT name FROM customers WHERE id=?", (party_id,))
            return (r or {}).get("name", "")
        if party_type == "supplier" and party_id:
            r = _one(conn, "SELECT name FROM suppliers WHERE id=?", (party_id,))
            return (r or {}).get("name", "")
    except Exception:
        if strict:
            raise
    return ""


def get_account_book(account, date_from, date_to, limit=500, *, _read_only=False):
    """Day-book rows for one account ('cash'/'bank') in a date range.

    Returns (rows, totals) where each row is {txn_date, description, party,
    inflow, outflow} and totals = {inflow, outflow, net}.
    """
    try:
        if not _read_only:
            _ensure_financial_tables()
        conn = get_connection()
        rows = _rows(conn, """SELECT * FROM party_transactions
            WHERE account=? AND date(txn_date) BETWEEN date(?) AND date(?)
            ORDER BY txn_date, id""", (account, date_from, date_to))
        out = []
        inflow = outflow = 0.0
        for r in rows:
            vt = r.get("voucher_type", "")
            if vt in _BOOK_INFLOW:
                amt = float(r.get(_BOOK_INFLOW[vt], 0) or 0)
                if amt <= 0:
                    continue
                inflow += amt
                out.append({
                    "txn_date": (r.get("txn_date", "") or "")[:16],
                    "description": f"{_VOUCHER_LABELS.get(vt, vt)} {r.get('ref', '')}".strip(),
                    "party": _party_display_name(conn, r.get("party_type", ""), r.get("party_id", 0)),
                    "inflow": amt, "outflow": 0.0,
                    "mode": r.get("payment_mode", ""),
                    "by": r.get("created_by", ""),
                })
            elif vt in _BOOK_OUTFLOW:
                amt = float(r.get(_BOOK_OUTFLOW[vt], 0) or 0)
                if amt <= 0:
                    continue
                outflow += amt
                out.append({
                    "txn_date": (r.get("txn_date", "") or "")[:16],
                    "description": f"{_VOUCHER_LABELS.get(vt, vt)} {r.get('ref', '')}".strip(),
                    "party": _party_display_name(conn, r.get("party_type", ""), r.get("party_id", 0)),
                    "inflow": 0.0, "outflow": amt,
                    "mode": r.get("payment_mode", ""),
                    "by": r.get("created_by", ""),
                })
        conn.close()
        out = out[-int(limit or 500):]
        return out, {"inflow": inflow, "outflow": outflow,
                     "net": inflow - outflow}
    except Exception as e:
        logging.error(f"get_account_book: {e}")
        if _read_only:
            raise
        return [], {"inflow": 0.0, "outflow": 0.0, "net": 0.0}


def _book_day_total(account, day, *, _read_only=False):
    rows, totals = get_account_book(account, day, day, limit=100000, _read_only=_read_only)
    return totals


def get_day_figures(day, *, _read_only=False):
    """System cash position for one day: opening + in - out = expected."""
    try:
        conn = get_connection()
        prev = _one(conn, """SELECT counted_cash FROM daily_closings
            WHERE day < date(?) AND counted_cash IS NOT NULL
            ORDER BY day DESC LIMIT 1""", (day,))
        conn.close()
        if prev is not None and prev.get("counted_cash") is not None:
            opening = float(prev.get("counted_cash") or 0)
            opening_src = "prev close"
        else:
            month, year = day[5:7], day[0:4]
            ob = get_opening_balance(month, year, _read_only=_read_only) or {}
            opening = float(ob.get("cash_in_hand", 0) or 0)
            opening_src = "monthly opening"
        totals = _book_day_total("cash", day, _read_only=_read_only)
        expected = opening + totals["inflow"] - totals["outflow"]
        return {"day": day, "opening": opening, "opening_src": opening_src,
                "cash_in": totals["inflow"], "cash_out": totals["outflow"],
                "expected": expected}
    except Exception as e:
        logging.error(f"get_day_figures: {e}")
        if _read_only:
            raise
        return {"day": day, "opening": 0.0, "opening_src": "error",
                "cash_in": 0.0, "cash_out": 0.0, "expected": 0.0}


def get_daily_closing(day):
    try:
        _ensure_daily_closings_table()
        conn = get_connection()
        row = _one(conn, "SELECT * FROM daily_closings WHERE day=date(?)", (day,))
        conn.close()
        return row
    except Exception as e:
        logging.error(f"get_daily_closing: {e}")
        return None


def save_daily_closing(day, counted_cash, notes="", user=""):
    """Save (or re-save while unlocked) a day's closing. Locked days refuse."""
    import math
    try:
        counted_cash = float(counted_cash)
        if not math.isfinite(counted_cash):
            return False, "Counted cash must be a finite number."
    except (TypeError, ValueError):
        return False, "Counted cash must be a number."
    try:
        _ensure_daily_closings_table()
        conn = get_connection()
        figs = get_day_figures(day)
        if figs.get("opening_src") == "error":
            conn.close()
            return False, "Unable to verify closing figures."
        conn.execute("BEGIN IMMEDIATE")
        check_legacy_transaction(conn)
        existing = _one(conn, "SELECT locked FROM daily_closings WHERE day=date(?)", (day,))
        if existing and existing.get("locked"):
            conn.rollback()
            conn.close()
            return False, "Day is locked. Closing cannot be changed."
        conn.execute(
            """INSERT INTO daily_closings
               (day,opening_cash,cash_in,cash_out,expected_cash,counted_cash,
                difference,notes,created_by,locked,created_at)
               VALUES(date(?),?,?,?,?,?,?,?, ?,0,?)
               ON CONFLICT(day) DO UPDATE SET
                 opening_cash=excluded.opening_cash, cash_in=excluded.cash_in,
                 cash_out=excluded.cash_out, expected_cash=excluded.expected_cash,
                 counted_cash=excluded.counted_cash,
                 difference=excluded.difference, notes=excluded.notes,
                 created_by=excluded.created_by, created_at=excluded.created_at""",
            (day, figs["opening"], figs["cash_in"], figs["cash_out"],
             figs["expected"], counted_cash, counted_cash - figs["expected"],
             notes or "", user or "", _now()))
        conn.commit(); conn.close()
        logging.info(f"Daily closing {day}: expected {figs['expected']:.2f}, counted {counted_cash:.2f} by {user}")
        return True, None
    except Exception as e:
        logging.error(f"save_daily_closing: {e}", exc_info=True)
        return False, str(e)


def lock_daily_closing(day, user=""):
    """Lock a saved closing. Locked days reject re-save and backdated vouchers."""
    try:
        _ensure_daily_closings_table()
        conn = get_readonly_connection()
        row = _one(conn, """SELECT id,counted_cash,notes,created_at FROM daily_closings
                             WHERE day=date(?)""", (day,))
        conn.close()
        if not row:
            return False, "Save the closing first, then lock it."
        if row["counted_cash"] is None:
            return False, "Enter the counted cash before locking."
        expected_draft = tuple(row[k] for k in ("id", "counted_cash", "notes", "created_at"))
        return close_day(day, row["counted_cash"], notes=row["notes"] or "",
                         user=user, _expected_draft=expected_draft)
    except Exception as e:
        logging.error(f"lock_daily_closing: {e}", exc_info=True)
        return False, str(e)


def is_day_locked(day):
    try:
        _ensure_daily_closings_table()
        conn = get_connection()
        row = _one(conn, "SELECT locked FROM daily_closings WHERE day=date(?)", (day,))
        conn.close()
        return bool(row and row.get("locked"))
    except Exception:
        return False


def last_locked_day():
    try:
        _ensure_daily_closings_table()
        conn = get_connection()
        row = _one(conn, "SELECT MAX(day) AS d FROM daily_closings WHERE locked=1")
        conn.close()
        return (row or {}).get("d")
    except Exception:
        return None


def _refuses_locked_date(date_str):
    """True when an explicitly dated voucher falls on/before the last lock.

    Same-day activity is always allowed; only backdating into a locked
    period is refused, so the normal counter flow never trips this.
    """
    try:
        if not date_str:
            return False
        day = str(date_str)[:10]
        today = datetime.now().strftime("%Y-%m-%d")
        if day >= today:
            return False
        last = last_locked_day()
        return bool(last and day <= last)
    except Exception:
        return False


def _ensure_daily_closings_table():
    try:
        conn = get_connection()
        conn.execute("""CREATE TABLE IF NOT EXISTS daily_closings (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            day          TEXT NOT NULL UNIQUE,
            opening_cash REAL DEFAULT 0.0,
            cash_in      REAL DEFAULT 0.0,
            cash_out     REAL DEFAULT 0.0,
            expected_cash REAL DEFAULT 0.0,
            counted_cash REAL,
            difference   REAL DEFAULT 0.0,
            notes        TEXT DEFAULT '',
            created_by   TEXT DEFAULT '',
            locked       INTEGER DEFAULT 0,
            created_at   TEXT DEFAULT CURRENT_TIMESTAMP)""")
        conn.commit(); conn.close()
    except Exception as e:
        logging.error(f"_ensure_daily_closings_table: {e}")


# ── JOURNAL-BACKED DAY BOOK (P2 Task 8) ────────────────────────────────
# The journal Day Book reads ONLY journal_entries/journal_lines/accounts.
# It never mixes business-table sums with journal sums. Legacy cash/bank
# books (get_account_book / get_day_figures) remain untouched for the
# historical v3.3 UI and tests.

_DAYBOOK_TYPES = [
    "Sales", "Purchases", "Customer Receipts", "Supplier Payments",
    "Expenses", "Other Income", "Cash/Bank Transfers", "Sales Returns",
    "Purchase Returns", "Journal Reversals", "Journal",
]

_TYPE_LABEL = {
    "sale": "Sales",
    "purchase": "Purchases",
    "payment_in": "Customer Receipts",
    "payment_out": "Supplier Payments",
    "expense": "Expenses",
    "extra_income": "Other Income",
    "transfer": "Cash/Bank Transfers",
    "sale_return": "Sales Returns",
    "purchase_return": "Purchase Returns",
}

_LABEL_TO_REFTYPES = {
    "Sales": {"sale"},
    "Purchases": {"purchase"},
    "Customer Receipts": {"payment_in"},
    "Supplier Payments": {"payment_out"},
    "Expenses": {"expense"},
    "Other Income": {"extra_income"},
    "Cash/Bank Transfers": {"transfer"},
    "Sales Returns": {"sale_return"},
    "Purchase Returns": {"purchase_return"},
    "Journal": {"journal"},
}


def get_accounts(active_only=True):
    """Return the chart of accounts as a list of dicts (resolved by code)."""
    try:
        _ensure_journal_tables()
        conn = get_connection()
        sql = "SELECT * FROM accounts"
        if active_only:
            sql += " WHERE COALESCE(is_active,1)=1"
        sql += " ORDER BY account_code"
        rows = _rows(conn, sql)
        conn.close()
        return rows
    except Exception as e:
        logging.error(f"get_accounts: {e}")
        return []


def get_day_book_types():
    """Stable list of Day Book transaction-type labels."""
    return list(_DAYBOOK_TYPES)


def get_day_book(date_from=None, date_to=None, transaction_types=None,
                 account_code=None, account_id=None, party_type=None,
                 party_id=None, search="", status=None, limit=2000):
    """Line-level Day Book built exclusively from posted journal entries.

    Every journal line appears exactly once. Unposted entries are excluded;
    reversed originals and their reversal entries are both shown so the
    audit trail is complete (they net to zero). Returns (rows, totals).

    Amounts are rupee floats converted from stored integer paise.
    """
    conn = None
    empty = {"debit": 0.0, "credit": 0.0, "lines": 0, "entries": 0}
    try:
        _ensure_journal_tables()
        date_from = str(date_from)[:10] if date_from else "1900-01-01"
        date_to = str(date_to)[:10] if date_to else "2999-12-31"
        if not _is_iso_date(date_from) or not _is_iso_date(date_to) or date_from > date_to:
            return [], {**empty, "error": "Select a valid date range."}
        conn = get_connection()
        conn.execute("BEGIN")
        sql = """
            SELECT je.id AS entry_id, je.journal_number,
                   je.transaction_date, je.narration, je.reference_type,
                   je.reference_id, je.status, je.created_by,
                   je.created_at, je.entry_time, je.reversal_of_id,
                   jl.id AS line_id, jl.debit_amount, jl.credit_amount,
                   jl.party_type, jl.party_id, jl.description, jl.source_ref,
                   a.account_code, a.account_name, a.account_type,
                   COALESCE(orig.reference_type, je.reference_type) AS effective_type
            FROM journal_entries je
            JOIN journal_lines jl ON jl.journal_entry_id = je.id
            LEFT JOIN accounts a ON a.id = jl.account_id
            LEFT JOIN journal_entries orig ON orig.id = je.reversal_of_id
            WHERE date(je.transaction_date) BETWEEN date(?) AND date(?)
              AND je.status IN ('Posted','Reversed')
        """
        params = [date_from, date_to]
        want_types = []
        if isinstance(transaction_types, str):
            transaction_types = [transaction_types]
        for t in (transaction_types or []):
            if t and t not in ("All", ""):
                want_types.append(t)
        if want_types:
            clauses = []
            if "Journal Reversals" in want_types:
                clauses.append("je.reversal_of_id IS NOT NULL")
            mapped = set()
            for label in want_types:
                mapped |= _LABEL_TO_REFTYPES.get(label, set())
            if mapped:
                clause = "COALESCE(orig.reference_type, je.reference_type) IN (%s)" % (
                    ",".join("?" * len(mapped)))
                if "Journal Reversals" not in want_types:
                    clause += " AND je.reversal_of_id IS NULL"
                clauses.append(clause)
                params.extend(sorted(mapped))
            if clauses:
                sql += " AND (" + " OR ".join(clauses) + ")"
        if account_code:
            sql += " AND a.account_code=?"
            params.append(account_code)
        elif account_id:
            sql += " AND jl.account_id=?"
            params.append(int(account_id))
        if party_type:
            sql += " AND jl.party_type=?"
            params.append(party_type)
        if party_id:
            sql += " AND jl.party_id=?"
            params.append(int(party_id))
        if status:
            sql += " AND je.status=?"
            params.append(status)
        sql += " ORDER BY je.transaction_date, je.id, jl.id"
        rows = _rows(conn, sql, params)
        out = []
        party_cache = {}
        for r in rows:
            effective = r.get("effective_type") or ""
            if r.get("reversal_of_id"):
                label = "Journal Reversals"
            else:
                label = _TYPE_LABEL.get(effective, "Journal")
            party = _party_display_name(conn, r.get("party_type", ""),
                                        r.get("party_id", 0), strict=True)
            # Walk-in sales have no customer master row; show the bill's
            # free-text customer name for display only (never for totals).
            if not party and effective == "sale" and r.get("reference_id"):
                bid = r.get("reference_id")
                if bid not in party_cache:
                    brow = _one(conn, "SELECT customer_name FROM bills WHERE bill_id=?",
                                (bid,))
                    party_cache[bid] = (brow or {}).get("customer_name", "") or ""
                party = party_cache[bid]
            row = {
                "entry_id": r.get("entry_id"),
                "line_id": r.get("line_id"),
                "journal_number": r.get("journal_number", ""),
                "transaction_date": r.get("transaction_date", ""),
                "entry_time": r.get("entry_time") or r.get("created_at") or "",
                "transaction_type": label,
                "reference": (f"{r.get('reference_type','')}#{r.get('reference_id',0)}"
                              if r.get("reference_id") else
                              (r.get("reference_type") or "")),
                "narration": r.get("narration", ""),
                "description": r.get("description", ""),
                "account_code": r.get("account_code", ""),
                "account_name": r.get("account_name", ""),
                "account_type": r.get("account_type", ""),
                "debit": _paise_to_amount(r.get("debit_amount")),
                "credit": _paise_to_amount(r.get("credit_amount")),
                "party": party,
                "party_type": r.get("party_type", ""),
                "party_id": r.get("party_id", 0),
                "source_ref": r.get("source_ref", "") or r.get("journal_number", ""),
                "status": r.get("status", ""),
                "created_by": r.get("created_by", ""),
            }
            if search:
                hay = " ".join(str(row.get(k, "")) for k in (
                    "journal_number", "narration", "description", "reference",
                    "account_code", "account_name", "party", "source_ref"))
                if search.lower() not in hay.lower():
                    continue
            out.append(row)
        try:
            lim = int(limit or 2000)
        except (TypeError, ValueError):
            lim = 2000
        if lim > 0:
            out = out[-lim:]
        totals = {
            "debit": round(sum(r["debit"] for r in out), 2),
            "credit": round(sum(r["credit"] for r in out), 2),
            "lines": len(out),
            "entries": len({r["entry_id"] for r in out}),
        }
        return out, totals
    except Exception as e:
        logging.error("get_day_book failed (%s)", type(e).__name__)
        return [], {**empty, "error": "Day book unavailable. Please retry."}
    finally:
        if conn is not None:
            conn.close()


def get_day_book_totals(date_from=None, date_to=None, transaction_types=None,
                       account_code=None, account_id=None, party_type=None,
                       party_id=None, search="", status=None):
    """Totals only (debit, credit, lines, entries) for the same filters."""
    _, totals = get_day_book(
        date_from=date_from, date_to=date_to,
        transaction_types=transaction_types, account_code=account_code,
        account_id=account_id, party_type=party_type, party_id=party_id,
        search=search, status=status, limit=0)
    return totals


# ── TRIAL BALANCE & GENERAL LEDGER (P2 Task 9) ────────────────────────
# Both reports read ONLY posted journal lines (status Posted/Reversed).
# Draft/void entries are excluded. Original entries marked Reversed remain
# in the sums together with their reversal entry, so each reversal nets to
# zero exactly as in the Day Book. All arithmetic is done in integer paise;
# rupee floats are produced only at the API boundary.

_NORMAL_DEBIT_TYPES = {"asset", "expense", "cogs"}
_NORMAL_CREDIT_TYPES = {"liability", "equity", "income", "revenue"}


def _normal_balance(account_type):
    """Return 'Debit' or 'Credit' for an account type's normal balance."""
    t = (account_type or "").strip().lower()
    if t in _NORMAL_CREDIT_TYPES:
        return "Credit"
    if t in _NORMAL_DEBIT_TYPES:
        return "Debit"
    return "Debit"


def _blank_tb_totals():
    return {
        "opening_debit": 0.0, "opening_credit": 0.0,
        "period_debit": 0.0, "period_credit": 0.0,
        "closing_debit": 0.0, "closing_credit": 0.0,
        "journal_debit": 0.0, "journal_credit": 0.0,
        "difference": 0.0, "balanced": True, "accounts": 0,
    }


def get_trial_balance(date_from=None, date_to=None, as_of=None,
                      include_zero=True):
    """Journal-backed trial balance for a period or as of a date.

    Opening = posted lines strictly before ``date_from`` (zero when omitted).
    Period  = posted lines in ``[date_from, date_to]``.
    Closing = opening + period.

    Per account, net balances are presented on their actual side: a positive
    net (debit minus credit) goes to the debit column, a negative net goes to
    the credit column. Account type determines the reported ``normal_balance``
    (Asset/Expense = Debit, Liability/Equity/Income = Credit).

    ``as_of`` overrides ``date_to``. If only ``as_of`` is supplied, opening is
    zero and the period is every posted entry up to that date.

    Returns a dict with ``rows``, ``totals``, ``date_from``, ``date_to``,
    ``as_of`` and ``error``. Amounts are rupee floats converted from paise.
    """
    try:
        _ensure_journal_tables()
        d_from = str(date_from)[:10] if date_from else "1900-01-01"
        d_to = (str(as_of)[:10] if as_of else
                (str(date_to)[:10] if date_to else "2999-12-31"))
        out = {
            "rows": [], "totals": _blank_tb_totals(),
            "date_from": d_from, "date_to": d_to,
            "as_of": str(as_of)[:10] if as_of else "", "error": None,
        }
        if not _is_iso_date(d_from) or not _is_iso_date(d_to):
            out["error"] = "Dates must be in YYYY-MM-DD format."
            out["totals"]["balanced"] = False
            return out
        if d_from > d_to:
            out["error"] = "Start date must be on or before end date."
            out["totals"]["balanced"] = False
            return out

        conn = get_connection()
        try:
            conn.execute("BEGIN")
            open_rows = _rows(conn, """
                SELECT jl.account_id AS aid,
                       COALESCE(SUM(jl.debit_amount),0) AS d,
                       COALESCE(SUM(jl.credit_amount),0) AS c
                FROM journal_entries je
                JOIN journal_lines jl ON jl.journal_entry_id=je.id
                WHERE date(je.transaction_date) < date(?)
                  AND je.status IN ('Posted','Reversed')
                GROUP BY jl.account_id
            """, (d_from,))
            period_rows = _rows(conn, """
                SELECT jl.account_id AS aid,
                       COALESCE(SUM(jl.debit_amount),0) AS d,
                       COALESCE(SUM(jl.credit_amount),0) AS c
                FROM journal_entries je
                JOIN journal_lines jl ON jl.journal_entry_id=je.id
                WHERE date(je.transaction_date) BETWEEN date(?) AND date(?)
                  AND je.status IN ('Posted','Reversed')
                GROUP BY jl.account_id
            """, (d_from, d_to))
            accounts = _rows(conn, """
                SELECT id, account_code, account_name, account_type,
                       COALESCE(is_active,1) AS is_active
                FROM accounts ORDER BY account_code
            """)
            journal_total = _one(conn, """
                SELECT COALESCE(SUM(jl.debit_amount),0) AS d,
                       COALESCE(SUM(jl.credit_amount),0) AS c
                FROM journal_entries je
                JOIN journal_lines jl ON jl.journal_entry_id=je.id
                WHERE date(je.transaction_date) <= date(?)
                  AND je.status IN ('Posted','Reversed')
            """, (d_to,)) or {"d": 0, "c": 0}
        finally:
            conn.close()

        open_map = {int(r["aid"]): (int(r["d"] or 0), int(r["c"] or 0))
                    for r in open_rows if r.get("aid") is not None}
        period_map = {int(r["aid"]): (int(r["d"] or 0), int(r["c"] or 0))
                      for r in period_rows if r.get("aid") is not None}
        known_ids = {int(a["id"]) for a in accounts}

        rows = []
        sum_ob_d = sum_ob_c = 0
        sum_p_d = sum_p_c = 0
        sum_cb_d = sum_cb_c = 0

        def _append(aid, code, name, atype, active):
            nonlocal sum_ob_d, sum_ob_c, sum_p_d, sum_p_c
            nonlocal sum_cb_d, sum_cb_c
            od, oc = open_map.get(aid, (0, 0))
            pd, pc = period_map.get(aid, (0, 0))
            has_activity = any((od, oc, pd, pc))
            if not include_zero and not has_activity:
                return
            net_open = od - oc
            net_close = net_open + pd - pc
            ob_d = net_open if net_open > 0 else 0
            ob_c = -net_open if net_open < 0 else 0
            cb_d = net_close if net_close > 0 else 0
            cb_c = -net_close if net_close < 0 else 0
            sum_ob_d += ob_d
            sum_ob_c += ob_c
            sum_p_d += pd
            sum_p_c += pc
            sum_cb_d += cb_d
            sum_cb_c += cb_c
            rows.append({
                "account_id": aid,
                "account_code": code,
                "account_name": name,
                "account_type": atype,
                "is_active": bool(active),
                "normal_balance": _normal_balance(atype),
                "opening_debit": _paise_to_amount(ob_d),
                "opening_credit": _paise_to_amount(ob_c),
                "period_debit": _paise_to_amount(pd),
                "period_credit": _paise_to_amount(pc),
                "closing_debit": _paise_to_amount(cb_d),
                "closing_credit": _paise_to_amount(cb_c),
                "net_balance": _paise_to_amount(net_close),
            })

        for a in accounts:
            aid = int(a["id"])
            _append(aid, a.get("account_code", ""), a.get("account_name", ""),
                    a.get("account_type", ""), int(a.get("is_active") or 0) == 1)

        # Any journal line pointing at a missing account is surfaced as an
        # UNMAPPED row so the report still reconciles with raw journal lines.
        orphan_open = {k: v for k, v in open_map.items() if k not in known_ids}
        orphan_period = {k: v for k, v in period_map.items()
                         if k not in known_ids}
        orphan_ids = set(orphan_open) | set(orphan_period)
        if orphan_ids:
            od = sum(v[0] for v in orphan_open.values())
            oc = sum(v[1] for v in orphan_open.values())
            pd = sum(v[0] for v in orphan_period.values())
            pc = sum(v[1] for v in orphan_period.values())
            open_map[0] = (od, oc)
            period_map[0] = (pd, pc)
            _append(0, "UNMAPPED", "Unmapped journal lines", "Unknown", True)

        rows.sort(key=lambda r: (r["account_code"] != "UNMAPPED",
                                 r["account_code"]))

        diff_paise = sum_cb_d - sum_cb_c
        totals = {
            "opening_debit": _paise_to_amount(sum_ob_d),
            "opening_credit": _paise_to_amount(sum_ob_c),
            "period_debit": _paise_to_amount(sum_p_d),
            "period_credit": _paise_to_amount(sum_p_c),
            "closing_debit": _paise_to_amount(sum_cb_d),
            "closing_credit": _paise_to_amount(sum_cb_c),
            "journal_debit": _paise_to_amount(int(journal_total.get("d") or 0)),
            "journal_credit": _paise_to_amount(int(journal_total.get("c") or 0)),
            "difference": _paise_to_amount(diff_paise),
            "balanced": diff_paise == 0,
            "accounts": len(rows),
        }
        out["rows"] = rows
        out["totals"] = totals
        return out
    except Exception as e:
        logging.error(f"get_trial_balance: {e}", exc_info=True)
        out = {
            "rows": [], "totals": _blank_tb_totals(),
            "date_from": str(date_from or "")[:10],
            "date_to": str(date_to or "")[:10],
            "as_of": str(as_of or "")[:10], "error": str(e),
        }
        out["totals"]["balanced"] = False
        return out


def get_general_ledger(account_code, date_from=None, date_to=None,
                       search="", transaction_types=None, limit=5000):
    """Account-wise journal ledger with true running balances.

    Opening is the net of posted lines before ``date_from`` (debit positive).
    Running balances are computed over the complete date range first, then
    the display is filtered by transaction type and search. This guarantees
    that a row's running balance stays the true account balance even when
    filters hide some rows.

    Returns a dict with ``account``, ``opening_balance``, ``closing_balance``,
    ``rows``, ``totals``, ``date_from``, ``date_to`` and ``error``.
    """
    empty = {
        "account": None, "rows": [], "opening_balance": 0.0,
        "closing_balance": 0.0, "date_from": "", "date_to": "",
        "totals": {"debit": 0.0, "credit": 0.0, "lines": 0,
                   "opening_balance": 0.0, "closing_balance": 0.0},
        "error": None,
    }
    try:
        _ensure_journal_tables()
        code = (account_code or "").strip()
        d_from = str(date_from)[:10] if date_from else "1900-01-01"
        d_to = str(date_to)[:10] if date_to else "2999-12-31"
        empty["date_from"], empty["date_to"] = d_from, d_to
        if not code:
            empty["error"] = "Select an account from the chart of accounts."
            return empty
        if not _is_iso_date(d_from) or not _is_iso_date(d_to):
            empty["error"] = "Dates must be in YYYY-MM-DD format."
            return empty
        if d_from > d_to:
            empty["error"] = "Start date must be on or before end date."
            return empty

        conn = get_connection()
        try:
            conn.execute("BEGIN")
            acc = _one(conn, """
                SELECT id, account_code, account_name, account_type,
                       COALESCE(is_active,1) AS is_active
                FROM accounts WHERE account_code=?
            """, (code,))
            if not acc:
                empty["error"] = (f"Account '{code}' was not found in the "
                                  "chart of accounts.")
                return empty
            aid = int(acc["id"])
            ob = _one(conn, """
                SELECT COALESCE(SUM(jl.debit_amount),0) AS d,
                       COALESCE(SUM(jl.credit_amount),0) AS c
                FROM journal_entries je
                JOIN journal_lines jl ON jl.journal_entry_id=je.id
                WHERE jl.account_id=? AND date(je.transaction_date) < date(?)
                  AND je.status IN ('Posted','Reversed')
            """, (aid, d_from)) or {"d": 0, "c": 0}
            opening_paise = int(ob.get("d") or 0) - int(ob.get("c") or 0)
            raw = _rows(conn, """
                SELECT je.id AS entry_id, je.journal_number,
                       je.transaction_date, je.narration, je.reference_type,
                       je.reference_id, je.status, je.reversal_of_id,
                       jl.id AS line_id, jl.debit_amount, jl.credit_amount,
                       jl.description, jl.source_ref,
                       COALESCE(orig.reference_type, je.reference_type)
                           AS effective_type
                FROM journal_entries je
                JOIN journal_lines jl ON jl.journal_entry_id=je.id
                LEFT JOIN journal_entries orig ON orig.id=je.reversal_of_id
                WHERE jl.account_id=?
                  AND date(je.transaction_date) BETWEEN date(?) AND date(?)
                  AND je.status IN ('Posted','Reversed')
                ORDER BY je.transaction_date, je.id, jl.id
            """, (aid, d_from, d_to))
            acc_info = {
                "account_code": acc.get("account_code", ""),
                "account_name": acc.get("account_name", ""),
                "account_type": acc.get("account_type", ""),
                "normal_balance": _normal_balance(acc.get("account_type", "")),
                "is_active": bool(int(acc.get("is_active") or 0)),
            }
        finally:
            conn.close()

        wanted = []
        if isinstance(transaction_types, str):
            transaction_types = [transaction_types]
        for t in (transaction_types or []):
            if t and t not in ("All", ""):
                wanted.append(t)

        running = opening_paise
        all_rows = []
        for r in raw:
            debit = int(r.get("debit_amount") or 0)
            credit = int(r.get("credit_amount") or 0)
            running += debit - credit
            effective = r.get("effective_type") or ""
            label = ("Journal Reversals" if r.get("reversal_of_id")
                     else _TYPE_LABEL.get(effective, "Journal"))
            ref = (f"{r.get('reference_type','')}#{r.get('reference_id',0)}"
                   if r.get("reference_id") else (r.get("reference_type") or ""))
            all_rows.append({
                "entry_id": r.get("entry_id"),
                "line_id": r.get("line_id"),
                "journal_number": r.get("journal_number", ""),
                "transaction_date": r.get("transaction_date", ""),
                "transaction_type": label,
                "reference": ref,
                "narration": r.get("narration", ""),
                "description": r.get("description", ""),
                "source_ref": r.get("source_ref", "") or r.get("journal_number", ""),
                "status": r.get("status", ""),
                "debit": _paise_to_amount(debit),
                "credit": _paise_to_amount(credit),
                "balance": _paise_to_amount(running),
                "_balance_paise": running,
            })
        closing_paise = running

        display = []
        for row in all_rows:
            if wanted and row["transaction_type"] not in wanted:
                continue
            if search:
                hay = " ".join(str(row.get(k, "")) for k in (
                    "journal_number", "reference", "narration", "description",
                    "source_ref", "transaction_type", "status"))
                if search.lower() not in hay.lower():
                    continue
            display.append(row)
        try:
            lim = int(limit or 0)
        except (TypeError, ValueError):
            lim = 0
        if lim > 0:
            display = display[-lim:]
        for row in display:
            row.pop("_balance_paise", None)

        tot_debit = sum(_paise(row["debit"]) for row in display)
        tot_credit = sum(_paise(row["credit"]) for row in display)
        return {
            "account": acc_info,
            "rows": display,
            "opening_balance": _paise_to_amount(opening_paise),
            "closing_balance": _paise_to_amount(closing_paise),
            "date_from": d_from,
            "date_to": d_to,
            "totals": {
                "debit": _paise_to_amount(tot_debit),
                "credit": _paise_to_amount(tot_credit),
                "lines": len(display),
                "opening_balance": _paise_to_amount(opening_paise),
                "closing_balance": _paise_to_amount(closing_paise),
            },
            "error": None,
        }
    except Exception as e:
        logging.error(f"get_general_ledger: {e}", exc_info=True)
        empty["error"] = str(e)
        return empty


def get_journal_entry(entry_id):
    """Return one journal entry with its lines, or None when not found."""
    try:
        _ensure_journal_tables()
        conn = get_connection()
        try:
            entry = _one(conn, "SELECT * FROM journal_entries WHERE id=?",
                         (int(entry_id or 0),))
            if not entry:
                return None
            lines = _rows(conn, """
                SELECT jl.id, jl.account_id, jl.debit_amount, jl.credit_amount,
                       jl.party_type, jl.party_id, jl.description, jl.source_ref,
                       a.account_code, a.account_name, a.account_type
                FROM journal_lines jl
                LEFT JOIN accounts a ON a.id=jl.account_id
                WHERE jl.journal_entry_id=? ORDER BY jl.id
            """, (entry["id"],))
        finally:
            conn.close()
        out = dict(entry)
        out["debit_total"] = _paise_to_amount(
            sum(int(l.get("debit_amount") or 0) for l in lines))
        out["credit_total"] = _paise_to_amount(
            sum(int(l.get("credit_amount") or 0) for l in lines))
        out["balanced"] = (sum(int(l.get("debit_amount") or 0) for l in lines) ==
                           sum(int(l.get("credit_amount") or 0) for l in lines))
        out["lines"] = [{
            "id": l.get("id"),
            "account_id": l.get("account_id"),
            "account_code": l.get("account_code", ""),
            "account_name": l.get("account_name", ""),
            "account_type": l.get("account_type", ""),
            "debit": _paise_to_amount(l.get("debit_amount")),
            "credit": _paise_to_amount(l.get("credit_amount")),
            "party_type": l.get("party_type", ""),
            "party_id": l.get("party_id", 0),
            "description": l.get("description", ""),
            "source_ref": l.get("source_ref", ""),
        } for l in lines]
        return out
    except Exception as e:
        logging.error(f"get_journal_entry: {e}", exc_info=True)
        return None


# ── FINANCIAL STATEMENTS (P2 Task 10) ─────────────────────────────────
# Profit & Loss and Balance Sheet read ONLY posted journal lines
# (status Posted/Reversed). Draft/Void entries are excluded. Original
# entries marked Reversed stay in the sums next to their reversal so each
# reversal nets to zero. All arithmetic is integer paise; rupee floats are
# produced only at the API boundary.
#
# The engine does not currently post COGS/GST or monthly opening balances
# into the journal. Those gaps are reported explicitly instead of being
# invented or patched with business-table figures.

_INCOME_TYPES = {"income", "revenue"}
_EXPENSE_TYPES = {"expense", "cogs"}


def get_financial_year_start(day=None):
    """Return the Indian financial-year start (1 April) for a date."""
    try:
        d = str(day or datetime.now().strftime("%Y-%m-%d"))[:10]
        year, month = int(d[:4]), int(d[5:7])
        start_year = year if month >= 4 else year - 1
        return f"{start_year}-04-01"
    except Exception:
        return "1900-01-01"


def _is_iso_date(value):
    try:
        datetime.strptime(str(value)[:10], "%Y-%m-%d")
        return True
    except Exception:
        return False


def _posted_sums(conn, date_from=None, date_to=None, before=None):
    """{account_id: (debit_paise, credit_paise)} for posted journal lines."""
    where = ["je.status IN ('Posted','Reversed')"]
    params = []
    if before:
        where.append("date(je.transaction_date) < date(?)")
        params.append(before)
    if date_from:
        where.append("date(je.transaction_date) >= date(?)")
        params.append(date_from)
    if date_to:
        where.append("date(je.transaction_date) <= date(?)")
        params.append(date_to)
    rows = _rows(conn, f"""
        SELECT jl.account_id AS aid,
               COALESCE(SUM(jl.debit_amount),0) AS d,
               COALESCE(SUM(jl.credit_amount),0) AS c
        FROM journal_entries je
        JOIN journal_lines jl ON jl.journal_entry_id=je.id
        WHERE {' AND '.join(where)}
        GROUP BY jl.account_id
    """, params)
    return {int(r["aid"]): (int(r["d"]), int(r["c"])) for r in rows}


def _chart_by_id(conn):
    return {int(a["id"]): a for a in _rows(conn, """
        SELECT id, account_code, account_name, account_type,
               COALESCE(is_active,1) AS is_active
        FROM accounts ORDER BY account_code
    """)}


def _period_profit_paise(sums, accounts):
    """Net profit (income - expense) in paise for the supplied sums."""
    income = expense = 0
    for aid, (d, c) in sums.items():
        a = accounts.get(aid)
        if not a:
            continue
        t = (a.get("account_type") or "").strip().lower()
        if t in _INCOME_TYPES:
            income += c - d
        elif t in _EXPENSE_TYPES:
            expense += d - c
    return income - expense, income, expense


def _pl_group(account_code, side):
    code = account_code or ""
    if side == "income":
        if code == ACC_SALES:
            return "Sales Revenue"
        if code == ACC_OTHER_INCOME:
            return "Other Income"
        return "Other Operating Income"
    if code == ACC_COGS:
        return "Cost of Goods Sold"
    if code == ACC_RENT:
        return "Rent"
    if code == ACC_ELECTRICITY:
        return "Electricity & Utilities"
    if code == ACC_OPEX:
        return "Salary & Wages (Operating Expenses)"
    if code == ACC_OTHER_EXPENSE:
        return "Other Expenses"
    return "Other Operating Expenses"


def get_profit_loss(date_from=None, date_to=None):
    """Journal-backed Profit & Loss for a period.

    Income accounts are credited-positive; expense accounts are debit-
    positive. Capital and loan postings live in Equity/Liability and are
    therefore never counted as income. Cash/bank transfers touch only asset
    accounts and never enter the P&L.

    ``date_from`` defaults to the financial-year start of ``date_to`` (or
    today). ``gross_profit`` is returned only when the COGS account has
    posted activity in the period; otherwise it is ``None`` because the
    current sales workflow does not post COGS.
    """
    try:
        _ensure_journal_tables()
        d_to = str(date_to)[:10] if date_to else datetime.now().strftime("%Y-%m-%d")
        d_from = str(date_from)[:10] if date_from else get_financial_year_start(d_to)
        out = {
            "date_from": d_from, "date_to": d_to,
            "financial_year_start": get_financial_year_start(d_to),
            "income": {
                "sales_revenue": 0.0, "other_operating_income": 0.0,
                "other_income": 0.0, "total": 0.0, "accounts": [],
            },
            "expenses": {
                "cogs": 0.0, "rent": 0.0, "electricity": 0.0,
                "salary_wages": 0.0, "other_operating": 0.0,
                "other": 0.0, "total": 0.0, "accounts": [],
            },
            "gross_profit": None, "gross_profit_supported": False,
            "net_profit": 0.0, "net_profit_label": "Profit",
            "unmapped": {"lines": 0, "amount": 0.0},
            "notes": [], "error": None,
        }
        if not _is_iso_date(d_from) or not _is_iso_date(d_to):
            out["error"] = "Dates must be in YYYY-MM-DD format."
            return out
        if d_from > d_to:
            out["error"] = "Start date must be on or before end date."
            return out

        conn = get_connection()
        try:
            conn.execute("BEGIN")
            sums = _posted_sums(conn, d_from, d_to)
            accounts = _chart_by_id(conn)
        finally:
            conn.close()

        income_total = expense_total = 0
        cogs_debit = cogs_credit = 0
        sales_paise = 0
        unmapped_lines = 0
        unmapped_net = 0

        for aid, (d, c) in sorted(sums.items()):
            a = accounts.get(aid)
            if not a:
                unmapped_net += d - c
                unmapped_lines += 1
                continue
            code = a.get("account_code", "")
            name = a.get("account_name", "")
            t = (a.get("account_type") or "").strip().lower()
            if t in _INCOME_TYPES:
                amount = c - d
                if not amount and not (d or c):
                    continue
                group = _pl_group(code, "income")
                income_total += amount
                if code == ACC_SALES:
                    sales_paise += amount
                out["income"]["accounts"].append({
                    "account_id": aid, "account_code": code,
                    "account_name": name, "group": group,
                    "amount": _paise_to_amount(amount),
                })
            elif t in _EXPENSE_TYPES:
                amount = d - c
                if not amount and not (d or c):
                    continue
                group = _pl_group(code, "expense")
                expense_total += amount
                if code == ACC_COGS:
                    cogs_debit += d
                    cogs_credit += c
                out["expenses"]["accounts"].append({
                    "account_id": aid, "account_code": code,
                    "account_name": name, "group": group,
                    "amount": _paise_to_amount(amount),
                })

        # Summary buckets (integer paise).
        buckets_i = {"Sales Revenue": 0, "Other Operating Income": 0,
                     "Other Income": 0}
        buckets_e = {"Cost of Goods Sold": 0, "Rent": 0,
                     "Electricity & Utilities": 0,
                     "Salary & Wages (Operating Expenses)": 0,
                     "Other Operating Expenses": 0, "Other Expenses": 0}
        for r in out["income"]["accounts"]:
            buckets_i[r["group"]] += _paise(r["amount"])
        for r in out["expenses"]["accounts"]:
            buckets_e[r["group"]] += _paise(r["amount"])

        out["income"]["sales_revenue"] = _paise_to_amount(
            buckets_i["Sales Revenue"])
        out["income"]["other_operating_income"] = _paise_to_amount(
            buckets_i["Other Operating Income"])
        out["income"]["other_income"] = _paise_to_amount(
            buckets_i["Other Income"])
        out["income"]["total"] = _paise_to_amount(income_total)
        out["expenses"]["cogs"] = _paise_to_amount(
            buckets_e["Cost of Goods Sold"])
        out["expenses"]["rent"] = _paise_to_amount(buckets_e["Rent"])
        out["expenses"]["electricity"] = _paise_to_amount(
            buckets_e["Electricity & Utilities"])
        out["expenses"]["salary_wages"] = _paise_to_amount(
            buckets_e["Salary & Wages (Operating Expenses)"])
        out["expenses"]["other_operating"] = _paise_to_amount(
            buckets_e["Other Operating Expenses"])
        out["expenses"]["other"] = _paise_to_amount(
            buckets_e["Other Expenses"])
        out["expenses"]["total"] = _paise_to_amount(expense_total)

        net_paise = income_total - expense_total
        out["net_profit"] = _paise_to_amount(net_paise)
        out["net_profit_label"] = "Profit" if net_paise >= 0 else "Loss"

        cogs_supported = (cogs_debit + cogs_credit) > 0
        out["gross_profit_supported"] = cogs_supported
        if cogs_supported:
            out["gross_profit"] = _paise_to_amount(
                sales_paise - (cogs_debit - cogs_credit))
        else:
            out["notes"].append(
                "COGS is not posted by the current sales workflow, so gross "
                "profit is unavailable. Inventory purchases are capitalised "
                "to ASSETS:Inventory until a COGS entry is posted.")
        out["notes"].append(
            "GST Payable is not posted by the sale/purchase journals; GST is "
            "not represented in this statement.")
        if unmapped_lines:
            out["notes"].append(
                f"{unmapped_lines} account group(s) with posted journal lines "
                "are missing from the chart of accounts and are excluded from "
                "classification.")
        out["unmapped"] = {
            "lines": unmapped_lines,
            "amount": _paise_to_amount(unmapped_net),
        }
        return out
    except Exception as e:
        logging.error("get_profit_loss failed (%s)", type(e).__name__)
        return {
            "date_from": str(date_from or "")[:10],
            "date_to": str(date_to or "")[:10],
            "income": {"sales_revenue": 0.0, "other_operating_income": 0.0,
                       "other_income": 0.0, "total": 0.0, "accounts": []},
            "expenses": {"cogs": 0.0, "rent": 0.0, "electricity": 0.0,
                         "salary_wages": 0.0, "other_operating": 0.0,
                         "other": 0.0, "total": 0.0, "accounts": []},
            "gross_profit": None, "gross_profit_supported": False,
            "net_profit": 0.0, "net_profit_label": "Profit",
            "unmapped": {"lines": 0, "amount": 0.0},
            "notes": [], "error": "Profit and loss unavailable. Please retry.",
        }


def get_balance_sheet(as_of=None, period_start=None):
    """Journal-backed Balance Sheet as of a date.

    Assets/liabilities/equity use cumulative posted balances through
    ``as_of``. Equity is split into:

    * ``retained_earnings`` = EXPENSES:Retained Earnings balance plus the
      net profit of all periods strictly before ``period_start``.
    * ``current_period_profit`` = net profit from ``period_start`` through
      ``as_of``.

    Because the journal never closes income/expense accounts automatically,
    total equity must include cumulative profit for the statement to
    reconcile. Splitting at the financial-year boundary avoids double
    counting current-period profit.

    The statement is never forced to balance. ``difference`` exposes any
    unmapped lines, unclassified accounts or unbalanced journals.
    """
    try:
        _ensure_journal_tables()
        d_asof = str(as_of)[:10] if as_of else datetime.now().strftime("%Y-%m-%d")
        p_start = (str(period_start)[:10] if period_start
                   else get_financial_year_start(d_asof))
        out = {
            "as_of": d_asof, "period_start": p_start,
            "financial_year_start": get_financial_year_start(d_asof),
            "assets": {"total": 0.0, "accounts": []},
            "liabilities": {"total": 0.0, "accounts": []},
            "equity": {
                "owner_capital": 0.0, "retained_earnings": 0.0,
                "current_period_profit": 0.0, "other_equity": 0.0,
                "total": 0.0, "accounts": [],
            },
            "total_assets": 0.0, "total_liabilities": 0.0,
            "total_equity": 0.0, "total_liabilities_equity": 0.0,
            "difference": 0.0, "balanced": True,
            "prior_period_profit": 0.0, "current_period_profit": 0.0,
            "unmapped": {"lines": 0, "amount": 0.0, "accounts": []},
            "unclassified": {"lines": 0, "amount": 0.0, "accounts": []},
            "contra_balances": [],
            "inconsistencies": [], "notes": [], "error": None,
        }
        if not _is_iso_date(d_asof) or not _is_iso_date(p_start):
            out["error"] = "Dates must be in YYYY-MM-DD format."
            out["balanced"] = False
            return out
        if p_start > d_asof:
            out["error"] = "Financial-year start must be on or before the as-of date."
            out["balanced"] = False
            return out

        conn = get_connection()
        try:
            conn.execute("BEGIN")
            cumulative = _posted_sums(conn, date_to=d_asof)
            prior = _posted_sums(conn, before=p_start)
            current = _posted_sums(conn, date_from=p_start, date_to=d_asof)
            accounts = _chart_by_id(conn)
        finally:
            conn.close()

        total_assets = total_liabilities = 0
        equity_total = 0
        retained_account = 0
        capital = 0
        other_equity = 0

        for aid, a in sorted(accounts.items()):
            d, c = cumulative.get(aid, (0, 0))
            t = (a.get("account_type") or "").strip().lower()
            code = a.get("account_code", "")
            name = a.get("account_name", "")
            if t == "asset":
                amount = d - c
                total_assets += amount
                if amount or (d or c):
                    out["assets"]["accounts"].append({
                        "account_id": aid, "account_code": code,
                        "account_name": name, "amount": _paise_to_amount(amount),
                    })
            elif t == "liability":
                amount = c - d
                total_liabilities += amount
                if amount or (d or c):
                    out["liabilities"]["accounts"].append({
                        "account_id": aid, "account_code": code,
                        "account_name": name, "amount": _paise_to_amount(amount),
                    })
            elif t == "equity":
                amount = c - d
                equity_total += amount
                if code == ACC_RETAINED:
                    retained_account += amount
                elif code == ACC_CAPITAL:
                    capital += amount
                else:
                    other_equity += amount
                if amount or (d or c):
                    out["equity"]["accounts"].append({
                        "account_id": aid, "account_code": code,
                        "account_name": name, "amount": _paise_to_amount(amount),
                    })

        prior_profit, _, _ = _period_profit_paise(prior, accounts)
        current_profit, _, _ = _period_profit_paise(current, accounts)
        retained = retained_account + prior_profit
        total_equity = equity_total + prior_profit + current_profit

        out["assets"]["total"] = _paise_to_amount(total_assets)
        out["liabilities"]["total"] = _paise_to_amount(total_liabilities)
        out["equity"]["owner_capital"] = _paise_to_amount(capital)
        out["equity"]["retained_earnings"] = _paise_to_amount(retained)
        out["equity"]["current_period_profit"] = _paise_to_amount(current_profit)
        out["equity"]["other_equity"] = _paise_to_amount(other_equity)
        out["equity"]["total"] = _paise_to_amount(total_equity)
        out["total_assets"] = _paise_to_amount(total_assets)
        out["total_liabilities"] = _paise_to_amount(total_liabilities)
        out["total_equity"] = _paise_to_amount(total_equity)
        out["total_liabilities_equity"] = _paise_to_amount(
            total_liabilities + total_equity)
        out["prior_period_profit"] = _paise_to_amount(prior_profit)
        out["current_period_profit"] = _paise_to_amount(current_profit)
        diff = total_assets - (total_liabilities + total_equity)
        out["difference"] = _paise_to_amount(diff)
        out["balanced"] = diff == 0

        known_ids = set(accounts)
        unmapped_net = 0
        unmapped_lines = 0
        for aid, (d, c) in cumulative.items():
            if aid in known_ids:
                continue
            unmapped_lines += 1
            unmapped_net += d - c
            out["unmapped"]["accounts"].append({
                "account_id": aid, "account_code": "UNMAPPED",
                "account_name": "Unmapped journal lines",
                "amount": _paise_to_amount(d - c),
            })
        out["unmapped"]["lines"] = unmapped_lines
        out["unmapped"]["amount"] = _paise_to_amount(unmapped_net)

        unknown_net = 0
        unknown_lines = 0
        for aid, (d, c) in cumulative.items():
            a = accounts.get(aid)
            if not a:
                continue
            t = (a.get("account_type") or "").strip().lower()
            if t not in {"asset", "liability", "equity"} | _INCOME_TYPES | _EXPENSE_TYPES:
                unknown_lines += 1
                unknown_net += d - c
                out["unclassified"]["accounts"].append({
                    "account_id": aid, "account_code": a.get("account_code", ""),
                    "account_name": a.get("account_name", ""),
                    "amount": _paise_to_amount(d - c),
                })
        out["unclassified"]["lines"] = unknown_lines
        out["unclassified"]["amount"] = _paise_to_amount(unknown_net)

        if unmapped_lines:
            out["inconsistencies"].append(
                f"{unmapped_lines} journal account group(s) are missing from "
                "the chart of accounts.")
        if unknown_lines:
            out["inconsistencies"].append(
                f"{unknown_lines} account(s) have an unrecognised account type.")
        if diff != 0:
            out["inconsistencies"].append(
                "Assets do not equal liabilities plus equity; see the "
                "difference figure and unmapped/unclassified rows.")
        contra = []
        for key, label in (("assets", "asset"), ("liabilities", "liability")):
            for r in out[key]["accounts"]:
                if r["amount"] < 0:
                    contra.append({
                        "section": label,
                        "account_code": r["account_code"],
                        "account_name": r["account_name"],
                        "amount": r["amount"],
                    })
        out["contra_balances"] = contra
        if contra:
            # A negative AR/AP balance is normally a customer/supplier advance,
            # so it is reported for attention rather than declared an error.
            out["notes"].append(
                f"{len(contra)} contra balance(s) found (negative asset or "
                "liability balances); review them against customer/supplier "
                "advances.")
        out["notes"].append(
            "Monthly opening balances in the legacy opening_balance table are "
            "not journalised and are therefore excluded from this statement.")
        out["notes"].append(
            "Income and expense accounts are not closed automatically; "
            "cumulative profit is presented within equity.")
        return out
    except Exception as e:
        logging.error(f"get_balance_sheet: {e}", exc_info=True)
        return {
            "as_of": str(as_of or "")[:10],
            "period_start": str(period_start or "")[:10],
            "assets": {"total": 0.0, "accounts": []},
            "liabilities": {"total": 0.0, "accounts": []},
            "equity": {"owner_capital": 0.0, "retained_earnings": 0.0,
                       "current_period_profit": 0.0, "other_equity": 0.0,
                       "total": 0.0, "accounts": []},
            "total_assets": 0.0, "total_liabilities": 0.0,
            "total_equity": 0.0, "total_liabilities_equity": 0.0,
            "difference": 0.0, "balanced": False,
            "prior_period_profit": 0.0, "current_period_profit": 0.0,
            "unmapped": {"lines": 0, "amount": 0.0, "accounts": []},
            "unclassified": {"lines": 0, "amount": 0.0, "accounts": []},
            "contra_balances": [],
            "inconsistencies": [str(e)], "notes": [], "error": str(e),
        }


# ── JOURNAL-BACKED DAILY CLOSING (P2 Task 8) ──────────────────────────

def _journal_has_entries_for_day(conn, day):
    row = _one(conn,
               """SELECT COUNT(*) AS n FROM journal_entries
                  WHERE date(transaction_date)=date(?)
                    AND status IN ('Posted','Reversed')""",
               (day,))
    return int((row or {}).get("n", 0) or 0) > 0


def _journal_bucket_totals(conn, account_code, day):
    """Debit/credit totals by effective voucher type for one account/day."""
    rows = _rows(conn, """
        SELECT COALESCE(orig.reference_type, je.reference_type) AS etype,
               COALESCE(SUM(jl.debit_amount),0) AS debit,
               COALESCE(SUM(jl.credit_amount),0) AS credit
        FROM journal_entries je
        JOIN journal_lines jl ON jl.journal_entry_id = je.id
        JOIN accounts a ON a.id = jl.account_id
        LEFT JOIN journal_entries orig ON orig.id = je.reversal_of_id
        WHERE a.account_code=? AND date(je.transaction_date)=date(?)
          AND je.status IN ('Posted','Reversed')
        GROUP BY etype
    """, (account_code, day))
    buckets = {}
    for r in rows:
        buckets[r.get("etype") or ""] = {
            "debit": _paise_to_amount(r.get("debit")),
            "credit": _paise_to_amount(r.get("credit")),
        }
    return buckets


def _opening_cash_for(conn, day, *, _read_only=False):
    prev = _one(conn, """SELECT counted_cash FROM daily_closings
        WHERE day < date(?) AND counted_cash IS NOT NULL
        ORDER BY day DESC LIMIT 1""", (day,))
    if prev is not None and prev.get("counted_cash") is not None:
        return float(prev.get("counted_cash") or 0), "prev close"
    month, year = str(day)[5:7], str(day)[0:4]
    ob = get_opening_balance(month, year, _read_only=_read_only) or {}
    return float(ob.get("cash_in_hand", 0) or 0), "monthly opening"


def _opening_bank_for(conn, day, *, _read_only=False):
    prev = _one(conn, """SELECT bank_closing, closing_status FROM daily_closings
        WHERE day < date(?) ORDER BY day DESC LIMIT 1""", (day,))
    if prev is not None and (prev.get("closing_status") or "") == "Closed" \
            and prev.get("bank_closing") is not None:
        return float(prev.get("bank_closing") or 0), "prev close"
    month, year = str(day)[5:7], str(day)[0:4]
    ob = get_opening_balance(month, year, _read_only=_read_only) or {}
    return float(ob.get("bank_balance", 0) or 0), "monthly opening"


def get_daily_closing_data(day, *, _read_only=False):
    """Journal-backed closing figures for one business day.

    Cash and bank are computed separately from posted journal lines only.
    A legacy per-day fallback is used ONLY when the day has zero journal
    entries, so legacy history is never mixed with journal figures.
    """
    day = str(day)[:10]
    empty = {
        "day": day, "opening_cash": 0.0, "opening_src": "error",
        "cash_sales": 0.0, "cash_receipts": 0.0, "cash_purchases": 0.0,
        "cash_supplier_payments": 0.0, "cash_expenses": 0.0,
        "cash_other_income": 0.0, "cash_transfers_in": 0.0,
        "cash_transfers_out": 0.0, "cash_misc_in": 0.0,
        "cash_misc_out": 0.0, "cash_in": 0.0, "cash_out": 0.0,
        "expected_cash": 0.0, "actual_cash": None, "difference": None,
        "bank_opening": 0.0, "bank_in": 0.0, "bank_out": 0.0,
        "bank_closing": 0.0, "total_debit": 0.0, "total_credit": 0.0,
        "txn_count": 0, "status": "Open", "closed_by": "", "closed_at": "",
        "reopened_by": "", "reopened_at": "", "reopen_reason": "",
        "notes": "", "source": "journal",
    }
    try:
        if not _read_only:
            _ensure_journal_tables()
        conn = get_connection()
        has_journal = _journal_has_entries_for_day(conn, day)
        saved = _one(conn, "SELECT * FROM daily_closings WHERE day=date(?)", (day,))
        if not has_journal:
            # Legacy-only day: derive from the historical cash/bank books.
            figs = get_day_figures(day, _read_only=_read_only)
            _, bank_totals = get_account_book("bank", day, day, _read_only=_read_only)
            bank_opening, _ = _opening_bank_for(conn, day, _read_only=_read_only)
            data = dict(empty)
            data.update({
                "opening_cash": float(figs.get("opening", 0) or 0),
                "opening_src": figs.get("opening_src", "monthly opening"),
                "cash_in": float(figs.get("cash_in", 0) or 0),
                "cash_out": float(figs.get("cash_out", 0) or 0),
                "expected_cash": float(figs.get("expected", 0) or 0),
                "cash_misc_in": float(figs.get("cash_in", 0) or 0),
                "cash_misc_out": float(figs.get("cash_out", 0) or 0),
                "bank_opening": bank_opening,
                "bank_in": float(bank_totals.get("inflow", 0) or 0),
                "bank_out": float(bank_totals.get("outflow", 0) or 0),
                "bank_closing": bank_opening + float(bank_totals.get("inflow", 0) or 0)
                                - float(bank_totals.get("outflow", 0) or 0),
                "source": "legacy",
            })
        else:
            opening, opening_src = _opening_cash_for(conn, day, _read_only=_read_only)
            bank_opening, _ = _opening_bank_for(conn, day, _read_only=_read_only)
            cb = _journal_bucket_totals(conn, ACC_CASH, day)
            bb = _journal_bucket_totals(conn, ACC_BANK, day)

            def _sum(buckets, side):
                return round(sum(v.get(side, 0.0) for v in buckets.values()), 2)

            cash_in = _sum(cb, "debit")
            cash_out = _sum(cb, "credit")
            bank_in = _sum(bb, "debit")
            bank_out = _sum(bb, "credit")

            def _b(side, etype):
                return round(cb.get(etype, {}).get(side, 0.0), 2)

            data = dict(empty)
            data.update({
                "opening_cash": opening,
                "opening_src": opening_src,
                "cash_sales": _b("debit", "sale"),
                "cash_receipts": _b("debit", "payment_in"),
                "cash_other_income": _b("debit", "extra_income"),
                "cash_transfers_in": _b("debit", "transfer"),
                "cash_purchases": _b("credit", "purchase"),
                "cash_supplier_payments": _b("credit", "payment_out"),
                "cash_expenses": _b("credit", "expense"),
                "cash_transfers_out": _b("credit", "transfer"),
                "cash_misc_in": round(cash_in - (
                    _b("debit", "sale") + _b("debit", "payment_in") +
                    _b("debit", "extra_income") + _b("debit", "transfer")), 2),
                "cash_misc_out": round(cash_out - (
                    _b("credit", "purchase") + _b("credit", "payment_out") +
                    _b("credit", "expense") + _b("credit", "transfer")), 2),
                "cash_in": cash_in,
                "cash_out": cash_out,
                "expected_cash": round(opening + cash_in - cash_out, 2),
                "bank_opening": bank_opening,
                "bank_in": bank_in,
                "bank_out": bank_out,
                "bank_closing": round(bank_opening + bank_in - bank_out, 2),
                "source": "journal",
            })
            tot = _one(conn, """
                SELECT COALESCE(SUM(jl.debit_amount),0) AS d,
                       COALESCE(SUM(jl.credit_amount),0) AS c,
                       COUNT(DISTINCT je.id) AS n
                FROM journal_entries je
                JOIN journal_lines jl ON jl.journal_entry_id = je.id
                WHERE date(je.transaction_date)=date(?)
                  AND je.status IN ('Posted','Reversed')
            """, (day,))
            data["total_debit"] = _paise_to_amount((tot or {}).get("d"))
            data["total_credit"] = _paise_to_amount((tot or {}).get("c"))
            data["txn_count"] = int((tot or {}).get("n", 0) or 0)
        if saved:
            if saved.get("counted_cash") is not None:
                data["actual_cash"] = float(saved.get("counted_cash") or 0)
                data["difference"] = round(
                    data["actual_cash"] - data["expected_cash"], 2)
            data["status"] = (saved.get("closing_status") or
                              ("Closed" if saved.get("locked") else "Open"))
            data["closed_by"] = saved.get("closed_by") or saved.get("created_by") or ""
            data["closed_at"] = saved.get("closed_at") or ""
            data["reopened_by"] = saved.get("reopened_by") or ""
            data["reopened_at"] = saved.get("reopened_at") or ""
            data["reopen_reason"] = saved.get("reopen_reason") or ""
            data["notes"] = saved.get("notes") or ""
            if saved.get("bank_closing") is not None:
                data["stored_bank_closing"] = float(saved.get("bank_closing") or 0)
        conn.close()
        return data
    except Exception as e:
        logging.error(f"get_daily_closing_data: {e}", exc_info=True)
        if _read_only:
            raise
        return dict(empty)


def is_day_closed(day):
    """True when the journal closing workflow has finalized this day."""
    try:
        _ensure_journal_tables()
        conn = get_connection()
        row = _one(conn, """SELECT closing_status, locked FROM daily_closings
                            WHERE day=date(?)""", (str(day)[:10],))
        conn.close()
        if not row:
            return False
        return (row.get("closing_status") or "") == "Closed" or \
            int(row.get("locked") or 0) == 1
    except Exception:
        return False


def close_day(day, counted_cash, bank_closing=None, notes="", user="", *, _expected_draft=None):
    """Finalize a business day. Refuses duplicate closing. Never forces cash.

    Returns (True, None) or (False, error). Expected cash is journal-backed;
    the counted/actual cash is stored as entered and the difference is the
    signed variance (actual - expected). Closing sets locked=1 so backdated
    vouchers into the day are refused by ``_refuses_locked_date``.
    """
    day = str(day)[:10]
    import math
    try:
        counted = float(counted_cash)
        if not math.isfinite(counted):
            return False, "Counted cash must be a finite number."
    except (TypeError, ValueError):
        return False, "Counted cash must be a number."
    if bank_closing is not None:
        try:
            bank_close = float(bank_closing)
            if not math.isfinite(bank_close):
                return False, "Bank closing must be a finite number."
        except (TypeError, ValueError):
            return False, "Bank closing must be a number."
    else:
        bank_close = None
    try:
        _ensure_daily_closings_table()
        _ensure_journal_tables()
        _ensure_financial_tables()
        _ensure_opening_balance_table()
        conn = get_connection()
        try:
            # The summary uses separate read connections. Reject any intervening
            # commit before locking so we never persist a stale closing total.
            version = conn.execute("PRAGMA data_version").fetchone()[0]
            data = get_daily_closing_data(day, _read_only=True)
            if data.get("opening_src") == "error":
                raise ValueError("Unable to verify closing figures. Retry after checking the database.")
            expected = float(data.get("expected_cash", 0) or 0)
            diff = round(counted - expected, 2)
            if bank_close is None:
                bank_close = round(float(data.get("bank_closing", 0) or 0), 2)
            conn.execute("BEGIN IMMEDIATE")
            check_legacy_transaction(conn)
            if conn.execute("PRAGMA data_version").fetchone()[0] != version:
                raise ValueError("Business data changed while closing. Refresh the figures and retry.")
            existing = _one(conn, """SELECT id, locked, closing_status, counted_cash, notes, created_at
                                     FROM daily_closings WHERE day=date(?)""",
                           (day,))
            if existing and ((existing.get("closing_status") or "") == "Closed"
                             or int(existing.get("locked") or 0) == 1):
                conn.rollback(); conn.close()
                return False, "Day is already closed. Reopen it before closing again."
            if _expected_draft is not None:
                actual = (tuple(existing[k] for k in ("id", "counted_cash", "notes", "created_at"))
                          if existing else None)
                if actual != _expected_draft:
                    raise ValueError("Closing draft changed. Refresh it before locking.")
            now = _now()
            conn.execute(
                """INSERT INTO daily_closings
                   (day, opening_cash, cash_in, cash_out, expected_cash,
                    counted_cash, difference, notes, created_by, locked,
                    created_at, bank_opening, bank_closing, total_debit,
                    total_credit, txn_count, closing_status, closed_by,
                    closed_at)
                   VALUES(date(?),?,?,?,?,?,?,?,?,1,?,?,?,?,?,?,'Closed',?,?)
                   ON CONFLICT(day) DO UPDATE SET
                     opening_cash=excluded.opening_cash,
                     cash_in=excluded.cash_in, cash_out=excluded.cash_out,
                     expected_cash=excluded.expected_cash,
                     counted_cash=excluded.counted_cash,
                     difference=excluded.difference, notes=excluded.notes,
                     bank_opening=excluded.bank_opening,
                     bank_closing=excluded.bank_closing,
                     total_debit=excluded.total_debit,
                     total_credit=excluded.total_credit,
                     txn_count=excluded.txn_count,
                     closing_status='Closed', locked=1,
                     closed_by=excluded.closed_by,
                     closed_at=excluded.closed_at""",
                (day, float(data.get("opening_cash", 0) or 0),
                 float(data.get("cash_in", 0) or 0),
                 float(data.get("cash_out", 0) or 0), expected, counted, diff,
                 notes or "", user or "", now,
                 float(data.get("bank_opening", 0) or 0), bank_close,
                 float(data.get("total_debit", 0) or 0),
                 float(data.get("total_credit", 0) or 0),
                 int(data.get("txn_count", 0) or 0), user or "", now))
            conn.commit()
            conn.close()
        except Exception:
            try: conn.rollback()
            except Exception: pass
            conn.close()
            raise
        logging.info(f"Day {day} closed by {user}: expected {expected:.2f}, "
                     f"counted {counted:.2f}, diff {diff:.2f}")
        if user:
            _audit(user, "day_close", "daily_closing", 0,
                   f"{day}: expected {expected:.2f} counted {counted:.2f} "
                   f"difference {diff:.2f} bank {bank_close:.2f}")
        return True, None
    except Exception as e:
        logging.error(f"close_day: {e}", exc_info=True)
        return False, str(e)


def _user_is_admin(conn, username):
    if not username:
        return False
    row = _one(conn, "SELECT role FROM users WHERE username=?", (username,))
    return bool(row and (row.get("role") or "").lower() == "admin")


def reopen_day(day, reason="", user="", is_admin=False):
    """ADMIN-only reopen of a closed day, with a mandatory audit reason.

    History is preserved: the last closure's closed_by/closed_at and counted
    figures remain, and every reopen is written to activity_log. Returns
    (True, None) or (False, error).
    """
    day = str(day)[:10]
    reason = (reason or "").strip()
    if not reason:
        return False, "A reason is required to reopen a closed day."
    try:
        _ensure_daily_closings_table()
        _ensure_journal_tables()
        conn = get_connection()
        try:
            conn.execute("BEGIN IMMEDIATE")
            check_legacy_transaction(conn)
            if not is_admin and not _user_is_admin(conn, user):
                conn.rollback(); conn.close()
                return False, "Only an ADMIN can reopen a closed day."
            row = _one(conn, """SELECT id, locked, closing_status
                                FROM daily_closings WHERE day=date(?)""",
                       (day,))
            if not row or ((row.get("closing_status") or "") != "Closed"
                           and not int(row.get("locked") or 0)):
                conn.rollback(); conn.close()
                return False, "Day is not closed."
            now = _now()
            conn.execute(
                """UPDATE daily_closings
                   SET closing_status='Open', locked=0,
                       reopened_by=?, reopened_at=?, reopen_reason=?
                   WHERE day=date(?)""",
                (user or "", now, reason, day))
            conn.commit()
            conn.close()
        except Exception:
            try: conn.rollback()
            except Exception: pass
            conn.close()
            raise
        logging.info(f"Day {day} reopened by {user}: {reason}")
        _audit(user or "unknown", "day_reopen", "daily_closing", 0,
               f"{day}: {reason}")
        return True, None
    except Exception as e:
        logging.error(f"reopen_day: {e}", exc_info=True)
        return False, str(e)


def get_closing_history(limit=60):
    """Most recent daily closings, newest business date first."""
    try:
        _ensure_journal_tables()
        conn = get_connection()
        try:
            lim = int(limit or 60)
        except (TypeError, ValueError):
            lim = 60
        rows = _rows(conn,
                     """SELECT * FROM daily_closings
                        ORDER BY day DESC LIMIT ?""", (lim,))
        conn.close()
        return rows
    except Exception as e:
        logging.error(f"get_closing_history: {e}")
        return []


def create_transfer(from_account, to_account, amount, date_str=None,
                    remarks="", created_by=""):
    """Move money between cash and bank using a journal entry only.

    ``from_account``/``to_account`` accept 'cash'/'bank' or a full
    account_code. Returns (journal_entry_id, None) or (None, error).
    """
    def _code(value):
        v = (value or "").strip()
        if v.lower() == "cash":
            return ACC_CASH
        if v.lower() == "bank":
            return ACC_BANK
        return v

    src = _code(from_account)
    dst = _code(to_account)
    if not src or not dst:
        return None, "Both source and destination accounts are required."
    if src == dst:
        return None, "Source and destination accounts must differ."
    if src not in (ACC_CASH, ACC_BANK) or dst not in (ACC_CASH, ACC_BANK):
        return None, "Transfers are supported between cash and bank only."
    try:
        amt = float(amount)
    except (TypeError, ValueError):
        return None, "Amount must be a number."
    amount_paise = _paise(amt)
    if amt <= 0:
        return None, "Amount must be greater than zero."
    if date_str and _refuses_locked_date(date_str):
        return None, f"Date {str(date_str)[:10]} falls in a locked closing period."
    txn_date = date_str or _now()
    label = "Cash to Bank" if src == ACC_CASH else "Bank to Cash"
    narr = f"{label} transfer"
    if remarks:
        narr += f" - {remarks}"
    try:
        _ensure_journal_tables()
        conn = get_connection()
        c = conn.cursor()
        # Look up account ID from account code
        acc_row = c.execute(
            "SELECT id FROM accounts WHERE account_code=?",
            (src,)
        ).fetchone()
        source_account_id = acc_row["id"] if acc_row else None
        
        try:
            conn.execute("BEGIN IMMEDIATE")
            # Calculate available balance from posted journal lines (source of truth)
            if source_account_id is not None:
                row = c.execute(
                    "SELECT SUM(jl.debit_amount - jl.credit_amount) as net_paise "
                    "FROM journal_lines jl "
                    "JOIN journal_entries je ON jl.journal_entry_id = je.id "
                    "WHERE jl.account_id = ? AND je.status = 'Posted'",
                    (source_account_id,)
                ).fetchone()
            else:
                row = None
            source_net_paise = row["net_paise"] if row and row["net_paise"] is not None else 0

            # Validate source has sufficient balance
            if source_net_paise < amount_paise:
                conn.rollback()
                conn.close()
                return None, (
                    f"Insufficient balance in account {src} "
                    f"(available: {source_net_paise // 100:.2f} rupees, "
                    f"requested: {amount_paise // 100:.2f} rupees)"
                )

            base = "TRF-" + datetime.now().strftime("%Y%m%d%H%M%S%f")
            jn = base
            n = 0
            while _one(conn, "SELECT id FROM journal_entries WHERE journal_number=?",
                       (jn,)):
                n += 1
                jn = f"{base}-{n}"
            lines = [
                {"account_code": dst, "debit_amount_paise": _paise(amt),
                 "description": narr},
                {"account_code": src, "credit_amount_paise": _paise(amt),
                 "description": narr},
            ]
            entry_id, err = _post_journal(
                conn, jn, txn_date, narr, lines,
                reference_type="transfer", reference_id=0,
                created_by=created_by or "", idempotent=False)
            if err:
                conn.rollback(); conn.close()
                return None, err
            conn.commit()
            conn.close()
        except Exception:
            try: conn.rollback()
            except Exception: pass
            conn.close()
            raise
        if created_by:
            _audit(created_by, "transfer_create", "journal", entry_id,
                   f"{label} {amt:.2f}")
        return entry_id, None
    except Exception as e:
        logging.error(f"create_transfer: {e}", exc_info=True)
        return None, str(e)


def _line_tax(conn, item_type, pid, subtotal):
    """GST for one bill line. Selling prices are treated as TAX-INCLUSIVE,
    so recording the breakup never changes bill totals or profit math:
    gst = subtotal - subtotal / (1 + rate/100). Returns (rate, gst)."""
    try:
        rate = 0.0
        if item_type == "product" and pid:
            row = _one(conn, "SELECT tax_rate FROM products WHERE id=?", (pid,))
            rate = float((row or {}).get("tax_rate", 0) or 0)
        elif item_type == "tempered_glass" and pid:
            row = _one(conn, "SELECT tax_rate FROM tempered_glass WHERE id=?", (pid,))
            rate = float((row or {}).get("tax_rate", 0) or 0)
        if rate > 0 and float(subtotal or 0) > 0:
            gst = _included_gst(subtotal, rate)
            return rate, gst
    except Exception as e:
        logging.error(f"_line_tax: {e}")
    return 0.0, 0.0


# ── ACTIVITY AUDIT LOG (v3.3) ─────────────────────────────────────────────
# Best-effort by design: logging must never break the operation it audits.

def log_activity(username, action, ref_type="", ref_id=0, details=""):
    """Record who did what. Never raises."""
    try:
        conn = get_connection()
        conn.execute(
            """INSERT INTO activity_log(username,action,ref_type,ref_id,details,ts)
               VALUES(?,?,?,?,?,?)""",
            (username or "", action or "", ref_type or "",
             int(ref_id or 0), details or "", _now()))
        conn.commit(); conn.close()
    except Exception as e:
        try:
            logging.error(f"log_activity: {e}")
        except Exception:
            pass


def _audit(*args, **kwargs):
    """Bulletproof audit wrapper for internal call sites.

    log_activity() already guards itself, but business operations must
    survive even a broken audit path — so every internal logging call
    goes through here, which swallows everything.
    """
    try:
        log_activity(*args, **kwargs)
    except Exception:
        pass


def get_activity_log(limit=200, search="", username=""):
    """Newest-first audit entries, optionally filtered."""
    try:
        conn = get_connection()
        sql = "SELECT * FROM activity_log WHERE 1=1"
        params = []
        if (username or "").strip():
            sql += " AND username=?"
            params.append(username.strip())
        if (search or "").strip():
            sql += " AND (action LIKE ? OR ref_type LIKE ? OR details LIKE ?)"
            params.extend([f"%{search.strip()}%"] * 3)
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(int(limit or 200))
        rows = _rows(conn, sql, params)
        conn.close()
        return rows
    except Exception as e:
        logging.error(f"get_activity_log: {e}")
        return []


# ── OPENING BALANCE (extended: cash, bank, stock, extra income) ──────────────
def get_opening_balance(month, year, *, _read_only=False):
    """Returns dict with cash_in_hand, bank_balance, stock_value, extra_income, and computed networth."""
    if not _read_only:
        _ensure_opening_balance_table()
    try:
        conn = get_connection(); c = conn.cursor()
        c.execute("""SELECT cash_in_hand, bank_balance, stock_value, extra_income
            FROM opening_balance WHERE month=? AND year=?""",
            (str(month).zfill(2), str(year)))
        row = c.fetchone(); conn.close()
        if not row:
            return None
        cash  = float(row["cash_in_hand"]  or 0)
        bank  = float(row["bank_balance"]  or 0)
        stock = float(row["stock_value"]   or 0)
        extra = float(row["extra_income"]  or 0)
        return {
            "cash_in_hand": cash,
            "bank_balance": bank,
            "stock_value":  stock,
            "extra_income": extra,
            "opening_networth": cash + bank + stock + extra,
        }
    except Exception as e:
        logging.error(f"get_opening_balance: {e}")
        if _read_only:
            raise
        return None

def set_opening_balance(month, year, cash_in_hand=0.0, bank_balance=0.0,
                        stock_value=0.0, extra_income=0.0):
    """Saves the 4 opening balance components. Returns True/False."""
    _ensure_opening_balance_table()
    try:
        conn = get_connection()
        conn.execute("""INSERT OR REPLACE INTO opening_balance
            (month, year, cash_in_hand, bank_balance, stock_value, extra_income)
            VALUES(?,?,?,?,?,?)""",
            (str(month).zfill(2), str(year),
             float(cash_in_hand), float(bank_balance),
             float(stock_value), float(extra_income)))
        conn.commit(); conn.close()
        return True
    except Exception as e:
        logging.error(f"set_opening_balance: {e}"); return False

def _ensure_opening_balance_table():
    conn = get_connection()
    conn.execute("""CREATE TABLE IF NOT EXISTS opening_balance (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        month         TEXT NOT NULL,
        year          TEXT NOT NULL,
        cash_in_hand  REAL DEFAULT 0.0,
        bank_balance  REAL DEFAULT 0.0,
        stock_value   REAL DEFAULT 0.0,
        extra_income  REAL DEFAULT 0.0,
        UNIQUE(month, year))""")
    # Migration: add new columns if table already existed with only cash_in_hand
    for col in ("bank_balance", "stock_value", "extra_income"):
        try:
            conn.execute(f"ALTER TABLE opening_balance ADD COLUMN {col} REAL DEFAULT 0.0")
        except:
            pass
    conn.commit(); conn.close()

def carry_forward_balance(from_month, from_year, to_month, to_year):
    """
    Copies closing balances from one month into the next month's opening
    balance. Extra income always resets to 0 for the new month.
    Returns True on success.
    """
    try:
        closing = get_closing_balance(from_month, from_year)
        return set_opening_balance(
            to_month, to_year,
            cash_in_hand=closing["cash_balance"],
            bank_balance=closing["bank_balance"],
            stock_value=closing["stock_value"],
            extra_income=0.0)
    except Exception as e:
        logging.error(f"carry_forward_balance: {e}")
        return False


# ── EXTRA INCOME ──────────────────────────────────────────────────────────────
def add_extra_income(amount, payment_mode="Cash", source="", remarks="", date=None, created_by=""):
    _ensure_financial_tables()
    _ensure_daily_closings_table()
    now = date or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = get_connection()
    try:
        # IMMEDIATE serializes this posting against close_day()/
        # lock_daily_closing() before the lock is checked.
        conn.execute("BEGIN IMMEDIATE")
        check_legacy_transaction(conn)
        locked = _locked_day_error(conn, now)
        if locked:
            conn.rollback()
            raise LockedDayError(locked)
        cur = conn.execute(
            """INSERT INTO extra_income(date, amount, payment_mode, source, remarks)
               VALUES(?,?,?,?,?)""",
            (now, float(amount), payment_mode, source, remarks))
        eid = cur.lastrowid
        _ensure_party_ledger_table(conn)
        _post_party_txn(conn, "income", 0, "extra_income", eid,
                        credit=float(amount or 0), payment_mode=payment_mode,
                        account=_account_for_mode(payment_mode),
                        txn_date=now, created_by=created_by or "",
                        ref=(source or remarks or f"EXTRA-{eid}")[:80])
        _post_income_journal(conn, eid, amount, payment_mode, source, now,
                             created_by=created_by or "")
        conn.commit()
        conn.close()
        return True
    except LockedDayError:
        try: conn.close()
        except Exception: pass
        raise
    except Exception as e:
        try: conn.rollback()
        except Exception: pass
        try: conn.close()
        except Exception: pass
        logging.error(f"add_extra_income: {e}")
        return False


def get_extra_income_for_month(month, year):
    """Returns dict: {cash, bank, total}."""
    _ensure_financial_tables()
    try:
        conn = get_connection()
        c = conn.cursor()
        period = f"{year}-{str(month).zfill(2)}"
        c.execute(
            """SELECT COALESCE(payment_mode,'Cash') AS mode,
               COALESCE(SUM(amount),0) AS total
               FROM extra_income
               WHERE strftime('%Y-%m', date)=?
               GROUP BY mode""",
            (period,))
        cash = bank = 0.0
        for r in c.fetchall():
            if r[0] == "Cash":
                cash = float(r[1])
            elif r[0] in ("UPI", "Bank"):
                bank = float(r[1])
        conn.close()
        return {"cash": cash, "bank": bank, "total": cash + bank}
    except Exception as e:
        logging.error(f"get_extra_income_for_month: {e}")
        return {"cash": 0.0, "bank": 0.0, "total": 0.0}


def get_all_extra_income(month=None, year=None):
    _ensure_financial_tables()
    try:
        conn = get_connection()
        c = conn.cursor()
        sql = "SELECT * FROM extra_income WHERE 1=1"
        params = []
        if month and year:
            sql += " AND strftime('%Y-%m', date)=?"
            params.append(f"{year}-{str(month).zfill(2)}")
        sql += " ORDER BY date DESC"
        c.execute(sql, params)
        rows = c.fetchall()
        conn.close()
        cols = ["id", "date", "amount", "payment_mode", "source", "remarks"]
        return [dict(zip(cols, r)) for r in rows]
    except Exception as e:
        logging.error(f"get_all_extra_income: {e}")
        return []


def delete_extra_income(income_id):
    _ensure_daily_closings_table()
    conn = get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        check_legacy_transaction(conn)
        row = _one(conn, "SELECT date FROM extra_income WHERE id=?", (income_id,))
        locked = _locked_day_error(conn, (row or {}).get("date"))
        if locked:
            conn.rollback()
            raise LockedDayError(locked)
        _void_journal(conn, "extra_income", income_id, "Other income deleted")
        # Remove the party_transactions row created by _post_party_txn
        conn.execute(
            """DELETE FROM party_transactions
               WHERE party_type='income' AND voucher_type='extra_income'
                 AND voucher_id=?""",
            (income_id,)
        )
        conn.execute("DELETE FROM extra_income WHERE id=?", (income_id,))
        conn.commit()
        conn.close()
        return True
    except LockedDayError:
        try: conn.close()
        except Exception: pass
        raise
    except Exception as e:
        try: conn.rollback()
        except Exception: pass
        try: conn.close()
        except Exception: pass
        logging.error(f"delete_extra_income: {e}")
        return False


# ── CASH / BANK FLOW BREAKDOWN ────────────────────────────────────────────────
def get_purchases_by_payment_mode(month, year):
    """Returns dict {cash, bank, total} of purchase spend for the month."""
    _ensure_financial_tables()
    try:
        conn = get_connection()
        c = conn.cursor()
        period = f"{year}-{str(month).zfill(2)}"
        c.execute(
            """SELECT COALESCE(payment_mode,'Cash') AS mode,
               COALESCE(SUM(total_amount),0) AS total
               FROM purchases
               WHERE strftime('%Y-%m', purchase_date)=?
               GROUP BY mode""",
            (period,))
        cash = bank = 0.0
        for r in c.fetchall():
            if r[0] == "Cash":
                cash = float(r[1])
            elif r[0] in ("UPI", "Bank"):
                bank = float(r[1])
        conn.close()
        return {"cash": cash, "bank": bank, "total": cash + bank}
    except Exception as e:
        logging.error(f"get_purchases_by_payment_mode: {e}")
        return {"cash": 0.0, "bank": 0.0, "total": 0.0}


def get_expenses_by_payment_mode(month, year):
    """Returns dict {cash, bank, total} of expenses for the month."""
    _ensure_financial_tables()
    try:
        conn = get_connection()
        c = conn.cursor()
        period = f"{year}-{str(month).zfill(2)}"
        c.execute(
            """SELECT COALESCE(payment_mode,'Cash') AS mode,
               COALESCE(SUM(amount),0) AS total
               FROM expenses
               WHERE strftime('%Y-%m', date)=?
               GROUP BY mode""",
            (period,))
        cash = bank = 0.0
        for r in c.fetchall():
            if r[0] == "Cash":
                cash = float(r[1])
            elif r[0] in ("UPI", "Bank"):
                bank = float(r[1])
        conn.close()
        return {"cash": cash, "bank": bank, "total": cash + bank}
    except Exception as e:
        logging.error(f"get_expenses_by_payment_mode: {e}")
        return {"cash": 0.0, "bank": 0.0, "total": 0.0}


# ── CURRENT CASH / BANK / NET WORTH (live) ────────────────────────────────────
def _sales_totals(month, year):
    """Returns (cash_sales, upi_sales) for the month, handling split (Cash+UPI) payments."""
    period = f"{year}-{str(month).zfill(2)}"
    conn = get_connection()
    try:
        rows = _rows(conn, """
            SELECT COALESCE(payment_mode,'Cash') AS mode,
                   COALESCE(SUM(COALESCE(cash_amount,0)),0) AS cash_amt,
                   COALESCE(SUM(COALESCE(upi_amount,0)),0) AS upi_amt,
                   COALESCE(SUM(total_amount),0) AS total
            FROM bills
            WHERE strftime('%Y-%m', bill_date)=?
              AND (deleted IS NULL OR deleted=0)
            GROUP BY mode""", (period,))
    finally:
        conn.close()
    cash = upi = 0.0
    for r in rows:
        mode = r["mode"]
        if mode == "Cash":
            cash += float(r["cash_amt"]) or float(r["total"])
        elif mode == "UPI":
            upi += float(r["upi_amt"]) or float(r["total"])
        elif mode == "Cash+UPI":
            cash += float(r["cash_amt"])
            upi += float(r["upi_amt"])
    return cash, upi


def get_current_cash(month, year):
    """
    Cash In Hand = Opening Cash + Cash Sales + Extra Income(Cash)
                   - Cash Purchases - Cash Expenses
    """
    try:
        ob = get_opening_balance(month, year) or {}
        opening = ob.get("cash_in_hand", 0.0)

        cash_sales, _ = _sales_totals(month, year)

        extra   = get_extra_income_for_month(month, year)
        purch   = get_purchases_by_payment_mode(month, year)
        expense = get_expenses_by_payment_mode(month, year)

        return (opening + cash_sales + extra["cash"]
                - purch["cash"] - expense["cash"])
    except Exception as e:
        logging.error(f"get_current_cash: {e}")
        return 0.0


def get_current_bank(month, year):
    """
    Bank Balance = Opening Bank + UPI Sales + Extra Income(Bank)
                   - Bank Purchases - Bank Expenses
    """
    try:
        ob = get_opening_balance(month, year) or {}
        opening = ob.get("bank_balance", 0.0)

        _, upi_sales = _sales_totals(month, year)

        extra   = get_extra_income_for_month(month, year)
        purch   = get_purchases_by_payment_mode(month, year)
        expense = get_expenses_by_payment_mode(month, year)

        return (opening + upi_sales + extra["bank"]
                - purch["bank"] - expense["bank"])
    except Exception as e:
        logging.error(f"get_current_bank: {e}")
        return 0.0


def get_net_worth(month, year):
    """Net Worth = Cash in Hand + Cash in Bank + Stock Value."""
    try:
        cash  = get_current_cash(month, year)
        bank  = get_current_bank(month, year)
        stock = get_stock_value()
        return cash + bank + stock
    except Exception as e:
        logging.error(f"get_net_worth: {e}")
        return 0.0


def get_closing_balance(month, year):
    """
    Returns dict with all closing figures for the month — used both by
    the Balance tab display and by carry_forward_balance().
    """
    cash  = get_current_cash(month, year)
    bank  = get_current_bank(month, year)
    stock = get_stock_value()
    return {
        "cash_balance": cash,
        "bank_balance": bank,
        "stock_value":  stock,
        "net_worth":    cash + bank + stock,
    }


def get_current_balance(month, year):
    """
    Full live snapshot used by the Balance tab.
    Returns dict with every figure required by the new dashboard cards.
    """
    try:
        ob = get_opening_balance(month, year) or {
            "cash_in_hand": 0.0, "bank_balance": 0.0,
            "stock_value": 0.0, "extra_income": 0.0,
        }

        period = f"{year}-{str(month).zfill(2)}"
        conn = get_connection()
        c = conn.cursor()
        cash_sales, upi_sales = _sales_totals(month, year)
        conn.close()

        extra_income = get_extra_income_for_month(month, year)
        purchases    = get_purchases_by_payment_mode(month, year)
        expenses     = get_expenses_by_payment_mode(month, year)

        opening_net_worth = (ob["cash_in_hand"] + ob["bank_balance"]
                     + ob["stock_value"] + ob["extra_income"])

        cash_balance = get_current_cash(month, year)
        bank_balance = get_current_bank(month, year)
        stock_value  = get_stock_value()
        net_worth=(
            cash_balance
            +
            bank_balance
            +
            stock_value
            )
        # Profit (this month) = pure sale margin, independent of expenses.
        # Expenses already reduce Net Worth (via cash balance), so they are
        # NOT subtracted again here — these are two separate metrics.
        conn2 = get_connection()
        c2 = conn2.cursor()

        c2.execute(
            "SELECT COALESCE(SUM(total_profit),0) FROM bills WHERE strftime('%Y-%m', bill_date)=?",
            (period,))
        sales_profit = float(c2.fetchone()[0])

        c2.execute(
            """SELECT COALESCE(SUM(amount),0) FROM services
               WHERE strftime('%Y-%m', date)=? AND status='Completed'""",
            (period,))
        service_profit = float(c2.fetchone()[0])

        c2.execute(
            "SELECT COALESCE(SUM(commission),0) FROM recharge_records WHERE strftime('%Y-%m', date)=?",
            (period,))
        recharge_profit = float(c2.fetchone()[0])

        conn2.close()

        profit = sales_profit + service_profit + recharge_profit

        return {
            "opening_cash":         ob["cash_in_hand"],
            "opening_bank":         ob["bank_balance"],
            "opening_stock":        ob["stock_value"],
            "opening_extra_income": ob["extra_income"],
            "opening_net_worth":    opening_net_worth,

            "cash_sales":   cash_sales,
            "upi_sales":    upi_sales,
            "extra_income": extra_income["total"],

            "purchase_total": purchases["total"],
            "purchase_cash":  purchases["cash"],
            "purchase_bank":  purchases["bank"],

            "expense_total": expenses["total"],
            "expense_cash":  expenses["cash"],
            "expense_bank":  expenses["bank"],

            "cash_balance": cash_balance,
            "bank_balance": bank_balance,
            "stock_value":  stock_value,
            "net_worth":    net_worth,
            "profit":       profit,

            # Backward-compat keys (old widget code used these names)
            "opening":   ob["cash_in_hand"],
            "expenses":  expenses["total"],
            "purchases": purchases["total"],
            "current":   cash_balance,
        }
    except Exception as e:
        logging.error(f"get_current_balance: {e}")
        return {
            "opening_cash": 0, "opening_bank": 0, "opening_stock": 0,
            "opening_extra_income": 0, "opening_net_worth": 0,
            "cash_sales": 0, "upi_sales": 0, "extra_income": 0,
            "purchase_total": 0, "purchase_cash": 0, "purchase_bank": 0,
            "expense_total": 0, "expense_cash": 0, "expense_bank": 0,
            "cash_balance": 0, "bank_balance": 0, "stock_value": 0,
            "net_worth": 0, "profit": 0,
            "opening": 0, "expenses": 0, "purchases": 0, "current": 0,
        }


# ── MONTHLY FINANCIAL SNAPSHOT (saved summary row) ────────────────────────────
def save_monthly_financial_snapshot(month, year):
    """
    Computes and stores (or updates) the monthly_financials row for the
    given month. Call this whenever you want to 'lock in' a month's
    numbers (e.g. on export, or at month end).
    """
    _ensure_financial_tables()
    try:
        bal = get_current_balance(month, year)
        conn = get_connection()
        conn.execute(
            """INSERT OR REPLACE INTO monthly_financials
               (month, year, opening_cash, opening_bank, opening_stock,
                opening_extra_income, cash_sales, upi_sales, purchase_total,
                expense_total, cash_balance, bank_balance, stock_value, net_worth)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (str(month).zfill(2), str(year),
             bal["opening_cash"], bal["opening_bank"], bal["opening_stock"],
             bal["opening_extra_income"], bal["cash_sales"], bal["upi_sales"],
             bal["purchase_total"], bal["expense_total"],
             bal["cash_balance"], bal["bank_balance"],
             bal["stock_value"], bal["net_worth"]))
        conn.commit()
        conn.close()
        return True
    except Exception as e:
        logging.error(f"save_monthly_financial_snapshot: {e}")
        return False


def get_monthly_financial_summary(month, year):
    """Returns the saved monthly_financials row as a dict, or None."""
    _ensure_financial_tables()
    try:
        conn = get_connection()
        c = conn.cursor()
        c.execute(
            "SELECT * FROM monthly_financials WHERE month=? AND year=?",
            (str(month).zfill(2), str(year)))
        row = c.fetchone()
        conn.close()
        if not row:
            return None
        cols = [d[0] for d in c.description]
        return dict(zip(cols, row))
    except Exception as e:
        logging.error(f"get_monthly_financial_summary: {e}")
        return None


def get_all_monthly_financials():
    """Returns list of all saved monthly summaries, most recent first."""
    _ensure_financial_tables()
    try:
        conn = get_connection()
        c = conn.cursor()
        c.execute(
            "SELECT * FROM monthly_financials ORDER BY year DESC, month DESC")
        rows = c.fetchall()
        cols = [d[0] for d in c.description]
        conn.close()
        return [dict(zip(cols, r)) for r in rows]
    except Exception as e:
        logging.error(f"get_all_monthly_financials: {e}")
        return []


# ── INCOME BREAKDOWN (recharge + service, used in Excel export) ──────────────
def get_recharge_total_for_month(month, year):
    try:
        conn = get_connection()
        c = conn.cursor()
        period = f"{year}-{str(month).zfill(2)}"
        c.execute(
            """SELECT COALESCE(SUM(amount),0) FROM recharge_records
               WHERE strftime('%Y-%m', date)=?""",
            (period,))
        row = c.fetchone()
        conn.close()
        return float(row[0]) if row else 0.0
    except Exception as e:
        logging.error(f"get_recharge_total_for_month: {e}")
        return 0.0

def get_service_total_for_month(month, year):
    try:
        conn = get_connection()
        c = conn.cursor()
        period = f"{year}-{str(month).zfill(2)}"
        c.execute(
            """SELECT COALESCE(SUM(amount),0) FROM services
               WHERE strftime('%Y-%m', date)=? AND status='Completed'""",
            (period,))
        row = c.fetchone()
        conn.close()
        return float(row[0]) if row else 0.0
    except Exception as e:
        logging.error(f"get_service_total_for_month: {e}")
        return 0.0


def get_purchases_by_category_for_month(month, year):
    """Returns [(category, total)] for purchases this month."""
    try:
        conn = get_connection()
        c = conn.cursor()
        period = f"{year}-{str(month).zfill(2)}"
        c.execute(
            """SELECT COALESCE(category,'Other') AS cat,
               COALESCE(SUM(total_amount),0) AS total
               FROM purchases
               WHERE strftime('%Y-%m', purchase_date)=?
               GROUP BY cat ORDER BY total DESC""",
            (period,))
        rows = c.fetchall()
        conn.close()
        return [(r[0], float(r[1])) for r in rows]
    except Exception as e:
        logging.error(f"get_purchases_by_category_for_month: {e}")
        return []


def get_expenses_by_category_for_month(month, year):
    """Returns [(category, total)] for expenses this month."""
    try:
        conn = get_connection()
        c = conn.cursor()
        period = f"{year}-{str(month).zfill(2)}"
        c.execute(
            """SELECT category, COALESCE(SUM(amount),0) AS total
               FROM expenses
               WHERE strftime('%Y-%m', date)=?
               GROUP BY category ORDER BY total DESC""",
            (period,))
        rows = c.fetchall()
        conn.close()
        return [(r[0], float(r[1])) for r in rows]
    except Exception as e:
        logging.error(f"get_expenses_by_category_for_month: {e}")
        return []


def get_today_sales_total():
    """Returns today's sales total amount from bills."""
    try:
        conn = get_connection()
        row = _one(conn, "SELECT COALESCE(SUM(total_amount), 0.0) as total FROM bills WHERE date(bill_date) = date('now', 'localtime')")
        conn.close()
        return float(row["total"]) if row else 0.0
    except Exception as e:
        logging.error(f"get_today_sales_total: {e}")
        return 0.0


def get_low_stock_count():
    """Returns count of low stock items in inventory."""
    try:
        conn = get_connection()
        row = _one(conn, "SELECT COUNT(*) as cnt FROM products WHERE quantity <= low_stock_threshold")
        conn.close()
        return int(row["cnt"]) if row else 0
    except Exception as e:
        logging.error(f"get_low_stock_count: {e}")
        return 0


def get_today_expenses_total():
    """Returns today's total expenses."""
    try:
        conn = get_connection()
        row = _one(conn, "SELECT COALESCE(SUM(amount), 0.0) as total FROM expenses WHERE date(date) = date('now', 'localtime')")
        conn.close()
        return float(row["total"]) if row else 0.0
    except Exception as e:
        logging.error(f"get_today_expenses_total: {e}")
        return 0.0# ── TEMPERED GLASS STOCK ─────────────────────────────────────────────
def deduct_tempered_glass_stock(glass_id, qty):
    """Deduct stock from tempered glass. Returns True on success, False if insufficient stock."""
    conn = get_connection()
    row = _one(conn, "SELECT quantity FROM tempered_glass WHERE id=?", (glass_id,))
    if not row or row["quantity"] < qty:
        conn.close()
        return False
    conn.execute("UPDATE tempered_glass SET quantity=quantity-? WHERE id=?", (qty, glass_id))
    conn.execute(
        "INSERT INTO stock_history (item_type, source_table, source_id, product_name, change_qty, balance_after, reason, ref_type, ref_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ("tempered_glass", "tempered_glass", glass_id, f"Glass #{glass_id}", qty, row["quantity"] - qty, "Sale", "sale", glass_id)
    )
    conn.commit(); conn.close()
    return True

def add_tempered_glass_stock(glass_id, qty):
    """Add stock to tempered glass (for purchases)."""
    conn = get_connection()
    row = _one(conn, "SELECT quantity FROM tempered_glass WHERE id=?", (glass_id,))
    if not row:
        conn.close()
        return False
    conn.execute("UPDATE tempered_glass SET quantity=quantity+? WHERE id=?", (qty, glass_id))
    conn.execute(
        "INSERT INTO stock_history (item_type, source_table, source_id, product_name, change_qty, balance_after, reason, ref_type, ref_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ("tempered_glass", "tempered_glass", glass_id, f"Glass #{glass_id}", qty, row["quantity"] + qty, "Purchase", "purchase", glass_id)
    )
    conn.commit(); conn.close()
    return True

def record_tempered_glass_stock_history(glass_id, change_qty, reason, ref_type="sale"):
    """Record a stock history entry for tempered glass."""
    conn = get_connection()
    row = _one(conn, "SELECT quantity FROM tempered_glass WHERE id=?", (glass_id,))
    balance_after = row["quantity"] + change_qty if row else change_qty
    conn.execute(
        "INSERT INTO stock_history (item_type, source_table, source_id, product_name, change_qty, balance_after, reason, ref_type, ref_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ("tempered_glass", "tempered_glass", glass_id, f"Glass #{glass_id}", change_qty, balance_after, reason, ref_type, glass_id)
    )
    conn.execute("UPDATE tempered_glass SET quantity=? WHERE id=?", (balance_after, glass_id))
    conn.commit(); conn.close()

def get_tempered_glass_quantity(glass_id):
    """Get current quantity of tempered glass."""
    conn = get_connection()
    row = _one(conn, "SELECT quantity FROM tempered_glass WHERE id=?", (glass_id,))
    conn.close()
    return row["quantity"] if row else 0

def get_low_stock_tempered_glass(threshold=5):
    """Get tempered glass items below the low-stock threshold."""
    conn = get_connection()
    rows = _rows(conn, "SELECT * FROM tempered_glass WHERE quantity<=? ORDER BY quantity", (threshold,))
    conn.close()
    return rows

def update_tempered_glass_quantity(glass_id, new_qty):
    """Set quantity of tempered glass to a new value."""
    conn = get_connection()
    old_row = _one(conn, "SELECT quantity FROM tempered_glass WHERE id=?", (glass_id,))
    change = new_qty - (old_row["quantity"] if old_row else 0)
    conn.execute("UPDATE tempered_glass SET quantity=? WHERE id=?", (new_qty, glass_id))
    conn.execute(
        "INSERT INTO stock_history (item_type, source_table, source_id, product_name, change_qty, balance_after, reason, ref_type, ref_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ("tempered_glass", "tempered_glass", glass_id, f"Glass #{glass_id}", change, new_qty, "Adjustment", "adjustment", glass_id)
    )
    conn.commit(); conn.close()


# Desktop legacy entry points cannot be used by a stock-only session. The stock
# workspace uses its own capability-checked projections and atomic operations.
from authorization import protect_desktop_database, check_legacy_transaction
protect_desktop_database(globals())
