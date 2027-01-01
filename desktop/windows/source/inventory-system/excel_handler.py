"""
excel_handler.py  —  Yuva Inventory System v3.1
Commercial-grade Excel Import/Export subsystem.

This module provides a single authoritative Excel import engine with:
- Smart column mapping with ambiguity detection
- Full row validation before any database changes
- Preview mode with detailed statistics
- Atomic transactions with complete rollback
- Proper stock history audit trail
- Clear quantity semantics (ADD mode for imports)
- Free quantity support
- Price conflict detection and reporting
- Duplicate detection using product_code/SKU as primary key
"""

import os
import re
import sys
import io
import math
import zipfile
import pandas as pd
from datetime import datetime
from typing import Dict, List, Any, Optional, Tuple
import database as db
from constants import CANDIDATE_DATA_DIR

# RC-F7: frozen builds must not write next to the EXE (Program Files is
# read-only for standard users) — match RELEASE_NOTES layout: %APPDATA%.
if getattr(sys, "frozen", False):
    EXPORT_DIR = os.path.join(
        os.environ.get("APPDATA", os.path.expanduser("~")),
        CANDIDATE_DATA_DIR, "exports")
else:
    EXPORT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "exports")
os.makedirs(EXPORT_DIR, exist_ok=True)


# ==============================================================================
# SUPPORTED COLUMNS DEFINITION
# ==============================================================================
# This is the single source of truth for what columns the importer understands.
# Each entry defines: key, display name, required, default, validation, db column

SUPPORTED_COLUMNS = [
    {
        "key": "product_code",
        "label": "Product Code / SKU",
        "required": False,
        "default": "",
        "type": "string",
        "validation": None,
        "db_column": "product_code",
        "aliases": ["sku", "product code", "product_code", "code", "item code", "item_code"]
    },
    {
        "key": "name",
        "label": "Product Name *",
        "required": True,
        "default": "",
        "type": "string",
        "validation": lambda v: len(v.strip()) > 0,
        "error_msg": "Product name is required",
        "db_column": "name",
        "aliases": ["product name", "product", "item name", "item", "description", "model", "form name", "products", "name"]
    },
    {
        "key": "category",
        "label": "Category",
        "required": False,
        "default": "Other",
        "type": "string",
        "validation": None,
        "db_column": "category",
        "aliases": ["category", "type", "group"]
    },
    {
        "key": "company_name",
        "label": "Brand / Company",
        "required": False,
        "default": "",
        "type": "string",
        "validation": None,
        "db_column": "company_name",
        "aliases": ["brand", "company", "manufacturer", "make", "product code", "brand name", "company_name"]
    },
    {
        "key": "quantity",
        "label": "Quantity (Purchase Qty)",
        "required": False,
        "default": 0,
        "type": "int",
        "validation": lambda v: v >= 0,
        "error_msg": "Quantity cannot be negative",
        "db_column": "purchase_quantity",
        "aliases": ["qty", "quantity", "stock", "p qty", "p.qty", "purchase qty", "purchase quantity", "received qty"]
    },
    {
        "key": "free_qty",
        "label": "Free Quantity",
        "required": False,
        "default": 0,
        "type": "int",
        "validation": lambda v: v >= 0,
        "error_msg": "Free quantity cannot be negative",
        "db_column": "free_quantity",
        "aliases": ["free qty", "free quantity", "free", "bonus qty", "bonus", "free_qty"]
    },
    {
        "key": "purchase_price",
        "label": "Purchase Price",
        "required": False,
        "default": 0.0,
        "type": "float",
        "validation": lambda v: v >= 0,
        "error_msg": "Purchase price cannot be negative",
        "db_column": "purchase_price",
        "aliases": ["purchase price", "buy price", "purchase", "cost", "buy rate", "purchase rate", "1no purchase", "purchase_price"]
    },
    {
        "key": "selling_price",
        "label": "Selling Price",
        "required": False,
        "default": 0.0,
        "type": "float",
        "validation": lambda v: v >= 0,
        "error_msg": "Selling price cannot be negative",
        "db_column": "selling_price",
        "aliases": ["selling price", "sell price", "sale price", "sale rate", "sell rate", "sales rate", "selling_price"]
    },
    {
        "key": "mrp",
        "label": "MRP",
        "required": False,
        "default": 0.0,
        "type": "float",
        "validation": lambda v: v >= 0,
        "error_msg": "MRP cannot be negative",
        "db_column": "mrp",
        "aliases": ["mrp", "maximum retail price"]
    },
    {
        "key": "company_discount",
        "label": "Company Discount %",
        "required": False,
        "default": 0.0,
        "type": "float",
        "validation": lambda v: 0 <= v <= 100,
        "error_msg": "Company discount must be between 0 and 100",
        "db_column": "company_discount",
        "aliases": ["discount", "company discount", "disc%", "discount %", "company_discount"]
    },
    {
        "key": "supplier",
        "label": "Supplier",
        "required": False,
        "default": "",
        "type": "string",
        "validation": None,
        "db_column": "supplier",
        "aliases": ["supplier", "vendor", "source"]
    },
    {
        "key": "low_stock_threshold",
        "label": "Low Stock Threshold",
        "required": False,
        "default": 5,
        "type": "int",
        "validation": lambda v: v >= 0,
        "error_msg": "Low stock threshold cannot be negative",
        "db_column": "low_stock_threshold",
        "aliases": ["low stock", "threshold", "low alert", "minimum", "reorder level", "min stock", "low_stock_threshold"]
    },
    {
        "key": "sub_category",
        "label": "Sub Category",
        "required": False,
        "default": "",
        "type": "string",
        "validation": None,
        "db_column": "sub_category",
        "aliases": ["sub category", "sub-category", "subcategory", "sub_category"]
    },
    {
        "key": "tax_rate",
        "label": "Tax % (GST)",
        "required": False,
        "default": 0.0,
        "type": "float",
        "validation": lambda v: 0 <= v <= 100,
        "error_msg": "Tax % must be between 0 and 100",
        "db_column": "tax_rate",
        "aliases": ["tax %", "tax", "gst", "gst %", "tax_rate", "gst rate"]
    },
    {
        "key": "hsn",
        "label": "HSN Code",
        "required": False,
        "default": "",
        "type": "string",
        "validation": None,
        "db_column": "hsn",
        "aliases": ["hsn", "hsn code", "hsncode"]
    },
]


