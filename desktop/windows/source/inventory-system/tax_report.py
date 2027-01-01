"""Export recorded invoice tax figures for reconciliation (draft, not filing)."""
from datetime import date, datetime
from pathlib import Path
from collections import defaultdict
import hashlib
import json

import database as db


def _hsn_text(row):
    return str(row.get("hsn") or "").strip()


def _hsn_review_reason(code):
    if not code:
        return "HSN not recorded"
    if not code.isdigit():
        return "HSN contains non-digits (review hint)"
    if len(code) not in (4, 6, 8):
        return "HSN length is not 4, 6 or 8 digits (review hint)"
    return None


def _expected_tax_paise(net_paise, rate):
    """Expected tax at the recorded rate on the signed net taxable value."""
    if not rate or not net_paise:
        return 0
    amount = abs(int(net_paise)) / 100.0
    tax = db._paise(db._included_gst(amount, rate))
    return tax if net_paise > 0 else -tax


def recorded_tax_lines(start_date, end_date):
    start = date.fromisoformat(start_date)
    end = date.fromisoformat(end_date)
    if start > end:
        raise ValueError("Start date must be on or before end date.")
    conn = db.get_connection()
    try:
        raw = conn.execute(
            """SELECT b.bill_id,b.bill_no, b.bill_date, b.customer_name,
                      b.bill_status, b.total_amount, b.payment_mode,
                      b.discount_amount, b.discount_type, b.original_bill_id,
                      i.id AS item_id, i.hsn_snapshot AS hsn,
                      i.product_name, i.quantity, i.tax_rate,
                      i.subtotal, i.gst_amount,
                      i.discount_share, i.net_subtotal
               FROM bills b JOIN bill_items i ON i.bill_id=b.bill_id
               WHERE COALESCE(b.deleted,0)=0
                 AND COALESCE(b.bill_status,'') != 'Cancelled'
                 AND substr(b.bill_date,1,10) BETWEEN ? AND ?
               ORDER BY b.bill_date,b.bill_id,i.id""",
            (start.isoformat(), end.isoformat())).fetchall()
        rows = [dict(row) for row in raw]
    finally:
        conn.close()

    groups = defaultdict(list)
    for row in rows:
        groups[row["bill_id"]].append(row)
    for bill_rows in groups.values():
        stored = all(
            row.get("net_subtotal") is not None
            and row.get("discount_share") is not None
            for row in bill_rows)
        if stored:
            for row in bill_rows:
                row["allocation_source"] = "recorded"
                row["_gross_paise"] = db._paise(row.get("subtotal"))
                row["_discount_share_paise"] = db._paise(row.get("discount_share"))
                row["_net_paise"] = db._paise(row.get("net_subtotal"))
        else:
            # Historical rows predate stored discount allocation: derive the
            # draft split for review only. Stored tax is never rewritten here.
            shares = db._allocate_discount_shares(
                [row.get("subtotal") for row in bill_rows],
                bill_rows[0].get("discount_amount") or 0,
                bill_rows[0].get("discount_type") or "Fixed")
            for row, share in zip(bill_rows, shares):
                row["allocation_source"] = "derived-legacy"
                row["_gross_paise"] = db._paise(row.get("subtotal"))
                row["_discount_share_paise"] = share
                row["discount_share"] = share / 100.0
                row["_net_paise"] = row["_gross_paise"] - share
                row["net_subtotal"] = row["_net_paise"] / 100.0
        allocated = sum(row["_discount_share_paise"] for row in bill_rows)
        for row in bill_rows:
            row["_bill_discount_allocated_paise"] = allocated
            row["_tax_paise"] = db._paise(row.get("gst_amount"))
            row["_expected_tax_paise"] = _expected_tax_paise(
                row["_net_paise"], float(row.get("tax_rate") or 0))
            row["_tax_difference_paise"] = (
                row["_tax_paise"] - row["_expected_tax_paise"])
            row["item_key"] = f"{row['bill_id']}:{row['item_id']}"
    return rows


