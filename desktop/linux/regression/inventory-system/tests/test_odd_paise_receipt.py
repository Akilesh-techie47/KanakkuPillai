import re
from pathlib import Path
from pypdf import PdfReader
import invoice_generator as ig
def _fixture(monkeypatch,tmp_path):
    monkeypatch.setattr(ig,"INVOICE_DIR",str(tmp_path))
    monkeypatch.setattr(ig.cfg,"get",lambda key,default=None: {"currency_symbol":"Rs ","duplicate_invoice":False}.get(key,default))
    bill={"bill_id":701,"bill_no":"SYN-701","total_amount":0.20,"bill_date":"2027-01-01 06:30","payment_mode":"Cash"}
    lines=[{"product_name":"Synthetic item","quantity":1,"selling_price":0.20,"subtotal":0.20,"tax_rate":18,"gst_amount":0.03}]
    return bill,lines
def _assert_split(text):
    m=re.search(r"CGST\s*(?:Rs\s*)?(\d+\.\d{2})\s*\+ SGST\s*(?:Rs\s*)?(\d+\.\d{2})",text)
    assert m,text
    from decimal import Decimal
    assert Decimal(m[1])+Decimal(m[2])==Decimal("0.03")
def test_pdf_odd_paise(monkeypatch,tmp_path):
    bill,lines=_fixture(monkeypatch,tmp_path)
    p=ig.generate_cash_bill(bill,lines)
    assert p.endswith(".pdf")
    _assert_split("\n".join(x.extract_text() or "" for x in PdfReader(p).pages))
def test_text_odd_paise(monkeypatch,tmp_path):
    bill,lines=_fixture(monkeypatch,tmp_path)
    _assert_split(Path(ig._generate_text_fallback_bill(bill,lines)).read_text(encoding="utf-8"))