# Build alias map for fast lookup
COLUMN_ALIAS_MAP = {}
for col in SUPPORTED_COLUMNS:
    for alias in col["aliases"]:
        COLUMN_ALIAS_MAP[alias.upper().strip()] = col["key"]


# ==============================================================================
# SAFE VALUE CONVERTERS
# ==============================================================================

MAX_WORKBOOK_BYTES = 32 * 1024 * 1024
MAX_WORKBOOK_EXPANDED = 128 * 1024 * 1024


def _read_workbook(filepath):
    """Read one bounded snapshot; never extract archive members to disk."""
    with open(os.fspath(filepath), "rb") as stream:
        data = stream.read(MAX_WORKBOOK_BYTES + 1)
    if len(data) > MAX_WORKBOOK_BYTES:
        raise ValueError("Workbook exceeds the size limit.")
    source = io.BytesIO(data)
    if zipfile.is_zipfile(source):
        with zipfile.ZipFile(source) as archive:
            entries = archive.infolist()
            if (len(entries) > 1024 or any(e.flag_bits & 1 for e in entries)
                    or sum(e.file_size for e in entries) > MAX_WORKBOOK_EXPANDED):
                raise ValueError("Workbook archive exceeds the allowed limits.")
    source.seek(0)
    # Preserve literal text such as "NaN" so validation can distinguish it
    # from a genuinely empty cell.
    return pd.read_excel(source, sheet_name=None, header=None, keep_default_na=False)


