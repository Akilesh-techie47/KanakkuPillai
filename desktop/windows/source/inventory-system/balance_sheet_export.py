"""
balance_sheet_export.py — Yuva Inventory System v3.3
Exports the monthly Balance Sheet in the SAME layout the shop owner already
knows (Opening Assets / Income / Purchases / Expenses / Current Assets /
Net Worth), improved with formulas, borders, and professional formatting.
Does NOT change the underlying section structure.
"""

import os
import re
import sys
from datetime import datetime
import database as db
import settings_manager as cfg
from constants import APP_NAME, APP_VERSION, CANDIDATE_DATA_DIR
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, Border, Side, PatternFill
from openpyxl.utils import get_column_letter

# RC-F7: frozen builds write exports to %APPDATA% (documented layout),
# never next to the EXE under Program Files.
if getattr(sys, "frozen", False):
    EXPORT_DIR = os.path.join(
        os.environ.get("APPDATA", os.path.expanduser("~")),
        CANDIDATE_DATA_DIR, "exports")
else:
    EXPORT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "exports")
os.makedirs(EXPORT_DIR, exist_ok=True)

# ── Style constants ────────────────────────────────────────────────────────
FONT_TITLE   = Font(name="Calibri", size=16, bold=True, color="1A5276")
FONT_SUB     = Font(name="Calibri", size=12, bold=True, color="555555")
FONT_SECTION = Font(name="Calibri", size=12, bold=True, color="FFFFFF")
FONT_LABEL   = Font(name="Calibri", size=11)
FONT_VALUE   = Font(name="Calibri", size=11)
FONT_TOTAL   = Font(name="Calibri", size=11, bold=True)
FONT_BIG     = Font(name="Calibri", size=14, bold=True, color="FFFFFF")

FILL_SECTION = PatternFill("solid", fgColor="1A5276")
FILL_TOTAL   = PatternFill("solid", fgColor="EAF2F8")
FILL_NETWORTH= PatternFill("solid", fgColor="E67E22")
FILL_PROFIT  = PatternFill("solid", fgColor="1ABC9C")

THIN = Side(style="thin", color="BBBBBB")
BORDER_ALL = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)

MONTH_NAMES = ["", "January", "February", "March", "April", "May", "June",
               "July", "August", "September", "October", "November", "December"]


def _section_header(ws, row, text, span=2):
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=span)
    c = ws.cell(row=row, column=1, value=text)
    c.font = FONT_SECTION
    c.fill = FILL_SECTION
    c.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    for col in range(1, span + 1):
        ws.cell(row=row, column=col).fill = FILL_SECTION
    ws.row_dimensions[row].height = 22
    return row + 1


def _line(ws, row, label, value, bold=False, currency=True):
    lc = ws.cell(row=row, column=1, value=label)
    lc.font = FONT_TOTAL if bold else FONT_LABEL
    vc = ws.cell(row=row, column=2, value=value)
    vc.font = FONT_TOTAL if bold else FONT_VALUE
    if currency:
        vc.number_format = '₹#,##0.00'
    vc.alignment = Alignment(horizontal="right")
    lc.border = BORDER_ALL
    vc.border = BORDER_ALL
    if bold:
        lc.fill = FILL_TOTAL
        vc.fill = FILL_TOTAL
    return row + 1


def _blank(ws, row):
    return row + 1


