"""i18n.py — Yuva Inventory System v3.4 Internationalization System"""

from __future__ import annotations

import logging

import settings_manager as _cfg

# Language registry
LANGUAGES = {
    "en": "English",
    "ta": "தமிழ்",
    "hi": "हिन्दी",
    "te": "తెలుగు",
    "kn": "ಕನ್ನಡ",
    "ml": "മലയാളം",
    "bn": "বাংলা",
    "mr": "मराठी",
    "gu": "ગુજરાતી",
    "es": "Español",
    "fr": "Français",
    "ar": "العربية",
}

DEFAULT_LANG = "en"

# Translation tables: {language_code: {key: translated_string}}
TRANSLATIONS: dict = {
    "en": {
        "app.title": "Inventory · Billing · Service",
        "app.logout": "Logout",
        "app.back_home": "Dashboard Home",
        "app.back_to_module": "Back to {module} Home",
        "nav.sales": "SALES",
        "nav.purchase": "PURCHASE",
        "nav.accounts": "ACCOUNTS",
        "nav.home": "Home",
        "nav.inventory": "Inventory",
        "nav.reports": "Reports",
        "nav.settings": "Settings",
        "nav.sales_module": "SALES MODULE",
        "nav.purchase_module": "PURCHASE MODULE",
        "nav.accounts_module": "ACCOUNTS MODULE",
        "nav.stock_module": "STOCK MANAGEMENT",
        "card.sales.subtitle": "Billing · Bills History",
        "card.purchase.subtitle": "Inventory · Purchase · History · Glass · Suppliers · Services",
        "card.accounts.subtitle": "Customers · Suppliers · Expenses · Damage · Reports · Settings",
        "card.open": "Open {title}",
        "tile.billing": "New Bill (POS Terminal)",
        "tile.billing.desc": "Create a new sales bill / invoice",
        "tile.bills_history": "Bills History",
        "tile.bills_history.desc": "View, edit, return, and delete bills",
        "tile.inventory": "Inventory",
        "tile.inventory.desc": "Product stock management & Excel I/O",
        "tile.purchase_entry": "Purchase Entry",
        "tile.purchase_entry.desc": "Create new purchase orders from suppliers",
        "tile.purchase_history": "Purchase History",
        "tile.purchase_history.desc": "View past purchase records & details",
        "tile.tempered_glass": "Tempered Glass",
        "tile.tempered_glass.desc": "Glass inventory by mobile model",
        "tile.suppliers": "Suppliers",
        "tile.suppliers.desc": "Manage supplier contacts & accounts",
        "tile.services": "Services",
        "tile.services.desc": "Repair services status & tracking",
        "tile.stock_adjust": "Stock Adjustment",
        "tile.stock_adjust.desc": "Audited stock corrections & movement history",
        "tile.customers": "Customers",
        "tile.customers.desc": "Customer accounts & bill history",
        "tile.expenses": "Expenses",
        "tile.expenses.desc": "Track daily expenses & categories",
        "tile.damage": "Damage / Returns",
        "tile.damage.desc": "Damaged goods & return records",
        "tile.reports": "Reports",
        "tile.reports.desc": "Sales · Profit · Inventory · Balance",
        "tile.settings": "Settings",
        "tile.settings.desc": "Shop · Theme · Bill · Account config",
        "tile.open": "Open →",
        "kpi.total_products": "Total Products",
        "kpi.low_stock": "Low Stock",
        "kpi.pending_service": "Pending Services",
        "kpi.total_bills": "Total Bills",
        "kpi.stock_value": "Stock Value",
        "kpi.today_sales": "Today's Sales",
        "kpi.service_completed": "Service Done (MTD)",
        "kpi.xerox_revenue": "Xerox Revenue",
        "access.denied": "Access denied for '{page}'.",
        "access.denied_body": "Your role does not have permission to view this page.",
        "access.denied_title": "Access Denied",
        "common.save": "Save",
        "common.cancel": "Cancel",
        "common.delete": "Delete",
        "common.edit": "Edit",
        "common.add": "Add",
        "common.search": "Search",
        "common.back": "Back",
        "common.next": "Next",
        "common.close": "Close",
        "common.confirm": "Confirm",
        "common.yes": "Yes",
        "common.no": "No",
        "common.ok": "OK",
        "common.loading": "Loading…",
        "common.export": "Export",
        "common.import": "Import",
        "common.print": "Print",
        "common.refresh": "Refresh",
        "common.select": "Select",
        "common.all": "All",
        "common.none": "None",
        "common.total": "Total",
        "common.date": "Date",
        "common.amount": "Amount",
        "common.quantity": "Quantity",
        "common.price": "Price",
        "common.name": "Name",
        "common.phone": "Phone",
        "common.address": "Address",
        "common.remarks": "Remarks",
        "common.status": "Status",
        "common.actions": "Actions",
        "settings.title": "Settings",
        "settings.shop_info": "Shop Information",
        "settings.bill_config": "Bill Configuration",
        "settings.appearance": "Appearance",
        "settings.language": "Language",
        "settings.language_hint": "Interface language (restart for full effect)",
        "settings.backup": "Backup & Restore",
        "settings.users": "User Management",
        "settings.about": "About",
        "login.title": "Login",
        "login.username": "Username",
        "login.password": "Password",
        "login.submit": "Login",
        "login.error": "Invalid username or password",
        "msg.saved": "Saved",
        "msg.saved_body": "Settings saved successfully.",
        "msg.error": "Error",
        "msg.warning": "Warning",
        "msg.success": "Success",
        "msg.confirm_delete": "Are you sure you want to delete this record?",
        "msg.delete_success": "Record deleted successfully.",
        "msg.no_selection": "Please select a record first.",
        "msg.required_field": "This field is required.",
        "msg.invalid_amount": "Please enter a valid amount.",
        "msg.invalid_phone": "Please enter a valid phone number.",
        "msg.backup_success": "Backup completed successfully.",
        "msg.restore_success": "Restore completed. Please restart the application.",
    },
    "ta": {
        "app.title": "சரக்கு · பillitிங் · சேவை",
        "app.logout": "வெளியேறு",
        "app.back_home": "முகappone",
        "app.back_to_module": "{module}முகapparikkk tornare",
        "nav.sales": "விற்பனை",
        "nav.purchase": "கொல்வரிசு",
        "nav.accounts": "கணக்கு",
        "nav.home": "முகappone",
        "nav.inventory": "சரக்கூப்பு",
        "nav.reports": "றசரikai",
        "nav.settings": "அமைப்பு வடிவினியோன்",
        "nav.sales_module": "விற்பனை_MODULE",
        "nav.purchase_module": "கொல்வ_MODULE",
        "nav.accounts_module": "கண acc_MODULE",
        "nav.stock_module": "இருப்பு மேலாண்மை",
        "card.sales.subtitle": "pitaling · பில் வரலாறு",
        "card.purchase.subtitle": "sarakku · kolemu · வரலாறு · கண்ணாடி · ச abLyiye · சேva",
        "card.accounts.subtitle": "வாடikkkiyாளர் · ச abLyiye · செலavuctures · sectão · arrangement",
        "card.open": "{title} திற",
        "tile.billing": "pitaling (POS முனையம்)",
        "tile.billing.desc": "புதிய விற்பனை பில் / invoiced create",
        "tile.bills_history": "pitaling வரலாறு",
        "tile.bills_history.desc": "pitalikan காண, திருத்த, திரumbkd, நீkkeeth",
        "tile.inventory": "sarakku",
        "tile.inventory.desc": "பொருட்கள் sarakku stock management & Excel I/O",
        "tile.purchase_entry": "koglmutation பதிவு",
        "tile.purchase_entry.desc": "sapli farmersitr Orders from suppliers",
        "tile.purchase_history": "koglmutation வரலாறு",
        "tile.tempered_glass": "டெம்பர்டு கிளாஸ்",
        "tile.tempered_glass.desc": "மொபைல் மாடல் inventory",
        "tile.suppliers": "sapli farmersitr",
        "tile.suppliers.desc": "sapli farmersitr தொடர்பuctures & accounts manage",
        "tile.services": "சேவை",
        "tile.services.desc": "repair services status & tracking",
        "tile.stock_adjust": "iruppu sarichal",
        "tile.stock_adjust.desc": "audited stock corrections & movement history",
        "tile.customers": "வாடikkkiyாளர்",
        "tile.customers.desc": "vadikkkiyorale accounts & bill history",
        "tile.expenses": "சceralvices",
        "tile.expenses.desc": "தினசரிceralvices & categories track",
        "tile.damage": "சetedham / திரும்பல்",
        "tile.damage.desc": "severely damaged goods & return records",
        "tile.reports": "றisations",
        "tile.reports.desc": "vippuvan · lābham · saraku · iruppu",
        "tile.settings": "அமைப்பு வடிவினியோன்",
        "tile.settings.desc": "kaadhi · théem · bill · account config",
        "tile.open": "தirth →",
        "kpi.total_products": "மொttet objekte",
        "kpi.low_stock": "கuraiiruppu",
        "kpi.pending_service": "niluvathil ullavarai kk services",
        "kpi.total_bills": "மொத்துBill",
        "kpi.stock_value": "iruppu mudippu",
        "kpi.today_sales": "இன்றைய விற்பனை",
        "kpi.service_completed": "seva mudindatu (māntam)",
        "kpi.xerox_revenue": "jerāks revenue",
        "access.denied": "'{page}' aanukal mugakkuka.",
        "access.denied_body": "ṉiṉaip puṟiṉaṉ role functions not have permission to view this page.",
        "access.denied_title": "aanukal mugakkuka",
        "common.save": "சேமி",
        "common.cancel": "ரத்து",
        "common.delete": "நீக்கு",
        "common.edit": "திருத்து",
        "common.add": "சேர்",
        "common.search": "தேடு",
        "common.back": "பின்னை",
        "common.next": "அடுத்து",
        "common.close": "மூடு",
        "common.confirm": "உருதிப்படுத்து",
        "common.yes": "ஆம்",
        "common.no": "இல்லை",
        "common.ok": "சரி",
        "common.loading": "ஏ Harrington",
        "common.export": "ஏ Harrington",
        "common.import": "றakkkmigration",
        "common.print": "அச்சikkk",
        "common.refresh": "pitaling",
        "common.select": "teeDecisionkKK",
        "common.all": "அனaituuene",
        "common.none": "ஒன்றுமilles",
        "common.total": "மொத்தம்",
        "common.date": "தேதி",
        "common.amount": "θikkk kk",
        "common.quantity": "அளவு",
        "common.price": "விலை",
        "common.name": "பெயர்",
        "common.phone": "தொலைபேசி",
        "common.address": "முகவரி",
        "common.remarks": "kurippudu",
        "common.status": "நிலை",
        "common.actions": "செயlaments",
        "kpi.total_products": "மொttet objekte",
        "kpi.low_stock": "கuraiiruppu",
        "kpi.pending_service": "niluvathil ullavarai kk services",
        "kpi.total_bills": "மொத்துBill",
        "kpi.stock_value": "iruppu mudippu",
        "kpi.today_sales": "இன்றைய விற்பனை",
        "kpi.service_completed": "seva mudindatu (māntam)",
        "kpi.xerox_revenue": "jerāks revenue",
        "msg.saved": "சேமikkk되었습니다",
        "msg.saved_body": "அ mappings victuuriṉaṉSuccessfully",
        "msg.error": "பிழை",
        "msg.warning": "எச்சarrakki",
        "msg.success": " வெற்றி",
        "msg.confirm_delete": "இந்த பதிவaiDelete?",
        "msg.delete_success": "pitaling victuuriṉaṉSuccessfullyDeleted",
        "msg.no_selection": "முதலில் ஒரு பதிவு thriveDKR.",
        "msg.required_field": "inth field is required.",
        "msg.invalid_amount": "சரியankan quantity quantity",
        "msg.invalid_phone": "சரியankan telefono number",
        "msg.backup_success": "Backup completed successfully.",
        "msg.restore_success": "Restore completed. Please restart the application.",
        "login.title": "Login",
        "login.username": "Username",
        "login.password": "Password",
        "login.submit": "Login",
        "login.error": "Invalid username or password",
        "settings.title": "Settings",
        "settings.shop_info": "Shop Information",
        "settings.bill_config": "Bill Configuration",
        "settings.appearance": "Appearance",
        "settings.language": "Language",
        "settings.language_hint": "Interface language (restart for full effect)",
        "settings.backup": "Backup & Restore",
        "settings.users": "User Management",
        "settings.about": "About",
        "tile.purchase_history.desc": "View past purchase records & details",
    },
    "hi": {},
    "te": {},
    "bn": {},
    "mr": {},
    "gu": {},
    "es": {},
    "fr": {},
    "ar": {},
}

