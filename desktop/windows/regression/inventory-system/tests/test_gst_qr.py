"""GST-ready fields + invoice split + UPI QR tests (v3.3 Feature 11).

Selling prices are tax-INCLUSIVE: recording the CGST/SGST breakup must
never change bill totals or profit. QR appears only for UPI-involved
bills when a shop UPI ID is configured.
"""
import os

from tests.conftest import _make_bill_item


def _taxed_product(db_clean, rate=18.0, hsn="8528"):
    pid = db_clean.add_product("GST Gadget", "Accessories", 10, 100.0,
                               118.0, mrp=130.0, product_code="PC-GST",
                               tax_rate=rate, hsn=hsn)
    return db_clean.get_product_by_id(pid)


def _taxed_glass(db_clean, rate=12.0):
    gid = db_clean.add_glass("GST Glass", "TG-GST", 10, 50.0, 112.0,
                             "GlassCo", tax_rate=rate, hsn="7007")
    return db_clean.get_glass_by_id(gid)


# ── persistence ─────────────────────────────────────────────────────────────

def test_tax_hsn_persisted(db_clean):
    prod = _taxed_product(db_clean, rate=18.0, hsn="8528")
    assert prod["tax_rate"] == 18.0
    assert prod["hsn"] == "8528"
    glass = _taxed_glass(db_clean, rate=12.0)
    assert glass["tax_rate"] == 12.0
    assert glass["hsn"] == "7007"


def test_tax_defaults_zero(db_clean):
    pid = db_clean.add_product("Plain Cover", "Accessories", 5, 10.0, 20.0,
                               product_code="PC-PLAIN")
    prod = db_clean.get_product_by_id(pid)
    assert float(prod.get("tax_rate", 0) or 0) == 0.0
    # update without tax kwargs preserves existing rate
    db_clean.update_product(pid, "Plain Cover", "Accessories", 5, 10.0, 20.0,
                            tax_rate=5.0)
    assert db_clean.get_product_by_id(pid)["tax_rate"] == 5.0
    db_clean.update_product(pid, "Plain Cover", "Accessories", 5, 10.0, 20.0)
    assert db_clean.get_product_by_id(pid)["tax_rate"] == 5.0


# ── bill lines carry the breakup, totals untouched ──────────────────────────

def test_bill_lines_store_gst_without_changing_totals(db_clean):
    prod = _taxed_product(db_clean, rate=18.0)
    glass = _taxed_glass(db_clean, rate=12.0)
    items = [_make_bill_item(prod, qty=1),
             {"item_type": "tempered_glass", "source_table": "tempered_glass",
              "product_id": glass["id"],
              "product_code": glass.get("product_code", ""),
              "product_name": glass["glass_name"],
              "glass_number": glass.get("glass_number", ""),
              "category": "Tempered Glass", "quantity": 1,
              "purchase_price": float(glass.get("purchase_price", 0)),
              "selling_price": float(glass.get("selling_price", 0))}]
    bill_id, err = db_clean.create_bill("GST Buyer", items, "Cash",
                                        cash_amount=230.0)
    assert err is None, err
    lines = db_clean.get_bill_items(bill_id)
    by_type = {l["item_type"]: l for l in lines}
    # 118 @18% inclusive -> gst 18.00 ; 112 @12% inclusive -> gst 12.00
    assert by_type["product"]["tax_rate"] == 18.0
    assert by_type["product"]["gst_amount"] == 18.0
    assert by_type["tempered_glass"]["tax_rate"] == 12.0
    assert by_type["tempered_glass"]["gst_amount"] == 12.0
    conn = db_clean.get_connection()
    bill = conn.execute("SELECT total_amount, total_profit FROM bills"
                        " WHERE bill_id=?", (bill_id,)).fetchone()
    conn.close()
    assert bill[0] == 230.0
    assert bill[1] == (118.0 - 100.0) + (112.0 - 50.0)


def test_zero_rate_lines_store_zero_gst(db_clean):
    pid = db_clean.add_product("Plain Cover", "Accessories", 5, 10.0, 20.0,
                               product_code="PC-PLAIN2")
    prod = db_clean.get_product_by_id(pid)
    bill_id, err = db_clean.create_bill(
        "Walk-in", [_make_bill_item(prod, qty=1)], "Cash", cash_amount=20.0)
    assert err is None, err
    lines = db_clean.get_bill_items(bill_id)
    assert lines[0]["tax_rate"] == 0.0
    assert lines[0]["gst_amount"] == 0.0