def _numeric_error(value, kind):
    """Blank cells use the configured default; supplied numbers must be valid."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    try:
        if not isinstance(value, str) and pd.isna(value):
            return None
        if isinstance(value, bool):
            return "Expected a number."
        number = float(value)
        if not math.isfinite(number) or number < 0:
            return "Expected a finite non-negative number."
        if kind == "int" and (not number.is_integer() or number > 2**53 - 1):
            return "Expected a whole number within the supported range."
    except (TypeError, ValueError, OverflowError):
        return "Expected a number."
    return None

def _to_str(val, default=""):
    """Convert to string, handling NaN/None."""
    try:
        if pd.isna(val):
            return default
    except Exception:
        pass
    s = str(val).strip()
    return default if s.upper() in ("NAN", "NAT", "NONE", "") else s


def _to_int(val, default=0):
    """Convert to int, handling NaN/None. Returns default for negative."""
    try:
        if pd.isna(val):
            return default
        v = int(float(val))
        return v if v >= 0 else default
    except Exception:
        return default


def _to_float(val, default=0.0):
    """Convert to float, handling NaN/None. Returns default for negative."""
    try:
        if pd.isna(val):
            return default
        v = float(val)
        return v if v >= 0 else default
    except Exception:
        return default


# ==============================================================================
# HEADER DETECTION & COLUMN MAPPING
# ==============================================================================

def _find_header_row(df: pd.DataFrame, keywords: List[str]) -> Optional[int]:
    """Find the row index that contains column headers."""
    for i in range(min(15, len(df))):
        row_vals = [str(v).upper().strip() for v in df.iloc[i] if str(v) not in ("nan", "NaT", "")]
        score = sum(1 for k in keywords if any(k in rv for rv in row_vals))
        if score >= 2:
            return i
    return None


def _normalize_header(header: str) -> str:
    """Normalize header for matching."""
    return header.upper().strip()


def _map_columns(headers: List[str]) -> Tuple[Dict[int, str], List[str], List[str]]:
    """
    Map Excel column indices to internal field keys.
    
    Returns:
        - mapping: {col_index: field_key}
        - unmapped: list of column headers that couldn't be mapped
        - ambiguous: list of column headers that matched multiple fields
    """
    mapping = {}
    unmapped = []
    ambiguous = []
    used_keys = set()
    
    for idx, header in enumerate(headers):
        norm = _normalize_header(header)
        
        # Exact alias match
        matched_key = COLUMN_ALIAS_MAP.get(norm)
        
        if matched_key:
            # Check if this key is already mapped (duplicate column)
            if matched_key in used_keys:
                ambiguous.append(f"Column {idx} ('{header}'): duplicate mapping for '{matched_key}'")
            else:
                mapping[idx] = matched_key
                used_keys.add(matched_key)
        else:
            # No match found
            unmapped.append(f"Column {idx} ('{header}'): no matching field")
    
    return mapping, unmapped, ambiguous


def _get_product_by_id(conn, pid):
    """Get product by ID using the provided connection (for transaction consistency)."""
    row = conn.execute("SELECT * FROM products WHERE id=?", (pid,)).fetchone()
    return dict(row) if row else None


# ==============================================================================
# VALIDATION
# ==============================================================================

class ValidationError(Exception):
    """Structured validation error with row, column, value, message."""
    def __init__(self, row_num: int, column: str, value: Any, message: str, severity: str = "ERROR"):
        self.row_num = row_num
        self.column = column
        self.value = value
        self.message = message
        self.severity = severity
        super().__init__(f"Row {row_num}, {column}: {message} (value: {value!r})")


def _validate_row(row_data: Dict[str, Any], row_num: int, mapping: Dict[int, str], headers: List[str]) -> List[ValidationError]:
    """Validate a single row of data. Returns list of validation errors."""
    errors = []
    
    for col_def in SUPPORTED_COLUMNS:
        key = col_def["key"]
        required = col_def["required"]
        validation = col_def["validation"]
        error_msg = col_def.get("error_msg", "Invalid value")
        default = col_def["default"]
        
        # Find the column index for this field
        col_idx = None
        for idx, mapped_key in mapping.items():
            if mapped_key == key:
                col_idx = idx
                break
        
        # Get raw value
        raw_value = row_data.get(col_idx, default)
        
        # Check required
        if required and (raw_value is None or raw_value == "" or (isinstance(raw_value, str) and raw_value.strip() == "")):
            errors.append(ValidationError(row_num, key, raw_value, f"{col_def['label']} is required"))
            continue
        
        # Validate raw value for negative numbers BEFORE conversion
        if col_def["type"] in ("int", "float"):
            problem = _numeric_error(raw_value, col_def["type"])
            if problem:
                errors.append(ValidationError(row_num, key, raw_value, problem))
                continue
        
        # Type conversion and validation
        try:
            if col_def["type"] == "int":
                value = _to_int(raw_value, default)
            elif col_def["type"] == "float":
                value = _to_float(raw_value, default)
            else:
                value = _to_str(raw_value, default)
            
            if validation and not validation(value):
                errors.append(ValidationError(row_num, key, raw_value, error_msg))
                
        except Exception as e:
            errors.append(ValidationError(row_num, key, raw_value, f"Type conversion error: {e}"))
    
    return errors


# ==============================================================================
# DUPLICATE DETECTION & PRODUCT MATCHING
# ==============================================================================

def _find_existing_product(conn, product_code: str, name: str, company_name: str) -> Optional[dict]:
    """
    Find existing product using the hierarchy:
    1. product_code (SKU) - exact match, case-insensitive
    2. name + company_name - exact match, case-insensitive
    3. name only - exact match, case-insensitive (with warning)
    """
    if product_code:
        row = conn.execute(
            "SELECT * FROM products WHERE LOWER(product_code)=LOWER(?)",
            (product_code,)
        ).fetchone()
        if row:
            return dict(row)
    
    if company_name:
        row = conn.execute(
            "SELECT * FROM products WHERE LOWER(name)=LOWER(?) AND LOWER(COALESCE(company_name,''))=LOWER(?)",
            (name, company_name)
        ).fetchone()
        if row:
            return dict(row)
    
    # Name-only match - this is ambiguous, should warn
    row = conn.execute(
        "SELECT * FROM products WHERE LOWER(name)=LOWER(?)",
        (name,)
    ).fetchone()
    if row:
        return dict(row)
    
    return None


# ==============================================================================
# PRICE CONFLICT DETECTION
# ==============================================================================

def _detect_price_conflicts(existing: dict, new_data: dict) -> List[str]:
    """Detect price differences between existing and new data."""
    warnings = []
    fields_to_check = [
        ("purchase_price", "Purchase Price"),
        ("selling_price", "Selling Price"),
        ("mrp", "MRP"),
        ("company_discount", "Company Discount"),
    ]
    
    for field, label in fields_to_check:
        existing_val = existing.get(field, 0) or 0
        new_val = new_data.get(field, 0) or 0
        if abs(existing_val - new_val) > 0.001:  # Float comparison
            warnings.append(f"{label}: existing ₹{existing_val:.2f} → new ₹{new_val:.2f}")
    
    return warnings


# ==============================================================================
# PREVIEW / DRY-RUN
# ==============================================================================

def preview_import(filepath: str, *, _sheets=None) -> Dict[str, Any]:
    """
    Perform a complete dry-run of the import without modifying the database.
    Returns detailed statistics and warnings for user confirmation.
    """
    result = {
        "file_path": filepath,
        "sheets": {},
        "summary": {
            "total_rows": 0,
            "valid_rows": 0,
            "invalid_rows": 0,
            "new_products": 0,
            "existing_products": 0,
            "price_conflicts": 0,
            "warnings": 0,
            "errors": 0,
        },
        "errors": [],
        "warnings": [],
        "row_details": [],  # List of {row_num, status, product_name, action, warnings, errors}
    }
    
    try:
        all_sheets = _read_workbook(filepath) if _sheets is None else _sheets
    except Exception as e:
        result["errors"].append(f"Cannot read file: {e}")
        return result
    
    conn = db.get_connection()
    try:
        for sheet_name, df_raw in all_sheets.items():
            if df_raw.empty:
                result["sheets"][sheet_name] = {"skipped": True, "reason": "Empty sheet"}
                continue
            
            sheet_result = _preview_sheet(conn, sheet_name, df_raw)
            result["sheets"][sheet_name] = sheet_result
            
            # Aggregate summary
            result["summary"]["total_rows"] += sheet_result.get("total_rows", 0)
            result["summary"]["valid_rows"] += sheet_result.get("valid_rows", 0)
            result["summary"]["invalid_rows"] += sheet_result.get("invalid_rows", 0)
            result["summary"]["new_products"] += sheet_result.get("new_products", 0)
            result["summary"]["existing_products"] += sheet_result.get("existing_products", 0)
            result["summary"]["price_conflicts"] += sheet_result.get("price_conflicts", 0)
            result["summary"]["warnings"] += sheet_result.get("warnings", 0)
            result["summary"]["errors"] += sheet_result.get("errors", 0)
            
            # Aggregate row details
            result["row_details"].extend(sheet_result.get("row_details", []))
            
    finally:
        conn.close()
    
    return result


def _preview_valid_detail(conn, row_data, mapping, row_num):
    """Project a validated row without changing inventory."""
    columns = {name: index for index, name in mapping.items()}
    name = _to_str(row_data.get(columns.get("name"), ""))
    if not name:
        return {"row_num": row_num, "status": "INVALID", "product_name": "",
                "action": "SKIP", "errors": ["Product name is empty"], "warnings": []}
    code = _to_str(row_data.get(columns.get("product_code"), ""))
    company = _to_str(row_data.get(columns.get("company_name"), ""))
    existing = _find_existing_product(conn, code, name, company)
    prices = {key: _to_float(row_data.get(columns[key]))
              for key in ("purchase_price", "selling_price", "mrp", "company_discount")
              if key in columns}
    warnings = _detect_price_conflicts(existing, prices) if existing else []
    return {"row_num": row_num, "status": "VALID", "product_name": name,
            "product_code": code, "company_name": company,
            "action": "UPDATE" if existing else "ADD", "warnings": warnings, "errors": [],
            "quantity": _to_int(row_data.get(columns.get("quantity")), 0),
            "free_qty": _to_int(row_data.get(columns.get("free_qty")), 0)}


def _preview_sheet(conn, sheet_name: str, df_raw: pd.DataFrame) -> Dict[str, Any]:
    """Preview a single sheet."""
    result = {
        "sheet_name": sheet_name,
        "total_rows": 0,
        "valid_rows": 0,
        "invalid_rows": 0,
        "new_products": 0,
        "existing_products": 0,
        "price_conflicts": 0,
        "warnings": 0,
        "errors": 0,
        "row_details": [],
        "detected_headers": [],
        "column_mapping": {},
        "unmapped_columns": [],
        "ambiguous_columns": [],
    }
    
    # Detect header row
    header_row = _find_header_row(df_raw, ["NAME", "PRODUCT", "SKU", "CODE", "QTY", "QUANTITY", "PRICE", "PURCHASE", "SALE"])
    if header_row is None:
        result["errors"] = 1
        result["row_details"].append({
            "row_num": 0,
            "status": "ERROR",
            "message": "Could not detect header row. Ensure first row contains column names."
        })
        return result
    
    headers = [str(v) for v in df_raw.iloc[header_row]]
    result["detected_headers"] = headers
    
    # Map columns
    mapping, unmapped, ambiguous = _map_columns(headers)
    result["column_mapping"] = {str(k): v for k, v in mapping.items()}
    result["unmapped_columns"] = unmapped
    result["ambiguous_columns"] = ambiguous
    
    if ambiguous:
        result["warnings"] += len(ambiguous)
    
    # Process data rows
    data_rows = df_raw.iloc[header_row + 1:]
    
    for row_idx, (_, row) in enumerate(data_rows.iterrows(), start=header_row + 2):
        row_num = row_idx
        row_data = {i: row.iloc[i] if i < len(row) else None for i in range(len(headers))}
        
        # Validate
        errors = _validate_row(row_data, row_num, mapping, headers)
        
        if errors:
            result["invalid_rows"] += 1
            result["errors"] += len([e for e in errors if e.severity == "ERROR"])
            result["warnings"] += len([e for e in errors if e.severity == "WARNING"])
            result["row_details"].append({
                "row_num": row_num,
                "status": "INVALID",
                "product_name": _to_str(row_data.get(next((k for k, v in mapping.items() if v == "name"), None), "")),
                "action": "SKIP",
                "errors": [f"{e.column}: {e.message}" for e in errors],
                "warnings": [],
            })
            continue
        
        detail = _preview_valid_detail(conn, row_data, mapping, row_num)
        if detail["status"] == "INVALID":
            result["invalid_rows"] += 1
            result["row_details"].append(detail)
            continue
        if detail["action"] == "UPDATE":
            result["existing_products"] += 1
            if detail["warnings"]:
                result["price_conflicts"] += 1
        else:
            result["new_products"] += 1
        result["valid_rows"] += 1
        result["row_details"].append(detail)

    result["total_rows"] = result["valid_rows"] + result["invalid_rows"]
    return result


# ==============================================================================
# ACTUAL IMPORT (with transaction)
# ==============================================================================

def import_inventory_from_excel(filepath: str, confirm: bool = True, preview_only: bool = False) -> Dict[str, Any]:
    """
    Import inventory from Excel file.
    
    Args:
        filepath: Path to Excel file
        confirm: If False, skip confirmation (use after preview)
        preview_only: If True, only run preview and return results
    
    Returns:
        Result dictionary with added, updated, errors, and detailed report
    """
    if preview_only:
        return preview_import(filepath)
    
    # Validate and post the same parsed snapshot even if the file changes.
    try:
        sheets = _read_workbook(filepath)
    except Exception as e:
        return {"added": 0, "updated": 0, "total": 0,
                "errors": [f"Cannot read file: {e}"], "sheet_results": {}}
    preview = preview_import(filepath, _sheets=sheets)
    
    if preview["summary"]["valid_rows"] == 0:
        # Collect all row-level errors
        all_errors = list(preview["errors"])
        for sheet_name, sheet_data in preview["sheets"].items():
            for row_detail in sheet_data.get("row_details", []):
                for err in row_detail.get("errors", []):
                    all_errors.append(f"Row {row_detail['row_num']}: {err}")
        
        return {
            "added": 0,
            "updated": 0,
            "errors": all_errors if all_errors else ["No valid rows to import"],
            "total": 0,
            "sheet_results": preview["sheets"],
            "preview": preview,
        }
    
    if preview["summary"]["errors"] > 0 and not confirm:
        return {
            "added": 0,
            "updated": 0,
            "errors": ["Import has validation errors. Fix errors or use confirm=True to import valid rows only."],
            "total": 0,
            "sheet_results": preview["sheets"],
            "preview": preview,
        }
    
    # Now do actual import
    return _execute_import(filepath, preview, _sheets=sheets)


def _execute_import(filepath: str, preview: Dict[str, Any], *, _sheets=None) -> Dict[str, Any]:
    """Execute the actual import using preview data."""
    result = {
        "added": 0,
        "updated": 0,
        "errors": [],
        "total": 0,
        "sheet_results": {},
        "price_conflicts": [],
        "warnings": 0,  # Changed from list to int counter
        "stock_changes": [],  # For verification
    }
    
    try:
        all_sheets = _read_workbook(filepath) if _sheets is None else _sheets
    except Exception as e:
        result["errors"].append(f"Cannot read file: {e}")
        return result
    
    conn = db.get_connection()
    try:
        conn.execute("BEGIN")
        
        for sheet_name, df_raw in all_sheets.items():
            if df_raw.empty:
                continue
            
            sheet_preview = preview["sheets"].get(sheet_name, {})
            if not sheet_preview or sheet_preview.get("skipped"):
                continue
            
            sr = _import_sheet(conn, sheet_name, df_raw, sheet_preview)
            result["added"] += sr["added"]
            result["updated"] += sr["updated"]
            result["total"] += sr["total"]
            result["errors"] += sr["errors"]
            result["warnings"] += sr["warnings"]  # Now both are ints
            result["price_conflicts"].extend(sr["price_conflicts"])
            result["stock_changes"].extend(sr["stock_changes"])
            result["sheet_results"][sheet_name] = sr
        
        # Check for any critical errors
        if result["errors"]:
            conn.rollback()
            result.update(added=0, updated=0, total=0, stock_changes=[],
                          sheet_results={}, rolled_back=True)
        else:
            conn.commit()
            
    except Exception as e:
        conn.rollback()
        result.update(added=0, updated=0, total=0, stock_changes=[],
                      sheet_results={}, rolled_back=True)
        result["errors"].append(f"Import failed: {e}")
    finally:
        conn.close()
    
    return result


def _import_sheet(conn, sheet_name: str, df_raw: pd.DataFrame, sheet_preview: Dict) -> Dict[str, Any]:
    """Import a single sheet within a transaction."""
    result = {
        "added": 0,
        "updated": 0,
        "errors": [],
        "warnings": 0,
        "total": 0,
        "price_conflicts": [],
        "stock_changes": [],
        "row_results": [],
    }
    
    # Track products added/updated in this import session to handle duplicates within the same file
    session_products = {}  # key: (product_code, name, company_name) -> product_id
    
    header_row = _find_header_row(df_raw, ["NAME", "PRODUCT", "SKU", "CODE", "QTY", "QUANTITY", "PRICE", "PURCHASE", "SALE"])
    if header_row is None:
        result["errors"].append("Header row not found")
        return result
    
    headers = [str(v) for v in df_raw.iloc[header_row]]
    mapping, _, _ = _map_columns(headers)
    data_rows = df_raw.iloc[header_row + 1:]
    
    for row_idx, (_, row) in enumerate(data_rows.iterrows(), start=header_row + 2):
        row_num = row_idx
        row_data = {i: row.iloc[i] if i < len(row) else None for i in range(len(headers))}
        
        # Validate (should pass since preview passed)
        errors = _validate_row(row_data, row_num, mapping, headers)
        if errors:
            # For atomic import, raise exception to trigger rollback
            raise ValueError(f"Row {row_num}: {errors[0].message}")
        
        # Extract all fields
        extracted = {}
        for col_def in SUPPORTED_COLUMNS:
            key = col_def["key"]
            col_idx = next((k for k, v in mapping.items() if v == key), None)
            if col_idx is not None:
                if col_def["type"] == "int":
                    extracted[key] = _to_int(row_data.get(col_idx), col_def["default"])
                elif col_def["type"] == "float":
                    extracted[key] = _to_float(row_data.get(col_idx), col_def["default"])
                else:
                    extracted[key] = _to_str(row_data.get(col_idx), col_def["default"])
            else:
                extracted[key] = col_def["default"]
        
        name = extracted["name"]
        product_code = db._normalize_identifier(extracted["product_code"])
        company_name = extracted["company_name"]
        
        if not name:
            continue
        
        # Create session key for duplicate detection within this import
        session_key = (product_code.lower() if product_code else "", name.lower(), company_name.lower())
        
        # Check if we already processed this product in this session
        existing = None
        if session_key in session_products:
            # Product was added/updated earlier in this import
            existing = _get_product_by_id(conn, session_products[session_key])
        else:
            # Check database for existing product
            existing = _find_existing_product(conn, product_code, name, company_name)
            if existing:
                session_products[session_key] = existing["id"]
        
        # Detect price conflicts
        price_warnings = []
        if existing:
            new_price_data = {k: extracted[k] for k in ["purchase_price", "selling_price", "mrp", "company_discount"]}
            price_warnings = _detect_price_conflicts(existing, new_price_data)
            if price_warnings:
                result["price_conflicts"].extend([f"Row {row_num} ({name}): {w}" for w in price_warnings])
        
        now = db._now()
        eff_price = extracted["purchase_price"] * (1 - extracted["company_discount"] / 100) if extracted["company_discount"] else extracted["purchase_price"]
        mrp_val = extracted["mrp"] or extracted["selling_price"]
        
        try:
            if existing:
                # UPDATE - ADD to existing quantity (ADD semantics)
                old_qty = existing.get("quantity", 0)
                old_purchase_qty = existing.get("purchase_quantity", 0)
                old_free_qty = existing.get("free_quantity", 0)
                effective_code = product_code or db._normalize_identifier(
                    existing.get("product_code", ""))
                effective_code = db._assert_unique_identifier(
                    conn, effective_code, exclude_product_id=existing["id"],
                    label="Product code")
                
                new_qty = old_qty + extracted["quantity"] + extracted["free_qty"]
                new_purchase_qty = old_purchase_qty + extracted["quantity"]
                new_free_qty = old_free_qty + extracted["free_qty"]
                
                # Update product with new prices (from Excel) and added quantities
                conn.execute(
                    """UPDATE products SET
                       name=?,category=?,product_code=?,item_type=?,sub_category=?,company_name=?,
                       quantity=?,purchase_quantity=?,free_quantity=?,
                       purchase_price=?,selling_price=?,mrp=?,company_discount=?,effective_purchase_price=?,
                       supplier=?,low_stock_threshold=?,updated_at=?,status=?,tax_rate=?,hsn=? WHERE id=?""",
                    (name, extracted["category"], effective_code,
                     existing.get("item_type", "product"),
                     extracted["sub_category"] or existing.get("sub_category", ""),
                     company_name or existing.get("company_name", ""),
                     new_qty, new_purchase_qty, new_free_qty,
                     extracted["purchase_price"], extracted["selling_price"], mrp_val,
                     extracted["company_discount"], eff_price,
                     extracted["supplier"], extracted["low_stock_threshold"], now, "Active",
                     float(extracted.get("tax_rate", 0) or 0),
                     extracted.get("hsn", "") or existing.get("hsn", ""),
                     existing["id"]))
                
                # Record stock change in history
                change = new_qty - old_qty
                conn.execute(
                    """INSERT INTO stock_history
                       (item_type,source_table,source_id,product_name,change_qty,
                        balance_after,reason,ref_type,ref_id,created_at)
                       VALUES('product','products',?,?,?,?,'Import Update','product_import',?,?)""",
                    (existing["id"], name, change, new_qty, existing["id"], now))
                
                result["updated"] += 1
                result["stock_changes"].append({
                    "product_id": existing["id"],
                    "product_name": name,
                    "old_qty": old_qty,
                    "added_qty": extracted["quantity"] + extracted["free_qty"],
                    "new_qty": new_qty,
                    "action": "UPDATE_ADD"
                })
                result["row_results"].append({
                    "row": row_num,
                    "product": name,
                    "action": "UPDATED",
                    "old_qty": old_qty,
                    "new_qty": new_qty,
                    "price_warnings": price_warnings
                })
            else:
                # ADD new product
                display_id = db._next_display_id(conn, extracted["category"])
                if not product_code:
                    product_code = display_id
                else:
                    product_code = db._assert_unique_identifier(
                        conn, product_code, label="Product code")
                
                # Insert product
                cur = conn.execute(
                    """INSERT INTO products
                       (display_id,product_code,item_type,category,sub_category,is_service,is_product,
                        name,company_name,quantity,purchase_quantity,free_quantity,
                        purchase_price,selling_price,mrp,company_discount,effective_purchase_price,
                        supplier,low_stock_threshold,created_at,updated_at,status,tax_rate,hsn)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (display_id, product_code, "product", extracted["category"],
                     extracted["sub_category"], 0, 1,
                     name, company_name,
                     extracted["quantity"] + extracted["free_qty"],
                     extracted["quantity"], extracted["free_qty"],
                     extracted["purchase_price"], extracted["selling_price"], mrp_val,
                     extracted["company_discount"], eff_price,
                     extracted["supplier"], extracted["low_stock_threshold"],
                     now, now, "Active",
                     float(extracted.get("tax_rate", 0) or 0),
                     extracted.get("hsn", "")))
                new_id = cur.lastrowid
                
                # Record initial stock in history
                conn.execute(
                    """INSERT INTO stock_history
                       (item_type,source_table,source_id,product_name,change_qty,
                        balance_after,reason,ref_type,ref_id,created_at)
                       VALUES('product','products',?,?,?,?,'Initial Stock','product_import',?,?)""",
                    (new_id, name, extracted["quantity"] + extracted["free_qty"],
                     extracted["quantity"] + extracted["free_qty"], new_id, now))
                
                # Track in session for duplicate detection
                session_products[session_key] = new_id
                
                result["added"] += 1
                result["stock_changes"].append({
                    "product_id": new_id,
                    "product_name": name,
                    "old_qty": 0,
                    "added_qty": extracted["quantity"] + extracted["free_qty"],
                    "new_qty": extracted["quantity"] + extracted["free_qty"],
                    "action": "ADD_NEW"
                })
                result["row_results"].append({
                    "row": row_num,
                    "product": name,
                    "action": "ADDED",
                    "new_qty": extracted["quantity"] + extracted["free_qty"],
                    "price_warnings": price_warnings
                })
            
            result["total"] += 1
            
        except Exception as e:
            raise ValueError(f"Row {row_num} ({name}): {e}")
    
    return result


