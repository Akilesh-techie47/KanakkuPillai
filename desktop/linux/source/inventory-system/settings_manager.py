import json
import os
import sys
from constants import APP_NAME, CANDIDATE_DATA_DIR

# Frozen (PyInstaller EXE) installs may live under Program Files (read-only
# for standard users), so settings must live in per-user %APPDATA% — the
# layout already promised by README/USER_MANUAL. Dev/unfrozen runs keep
# using ./settings.json next to the source.
if getattr(sys, "frozen", False):
    BASE_DIR = os.path.join(
        os.environ.get("APPDATA", os.path.expanduser("~")), CANDIDATE_DATA_DIR)
    os.makedirs(BASE_DIR, exist_ok=True)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SETTINGS_FILE = os.path.join(BASE_DIR, "settings.json")

DEFAULT_SETTINGS = {
    "shop_name": APP_NAME,
    "shop_address": "",
    "shop_phone": "",
    "shop_gst": "",
    "bill_footer_text": "Thank you! Visit again.",
    "bill_proprietor_label": "Proprietor",
    "currency": "INR",
    "currency_symbol": "₹",
    "shop_upi_id": "",
    "duplicate_invoice": True,
    "bill_format": "auto",
    "bill_template_path": "",
    "bill_number_format": "{year}-{seq:04d}",
    "theme": "Light",
    "color_theme": "blue",
    "language": "en",
    "show_purchase_price": False,
    "backup_location": "",
    "auto_backup": True,
    "backup_interval_days": 1,
    "printer_name": "",
    "default_payment_mode": "Cash",
    "dashboard_widgets": [
        "kpi_cards",
        "bar_chart",
        "pie_chart",
        "line_chart",
        "low_stock",
        "best_sellers",
    ],
}


def load():

    if not os.path.exists(SETTINGS_FILE):
        save(DEFAULT_SETTINGS)
        return DEFAULT_SETTINGS.copy()

    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)

        merged = DEFAULT_SETTINGS.copy()
        merged.update(data)

        return merged

    except Exception:
        return DEFAULT_SETTINGS.copy()


def save(data):

    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4)


def get(key, default=None):

    settings = load()
    return settings.get(key, default)


def set(key, value):

    settings = load()
    settings[key] = value
    save(settings)


def get_all():

    return load()


def set_many(data: dict):

    settings = load()

    settings.update(data)

    save(settings)