def _dataset_sha256(rows):
    payload = []
    for row in sorted(rows, key=lambda item: (item["bill_id"], item["item_id"])):
        payload.append({
            "bill_id": int(row["bill_id"]),
            "item_id": int(row["item_id"]),
            "bill_no": str(row.get("bill_no") or ""),
            "bill_date": str(row.get("bill_date") or ""),
            "status": str(row.get("bill_status") or ""),
            "payment_mode": str(row.get("payment_mode") or ""),
            "customer": str(row.get("customer_name") or ""),
            "product": str(row.get("product_name") or ""),
            "quantity": int(row.get("quantity") or 0),
            "rate": float(row.get("tax_rate") or 0),
            "hsn": _hsn_text(row),
            "gross_paise": int(row["_gross_paise"]),
            "discount_share_paise": int(row["_discount_share_paise"]),
            "net_paise": int(row["_net_paise"]),
            "recorded_tax_paise": int(row["_tax_paise"]),
            "expected_tax_paise": int(row["_expected_tax_paise"]),
            "bill_total_paise": db._paise(row.get("total_amount")),
            "bill_discount_input": float(row.get("discount_amount") or 0),
            "bill_discount_type": str(row.get("discount_type") or "Fixed"),
            "original_bill_id": row.get("original_bill_id"),
            "allocation_source": row.get("allocation_source") or "",
        })
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                     ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _outward_totals(rows):
    totals = {
        "gross": 0, "discount": 0, "net": 0, "tax": 0, "expected": 0,
        "sales_net": 0, "returns_net": 0, "tax_diff_lines": 0,
        "missing_hsn": 0, "hsn_format": 0,
    }
    for row in rows:
        totals["gross"] += row["_gross_paise"]
        totals["discount"] += row["_discount_share_paise"]
        totals["net"] += row["_net_paise"]
        totals["tax"] += row["_tax_paise"]
        totals["expected"] += row["_expected_tax_paise"]
        is_return = (bool(row.get("original_bill_id"))
                     or int(row.get("quantity") or 0) < 0)
        if is_return:
            totals["returns_net"] += row["_net_paise"]
        else:
            totals["sales_net"] += row["_net_paise"]
        if abs(row["_tax_difference_paise"]) > 1:
            totals["tax_diff_lines"] += 1
        code = _hsn_text(row)
        if not code:
            totals["missing_hsn"] += 1
        elif _hsn_review_reason(code):
            totals["hsn_format"] += 1
    return totals


def reconcile_recorded_tax(start_date, end_date):
    """Deterministic draft reconciliation summary for the signed ledger."""
    rows = recorded_tax_lines(start_date, end_date)
    totals = _outward_totals(rows)
    return {
        "start_date": start_date,
        "end_date": end_date,
        "line_count": len(rows),
        "bill_count": len({row["bill_id"] for row in rows}),
        "gross_before_discount": totals["gross"] / 100.0,
        "bill_discount_allocated": totals["discount"] / 100.0,
        "net_taxable_value": totals["net"] / 100.0,
        "sales_net_taxable_value": totals["sales_net"] / 100.0,
        "returns_net_taxable_value": totals["returns_net"] / 100.0,
        "recorded_tax": totals["tax"] / 100.0,
        "expected_tax": totals["expected"] / 100.0,
        "tax_difference": (totals["tax"] - totals["expected"]) / 100.0,
        "lines_with_tax_difference_over_0_01": totals["tax_diff_lines"],
        "lines_missing_hsn": totals["missing_hsn"],
        "hsn_format_review_hints": totals["hsn_format"],
        "dataset_sha256": _dataset_sha256(rows),
    }


def _purchase_review_action(issue):
    if issue.startswith("Missing tax breakdown"):
        return "Enter CGST/SGST or IGST on this purchase line"
    if issue.startswith("Return awaits"):
        return "Enter tax on the original purchase; the return credit is derived automatically"
    if issue.startswith("Return tax recorded but"):
        return "Enter tax on the original purchase and re-check the return"
    if issue.startswith("Return tax is not derived"):
        return "Re-save the original purchase tax to derive the return tax"
    if issue.startswith("Return entry is not linked"):
        return "Inspect legacy return row and link it to purchase_returns"
    if issue.startswith("Recorded tax exceeds"):
        return "Correct the tax split; tax cannot exceed the line amount"
    if issue.startswith("CGST and SGST"):
        return "Confirm the supplier invoice central/state split"
    if issue.startswith("IGST recorded"):
        return "Keep either IGST or CGST/SGST, not both"
    return "Check the supplier invoice and recorded line tax"