# ==============================================================================
# EXPORT FUNCTIONS (unchanged but cleaned)
# ==============================================================================

def _fit_columns(writer, sheet_name: str, df: pd.DataFrame):
    try:
        ws = writer.sheets[sheet_name]
        for col in ws.columns:
            max_len = max((len(str(c.value)) for c in col if c.value), default=10)
            ws.column_dimensions[col[0].column_letter].width = min(max_len + 4, 55)
    except Exception:
        pass


def _stamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


_EXPORT_PREFIXES = ("Inventory_", "Full_Report_", "Sample_",
                    "Balance_", "Template_")


def _prune_exports(keep=30):
    """Retention: keep only the newest Yuva-generated workbooks.

    Matches known filename prefixes only — never touches foreign files.
    Best-effort; export must succeed even if pruning fails.
    """
    try:
        os.makedirs(EXPORT_DIR, exist_ok=True)
        cands = []
        for f in os.listdir(EXPORT_DIR):
            if f.endswith(".xlsx") and f.startswith(_EXPORT_PREFIXES):
                p = os.path.join(EXPORT_DIR, f)
                try:
                    cands.append((os.stat(p).st_mtime, p))
                except OSError:
                    continue
        cands.sort(reverse=True)
        for _, p in cands[keep:]:
            try:
                os.remove(p)
            except OSError:
                pass
    except Exception as e:
        import logging
        logging.error(f"export retention: {e}")


