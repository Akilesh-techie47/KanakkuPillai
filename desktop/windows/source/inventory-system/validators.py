"""
validators.py — Yuva Inventory System v3.1
Input validation helpers used across all pages.
"""


def validate_product(name, quantity, purchase_price, selling_price, threshold=5):
    """Returns (True, None) or (False, error_message)."""
    if not name or not name.strip():
        return False, "Product name is required."
    if len(name.strip()) > 200:
        return False, "Product name is too long (max 200 chars)."
    try:
        qty = int(quantity)
        if qty < 0:
            return False, "Quantity cannot be negative."
    except (TypeError, ValueError):
        return False, "Quantity must be a whole number."
    try:
        buy = float(purchase_price)
        if buy < 0:
            return False, "Purchase price cannot be negative."
    except (TypeError, ValueError):
        return False, "Purchase price must be a number."
    try:
        sell = float(selling_price)
        if sell < 0:
            return False, "Selling price cannot be negative."
    except (TypeError, ValueError):
        return False, "Selling price must be a number."
    try:
        thr = int(threshold)
        if thr < 0:
            return False, "Low stock threshold cannot be negative."
    except (TypeError, ValueError):
        return False, "Low stock threshold must be a whole number."
    return True, None


def validate_glass(name, quantity, purchase_price, selling_price):
    if not name or not name.strip():
        return False, "Glass name is required."
    try:
        qty = int(quantity)
        if qty < 0:
            return False, "Stock cannot be negative."
    except (TypeError, ValueError):
        return False, "Stock must be a whole number."
    try:
        float(purchase_price)
        float(selling_price)
    except (TypeError, ValueError):
        return False, "Prices must be numbers."
    return True, None


def validate_bill_item(product, quantity, stock):
    try:
        qty = int(quantity)
        if qty <= 0:
            return False, "Quantity must be greater than 0."
        if qty > stock:
            return False, f"Only {stock} in stock for '{product}'."
    except (TypeError, ValueError):
        return False, "Quantity must be a whole number."
    return True, None


def validate_service(customer_name, amount):
    if not customer_name or not customer_name.strip():
        return False, "Customer name is required."
    try:
        amt = float(amount)
        if amt < 0:
            return False, "Amount cannot be negative."
    except (TypeError, ValueError):
        return False, "Amount must be a number."
    return True, None


def validate_purchase(product_name, quantity, purchase_price):
    if not product_name or not product_name.strip():
        return False, "Product name is required."
    try:
        qty = int(quantity)
        if qty <= 0:
            return False, "Quantity must be > 0."
    except (TypeError, ValueError):
        return False, "Quantity must be a whole number."
    try:
        price = float(purchase_price)
        if price < 0:
            return False, "Price cannot be negative."
    except (TypeError, ValueError):
        return False, "Price must be a number."
    return True, None


def validate_recharge(phone, amount):
    if not phone or not phone.strip():
        return False, "Phone number is required."
    try:
        amt = float(amount)
        if amt <= 0:
            return False, "Amount must be > 0."
    except (TypeError, ValueError):
        return False, "Amount must be a number."
    return True, None


def validate_expense(description, amount):
    if not description or not description.strip():
        return False, "Description is required."
    try:
        amt = float(amount)
        if amt <= 0:
            return False, "Amount must be > 0."
    except (TypeError, ValueError):
        return False, "Amount must be a number."
    return True, None


def safe_float(val, default=0.0):
    try:
        v = float(val)
        return v if v == v else default  # nan check
    except (TypeError, ValueError):
        return default


def safe_int(val, default=0):
    try:
        return int(float(val))
    except (TypeError, ValueError):
        return default


def safe_str(val, default=""):
    try:
        import pandas as pd
        if pd.isna(val):
            return default
    except Exception:
        pass
    if val is None:
        return default
    s = str(val).strip()
    return default if s.upper() in ("NAN", "NAT", "NONE", "") else s