# ── Runtime state ────────────────────────────────────────────────────────────
_current_lang: str | None = None   # lazily loaded from settings


def get_language() -> str:
    """Return the active language code ('en' / 'ta')."""
    global _current_lang
    if _current_lang is None:
        stored = _cfg.get("language", DEFAULT_LANG)
        _current_lang = stored if stored in LANGUAGES else DEFAULT_LANG
    return _current_lang


def set_language(code: str) -> bool:
    """Persist the language selection and update runtime state.

    Returns True if the code was applied, False if unknown.
    """
    global _current_lang
    if code not in LANGUAGES:
        logging.warning(f"i18n: unknown language code '{code}'")
        return False
    _current_lang = code
    _cfg.set("language", code)
    return True


def available_languages() -> dict[str, str]:
    """Return {code: display_name} for the language selector."""
    return dict(LANGUAGES)


def t(key: str, **kwargs) -> str:
    """Translate *key* into the active language.

    Falls back: active language → English → the key itself.
    Supports str.format kwargs:  t("card.open", title="SALES")
    """
    lang = get_language()
    table = TRANSLATIONS.get(lang, {})
    text = table.get(key)
    if text is None:
        text = TRANSLATIONS.get(DEFAULT_LANG, {}).get(key, key)
    if kwargs:
        try:
            text = text.format(**kwargs)
        except Exception:
            pass
    return text


def reset_cache() -> None:
    """Force get_language() to re-read settings (used by tests)."""
    global _current_lang
    _current_lang = None


def add_language(code: str, name: str, table: dict[str, str]) -> None:
    """Register a new language at runtime (for future locale additions)."""
    LANGUAGES[code] = name
    TRANSLATIONS[code] = table
    logging.info(f"i18n: registered language '{name}' ({code})")