def export_monthly_balance_sheet(month, year, shop_name=None):
    """
    Generates the monthly balance sheet Excel file using the SAME section
    layout as the original template:
      OPENING ASSETS / INCOME / PURCHASES / EXPENSES / CURRENT ASSETS / NET WORTH
    Returns the file path.
    """
    if shop_name is None:
        shop_name = cfg.get("shop_name", APP_NAME)
    month, year = str(month), str(year)
    if (not re.fullmatch(r"[0-9]{1,2}", month) or not 1 <= int(month) <= 12
            or not re.fullmatch(r"[0-9]{4}", year) or int(year) == 0):
        raise ValueError("Select a valid month and four-digit year.")
    month = month.zfill(2)

    bal = db.get_current_balance(month, year)

    wb = Workbook()
    ws = wb.active
    ws.title = "Balance Sheet"
    ws.sheet_view.showGridLines = False

    for col, w in zip("AB", (32, 20)):
        ws.column_dimensions[col].width = w

    row = 1
    ws.merge_cells(f"A{row}:B{row}")
    c = ws.cell(row=row, column=1, value=shop_name.upper())
    c.data_type = "s"
    c.font = FONT_TITLE
    c.alignment = Alignment(horizontal="center")
    row += 1

    ws.merge_cells(f"A{row}:B{row}")
    c = ws.cell(row=row, column=1,
                value=f"{MONTH_NAMES[int(month)].upper()} {year} BALANCE SHEET")
    c.font = FONT_SUB
    c.alignment = Alignment(horizontal="center")
    row += 2

    # ── OPENING ASSETS ───────────────────────────────────────────────────
    row = _section_header(ws, row, "OPENING ASSETS")
    row = _line(ws, row, "Cash in Hand",  bal["opening_cash"])
    row = _line(ws, row, "Cash in Bank",  bal["opening_bank"])
    row = _line(ws, row, "Stock in Hand", bal["opening_stock"])
    row = _line(ws, row, "Extra Income",  bal["opening_extra_income"])
    row = _line(ws, row, "OPENING NET WORTH", bal["opening_net_worth"], bold=True)
    row = _blank(ws, row)

    # ── INCOME ────────────────────────────────────────────────────────────
    recharge_total = db.get_recharge_total_for_month(month, year)
    service_total  = db.get_service_total_for_month(month, year)

    row = _section_header(ws, row, "INCOME")
    row = _line(ws, row, "Cash Sales",  bal["cash_sales"])
    row = _line(ws, row, "UPI Sales",   bal["upi_sales"])
    row = _line(ws, row, "Recharge",    recharge_total)
    row = _line(ws, row, "Service",     service_total)
    row = _line(ws, row, "Other Income (Extra)", bal["extra_income"])
    total_income = (bal["cash_sales"] + bal["upi_sales"] + recharge_total
                    + service_total + bal["extra_income"])
    row = _line(ws, row, "TOTAL INCOME", total_income, bold=True)
    row = _blank(ws, row)

    # ── PURCHASES ─────────────────────────────────────────────────────────
    row = _section_header(ws, row, "PURCHASES")
    purchases_by_cat = db.get_purchases_by_category_for_month(month, year)
    if purchases_by_cat:
        for cat, total in purchases_by_cat:
            row = _line(ws, row, cat, total)
    else:
        row = _line(ws, row, "(no purchases this month)", 0)
    row = _line(ws, row, "TOTAL PURCHASES", bal["purchase_total"], bold=True)
    row = _blank(ws, row)

    # ── EXPENSES ──────────────────────────────────────────────────────────
    row = _section_header(ws, row, "EXPENSES")
    expenses_by_cat = db.get_expenses_by_category_for_month(month, year)
    if expenses_by_cat:
        for cat, total in expenses_by_cat:
            row = _line(ws, row, cat, total)
    else:
        row = _line(ws, row, "(no expenses this month)", 0)
    row = _line(ws, row, "TOTAL EXPENSES", bal["expense_total"], bold=True)
    row = _blank(ws, row)

    # ── CURRENT ASSETS ────────────────────────────────────────────────────
    row = _section_header(ws, row, "CURRENT ASSETS")
    row = _line(ws, row, "Cash in Hand", bal["cash_balance"])
    row = _line(ws, row, "Cash in Bank", bal["bank_balance"])
    row = _line(ws, row, "Stock Value",  bal["stock_value"])
    row = _blank(ws, row)

    # ── NET WORTH (highlighted) ──────────────────────────────────────────
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=1)
    lc = ws.cell(row=row, column=1, value="TOTAL NET WORTH")
    lc.font = FONT_BIG
    lc.fill = FILL_NETWORTH
    lc.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    vc = ws.cell(row=row, column=2, value=bal["net_worth"])
    vc.font = FONT_BIG
    vc.fill = FILL_NETWORTH
    vc.number_format = '₹#,##0.00'
    vc.alignment = Alignment(horizontal="right", vertical="center")
    ws.row_dimensions[row].height = 26
    row += 1

    # ── PROFIT (highlighted) ──────────────────────────────────────────────
    lc = ws.cell(row=row, column=1, value="PROFIT (this month)")
    lc.font = FONT_BIG
    lc.fill = FILL_PROFIT
    lc.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    vc = ws.cell(row=row, column=2, value=bal["profit"])
    vc.font = FONT_BIG
    vc.fill = FILL_PROFIT
    vc.number_format = '₹#,##0.00'
    vc.alignment = Alignment(horizontal="right", vertical="center")
    ws.row_dimensions[row].height = 26
    row += 2

    # Footer
    ws.merge_cells(f"A{row}:B{row}")
    fc = ws.cell(row=row, column=1,
                 value=f"Generated by {APP_NAME} v{APP_VERSION}  •  "
                       f"{datetime.now().strftime('%d-%b-%Y %H:%M')}")
    fc.font = Font(size=9, italic=True, color="888888")
    fc.alignment = Alignment(horizontal="center")

    filename = f"Balance_Sheet_{MONTH_NAMES[int(month)]}_{year}.xlsx"
    filepath = os.path.join(EXPORT_DIR, filename)
    wb.save(filepath)
    return filepath


def export_all_months_summary():
    """
    Exports a single workbook with one row per saved monthly_financials
    snapshot — useful for year-over-year comparison.
    """
    rows = db.get_all_monthly_financials()
    wb = Workbook()
    ws = wb.active
    ws.title = "Monthly Summary"

    headers = ["Month", "Year", "Opening Cash", "Opening Bank", "Opening Stock",
               "Cash Sales", "UPI Sales", "Purchases", "Expenses",
               "Closing Cash", "Closing Bank", "Stock Value", "Net Worth"]
    for col, h in enumerate(headers, start=1):
        c = ws.cell(row=1, column=col, value=h)
        c.font = FONT_SECTION
        c.fill = FILL_SECTION
        c.alignment = Alignment(horizontal="center")

    for r, row_data in enumerate(rows, start=2):
        vals = [
            MONTH_NAMES[int(row_data["month"])], row_data["year"],
            row_data["opening_cash"], row_data["opening_bank"], row_data["opening_stock"],
            row_data["cash_sales"], row_data["upi_sales"],
            row_data["purchase_total"], row_data["expense_total"],
            row_data["cash_balance"], row_data["bank_balance"],
            row_data["stock_value"], row_data["net_worth"],
        ]
        for col, v in enumerate(vals, start=1):
            cell = ws.cell(row=r, column=col, value=v)
            if col >= 3:
                cell.number_format = '₹#,##0.00'

    for col in range(1, len(headers) + 1):
        ws.column_dimensions[get_column_letter(col)].width = 16

    filepath = os.path.join(EXPORT_DIR, "Monthly_Financial_Summary.xlsx")
    wb.save(filepath)
    return filepath