def _literal_export_text(writer):
    """Keep all business text literal in generated workbooks, including '=…'."""
    for sheet in writer.sheets.values():
        for row in sheet.iter_rows():
            for cell in row:
                if isinstance(cell.value, str):
                    cell.data_type = "s"


def export_inventory_to_excel() -> str:
    """Export all products to Excel."""
    rows = db.get_all_products()
    df = pd.DataFrame(rows)
    fp = os.path.join(EXPORT_DIR, f"Inventory_{_stamp()}.xlsx")
    with pd.ExcelWriter(fp, engine="openpyxl") as w:
        df.to_excel(w, sheet_name="Inventory", index=False)
        _fit_columns(w, "Inventory", df)
        _literal_export_text(w)
    _prune_exports()
    return fp


def export_full_report() -> str:
    """Export comprehensive report with multiple sheets."""
    fp = os.path.join(EXPORT_DIR, f"Full_Report_{_stamp()}.xlsx")

    inv_rows = []
    for p in db.get_all_products():
        inv_rows.append({
            "Product": p["name"],
            "Category": p["category"],
            "Brand/Company": p.get("company_name", ""),
            "Stock": p["quantity"],
            "Purchase Qty": p.get("purchase_quantity", p["quantity"]),
            "Free Qty": p.get("free_quantity", 0),
            "Buy Price": p["purchase_price"],
            "Sell Price": p["selling_price"],
            "MRP": p.get("mrp", p["selling_price"]),
            "Disc%": p.get("company_discount", 0),
            "Stock Value": round(p["quantity"] * p["purchase_price"], 2),
            "Supplier": p.get("supplier", ""),
            "Low Alert": p["low_stock_threshold"],
            "Product Code": p.get("product_code", ""),
            "Tax %": p.get("tax_rate", 0),
            "HSN": p.get("hsn", ""),
            "Status": "LOW STOCK" if p["quantity"] <= p["low_stock_threshold"] else "OK",
        })

    sheets = [
        ("Inventory", pd.DataFrame(inv_rows)),
        ("Sales", pd.DataFrame(db.get_all_sales())),
        ("Bills", pd.DataFrame(db.get_all_bills())),
        ("Purchases", pd.DataFrame(db.get_all_purchases())),
        ("Expenses", pd.DataFrame(db.get_all_expenses())),
        ("Services", pd.DataFrame(db.get_all_services())),
        ("LowStock", pd.DataFrame(db.get_low_stock_products())),
        ("TemperedGlass", pd.DataFrame([{
            "Glass": g.get("glass_name", ""),
            "Number": g.get("glass_number", ""),
            "Stock": g.get("quantity", 0),
            "Buy Price": g.get("purchase_price", 0),
            "Sell Price": g.get("selling_price", 0),
            "Tax %": g.get("tax_rate", 0),
            "HSN": g.get("hsn", ""),
            "Supplier": g.get("supplier", ""),
        } for g in db.get_all_glass()])),
        ("Customers", pd.DataFrame([{
            "Name": c.get("name", ""),
            "Phone": c.get("phone", ""),
            "Due ₹": db.get_customer_dues(c["id"]),
        } for c in db.get_all_customers()])),
        ("Suppliers", pd.DataFrame([{
            "Name": s.get("name", ""),
            "Phone": s.get("phone", ""),
            "Payable ₹": db.get_supplier_dues(s["id"]),
        } for s in db.get_all_suppliers()])),
        ("StockHistory", pd.DataFrame([{
            "Date": r.get("created_at", "")[:16],
            "Item": r.get("product_name", ""),
            "Change": r.get("change_qty", 0),
            "Balance": r.get("balance_after", 0),
            "Reason": r.get("reason", ""),
            "Ref": f"{r.get('ref_type', '')}#{r.get('ref_id', 0)}",
            "By": r.get("created_by", ""),
        } for r in db.get_stock_history(limit=5000)])),
    ]
    with pd.ExcelWriter(fp, engine="openpyxl") as w:
        for name, df in sheets:
            if not df.empty:
                df.to_excel(w, sheet_name=name, index=False)
                _fit_columns(w, name, df)
        _literal_export_text(w)
    _prune_exports()
    return fp