def test_return_mirrors_negative_gst(db_clean):
    prod = _taxed_product(db_clean, rate=18.0)
    bill_id, err = db_clean.create_bill(
        "GST Buyer", [_make_bill_item(prod, qty=2)], "Cash",
        cash_amount=236.0)
    assert err is None, err
    items = db_clean.get_bill_items(bill_id)
    ret = dict(items[0])
    ret["quantity"] = 1
    ret_id, err = db_clean.add_bill_return(bill_id, [ret], "defect", 118.0)
    assert err is None, err
    rlines = db_clean.get_bill_items(ret_id)
    assert rlines[0]["tax_rate"] == 18.0
    assert rlines[0]["gst_amount"] == -18.0


def test_return_uses_original_tax_rate_after_product_rate_changes(db_clean):
    prod = _taxed_product(db_clean, rate=18.0)
    bill_id, error = db_clean.create_bill(
        "GST Buyer", [_make_bill_item(prod, qty=2)], "Cash", cash_amount=236.0
    )
    assert error is None
    conn = db_clean.get_connection()
    try:
        conn.execute("UPDATE products SET tax_rate=5 WHERE id=?", (prod["id"],))
        conn.commit()
    finally:
        conn.close()
    line = dict(db_clean.get_bill_items(bill_id)[0])
    line["quantity"] = 1
    return_id, error = db_clean.add_bill_return(bill_id, [line], "defect", 118.0)
    assert error is None
    returned = db_clean.get_bill_items(return_id)[0]
    assert returned["tax_rate"] == 18.0
    assert returned["gst_amount"] == -18.0


# ── invoice rendering ───────────────────────────────────────────────────────

def _bill_with_gst(db_clean):
    prod = _taxed_product(db_clean, rate=18.0)
    bill_id, err = db_clean.create_bill(
        "GST Buyer", [_make_bill_item(prod, qty=1)], "UPI",
        upi_amount=118.0)
    assert err is None, err
    bills = [b for b in db_clean.get_all_bills() if b["bill_id"] == bill_id]
    return bills[0], db_clean.get_bill_items(bill_id)


def _pdf_text(path):
    from pypdf import PdfReader

    try:
        reader = PdfReader(path)
        return "\n".join((p.extract_text() or "") for p in reader.pages)
    except Exception:
        return ""


def test_invoice_shows_gst_split_and_gstin(db_clean, tmp_path, monkeypatch):
    import invoice_generator as ig
    import settings_manager as cfg

    pytest = __import__("pytest")
    try:
        import pypdf  # noqa: F401
    except ImportError:
        pytest.skip("pypdf not installed")
    monkeypatch.setattr(cfg, "get",
                        lambda k, d=None: {"shop_gst": "33ABCDE1234F1Z5"}.get(k, d))
    bill, items = _bill_with_gst(db_clean)
    ig.INVOICE_DIR = str(tmp_path)
    path = ig.generate_cash_bill(bill, items, "GST Buyer")
    assert path.endswith(".pdf")
    text = _pdf_text(path)
    assert "GSTIN" in text
    assert "CGST" in text and "SGST" in text
    assert "9.00" in text  # 118 @18% -> 18 total -> 9.00 + 9.00


def test_invoice_no_gst_block_without_rates(db_clean, tmp_path, monkeypatch):
    import invoice_generator as ig
    import settings_manager as cfg

    pytest = __import__("pytest")
    try:
        import pypdf  # noqa: F401
    except ImportError:
        pytest.skip("pypdf not installed")
    monkeypatch.setattr(cfg, "get", lambda k, d=None: d)
    pid = db_clean.add_product("Plain Cover", "Accessories", 5, 10.0, 20.0,
                               product_code="PC-PLAIN3")
    prod = db_clean.get_product_by_id(pid)
    bill_id, err = db_clean.create_bill(
        "Walk-in", [_make_bill_item(prod, qty=1)], "Cash", cash_amount=20.0)
    assert err is None, err
    bills = [b for b in db_clean.get_all_bills() if b["bill_id"] == bill_id]
    ig.INVOICE_DIR = str(tmp_path)
    path = ig.generate_cash_bill(bills[0], db_clean.get_bill_items(bill_id),
                                 "Walk-in")
    text = _pdf_text(path)
    assert "CGST" not in text
    assert "GSTIN" not in text