def export_recorded_tax(start_date, end_date, directory=None):
    """Create a draft Excel reconciliation workbook with signed return lines.

    This is deliberately not a statutory GST return or portal upload file.
    """
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    if directory is None:
        from excel_handler import EXPORT_DIR
        directory = EXPORT_DIR
    rows = recorded_tax_lines(start_date, end_date)
    totals = _outward_totals(rows)
    digest = _dataset_sha256(rows)
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"Recorded_Tax_{start_date}_{end_date}_{datetime.now():%Y%m%d_%H%M%S_%f}.xlsx"
    workbook = Workbook()
    notes = workbook.active
    notes.title = "Read me"
    notes.append(["Recorded invoice tax reconciliation (draft)"])
    notes.append(["Period", start_date, end_date])
    notes.append(["Status", "DRAFT RECONCILIATION ONLY - not a statutory GST return, "
                            "GSTR filing or portal upload file."])
    notes.append(["Purpose", "Reconcile stored invoice tax and signed returns."])
    notes.append(["Discount reporting", "New bills allocate the bill discount to lines in paise "
                                        "and record tax on the discounted net taxable value. "
                                        "Historical rows marked 'derived-legacy' are derived for "
                                        "review only; stored tax is not rewritten."])
    notes.append(["Discount column", "Bill discount input is repeated per line for reference. "
                                     "Use 'Invoice discount allocated' and 'Line discount allocated' "
                                     "for reconciliation. Do not sum the repeated input column."])
    notes.append(["HSN review", "Missing, non-numeric or unusual HSN lengths are review hints only, "
                                "not statutory validation."])
    notes.append(["Rounding tolerance", "Expected tax is computed at the recorded rate on each net "
                                       "taxable line. Cumulative half-up return allocation may differ "
                                       "from that per-line figure by at most one paisa; only differences "
                                       "over INR 0.01 are flagged for review."])
    notes.append(["Official schema check", "GST portal Returns Offline Tool V3.2.4 was checked on "
                                           "2026-12-26 for section-wise CSV headings only. No statutory "
                                           "GSTR schema or validation rules were verified or generated "
                                           "by this workbook."])
    notes.append(["Outward missing statutory fields", "Customer GSTIN, place of supply, shop state, "
                                                       "invoice type, reverse charge, e-commerce GSTIN, "
                                                       "per-line CGST/SGST/IGST/cess split and shipping/export "
                                                       "details are not stored here. This workbook cannot be "
                                                       "filed as GSTR-1/3B."])
    notes.append(["Inward missing statutory fields", "Supplier GSTIN, place of supply, reverse charge, "
                                                      "HSN/SAC and ITC eligibility are not recorded on "
                                                      "purchases. The Purchase GST sheet is a reconciliation "
                                                      "aid only."])
    notes.append(["Statutory tax-expert gate", "A qualified tax practitioner must validate classification, "
                                                "rates, place of supply, tax split and statutory mapping before "
                                                "any GST filing."])
    notes.append(["Dataset SHA-256", digest])
    notes.append(["Historical records", "Missing HSN values are left unrecorded. Derived historical "
                                        "allocations are review estimates and do not alter recorded bills or tax."])

    detail = workbook.create_sheet("Invoice lines")
    detail.append(["Invoice", "Date", "Customer", "Status", "Bill discount input (reference)",
                   "Item", "Quantity", "Rate %", "Gross before bill discount",
                   "Recorded tax", "Net taxable less recorded tax", "HSN at sale",
                   "Discount type", "Invoice discount allocated", "Line discount allocated",
                   "Net taxable value", "Expected tax at recorded rate",
                   "Tax difference (recorded - expected)", "Allocation source", "Line key"])
    groups = defaultdict(lambda: [0, 0])
    review_rows = []
    codes = defaultdict(lambda: [0, 0, 0])
    months = defaultdict(lambda: [0, 0, 0])
    invoices = {}
    for row in rows:
        gross = row["_gross_paise"]
        tax = row["_tax_paise"]
        net = row["_net_paise"]
        expected = row["_expected_tax_paise"]
        rate = float(row["tax_rate"] or 0)
        code = _hsn_text(row)
        groups[rate][0] += net
        groups[rate][1] += tax
        detail.append([
            row["bill_no"] or "", row["bill_date"], row["customer_name"] or "",
            row["bill_status"] or "", float(row["discount_amount"] or 0),
            row["product_name"], row["quantity"], rate, gross / 100,
            tax / 100, (net - tax) / 100, row["hsn"] or "",
            row.get("discount_type") or "Fixed",
            row["_bill_discount_allocated_paise"] / 100,
            row["_discount_share_paise"] / 100, net / 100, expected / 100,
            (tax - expected) / 100, row["allocation_source"], row["item_key"]])
        # Customer/item/text columns must remain literal even if they start '='.
        for column in (1, 2, 3, 4, 6, 12, 13, 19, 20):
            detail.cell(detail.max_row, column).data_type = "s"

        hsn_reason = _hsn_review_reason(code)
        if hsn_reason:
            review_rows.append([row["bill_no"], row["bill_date"],
                                row["product_name"], hsn_reason])
        difference = row["_tax_difference_paise"]
        if abs(difference) > 1:
            review_rows.append([
                row["bill_no"], row["bill_date"], row["product_name"],
                f"Recorded tax differs from tax on net taxable value by INR {difference / 100:.2f}; review historical tax"])
        group = codes[(code or "Unrecorded", rate)]
        group[0] += row["quantity"]
        group[1] += net
        group[2] += tax
        month = months[row["bill_date"][:7]]
        month[int(net < 0)] += net
        month[2] += tax
        inv = invoices.get(row["bill_id"])
        if inv is None:
            inv = {"row": row, "gross": 0, "discount": 0, "net": 0, "tax": 0,
                   "expected": 0, "derived": False}
            invoices[row["bill_id"]] = inv
        inv["gross"] += gross
        inv["discount"] += row["_discount_share_paise"]
        inv["net"] += net
        inv["tax"] += tax
        inv["expected"] += expected
        if row["allocation_source"] != "recorded":
            inv["derived"] = True

    summary = workbook.create_sheet("By rate")
    summary.append(["Rate %", "Net taxable value", "Recorded tax",
                    "Net taxable less recorded tax"])
    for rate, (net, tax) in sorted(groups.items()):
        summary.append([rate, net / 100, tax / 100, (net - tax) / 100])

    register = workbook.create_sheet("Invoices")
    register.append(["Invoice", "Date", "Customer", "Mode", "Status",
                     "Recorded bill total", "Line gross", "Recorded GST", "Difference",
                     "Invoice discount allocated", "Discount type", "Discount input",
                     "Net taxable", "Expected tax", "Tax difference",
                     "Original bill ID", "Allocation source"])
    for inv in invoices.values():
        row = inv["row"]
        billed = db._paise(row["total_amount"])
        difference = inv["net"] - billed
        register.append([
            row["bill_no"], row["bill_date"], row["customer_name"], row["payment_mode"],
            row["bill_status"], billed / 100, inv["gross"] / 100, inv["tax"] / 100,
            difference / 100, inv["discount"] / 100, row.get("discount_type") or "Fixed",
            float(row["discount_amount"] or 0), inv["net"] / 100,
            inv["expected"] / 100, (inv["tax"] - inv["expected"]) / 100,
            row.get("original_bill_id") or "",
            "derived-legacy" if inv["derived"] else "recorded"])
        if difference != 0:
            review_rows.append([
                row["bill_no"], row["bill_date"], "Whole invoice",
                f"Bill total differs from line net after discount by INR {difference / 100:.2f}; review discount or adjustment"])
        if inv["derived"] and inv["discount"] != 0:
            review_rows.append([
                row["bill_no"], row["bill_date"], "Whole invoice",
                "Historical discount allocation derived for review; recorded tax was not rewritten"])
        review_rows.append([
            row["bill_no"], row["bill_date"], "Whole invoice",
            "Statutory outward fields missing: customer GSTIN, place of supply, CGST/SGST/IGST split"])

    hsn = workbook.create_sheet("HSN summary")
    hsn.append(["HSN at sale", "Rate %", "Net units", "Net line gross", "Recorded GST", "Gross less GST"])
    for (code, rate), (units, net, tax) in sorted(codes.items()):
        hsn.append([code, rate, units, net / 100, tax / 100, (net - tax) / 100])

    periods = workbook.create_sheet("Monthly")
    periods.append(["Month", "Sales gross", "Returns signed", "Net line gross", "Recorded GST", "Gross less GST"])
    for month, (sales, returns, tax) in sorted(months.items()):
        periods.append([month, sales / 100, returns / 100, (sales + returns) / 100,
                        tax / 100, (sales + returns - tax) / 100])

    sales_review = workbook.create_sheet("Review")
    sales_review.append(["Invoice", "Date", "Product", "Reason"])
    for review_row in review_rows:
        sales_review.append(review_row)

    from operations import (inward, summarize_inward, tax_review_reasons,
                            tax_status)
    purchases = workbook.create_sheet("Purchase GST")
    purchases.append(["Date", "Supplier", "Reference", "Item", "Gross", "CGST", "SGST", "IGST", "Review",
                      "Purchase ID", "Tax basis", "Linked purchase"])
    purchase_review = workbook.create_sheet("Purchase review")
    purchase_review.append(["Purchase ID", "Date", "Supplier", "Reference", "Item", "Gross", "Issue", "Action"])
    incoming = [0, 0, 0]
    pending = 0
    review_count = 0
    incoming_rows = inward(start_date, end_date)
    for p in incoming_rows:
        recorded = p["updated"] is not None
        is_return = (bool(p.get("return_of"))
                     or (p.get("quantity") or 0) < 0
                     or p["total_amount"] < 0)
        sign = -1 if is_return else 1
        taxes = [sign * (p[k] or 0) for k in ("central", "state", "integrated")]
        if not recorded:
            pending += 1
        else:
            for i, value in enumerate(taxes):
                incoming[i] += value
        issues = tax_review_reasons(p)
        status = tax_status(p)
        review_label = [status]
        for issue in issues:
            if issue not in review_label:
                review_label.append(issue)
        purchases.append([p["purchase_date"], p["supplier_name"], p["invoice_ref"], p["product_name"],
                          p["total_amount"], *[v / 100 if recorded else None for v in taxes],
                          " | ".join(review_label), p["id"], status,
                          f"#{p['return_of']}" if p.get("return_of") else ""])
        for issue in issues:
            purchase_review.append([p["id"], p["purchase_date"], p["supplier_name"],
                                    p["invoice_ref"], p["product_name"], p["total_amount"],
                                    issue, _purchase_review_action(issue)])
            review_count += 1

    reconciliation = workbook.create_sheet("Reconciliation")
    reconciliation.append(["Measure", "Value"])
    output = sum(item[1] for item in groups.values())
    reconciliation.append(["Recorded sales GST", output / 100])
    for label, value in zip(("Purchase CGST", "Purchase SGST", "Purchase IGST"), incoming):
        reconciliation.append([label, value / 100])
    reconciliation.append(["Purchase lines to review", pending])
    reconciliation.append(["Sales less entered purchase GST", (output - sum(incoming)) / 100])
    purchase_summary = summarize_inward(incoming_rows)
    reconciliation.append(["Purchase gross before tax", purchase_summary["purchase_gross_paise"] / 100])
    reconciliation.append(["Purchase return gross", purchase_summary["return_gross_paise"] / 100])
    reconciliation.append(["Purchase return tax (reduces purchase GST)",
                           sum(purchase_summary["return_totals_paise"]) / 100])
    reconciliation.append(["Purchase return lines awaiting original tax",
                           purchase_summary["awaiting"]])
    reconciliation.append(["Purchase return lines with derived tax",
                           purchase_summary["derived"]])
    reconciliation.append(["Purchase return lines with manual/legacy tax",
                           purchase_summary["manual_returns"]])
    reconciliation.append(["Purchase review flags", review_count])
    reconciliation.append(["Outward gross before bill discount", totals["gross"] / 100])
    reconciliation.append(["Outward bill discount allocated", totals["discount"] / 100])
    reconciliation.append(["Outward net taxable value", totals["net"] / 100])
    reconciliation.append(["Outward expected GST at recorded rates", totals["expected"] / 100])
    reconciliation.append(["Outward recorded less expected GST",
                           (totals["tax"] - totals["expected"]) / 100])
    reconciliation.append(["Outward sales net taxable value", totals["sales_net"] / 100])
    reconciliation.append(["Outward returns net taxable value", totals["returns_net"] / 100])
    reconciliation.append(["Outward lines with tax difference over 0.01", totals["tax_diff_lines"]])
    reconciliation.append(["Outward lines missing HSN", totals["missing_hsn"]])
    reconciliation.append(["Outward HSN format review hints", totals["hsn_format"]])
    reconciliation.append(["Outward review flags", len(review_rows)])
    reconciliation.append(["Outward dataset SHA-256", digest])
    reconciliation.append(["Statutory export status",
                           "Draft reconciliation only - not a filing-ready GST return"])

    notes.append(["Purchase tax", "Entered manually per purchase line. Return tax is derived proportionally from the original purchase; difference is not an input credit or tax liability calculation."])
    notes.append(["Purchase returns", "A return line's tax is derived from the original purchase tax and cannot be entered separately. Partial returns use cumulative half-up paise rounding so a full return closes exactly."])
    notes.append(["Purchase review", "The Purchase review sheet lists missing tax, returns awaiting original tax, component mismatches and legacy links. It is a reconciliation aid, not a filing."])

    for sheet in (detail, summary, register, hsn, periods, sales_review,
                  purchases, purchase_review, reconciliation):
        for cells in sheet:
            for cell in cells:
                if isinstance(cell.value, str):
                    cell.data_type = "s"
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="1F538D")
        for column in sheet.columns:
            sheet.column_dimensions[column[0].column_letter].width = 24
    for cells in notes.iter_rows():
        for cell in cells:
            if isinstance(cell.value, str):
                cell.data_type = "s"
    notes.column_dimensions["A"].width = 32
    notes.column_dimensions["B"].width = 100
    workbook.save(path)
    return str(path)


from authorization import protect_desktop_database as protect_desktop_service
protect_desktop_service(globals())