def generate_sample_template() -> str:
    """Generate the standard import template."""
    data = {
        "product_code":        ["", "", ""],
        "name":                ["A4 Paper Ream", "Pen Blue", "Samsung A12 Screen"],
        "category":            ["Stationery", "Stationery", "Mobile Spares"],
        "company_name":        ["", "", "Samsung"],
        "quantity":            [50, 100, 10],
        "free_qty":            [0, 0, 2],
        "purchase_price":      [180.0, 7.0, 600.0],
        "selling_price":       [220.0, 10.0, 850.0],
        "mrp":                 [220.0, 10.0, 900.0],
        "company_discount":    [0, 0, 5],
        "supplier":            ["Paper Co", "Pen Mart", "Spare Hub"],
        "low_stock_threshold": [10, 20, 3],
        "sub_category":        ["", "", ""],
        "tax_rate":            [0, 0, 18],
        "hsn":                 ["", "", ""],
    }
    path = os.path.join(EXPORT_DIR, "Sample_Import_Template.xlsx")
    pd.DataFrame(data).to_excel(path, index=False, engine="openpyxl")
    return path


# ==============================================================================
# TEMPERED GLASS IMPORT (kept separate for specialized handling)
# ==============================================================================

def import_tempered_glass_from_excel(filepath: str) -> Dict[str, Any]:
    """Import tempered glass from Excel - specialized handler."""
    result = {"added": 0, "updated": 0, "compatibility_added": 0,
              "duplicates": 0, "errors": [], "total": 0, "sheet_results": {}}
    try:
        sheets = _read_workbook(filepath)
    except Exception as e:
        result["errors"].append(f"Cannot read file: {e}")
        return result

    for sheet_name, df_raw in sheets.items():
        sr = _import_tempered_glass_sheet(df_raw, sheet_name)
        for key in ("added", "updated", "compatibility_added", "duplicates", "total"):
            result[key] += sr[key]
        result["errors"] += sr["errors"]
        result["sheet_results"][sheet_name] = sr
    return result