def test_invoice_qr_only_for_upi_with_id(db_clean, tmp_path, monkeypatch):
    import invoice_generator as ig
    import settings_manager as cfg

    pytest = __import__("pytest")
    try:
        import pypdf  # noqa: F401
    except ImportError:
        pytest.skip("pypdf not installed")
    monkeypatch.setattr(cfg, "get",
                        lambda k, d=None: {"shop_upi_id": "shop@upi"}.get(k, d))
    bill, items = _bill_with_gst(db_clean)  # UPI bill
    ig.INVOICE_DIR = str(tmp_path)
    path_upi = ig.generate_cash_bill(bill, items, "GST Buyer")
    text_upi = _pdf_text(path_upi)
    assert "shop@upi" in text_upi

    pid = db_clean.add_product("Plain Cover", "Accessories", 5, 10.0, 20.0,
                               product_code="PC-PLAIN4")
    prod = db_clean.get_product_by_id(pid)
    bill_id, err = db_clean.create_bill(
        "Walk-in", [_make_bill_item(prod, qty=1)], "Cash", cash_amount=20.0)
    assert err is None, err
    bills = [b for b in db_clean.get_all_bills() if b["bill_id"] == bill_id]
    path_cash = ig.generate_cash_bill(bills[0],
                                      db_clean.get_bill_items(bill_id),
                                      "Walk-in")
    assert "shop@upi" not in _pdf_text(path_cash)


# ── import + forms carry tax ────────────────────────────────────────────────

def test_excel_import_carries_tax_hsn(db_clean, tmp_path):
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["product_code", "name", "category", "quantity",
               "purchase_price", "selling_price", "tax_rate", "hsn"])
    ws.append(["PC-TAX", "Tax Widget", "Accessories", 5,
               100.0, 118.0, 18, "8528"])
    path = str(tmp_path / "tax.xlsx")
    wb.save(path)
    import excel_handler as eh
    result = eh.import_inventory_from_excel(path)
    assert result["added"] == 1, result["errors"]
    prod = db_clean.get_product_by_name("Tax Widget")
    assert prod["tax_rate"] == 18.0
    assert prod["hsn"] == "8528"


def test_inventory_and_glass_forms_carry_tax(db_clean, app_root):
    from ui.inventory_page import InventoryPage
    from ui.tempered_glass_page import TemperedGlassPage
    import authorization as auth

    assert db_clean.create_first_admin("synthetic_tax_ui_admin", "Synthetic123!")
    session = auth.issue(db_clean.validate_user("synthetic_tax_ui_admin", "Synthetic123!"))
    app_root._current_user = session
    inv = None
    tg = None
    try:
        inv = InventoryPage(app_root)
        tab = inv.all_tab
        tab._form_open.invoke()
        assert hasattr(tab,"f_tax") and hasattr(tab,"f_hsn")
        tab.f_name.insert(0,"Form Tax Product")
        tab.f_p_qty.insert(0,"4")
        tab.f_buy.insert(0,"50")
        tab.f_sell.insert(0,"118")
        tab.f_tax.insert(0,"18")
        tab.f_hsn.insert(0,"8528")
        tab._add()
        prod=db_clean.get_product_by_name("Form Tax Product")
        assert prod["tax_rate"] == 18.0 and prod["hsn"] == "8528"
        tg = TemperedGlassPage(app_root)
        assert hasattr(tg,"f_tax") and hasattr(tg,"f_hsn")
        tg.f_name.insert(0,"Form Glass")
        tg.f_number.insert(0,"TG-FORM")
        tg.f_qty.insert(0,"4")
        tg.f_buy.insert(0,"50")
        tg.f_sell.insert(0,"112")
        tg.f_tax.insert(0,"12")
        tg.f_hsn.insert(0,"7007")
        tg._add_glass()
        glass=db_clean.get_glass_by_number("TG-FORM")
        assert glass["tax_rate"] == 12.0 and glass["hsn"] == "7007"
    finally:
        if tg is not None: tg.destroy()
        if inv is not None: inv.destroy()
        app_root._current_user = None
        auth.end(session)
