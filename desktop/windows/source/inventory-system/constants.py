"""
constants.py — Yuva Inventory System v3.3
Central place for all shared constants.
"""

APP_NAME    = "KanakkuPillai"
# Candidate storage is independent of the legacy installed shop data.
CANDIDATE_DATA_DIR = "KanakkuPillaiRC18WindowsEarlyAccessTestCandidate"
APP_VERSION = "3.3.0"

# ─── BUILD FINGERPRINT (release identity, shown in Settings → About) ───────────────────────────────────────────────────────────────────────────────────
# Anti-stale-EXE measure: the About panel and this file must both read 3.3.0
# for a build to be considered current. Bump BUILD_ID whenever a new RC is cut.
BUILD_DATE = "2026-12-26"
BUILD_ID   = "3.3.0-rc18-windows-test"

# ─── ROLE-BASED ACCESS (single source of truth) ────────────────────────────────────────────────────────────────────────────────────────────────────
# Keys each role is allowed to navigate to (module-aware).
# ADMIN: all modules. USER: billing-only.
ACCESS_CONTROL = {
    "admin":  # ADMIN has full access
        {"sales", "purchase", "accounts", "billing", "bills_history", "inventory",
         "tempered_glass", "services", "purchase", "purchase_history", "customers", "suppliers",
         "expenses", "recharge", "damage", "reports", "settings", "xerox",
         "stock_adjust", "stock", "stock_workspace"},
    "user":   # USER billing-only
        {"billing", "bills_history"},
    "stock_manager": {"stock", "stock_workspace"},
}


def can_role_access(role, key):
    """Return True if the given role string may navigate to the page key."""
    return key in ACCESS_CONTROL.get(role or "", set())

# ─── Categories ───────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
STATIONERY_CATS = ["Stationery", "Xerox/Print", "Other"]
MOBILE_CATS     = ["Mobile Spares", "Accessories"]
ALL_CATS        = STATIONERY_CATS + MOBILE_CATS

CATEGORY_ICONS = {
    "Mobile Spares":  "📱",
    "Accessories":    "🔌",
    "Stationery":     "📝",
    "Xerox/Print":    "🖨️",
    "Tempered Glass": "🔲",
    "Other":          "📦",
}

# ─── Service Statuses ─────────────────────────────────────────────────────────────────────────────────────
SERVICE_STATUSES = ["Pending", "In Progress", "Completed", "Delivered", "Cancelled"]

# ─── Recharge Providers ──────────────────────────────────────────────────────────────────────────────────
RECHARGE_PROVIDERS = [
    "Jio", "Airtel", "Vi", "BSNL",
    "Dish TV", "Sun Direct", "Tata Play",
    "Other"
]

# ─── Expense Categories ──────────────────────────────────────────────────────────────────────────────────
EXPENSE_CATEGORIES = [
    "Rent", "Electricity", "Salary", "Transport",
    "Maintenance", "Stationery", "Internet", "Miscellaneous"
]

# ─── Colors ──────────────────────────────────────────────────────────────────────────────────────────────────────
COLOR_PRIMARY   = "#1f538d"
COLOR_SUCCESS   = "#27ae60"
COLOR_DANGER    = "#c0392b"
COLOR_WARNING   = "#f39c12"
COLOR_INFO      = "#2980b9"
COLOR_MUTED     = "#7f8c8d"
COLOR_PURPLE    = "#8e44ad"

HOVER_SUCCESS   = "#219a52"
HOVER_DANGER    = "#a93226"
HOVER_INFO      = "#2471a3"
HOVER_MUTED     = "#6c7a7d"
HOVER_PURPLE    = "#7d3c98"

# ─── Chart Palette ───────────────────────────────────────────────────────────────────────────────────────────
CHART_PALETTE   = ["#3498db","#e74c3c","#2ecc71","#f39c12",
                   "#9b59b6","#1abc9c","#e67e22","#34495e"]

# ─── Low Stock Defaults ──────────────────────────────────────────────────────────────────────────────────
LOW_STOCK_MOBILE     = 3
LOW_STOCK_STATIONERY = 10
LOW_STOCK_GLASS      = 2