def _import_tempered_glass_sheet(df_raw: pd.DataFrame, sheet_name: str) -> Dict[str, Any]:
    """Import a tempered glass sheet."""
    result = {"added": 0, "updated": 0, "compatibility_added": 0,
              "duplicates": 0, "errors": [], "total": 0}
    
    hrow = _find_header_row(df_raw, ["MODEL", "GLASS"])
    if hrow is None:
        hrow = _find_header_row(df_raw, ["S.NO", "PURCH"])
    if hrow is None:
        return result

    header = [str(v).strip().upper() for v in df_raw.iloc[hrow]]
    looks_like_glass = (
        "TEMPER" in sheet_name.upper()
        or any("GLASS" in h or "COMPATIBLE" in h for h in header)
    )
    if not looks_like_glass:
        return result

    def find_col(*names):
        for i, h in enumerate(header):
            if any(n in h for n in names):
                return i
        return None

    model_col = find_col("MODEL", "MOBILE")
    name_col = find_col("GLASS NAME", "GLASS", "PRODUCT", "DESCRIPTION")
    number_col = find_col("GLASS NUMBER", "GLASS NO", "NUMBER", "S.NO", "SNO")
    buy_col = find_col("PURCHASE", "BUY")
    sell_col = find_col("SELL", "SALE")
    qty_col = find_col("QTY", "QUANTITY", "STOCK")
    supplier_col = find_col("SUPPLIER")
    compat_col = find_col("COMPATIBLE")

    legacy_temper = name_col is None and model_col is not None and qty_col is not None

    conn = db.get_connection()
    try:
        conn.execute("BEGIN")
        for row_num, (_, row) in enumerate(df_raw.iloc[hrow + 1:].iterrows(), start=hrow + 2):
            try:
                if legacy_temper:
                    brand = _to_str(row.get(model_col, ""))
                    compatibility = _legacy_temper_models(row)
                    first_model = compatibility[0] if compatibility else ""
                    glass_name = " ".join(x for x in (brand, first_model, "Glass") if x).strip()
                    glass_number = _to_str(row.get(number_col, "")) if number_col is not None else _to_str(row.get(0, ""))
                    if not glass_number:
                        glass_number = f"{sheet_name}-{row_num}"
                else:
                    glass_name = _to_str(row.get(name_col, ""))
                    glass_number = _to_str(row.get(number_col, "")) if number_col is not None else ""
                    compatibility = []
                    if model_col is not None:
                        compatibility += _split_models(_to_str(row.get(model_col, "")))
                    if compat_col is not None:
                        compatibility += _split_models(_to_str(row.get(compat_col, "")))
                
                if not glass_name:
                    continue
                
                for column, kind in ((qty_col, "int"), (buy_col, "float"), (sell_col, "float")):
                    if column is not None and _numeric_error(row.get(column), kind):
                        raise ValueError("Invalid quantity or price.")
                qty = _to_int(row.get(qty_col, 0)) if qty_col is not None else 0
                buy = _to_float(row.get(buy_col, 0)) if buy_col is not None else 0.0
                sell = _to_float(row.get(sell_col, 0)) if sell_col is not None else 0.0
                if legacy_temper and sell <= 0:
                    sell = buy + 75 if buy else 0.0
                elif sell <= 0:
                    sell = buy
                supplier = _to_str(row.get(supplier_col, "")) if supplier_col is not None else ""
                result["total"] += 1

                ex = None
                if glass_number:
                    ex = conn.execute(
                        "SELECT id, quantity FROM tempered_glass WHERE LOWER(glass_number)=LOWER(?)",
                        (glass_number,)).fetchone()
                if not ex:
                    ex = conn.execute(
                        "SELECT id, quantity FROM tempered_glass WHERE LOWER(glass_name)=LOWER(?)",
                        (glass_name,)).fetchone()

                if ex:
                    gid = ex["id"]
                    glass_number = db._assert_unique_identifier(
                        conn, glass_number, exclude_glass_id=gid,
                        label="Glass number")
                    old_qty = int(ex["quantity"] or 0)
                    new_qty = old_qty + qty
                    conn.execute(
                        """UPDATE tempered_glass SET glass_name=?,glass_number=?,quantity=?,
                           purchase_price=?,selling_price=?,supplier=?,updated_at=? WHERE id=?""",
                        (glass_name, glass_number, new_qty, buy, sell, supplier, db._now(), gid))
                    if qty:
                        conn.execute(
                            """INSERT INTO stock_history
                               (item_type,source_table,source_id,product_name,change_qty,
                                balance_after,reason,ref_type,ref_id,created_at)
                               VALUES('tempered_glass','tempered_glass',?,?,?,?,'Import Update','glass_import',?,?)""",
                            (gid, glass_name, qty, new_qty, gid, db._now()))
                    result["updated"] += 1
                    result["duplicates"] += 1
                else:
                    glass_number = db._assert_unique_identifier(
                        conn, glass_number, label="Glass number")
                    cur = conn.execute(
                        """INSERT INTO tempered_glass
                           (glass_name,glass_number,quantity,purchase_price,selling_price,
                            supplier,created_at,updated_at,status)
                           VALUES(?,?,?,?,?,?,?,?,?)""",
                        (glass_name, glass_number, qty, buy, sell, supplier,
                         db._now(), db._now(), "Active"))
                    gid = cur.lastrowid
                    product_code = db._next_glass_product_code(conn, gid)
                    conn.execute("UPDATE tempered_glass SET product_code=? WHERE id=?",
                                 (product_code, gid))
                    if qty:
                        conn.execute(
                            """INSERT INTO stock_history
                               (item_type,source_table,source_id,product_name,change_qty,
                                balance_after,reason,ref_type,ref_id,created_at)
                               VALUES('tempered_glass','tempered_glass',?,?,?,?,'Initial Stock','glass_import',?,?)""",
                            (gid, glass_name, qty, qty, gid, db._now()))
                    result["added"] += 1

                for model in list(dict.fromkeys(compatibility)):
                    exists = conn.execute(
                        """SELECT id FROM glass_compatibility
                           WHERE glass_id=? AND LOWER(model_name)=LOWER(?)""",
                        (gid, model)).fetchone()
                    if not exists:
                        conn.execute(
                            "INSERT INTO glass_compatibility(glass_id,model_name) VALUES(?,?)",
                            (gid, model))
                        result["compatibility_added"] += 1
            except Exception as e:
                result["errors"].append(f"Row {row_num}: {e}")
        if result["errors"]:
            conn.rollback()
            result.update(added=0, updated=0, compatibility_added=0, duplicates=0,
                          total=0, rolled_back=True)
        else:
            conn.commit()
    except Exception as e:
        conn.rollback()
        result.update(added=0, updated=0, compatibility_added=0, duplicates=0,
                      total=0, rolled_back=True)
        result["errors"].append(f"{sheet_name}: import rolled back: {e}")
    finally:
        conn.close()
    return result


def _legacy_temper_models(row):
    models = []
    skip_words = {"FULL", "STOCK", "STOCK VALUE", "TOTAL", "NAN", "NONE"}
    for col in range(7, len(row)):
        value = _to_str(row.get(col, ""))
        if not value:
            continue
        upper = value.upper()
        if upper in skip_words:
            continue
        try:
            float(value)
            continue
        except Exception:
            pass
        models.extend(_split_models(value))
    return list(dict.fromkeys(models))


def _split_models(value):
    models = []
    for part in re.split(r"[,/|;\n]+", value or ""):
        model = part.strip()
        if model and model.upper() not in ("NAN", "NONE", "COMPATIBLE MODELS"):
            models.append(model)
    return list(dict.fromkeys(models))
