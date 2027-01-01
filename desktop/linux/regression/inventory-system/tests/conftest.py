import datetime
import os
import sys

import pytest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE not in sys.path:
    sys.path.insert(0, BASE)

os.environ.setdefault("MPLBACKEND", "Agg")

import database as db


def post_opening_balance(db, party_type, party_id, amount):
    """Post opening balance journal entry for a party so that
    get_customer_dues()/get_supplier_dues() return the canonical value.

    Customer: Debit AR, Credit Owner Capital
    Supplier: Debit Owner Capital, Credit AP

    Uses integer paise throughout.
    """
    conn = db.get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cur = conn.execute(
            """INSERT INTO journal_entries(journal_number, transaction_date,
               narration, reference_type, reference_id, status,
               created_by, created_at)
               VALUES(?, ?, ?, ?, ?, 'Posted', 'system', ?)""",
            (f"OPEN-{party_type}-{party_id}", now[:10],
             f"Opening balance for {party_type} {party_id}",
             "opening_balance", party_id, now))
        entry_id = cur.lastrowid
        ar_id = conn.execute(
            "SELECT id FROM accounts WHERE account_code=?", (db.ACC_AR,)).fetchone()["id"]
        ap_id = conn.execute(
            "SELECT id FROM accounts WHERE account_code=?", (db.ACC_AP,)).fetchone()["id"]
        cap_id = conn.execute(
            "SELECT id FROM accounts WHERE account_code=?", (db.ACC_CAPITAL,)).fetchone()["id"]
        if party_type == "customer":
            conn.execute(
                """INSERT INTO journal_lines(journal_entry_id, account_id,
                   debit_amount, credit_amount, party_type, party_id,
                   description)
                   VALUES(?, ?, ?, 0, ?, ?, 'Opening balance')""",
                (entry_id, ar_id, db._paise(amount), party_type, party_id))
            conn.execute(
                """INSERT INTO journal_lines(journal_entry_id, account_id,
                   debit_amount, credit_amount, party_type, party_id,
                   description)
                   VALUES(?, ?, 0, ?, '', 0, 'Opening balance')""",
                (entry_id, cap_id, db._paise(amount)))
        elif party_type == "supplier":
            conn.execute(
                """INSERT INTO journal_lines(journal_entry_id, account_id,
                   debit_amount, credit_amount, party_type, party_id,
                   description)
                   VALUES(?, ?, 0, ?, ?, ?, 'Opening balance')""",
                (entry_id, cap_id, db._paise(amount), party_type, party_id))
            conn.execute(
                """INSERT INTO journal_lines(journal_entry_id, account_id,
                   debit_amount, credit_amount, party_type, party_id,
                   description)
                   VALUES(?, ?, 0, ?, ?, ?, 'Opening balance')""",
                (entry_id, ap_id, db._paise(amount), party_type, party_id))
        conn.commit()
    finally:
        conn.close()


ALL_TABLES = [
    "lot_movements", "stock_lots", "tracking_modes",
    "purchase_receipt_requests","goods_receipts","purchase_order_lines","purchase_orders","purchase_tax",
    "warehouse_moves","warehouse_balances",
    "sales_order_dispatch_lines","sales_order_dispatches","sales_order_events", "sales_orders",
    "bill_items", "bills", "sales", "stock_history", "bill_returns",
    "bill_counters", "products", "tempered_glass", "glass_compatibility",
    "customers", "suppliers", "purchases", "recharge_records", "expenses",
    "damage_returns", "monthly_accounts", "xerox_bills", "opening_balance",
    "bank_transactions", "extra_income", "monthly_financials", "services",
    "party_transactions",
    "customer_receipts", "supplier_payments", "purchase_returns",
    "customer_receipt_allocations", "supplier_payment_allocations",
    "daily_closings", "service_parts", "activity_log",
    "journal_entries", "journal_lines",
]


@pytest.fixture(scope="session")
def db_session(tmp_path_factory):
    """Initialize database on a throwaway temp file for the whole test run."""
    tmp = tmp_path_factory.mktemp("data")
    db.DB_PATH = str(tmp / "test_inventory.db")
    db.BACKUP_DIR = str(tmp / "backups")
    os.makedirs(db.BACKUP_DIR, exist_ok=True)
    db.initialize_database()
    yield db


@pytest.fixture()
def db_clean(db_session):
    """Wipe all data rows before each test (keep schema + default admin)."""
    conn = db.get_connection()
    for table in ALL_TABLES:
        conn.execute(f"DELETE FROM {table}")
    conn.commit()
    conn.close()
    yield db


@pytest.fixture(scope="session")
def app_root():
    """A withdrawn CTk root usable by UI construction tests."""
    import customtkinter as ctk

    root = ctk.CTk()
    root.withdraw()
    yield root
    try:
        root.destroy()
    except Exception:
        pass


def _make_bill_item(product, qty=1, price=None, item_type="product"):
    sell = price if price is not None else float(product["selling_price"])
    return {
        "item_type": item_type,
        "source_table": "products" if item_type == "product" else item_type,
        "product_id": product["id"],
        "product_code": product.get("product_code", ""),
        "product_name": product["name"],
        "category": product.get("category", ""),
        "quantity": qty,
        "purchase_price": float(product.get("purchase_price", 0)),
        "selling_price": sell,
        "mrp": float(product.get("mrp", sell)),
    }
