"""
invoice_generator.py  —  Yuva Inventory System v3.3
Generates a high-fidelity PDF cash bill matching the shop's physical design.
Supports amount in words, payment breakdown, and multi-copy (Original/Duplicate) watermarks.
"""

import os
import sys
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
import settings_manager as cfg
from constants import APP_NAME, CANDIDATE_DATA_DIR

# RC-F8: frozen builds write invoice PDFs to %APPDATA% (documented layout),
# never next to the EXE under Program Files.
if getattr(sys, "frozen", False):
    INVOICE_DIR = os.path.join(
        os.environ.get("APPDATA", os.path.expanduser("~")),
        CANDIDATE_DATA_DIR, "invoices")
else:
    INVOICE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "invoices")
os.makedirs(INVOICE_DIR, exist_ok=True)


def _split_inclusive_gst(total):
    """Allocate displayed intrastate GST in exact paise; the components sum to the recorded total."""
    paise = int((Decimal(str(total)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    first = (paise + 1) // 2
    return Decimal(first) / 100, Decimal(paise - first) / 100


def number_to_words(number):
    """Converts a number to Indian currency format words (Rupees)."""
    try:
        number = int(float(number))
    except:
        return ""
    negative = number < 0
    number = abs(number)
    if number == 0:
        return "Zero Rupees Only"
    
    def convert_chunk(n):
        units = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten",
                 "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen"]
        tens = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]
        if n < 20:
            return units[n]
        elif n < 100:
            return tens[n // 10] + (" " + units[n % 10] if n % 10 != 0 else "")
        else:
            return units[n // 100] + " Hundred" + (" and " + convert_chunk(n % 100) if n % 100 != 0 else "")

    chunks = []
    if number >= 10000000:  # Crore
        crore = number // 10000000
        chunks.append(convert_chunk(crore) + " Crore")
        number %= 10000000
    if number >= 100000:  # Lakh
        lakh = number // 100000
        chunks.append(convert_chunk(lakh) + " Lakh")
        number %= 100000
    if number >= 1000:  # Thousand
        thousand = number // 1000
        chunks.append(convert_chunk(thousand) + " Thousand")
        number %= 1000
    if number > 0:
        chunks.append(convert_chunk(number))
        
    words = " ".join(chunks) + " Rupees Only"
    if negative:
        words = "Minus " + words
    return words


def generate_cash_bill(bill: dict, items: list, customer_name: str = "") -> str:
    """
    Generate a high-fidelity PDF cash bill matching the physical template.
    Saves and returns the PDF file path.
    """
    bill_id = bill.get("bill_id", 0)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"Bill_{bill_id}_{stamp}.pdf"
    filepath = os.path.join(INVOICE_DIR, filename)

    try:
        from reportlab.pdfgen import canvas as rl_canvas
        from reportlab.lib import colors

        # Page setup: Width 280 points (standard thermal/small format), height auto-calculated
        # GST breakup (prices are tax-INCLUSIVE): display-only split that
        # never alters totals. UPI QR needs vertical room too. NOTE: this
        # block runs before the settings block below, so it reads the UPI
        # ID itself instead of relying on the later local.
        _upi_id = cfg.get("shop_upi_id", "")
        total_gst = 0.0
        for _it in items:
            _rate = float(_it.get("tax_rate", 0) or 0)
            _sub = float(_it.get("subtotal",
                                 float(_it.get("selling_price", 0))
                                 * int(_it.get("quantity", 1))))
            if _rate > 0 and _sub > 0:
                _g = _it.get("gst_amount")
                total_gst += float(_g) if _g is not None else round(
                    _sub - _sub / (1 + _rate / 100), 2)
        total_gst = round(total_gst, 2)
        _pmode = bill.get("payment_mode", "Cash")
        _upi_amt = float(bill.get("upi_amount", 0) or 0)
        show_qr = bool(_upi_id) and (
            _pmode == "UPI" or _pmode == "Cash+UPI" or _upi_amt > 0)
        qr_amount = _upi_amt if _upi_amt > 0 else float(
            bill.get("total_amount", 0) or 0)
        width = 280
        height = max(520, 380 + len(items) * 18
                     + (30 if total_gst > 0 else 0) + (95 if show_qr else 0))
        
        # We will create a two-page PDF if duplicate copies are enabled
        c = rl_canvas.Canvas(filepath, pagesize=(width, height))
        
        # Get settings
        shop_name = cfg.get("shop_name", APP_NAME)
        shop_addr = cfg.get("shop_address", "")
        shop_phone = cfg.get("shop_phone", "")
        shop_gst = cfg.get("shop_gst", "")
        bill_footer = cfg.get("bill_footer_text", "Thank you! Visit again.")
        proprietor_label = cfg.get("bill_proprietor_label", "Proprietor")
        currency_symbol = cfg.get("currency_symbol", "\u20b9")
        duplicate_print = cfg.get("duplicate_invoice", True)

        def draw_page_content(copy_label):
            c.setFont("Helvetica", 8)
            y = height - 20
            
            # --- Watermark (Faint background text) ---
            c.saveState()
            c.setFont("Helvetica-Bold", 36)
            c.setFillColor(colors.HexColor("#f0f0f0"))
            # Rotate and draw watermark center
            c.translate(width / 2, height / 2)
            c.rotate(45)
            c.drawCentredString(0, 0, copy_label)
            c.restoreState()

            # --- Header ---
            c.setFont("Helvetica-Bold", 13)
            c.drawCentredString(width / 2, y, shop_name)
            y -= 14

            c.setFont("Helvetica", 7.5)
            for line in shop_addr.split("\n"):
                c.drawCentredString(width / 2, y, line)
                y -= 9
            
            if shop_phone:
                c.drawCentredString(width / 2, y, shop_phone)
                y -= 12

            if shop_gst:
                c.setFont("Helvetica", 7)
                c.drawCentredString(width / 2, y, f"GSTIN: {shop_gst}")
                y -= 11

            # --- CASH BILL Rounded Title ---
            y -= 10
            c.setFillColor(colors.black)
            c.roundRect(width / 2 - 45, y, 90, 14, 3, fill=True, stroke=False)
            c.setFillColor(colors.white)
            c.setFont("Helvetica-Bold", 8)
            c.drawCentredString(width / 2, y + 3.5, "CASH BILL")
            c.setFillColor(colors.black)
            y -= 12

            # --- Copy Tag ---
            c.setFont("Helvetica-Bold", 6.5)
            c.drawRightString(width - 15, y, f"*{copy_label}*")
            y -= 10

            # --- Customer Details ---
            c.setFont("Helvetica-Bold", 7.5)
            c.drawString(15, y, "M/s:")
            c.setFont("Helvetica", 7.5)
            cust_name = customer_name or bill.get("customer_name") or "Walk-in Customer"
            c.drawString(45, y, cust_name)
            y -= 12

            c.setFont("Helvetica-Bold", 7.5)
            c.drawString(15, y, "Address:")
            c.setFont("Helvetica", 7.5)
            c.drawString(55, y, bill.get("customer_address") or "—")
            y -= 12

            c.setFont("Helvetica-Bold", 7.5)
            c.drawString(15, y, "Phone:")
            c.setFont("Helvetica", 7.5)
            c.drawString(50, y, bill.get("customer_phone") or "—")
            y -= 14

            # --- Invoice Meta Box ---
            c.setLineWidth(0.5)
            c.setStrokeColor(colors.gray)
            c.line(15, y, width - 15, y)
            y -= 11
            
            c.setFont("Helvetica-Bold", 7.5)
            c.drawString(15, y, f"Bill No: {bill.get('bill_no') or bill_id}")
            
            bill_date = bill.get("bill_date", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
            c.drawRightString(width - 15, y, f"Date: {bill_date[:16]}")
            y -= 5
            c.line(15, y, width - 15, y)

            # --- Table Header ---
            y -= 12
            c.setFont("Helvetica-Bold", 7.5)
            c.drawString(15, y, "S.NO")
            c.drawString(45, y, "DESCRIPTION")
            c.drawString(195, y, "QTY")
            c.drawRightString(width - 15, y, "TOTAL")
            
            y -= 5
            c.line(15, y, width - 15, y)

            # --- Table Rows ---
            c.setFont("Helvetica", 7)
            for idx, it in enumerate(items):
                y -= 13
                c.drawString(15, y, str(idx + 1))
                pname = str(it.get("product_name", ""))
                if len(pname) > 45:
                    pname = pname[:21] + ".."
                c.drawString(45, y, pname)
                c.drawString(200, y, str(it.get("quantity", 1)))
                
                selling = float(it.get("selling_price", 0))
                qty = int(it.get("quantity", 1))
                sub = float(it.get("subtotal", selling * qty))
                c.drawRightString(width - 15, y, f"{currency_symbol}{sub:,.2f}")

            # --- Totals Section ---
            y -= 7
            c.line(15, y, width - 15, y)
            
            y -= 13
            c.setFont("Helvetica-Bold", 8)
            c.drawString(45, y, "TOTAL")
            c.drawRightString(width - 15, y, f"{currency_symbol}{float(bill.get('total_amount', 0)):,.2f}")
            
            y -= 5
            c.line(15, y, width - 15, y)

            # --- Amount In Words ---
            y -= 12
            c.setFont("Helvetica-Bold", 7)
            c.drawString(15, y, "Amount in words:")
            c.setFont("Helvetica", 7)
            words = number_to_words(bill.get('total_amount', 0))
            if len(words) > 40:
                c.drawString(15, y - 10, words)
                y -= 10
            else:
                c.drawString(90, y, words)
            y -= 12

            # --- Mode of Payment ---
            c.setFont("Helvetica-Bold", 7)
            pmode = bill.get("payment_mode", "Cash")
            c.drawString(15, y, f"Mode of Payment: {pmode}")
            y -= 10
            
            if pmode == "Cash+UPI" or (float(bill.get("cash_amount", 0)) > 0 and float(bill.get("upi_amount", 0)) > 0):
                c.setFont("Helvetica", 7)
                c.drawString(25, y, f"Cash Amount: {currency_symbol}{float(bill.get('cash_amount', 0)):,.2f}")
                y -= 10
                c.drawString(25, y, f"UPI Amount:  {currency_symbol}{float(bill.get('upi_amount', 0)):,.2f}")
                y -= 10
            
            change = float(bill.get("change_given", 0))
            if change > 0:
                c.setFont("Helvetica", 7)
                c.drawString(15, y, f"Balance/Change Given: {currency_symbol}{change:,.2f}")
                y -= 10

            if total_gst > 0:
                cgst, sgst = _split_inclusive_gst(total_gst)
                c.setFont("Helvetica", 7)
                c.drawString(15, y,
                             f"Incl. GST: CGST {currency_symbol}{cgst:,.2f}"
                             f" + SGST {currency_symbol}{sgst:,.2f}")
                y -= 10

            if show_qr:
                try:
                    from reportlab.graphics.barcode.qr import QrCodeWidget
                    from reportlab.graphics.shapes import Drawing
                    from reportlab.graphics import renderPDF
                    upi_uri = (f"upi://pay?pa={_upi_id}"
                               f"&pn={shop_name}&am={qr_amount:.2f}&cu=INR")
                    qr = QrCodeWidget(upi_uri)
                    d = Drawing(70, 70)
                    d.add(qr)
                    renderPDF.draw(d, c, width - 90, y - 72)
                    c.setFont("Helvetica", 6.5)
                    c.drawString(15, y - 12, "Scan to pay (UPI):")
                    c.setFont("Helvetica-Bold", 7)
                    c.drawString(15, y - 22,
                                 f"{currency_symbol}{qr_amount:,.2f} to {_upi_id}"[:38])
                    y -= 80
                except Exception as ex:
                    import logging
                    logging.error(f"UPI QR render failed: {ex}")

            y -= 5
            c.line(15, y, width - 15, y)

            # --- Footer Signatures ---
            y -= 14
            c.setFont("Helvetica-Bold", 7.5)
            c.drawRightString(width - 15, y, shop_name)
            y -= 10
            c.setFont("Helvetica", 6.5)
            c.drawRightString(width - 15, y, proprietor_label)
            
            y -= 14
            c.setFont("Helvetica-Oblique", 7)
            c.drawCentredString(width / 2, y, bill_footer)

        # Draw Page 1: ORIGINAL COPY
        draw_page_content("ORIGINAL COPY")
        c.showPage()
        
        # Draw Page 2: DUPLICATE COPY (if configured)
        if duplicate_print:
            draw_page_content("DUPLICATE COPY")
            c.showPage()
            
        c.save()
        return filepath
    except Exception as e:
        import traceback
        print(f"ReportLab generation failed: {e}\n{traceback.format_exc()}")
        return _generate_text_fallback_bill(bill, items, customer_name)


def _generate_text_fallback_bill(bill: dict, items: list, customer_name: str = "") -> str:
    """Generates plain text bill if ReportLab fails."""
    bill_id = bill.get("bill_id", 0)
    total = bill.get("total_amount", 0)
    discount = bill.get("discount_amount", 0)
    bill_date = bill.get("bill_date", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    customer = customer_name or bill.get("customer_name", "Walk-in Customer")

    width = 48
    line = "─" * width
    dline = "═" * width

    rows = [
        dline,
        f"{cfg.get('shop_name', APP_NAME)}".center(width),
        f"{cfg.get('shop_address', '')}".center(width),
        dline,
        f"  Bill No : {bill.get('bill_no') or bill_id}",
        f"  Date    : {bill_date[:16]}",
        f"  Customer: {customer}",
        line,
        f"  {'Item':<24} {'Qty':>3} {'Rate':>7} {'Total':>8}",
        line,
    ]

    for it in items:
        name = str(it.get("product_name", ""))[:24]
        qty = it.get("quantity", 1)
        rate = it.get("selling_price", 0)
        sub = it.get("subtotal", qty * rate)
        rows.append(f"  {name:<24} {qty:>3} {rate:>7.2f} {sub:>8.2f}")

    rows.append(line)
    if discount:
        rows.append(f"  {'Discount':<30} -{discount:>8.2f}")
    rows.append(f"  {'TOTAL':<30}  {total:>8.2f}")
    rows.append(f"  Payment Mode: {bill.get('payment_mode', 'Cash')}")
    try:
        import settings_manager as _cfg
        _gstin = _cfg.get("shop_gst", "")
        if _gstin:
            rows.append(f"  GSTIN: {_gstin}")
    except Exception:
        pass
    _tgst = 0.0
    for it in items:
        _r = float(it.get("tax_rate", 0) or 0)
        _s = float(it.get("subtotal", float(it.get("selling_price", 0)) * int(it.get("quantity", 1))))
        if _r > 0 and _s > 0:
            _g = it.get("gst_amount")
            _tgst += float(_g) if _g is not None else round(_s - _s / (1 + _r / 100), 2)
    if _tgst > 0:
        cgst, sgst = _split_inclusive_gst(_tgst)
        rows.append(f"  Incl. GST: CGST {cgst:>8.2f} + SGST {sgst:>8.2f}")
    rows.append(dline)
    rows.append("Thank you! Visit again.".center(width))
    rows.append(dline)

    text = "\n".join(rows)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filepath = os.path.join(INVOICE_DIR, f"Bill_{bill_id}_{stamp}.txt")
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(text)
    return filepath


def generate_xerox_bill(items: list, total: float, customer_name: str = "") -> str:
    """Generate xerox bill helper (converts to cash bill format)."""
    bill = {
        "bill_id": "Xerox",
        "total_amount": total,
        "customer_name": customer_name or "Walk-in Customer",
        "payment_mode": "Cash",
        "bill_date": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }
    mapped = []
    for it in items:
        mapped.append({
            "product_name": it.get("service_name", "Xerox/Print"),
            "quantity": it.get("quantity", 1),
            "selling_price": it.get("rate", 0),
            "subtotal": it.get("subtotal", 0),
            "item_type": "xerox"
        })
    return generate_cash_bill(bill, mapped, customer_name)


def generate_service_invoice(service: dict, parts: list) -> str:
    """Generate a service job-card/invoice reusing the cash-bill template.

    Line items = used parts (at recorded unit prices) + one labour line.
    Pure print path: creates no bills row, so service revenue is never
    double-counted. Returns the PDF file path.
    """
    service = service or {}
    mapped = []
    for p in parts or []:
        qty = int(p.get("quantity", 0) or 0)
        rate = float(p.get("unit_price", 0) or 0)
        mapped.append({
            "product_name": p.get("product_name") or "Spare part",
            "quantity": qty,
            "selling_price": rate,
            "subtotal": round(qty * rate, 2),
            "item_type": "service",
        })
    labour = float(service.get("labour_charge", 0) or 0)
    if labour:
        mapped.append({
            "product_name": f"Labour — {service.get('issue', 'service') or 'service'}"[:60],
            "quantity": 1,
            "selling_price": labour,
            "subtotal": round(labour, 2),
            "item_type": "service",
        })
    total = round(sum(m["subtotal"] for m in mapped), 2)
    bill = {
        "bill_id": service.get("job_no") or f"JOB-{service.get('id', 0)}",
        "bill_no": service.get("job_no") or "",
        "total_amount": total,
        "customer_name": service.get("customer_name", "") or "Walk-in Customer",
        "payment_mode": service.get("payment_mode", "") or "Cash",
        "bill_date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    device = service.get("device_name", "") or ""
    customer = (service.get("customer_name", "") or "Walk-in Customer")
    if device:
        customer = f"{customer} ({device})"
    return generate_cash_bill(bill, mapped, customer)

