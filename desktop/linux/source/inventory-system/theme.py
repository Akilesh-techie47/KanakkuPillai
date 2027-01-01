"""
theme.py — Yuva Inventory System v3.5
Central Fluent 2 + Material 3 semantic design-token and theme system.

Preserves all legacy APIs:
    from theme import theme, is_dark, style_treeview, apply_tree_style, FONT, apply_app_theme

Adds semantic tokens for typography, spacing, colors, border, corner radius,
table states, focus states, WCAG contrast helpers, and selectable theme presets:
    - light         (Fluent Light)
    - dark          (Fluent Dark)
    - burgundy      (Burgundy / Wine on warm cream)
    - midnight      (Midnight / Graphite Dark)
    - slate_indigo  (Slate / Indigo)
    - forest_teal   (Forest / Teal)
"""

from __future__ import annotations

import customtkinter as ctk
from tkinter import ttk
import tkinter as tk
import math
import random
import sys
from pathlib import Path


def material_texture_path(stone: bool) -> Path:
    """Resolve the same asset layout in source and a PyInstaller bundle."""
    bundle = getattr(sys, "_MEIPASS", None) if getattr(sys, "frozen", False) else None
    root = Path(bundle) if bundle else Path(__file__).resolve().parents[1]
    return root / "yuva_owner" / "assets" / "materials" / (
        "stoned.png" if stone else "traditional.png"
    )


def chalkboard_texture_path() -> Path:
    bundle = getattr(sys, "_MEIPASS", None) if getattr(sys, "frozen", False) else None
    root = Path(bundle) if bundle else Path(__file__).resolve().parents[1]
    return root / "yuva_owner" / "assets" / "materials" / "chalkboard.png"


_CHALK_FONT_LOADED = False
_CHALK_FONT_HANDLE = None


def chalk_display_family() -> str:
    """Register the original display font privately for this Windows process only."""
    global _CHALK_FONT_LOADED, _CHALK_FONT_HANDLE
    if _CHALK_FONT_LOADED:
        return "KanakkuPillai Chalk"
    if sys.platform != "win32":
        return "Segoe Print"
    bundle = getattr(sys, "_MEIPASS", None) if getattr(sys, "frozen", False) else None
    root = Path(bundle) if bundle else Path(__file__).resolve().parents[1]
    path = root / "yuva_owner" / "assets" / "fonts" / "kanakku_chalk.ttf"
    try:
        import atexit
        import ctypes
        from ctypes import wintypes
        if path.is_file():
            data = path.read_bytes()
            buffer = ctypes.create_string_buffer(data)
            gdi = ctypes.windll.gdi32
            add = gdi.AddFontMemResourceEx
            add.argtypes = (wintypes.LPVOID, wintypes.DWORD, wintypes.LPVOID,
                            ctypes.POINTER(wintypes.DWORD))
            add.restype = wintypes.HANDLE
            count = wintypes.DWORD()
            handle = add(buffer, len(data), None, ctypes.byref(count))
            if handle and count.value:
                _CHALK_FONT_HANDLE = handle
                remove = gdi.RemoveFontMemResourceEx
                remove.argtypes = (wintypes.HANDLE,)
                remove.restype = wintypes.BOOL
                atexit.register(remove, handle)
                _CHALK_FONT_LOADED = True
                return "KanakkuPillai Chalk"
    except (AttributeError, OSError):
        pass
    return "Segoe Print"

# ── Theme Presets (Fluent 2 + Material 3 semantic color roles) ────────────────
THEME_PRESETS: dict[str, dict] = {
    "light": {
        "label": "Light (Default)",
        "appearance_mode": "Light",
        "ctk_theme": "blue",
        # Surfaces
        "bg": "#F4F6F9",
        "surface": "#FFFFFF",
        "surface_container": "#EEF2F6",
        "surface_container_high": "#E2E8F0",
        "hover_surface": "#F1F5F9",
        # Typography on surfaces
        "text": "#0F172A",
        "secondary": "#475569",
        "muted": "#64748B",
        # Borders & focus
        "border": "#CBD5E1",
        "border_strong": "#94A3B8",
        "input": "#FFFFFF",
        "input_border": "#CBD5E1",
        "focus_ring": "#1D4ED8",
        # Brand / Primary
        "accent": "#1D4ED8",
        "accent_hover": "#1E40AF",
        "accent_text": "#1D4ED8",
        "on_primary": "#FFFFFF",
        "primary_container": "#DBEAFE",
        "on_primary_container": "#1E3A8A",
        # Treeview / Table states
        "table_bg": "#FFFFFF",
        "table_text": "#0F172A",
        "table_heading": "#E2E8F0",
        "table_heading_text": "#0F172A",
        "selected": "#1D4ED8",
        "selected_text": "#FFFFFF",
        "row_odd": "#F8FAFC",
        "row_hover": "#EFF6FF",
        "row_low_bg": "#FEF2F2",
        "row_low_fg": "#991B1B",
        # Semantic status
        "success": "#15803D",
        "success_bg": "#DCFCE7",
        "success_fg": "#14532D",
        "error": "#B91C1C",
        "error_bg": "#FEE2E2",
        "error_fg": "#7F1D1D",
        "warning": "#B45309",
        "warning_bg": "#FEF3C7",
        "warning_fg": "#78350F",
        "info": "#1D4ED8",
        "info_bg": "#DBEAFE",
        "info_fg": "#1E3A8A",
    },
    "dark": {
        "label": "Dark (Default)",
        "appearance_mode": "Dark",
        "ctk_theme": "blue",
        "bg": "#14161D",
        "surface": "#1D202B",
        "surface_container": "#252936",
        "surface_container_high": "#2E3344",
        "hover_surface": "#282D3B",
        "text": "#F1F5F9",
        "secondary": "#B4BFD0",
        "muted": "#94A3B8",
        "border": "#363C4E",
        "border_strong": "#4B556E",
        "input": "#181B24",
        "input_border": "#363C4E",
        "focus_ring": "#60A5FA",
        "accent": "#2563EB",
        "accent_hover": "#1D4ED8",
        "accent_text": "#60A5FA",
        "on_primary": "#FFFFFF",
        "primary_container": "#1E3A5F",
        "on_primary_container": "#DBEAFE",
        "table_bg": "#1D202B",
        "table_text": "#F1F5F9",
        "table_heading": "#252936",
        "table_heading_text": "#F8FAFC",
        "selected": "#1D4ED8",
        "selected_text": "#FFFFFF",
        "row_odd": "#232734",
        "row_hover": "#2A3040",
        "row_low_bg": "#451A1A",
        "row_low_fg": "#FECACA",
        "success": "#22C55E",
        "success_bg": "#143322",
        "success_fg": "#BBF7D0",
        "error": "#F87171",
        "error_bg": "#451A1A",
        "error_fg": "#FECACA",
        "warning": "#FBBF24",
        "warning_bg": "#3F2A10",
        "warning_fg": "#FDE68A",
        "info": "#60A5FA",
        "info_bg": "#1E3A5F",
        "info_fg": "#DBEAFE",
    },
    "burgundy": {
        "label": "Burgundy / Wine",
        "appearance_mode": "Light",
        "ctk_theme": "dark-blue",
        "bg": "#FAF6F3",
        "surface": "#FFFFFF",
        "surface_container": "#F3ECE8",
        "surface_container_high": "#E8DDD7",
        "hover_surface": "#F7EFEA",
        "text": "#23191B",
        "secondary": "#5C494E",
        "muted": "#756166",
        "border": "#DECFC8",
        "border_strong": "#BFA99F",
        "input": "#FFFFFF",
        "input_border": "#D4C2B9",
        "focus_ring": "#7A1C33",
        "accent": "#7A1C33",
        "accent_hover": "#5E1326",
        "accent_text": "#7A1C33",
        "on_primary": "#FFFFFF",
        "primary_container": "#F9E4E8",
        "on_primary_container": "#5E1326",
        "table_bg": "#FFFFFF",
        "table_text": "#23191B",
        "table_heading": "#EFE5DF",
        "table_heading_text": "#23191B",
        "selected": "#7A1C33",
        "selected_text": "#FFFFFF",
        "row_odd": "#FBF8F6",
        "row_hover": "#F6EAE6",
        "row_low_bg": "#FFE4E6",
        "row_low_fg": "#881337",
        "success": "#166534",
        "success_bg": "#DCFCE7",
        "success_fg": "#14532D",
        "error": "#9F1239",
        "error_bg": "#FFE4E6",
        "error_fg": "#881337",
        "warning": "#9A3412",
        "warning_bg": "#FFEDD5",
        "warning_fg": "#7C2D12",
        "info": "#1E40AF",
        "info_bg": "#DBEAFE",
        "info_fg": "#1E3A8A",
    },
    "midnight": {
        "label": "Midnight / Graphite",
        "appearance_mode": "Dark",
        "ctk_theme": "dark-blue",
        "bg": "#0F1115",
        "surface": "#171A21",
        "surface_container": "#1F242D",
        "surface_container_high": "#282E3A",
        "hover_surface": "#232834",
        "text": "#ECEFF4",
        "secondary": "#B0B8C7",
        "muted": "#8E98AA",
        "border": "#2E3440",
        "border_strong": "#434C5E",
        "input": "#13161C",
        "input_border": "#363E4D",
        "focus_ring": "#7AA8FF",
        "accent": "#2E6BE6",
        "accent_hover": "#2356C4",
        "accent_text": "#7AA8FF",
        "on_primary": "#FFFFFF",
        "primary_container": "#1B2A4A",
        "on_primary_container": "#DCE8FF",
        "table_bg": "#171A21",
        "table_text": "#ECEFF4",
        "table_heading": "#1F242D",
        "table_heading_text": "#F8FAFC",
        "selected": "#2E6BE6",
        "selected_text": "#FFFFFF",
        "row_odd": "#1C2028",
        "row_hover": "#242935",
        "row_low_bg": "#441B20",
        "row_low_fg": "#FECDD3",
        "success": "#22C55E",
        "success_bg": "#143322",
        "success_fg": "#BBF7D0",
        "error": "#F87171",
        "error_bg": "#451A1A",
        "error_fg": "#FECACA",
        "warning": "#FBBF24",
        "warning_bg": "#3F2A10",
        "warning_fg": "#FDE68A",
        "info": "#7AA8FF",
        "info_bg": "#1B2A4A",
        "info_fg": "#DCE8FF",
    },
    "slate_indigo": {
        "label": "Slate / Indigo",
        "appearance_mode": "Light",
        "ctk_theme": "blue",
        "bg": "#F3F5FA",
        "surface": "#FFFFFF",
        "surface_container": "#E8EDF7",
        "surface_container_high": "#DCE3F1",
        "hover_surface": "#EEF2FF",
        "text": "#161B2E",
        "secondary": "#47506B",
        "muted": "#616B87",
        "border": "#CBD4E6",
        "border_strong": "#9AA8C7",
        "input": "#FFFFFF",
        "input_border": "#C2CCE0",
        "focus_ring": "#4338CA",
        "accent": "#4338CA",
        "accent_hover": "#3730A3",
        "accent_text": "#4338CA",
        "on_primary": "#FFFFFF",
        "primary_container": "#E0E7FF",
        "on_primary_container": "#312E81",
        "table_bg": "#FFFFFF",
        "table_text": "#161B2E",
        "table_heading": "#E2E8F5",
        "table_heading_text": "#161B2E",
        "selected": "#4338CA",
        "selected_text": "#FFFFFF",
        "row_odd": "#F8FAFD",
        "row_hover": "#EEF2FF",
        "row_low_bg": "#FEF2F2",
        "row_low_fg": "#991B1B",
        "success": "#15803D",
        "success_bg": "#DCFCE7",
        "success_fg": "#14532D",
        "error": "#B91C1C",
        "error_bg": "#FEE2E2",
        "error_fg": "#7F1D1D",
        "warning": "#B45309",
        "warning_bg": "#FEF3C7",
        "warning_fg": "#78350F",
        "info": "#4338CA",
        "info_bg": "#E0E7FF",
        "info_fg": "#312E81",
    },
    "forest_teal": {
        "label": "Forest / Teal",
        "appearance_mode": "Light",
        "ctk_theme": "green",
        "bg": "#F2F6F4",
        "surface": "#FFFFFF",
        "surface_container": "#E5EEE9",
        "surface_container_high": "#D5E3DC",
        "hover_surface": "#ECF5F1",
        "text": "#13221D",
        "secondary": "#3E564E",
        "muted": "#557067",
        "border": "#C2D4CB",
        "border_strong": "#8FAEA0",
        "input": "#FFFFFF",
        "input_border": "#B8CDC2",
        "focus_ring": "#0F766E",
        "accent": "#0F766E",
        "accent_hover": "#115E59",
        "accent_text": "#0F766E",
        "on_primary": "#FFFFFF",
        "primary_container": "#CCFBF1",
        "on_primary_container": "#134E4A",
        "table_bg": "#FFFFFF",
        "table_text": "#13221D",
        "table_heading": "#DFECE6",
        "table_heading_text": "#13221D",
        "selected": "#0F766E",
        "selected_text": "#FFFFFF",
        "row_odd": "#F7FAF8",
        "row_hover": "#E9F5F0",
        "row_low_bg": "#FEF2F2",
        "row_low_fg": "#991B1B",
        "success": "#15803D",
        "success_bg": "#DCFCE7",
        "success_fg": "#14532D",
        "error": "#B91C1C",
        "error_bg": "#FEE2E2",
        "error_fg": "#7F1D1D",
        "warning": "#B45309",
        "warning_bg": "#FEF3C7",
        "warning_fg": "#78350F",
        "info": "#0F766E",
        "info_bg": "#CCFBF1",
        "info_fg": "#134E4A",
    },
}

# Monochrome presets inspired by the paper and ink logo.
THEME_PRESETS["paper"] = {
    **THEME_PRESETS["light"],
    "label": "Pencil / Paper",
    "bg": "#F4F2EC", "surface": "#FFFEF9",
    "surface_container": "#F0EEE7", "surface_container_high": "#E4E1D8",
    "hover_surface": "#EAE7DE", "text": "#20201E", "secondary": "#42423E",
    "muted": "#595953", "border": "#A09E95", "border_strong": "#64635C",
    "input": "#FFFEF9", "input_border": "#85837B", "focus_ring": "#30302D",
    "accent": "#30302D", "accent_hover": "#161615", "accent_text": "#30302D",
    "on_primary": "#FFFFFF", "primary_container": "#E3E0D6",
    "on_primary_container": "#20201E", "table_bg": "#FFFEF9",
    "table_text": "#20201E", "table_heading": "#E4E1D8",
    "table_heading_text": "#20201E", "selected": "#30302D", "selected_text": "#FFFFFF",
    "row_odd": "#F4F2EC", "row_hover": "#EAE7DE",
}
THEME_PRESETS["ink"] = {
    **THEME_PRESETS["dark"],
    "label": "Ink / High contrast",
    "bg": "#000000", "surface": "#101010", "surface_container": "#191919",
    "surface_container_high": "#282828", "hover_surface": "#303030",
    "text": "#FFFFFF", "secondary": "#E5E5E5", "muted": "#C6C6C6",
    "border": "#777777", "border_strong": "#AAAAAA", "input": "#101010",
    "input_border": "#888888", "focus_ring": "#FFFFFF",
    "accent": "#FFFFFF", "accent_hover": "#DDDDDD", "accent_text": "#FFFFFF",
    "on_primary": "#000000", "primary_container": "#303030",
    "on_primary_container": "#FFFFFF", "table_bg": "#101010", "table_text": "#FFFFFF",
    "table_heading": "#282828", "table_heading_text": "#FFFFFF",
    "selected": "#FFFFFF", "selected_text": "#000000", "row_odd": "#191919",
    "row_hover": "#303030",
}

# Warm palm and walnut presets keep text on solid, readable surfaces.
THEME_PRESETS["ezhuththaani"] = {
    **THEME_PRESETS["paper"],
    "label": "Ezhuththaani / Palm",
    "bg": "#E6C694", "surface": "#FFF4DC", "surface_container": "#F5E4C2",
    "surface_container_high": "#EBD4A8", "hover_surface": "#F2DFB8",
    "text": "#221B12", "secondary": "#51412E", "muted": "#685039",
    "border": "#AE8859", "border_strong": "#77552E", "input": "#FFFAEA",
    "input_border": "#927042", "focus_ring": "#59360E",
    "accent": "#62431F", "accent_hover": "#493015", "accent_text": "#59360E",
    "on_primary": "#FFFFFF", "primary_container": "#EBD4A8",
    "on_primary_container": "#33220F", "table_bg": "#FFF4DC",
    "table_text": "#221B12", "table_heading": "#EBD4A8",
    "table_heading_text": "#221B12", "selected": "#62431F",
    "selected_text": "#FFFFFF", "row_odd": "#F8E9CA", "row_hover": "#EBD4A8",
    "grain": "#D5AE78", "grain_light": "#EED5AA",
}
THEME_PRESETS["chalkwood"] = {
    **THEME_PRESETS["ink"],
    "label": "Chalkwood / Walnut", "bg": "#352318", "surface": "#392A20",
    "surface_container": "#453226", "surface_container_high": "#523D2E",
    "hover_surface": "#50392B", "text": "#FFF4DE", "secondary": "#E5D3B8",
    "muted": "#D3BA99", "border": "#896D53", "border_strong": "#C8AB88",
    "input": "#2C211A", "input_border": "#A88A6B", "focus_ring": "#FFE5A9",
    "accent": "#F4D7A6", "accent_hover": "#FFE8C4", "accent_text": "#FFE5BC",
    "on_primary": "#281B11", "primary_container": "#543D2B",
    "on_primary_container": "#FFF4DE", "table_bg": "#392A20",
    "table_text": "#FFF4DE", "table_heading": "#523D2E",
    "table_heading_text": "#FFF4DE", "selected": "#F4D7A6",
    "selected_text": "#281B11", "row_odd": "#413024", "row_hover": "#523D2E",
    "grain": "#412B1D", "grain_light": "#483023",
}

THEME_PRESETS["traditional_wood"] = {
    **THEME_PRESETS["ezhuththaani"],
    "label": "Traditional Wood",
    "bg": "#D9AA69", "surface": "#FFF0D4", "surface_container": "#F3D8A9",
    "surface_container_high": "#E8C28A", "hover_surface": "#EFD09A",
    "text": "#38200F", "secondary": "#62401F", "muted": "#725035",
    "border": "#A77A42", "border_strong": "#765025", "input": "#FFF6E2",
    "input_border": "#A77A42", "focus_ring": "#24669A", "accent": "#74451E",
    "accent_hover": "#573215", "accent_text": "#603714", "on_primary": "#FFF4DE",
    "primary_container": "#E8C28A", "on_primary_container": "#38200F",
    "table_bg": "#FFF0D4", "table_text": "#38200F", "table_heading": "#E8C28A",
    "table_heading_text": "#38200F", "selected": "#74451E", "selected_text": "#FFF4DE",
    "row_odd": "#FAE6C2", "row_hover": "#EFD09A",
    "grain": "#C79452", "grain_light": "#E7BE83",
}
THEME_PRESETS["stoned_wood"] = {
    **THEME_PRESETS["chalkwood"],
    "label": "Stoned Wood",
    "bg": "#292522", "surface": "#393430", "surface_container": "#453E38",
    "surface_container_high": "#514941", "hover_surface": "#51463D",
    "text": "#F6E8CE", "secondary": "#E0CCAA", "muted": "#C9B79C",
    "border": "#776A5B", "border_strong": "#A99780", "input": "#302B26",
    "input_border": "#91816E", "focus_ring": "#FFE0A8", "accent": "#D7C09A",
    "accent_hover": "#F2DAB1", "accent_text": "#F1D8B1", "on_primary": "#292117",
    "primary_container": "#514941", "on_primary_container": "#F6E8CE",
    "table_bg": "#393430", "table_text": "#F6E8CE", "table_heading": "#514941",
    "table_heading_text": "#F6E8CE", "selected": "#D7C09A", "selected_text": "#292117",
    "row_odd": "#403932", "row_hover": "#51463D",
    "grain": "#211E1C", "grain_light": "#37312C",
}
THEME_PRESETS["blackboard_chalk"] = {
    **THEME_PRESETS["ink"],
    "label": "Blackboard / Chalk",
    "bg": "#0F0F0F", "surface": "#161616", "surface_container": "#202020",
    "surface_container_high": "#292929", "hover_surface": "#292929",
    "text": "#FFFFFF", "secondary": "#E5E5E5", "muted": "#C9C9C9",
    "border": "#787878", "border_strong": "#A8A8A8", "input": "#161616",
    "input_border": "#787878", "focus_ring": "#F0D18A",
    "accent": "#F5F5F1", "accent_hover": "#FFFFFF", "accent_text": "#FFFFFF",
    "on_primary": "#101010", "primary_container": "#292929",
    "on_primary_container": "#FFFFFF", "table_bg": "#161616",
    "table_text": "#FFFFFF", "table_heading": "#292929",
    "table_heading_text": "#FFFFFF", "selected": "#F5F5F1",
    "selected_text": "#101010", "row_odd": "#202020", "row_hover": "#292929",
    "info": "#B4D8E4", "warning": "#F0D18A", "error": "#F0AC95",
}
THEME_PRESETS["assistant_classic"] = {
    **THEME_PRESETS["burgundy"], "label": "Assistant Classic",
    "bg": "#FAF6F0", "surface": "#FFFFFF", "accent": "#731626",
    "accent_hover": "#5E1326", "accent_text": "#731626",
}
THEME_PRESETS["assistant_classic_dark"] = {
    **THEME_PRESETS["midnight"], "label": "Assistant Classic Dark",
    "bg": "#171213", "surface": "#211A1B", "text": "#F5ECE7",
    "surface_container": "#282022", "surface_container_high": "#38292C",
    "hover_surface": "#38292C", "border": "#473A3C", "border_strong": "#76565E",
    "input": "#211A1B", "input_border": "#76565E",
    "table_bg": "#211A1B", "table_text": "#F5ECE7", "table_heading": "#282022",
    "table_heading_text": "#F5ECE7", "row_odd": "#282022", "row_hover": "#38292C",
    "primary_container": "#4B0B17", "on_primary_container": "#FFF4EC",
    "selected": "#E58A99", "selected_text": "#4B0B17",
    "secondary": "#C8B9B6", "accent": "#E58A99", "accent_hover": "#F4A9B5",
    "accent_text": "#E58A99", "on_primary": "#4B0B17", "focus_ring": "#E58A99",
}

TEXTURED_PRESETS = frozenset(("ezhuththaani", "chalkwood", "traditional_wood", "stoned_wood", "blackboard_chalk"))


def is_chalkboard_preset(preset=None):
    return (preset or get_active_preset()) == "blackboard_chalk"


def is_textured_preset(preset=None):
    return (preset or get_active_preset()) in TEXTURED_PRESETS


def is_carved_preset(preset=None):
    return (preset or get_active_preset()) in ("traditional_wood", "stoned_wood")

# Backward-compatible THEME dict
THEME = {
    "dark": THEME_PRESETS["dark"],
    "light": THEME_PRESETS["light"],
}

# Active preset state (defaults safely to "light" or synced from appearance mode)
_ACTIVE_PRESET: str | None = None

# Semantic status colours readable on BOTH light and dark backgrounds.
STATUS = {
    "success": "#15803D",
    "error":   "#B91C1C",
    "warning": "#B45309",
    "info":    "#1D4ED8",
}

# ── Typography scale (px) ────────────────────────────────────────────────────
# Crisp, scannable hierarchy for 1366x768 Windows laptops and Tamil/English text.
FONT_FAMILY = "Segoe UI"
FONT_FAMILY_FALLBACK = "Nirmala UI"

FONT = {
    "micro":     (FONT_FAMILY, 11, "normal"),
    "caption":   (FONT_FAMILY, 12, "normal"),
    "badge":     (FONT_FAMILY, 11, "bold"),
    "body":      (FONT_FAMILY, 13, "normal"),
    "body_bold": (FONT_FAMILY, 13, "bold"),
    "nav":       (FONT_FAMILY, 13, "bold"),
    "subtitle":  (FONT_FAMILY, 14, "bold"),
    "title":     (FONT_FAMILY, 16, "bold"),
    "heading":   (FONT_FAMILY, 18, "bold"),
    "kpi_label": (FONT_FAMILY, 11, "bold"),
    "kpi_value": (FONT_FAMILY, 20, "bold"),
    "display":   (FONT_FAMILY, 22, "bold"),
    "hero":      (FONT_FAMILY, 26, "bold"),
}

_SCRIPT_FALLBACKS = {
    "tamil":     ("Nirmala UI", "Noto Sans", "Segoe UI"),
    "hindi":     ("Nirmala UI", "Noto Sans", "Segoe UI"),
    "telugu":    ("Nirmala UI", "Noto Sans", "Segoe UI"),
    "kannada":   ("Nirmala UI", "Noto Sans", "Segoe UI"),
    "malayalam": ("Nirmala UI", "Noto Sans", "Segoe UI"),
    "bengali":   ("Nirmala UI", "Noto Sans", "Segoe UI"),
    "marathi":   ("Nirmala UI", "Noto Sans", "Segoe UI"),
    "gujarati":  ("Nirmala UI", "Noto Sans", "Segoe UI"),
    "arabic":    ("Noto Naskh Arabic", "Segoe UI", "TkDefaultFont"),
}

_LTR_LANGUAGES = {"en", "ta", "hi", "te", "kn", "ml", "bn", "mr", "gu", "es", "fr"}
_RTL_LANGUAGES = {"ar"}


def is_rtl_language(lang_code: str) -> bool:
    """Return True when *lang_code* requires right-to-left layout."""
    return lang_code in _RTL_LANGUAGES


def font(kind: str, family: str | None = None) -> ctk.CTkFont:
    """Return a CTkFont for a semantic size name."""
    fam, size, weight = FONT.get(kind, FONT["body"])
    if is_chalkboard_preset() and kind in ("subtitle", "title", "heading", "display", "hero"):
        fam, weight = chalk_display_family(), "normal"
    elif get_active_preset() == "paper" and kind in ("subtitle", "title", "heading", "display", "hero"):
        fam = "Segoe Print"
    if family:
        fam = family
    return ctk.CTkFont(family=fam, size=size, weight=weight)


# ── Spacing, Border & Radius tokens (px) ─────────────────────────────────────
SPACING = {
    "xxs": 2,
    "xs":  4,
    "sm":  8,
    "md":  12,
    "lg":  16,
    "xl":  24,
    "xxl": 32,
}

BORDER_WIDTH = 1
BORDER_WIDTH_STRONG = 2
BORDER_WIDTH_FOCUS = 2

CORNER_RADIUS_SM = 6
CORNER_RADIUS = 8
CORNER_RADIUS_LG = 12
CORNER_RADIUS_PILL = 999

RADIUS = {
    "sm":   CORNER_RADIUS_SM,
    "md":   CORNER_RADIUS,
    "lg":   CORNER_RADIUS_LG,
    "pill": CORNER_RADIUS_PILL,
}


# ── Preset Resolution & Safe Fallback ────────────────────────────────────────
def available_presets() -> dict[str, str]:
    """Return {preset_key: human_label} in display order."""
    return {k: v["label"] for k, v in THEME_PRESETS.items()}


def normalize_preset(preset: str | None, mode_hint: str | None = None) -> str:
    """Resolve a preset key safely, falling back to 'light' or 'dark'."""
    if isinstance(preset, str):
        key = preset.strip().lower().replace(" ", "_").replace("-", "_")
        aliases = {
            "burgundy_wine": "burgundy",
            "wine": "burgundy",
            "midnight_graphite": "midnight",
            "graphite": "midnight",
            "slate": "slate_indigo",
            "indigo": "slate_indigo",
            "forest": "forest_teal",
            "teal": "forest_teal",
        }
        key = aliases.get(key, key)
        if key in THEME_PRESETS:
            return key
    if isinstance(mode_hint, str) and mode_hint.strip().lower() == "dark":
        return "dark"
    return "light"


def get_active_preset() -> str:
    """Return the active preset key, syncing with appearance mode if unset."""
    if _ACTIVE_PRESET and _ACTIVE_PRESET in THEME_PRESETS:
        return _ACTIVE_PRESET
    return "dark" if is_dark() else "light"


def set_active_preset(preset: str | None) -> str:
    """Set the active theme preset with safe fallback and return resolved key."""
    global _ACTIVE_PRESET
    resolved = normalize_preset(preset)
    _ACTIVE_PRESET = resolved
    return resolved


def is_dark() -> bool:
    """True when the active preset or CustomTkinter is in Dark appearance mode."""
    if _ACTIVE_PRESET and _ACTIVE_PRESET in THEME_PRESETS:
        return THEME_PRESETS[_ACTIVE_PRESET]["appearance_mode"] == "Dark"
    return ctk.get_appearance_mode() == "Dark"


def theme(light: str, dark: str) -> str:
    """Return `dark` colour in Dark mode, otherwise `light` colour."""
    return dark if is_dark() else light


def get_colors(preset: str | None = None) -> dict:
    """Return the active (or requested) preset's semantic colour dict."""
    key = normalize_preset(preset) if preset else get_active_preset()
    return THEME_PRESETS[key]


def color(token: str, fallback: str | None = None) -> str:
    """Return a single semantic colour token from the active preset."""
    c = get_colors()
    if token in c:
        return c[token]
    return fallback if fallback is not None else c["text"]


class WoodGrainCanvas(tk.Canvas):
    """Decorative wood grain. Text and controls stay on solid surfaces."""

    def __init__(self, parent, *, band=False):
        self.band = band
        super().__init__(parent, height=16 if band else 1, highlightthickness=0,
                         borderwidth=0, takefocus=0)
        self.bind("<Configure>", lambda _event: self.redraw())
        self.refresh_theme()

    def refresh_theme(self):
        self.configure(height=16 if self.band and is_textured_preset() else 1)
        self.redraw()

    def redraw(self):
        c = get_colors()
        wood = is_textured_preset()
        self.configure(background=c["bg"] if wood else c["border"])
        self.delete("all")
        if not wood:
            return
        width, height = self.winfo_width(), self.winfo_height()
        if width < 2 or height < 2:
            return
        if is_chalkboard_preset():
            self.draw_chalkboard(width, height)
            return
        if get_active_preset() in ("traditional_wood", "stoned_wood"):
            self.draw_carved(c, width, height)
            return
        for i, y in enumerate(range(3, height, 7 if not self.band else 4)):
            points = []
            for x in range(0, width + 24, 24):
                knot = math.exp(-((x - width * .82) / 55) ** 2)
                points.extend((x, y + math.sin(x / 95 + i * 1.7) * 2.7
                               + knot * math.sin(y / 14) * 5))
            self.create_line(*points, fill=c["grain" if i % 2 else "grain_light"], smooth=True)
        if self.band and width > 180:
            # A small stylus and arithmetic marks in the decorative band.
            x = width - 118
            self.create_line(x, 10, x + 33, 4, x + 39, 6, x + 34, 8, x, 12,
                             fill=c["secondary"], width=2)
            self.create_text(width - 34, 8, text="+ − ÷ ×", fill=c["secondary"],
                             font=(FONT_FAMILY, 8))

    def draw_chalkboard(self, width, height):
        texture = chalkboard_texture_path()
        try:
            if getattr(self, "_material_path", None) != texture:
                self._material_image = tk.PhotoImage(file=str(texture), master=self)
                self._material_path = texture
            for x in range(0, width, self._material_image.width()):
                for y in range(0, height, self._material_image.height()):
                    self.create_image(x, y, image=self._material_image, anchor="nw")
        except tk.TclError:
            self.configure(background="#0F0F0F")
        if self.band:
            rng = random.Random(218)
            for y, color in ((5, "#D9D9D9"), (8, "#858585")):
                points = []
                for x in range(0, width + 16, 16):
                    points.extend((x, y + rng.uniform(-1, 1)))
                self.create_line(*points, fill=color, width=1, stipple="gray50")

    def draw_carved(self, c, width, height):
        stone = get_active_preset() == "stoned_wood"
        texture = material_texture_path(stone)
        if texture.is_file():
            try:
                if getattr(self, "_material_path", None) != texture:
                    self._material_image = tk.PhotoImage(file=str(texture), master=self)
                    self._material_path = texture
                for x in range(0, width, self._material_image.width()):
                    for y in range(0, height, self._material_image.height()):
                        self.create_image(x, y, image=self._material_image, anchor="nw")
                return
            except tk.TclError:
                pass
        rng = random.Random(47)
        y, i = 0.0, 0
        while y < height:
            y += rng.uniform(3, 7) if stone else rng.uniform(2, 5)
            points = []
            for x in range(0, width + 12, 12):
                wave = math.sin(x / (42 if stone else 105) + i * 1.9)
                knot = math.exp(-((x - width * .78) / 65) ** 2)
                points.extend((x, y + wave * (2.6 if stone else 1.4)
                               + knot * math.sin(y / 12) * (5 if stone else 3)))
            self.create_line(*points, fill=c["grain" if i % 2 else "grain_light"], smooth=True)
            i += 1
        if stone:
            for _ in range(int(width * height / 360)):
                x, y = rng.uniform(0, width), rng.uniform(0, height)
                self.create_line(x, y, x + rng.uniform(1, 4), y + .5,
                                 fill=c["grain_light"])
            for x in range(31, width, 173):
                self.create_line(x, 2, x + 7, min(height, 7), x + 4, min(height, 12),
                                 fill=c["grain"], width=1)
        if self.band:
            self.create_line(0, 1, width, 1, fill=c["border_strong"])
            self.create_line(0, height - 2, width, height - 2, fill=c["grain"])
            for x in (8, width - 8):
                self.create_oval(x - 2, 5, x + 2, 9, outline=c["border_strong"])


def status_color(kind: str) -> str:
    """Semantic status colour ('success'|'error'|'warning'|'info')."""
    c = get_colors()
    if kind in ("success", "error", "warning", "info"):
        return c[kind]
    return STATUS.get(kind, c["info"])


def status_tokens(kind: str) -> tuple[str, str, str]:
    """Return (fg, bg, accent) for a semantic status badge/banner."""
    c = get_colors()
    if kind in ("success", "error", "warning", "info"):
        return c[f"{kind}_fg"], c[f"{kind}_bg"], c[kind]
    return c["text"], c["surface_container"], c["border_strong"]


# ── WCAG Contrast Helpers ────────────────────────────────────────────────────
def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def relative_luminance(hex_color: str) -> float:
    """Compute WCAG 2.1 relative luminance for a #RRGGBB hex string."""
    r, g, b = _hex_to_rgb(hex_color)
    def _chan(v: int) -> float:
        s = v / 255.0
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4
    return 0.2126 * _chan(r) + 0.7152 * _chan(g) + 0.0722 * _chan(b)


def contrast_ratio(fg_hex: str, bg_hex: str) -> float:
    """Return WCAG 2.1 contrast ratio (1.0 to 21.0) between two hex colors."""
    l1 = relative_luminance(fg_hex)
    l2 = relative_luminance(bg_hex)
    lighter, darker = max(l1, l2), min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


# ── App & Treeview Theme Application ─────────────────────────────────────────
def apply_app_theme(
    mode: str | None = None,
    scaling: float = 1.0,
    preset: str | None = None,
) -> str:
    """Apply appearance mode, preset tokens, scaling, and Treeview styles.

    Parameters
    ----------
    mode : str | None
        "Light" / "Dark" / "System". None = keep current or derive from preset.
    scaling : float
        Global UI scaling factor. Defaults to 1.0 for crisp 1366x768 fit.
    preset : str | None
        Optional preset key ("light", "dark", "burgundy", "midnight",
        "slate_indigo", "forest_teal").

    Returns
    -------
    str
        The resolved preset key.
    """
    if preset is not None:
        resolved = set_active_preset(preset)
        preset_data = THEME_PRESETS[resolved]
        target_mode = preset_data["appearance_mode"]
        ctk.set_appearance_mode(target_mode)
        try:
            ctk.set_default_color_theme(preset_data["ctk_theme"])
        except Exception:
            pass
    else:
        if mode:
            ctk.set_appearance_mode(mode)
            if _ACTIVE_PRESET is None or _ACTIVE_PRESET in ("light", "dark"):
                set_active_preset("dark" if mode == "Dark" else "light")
        resolved = get_active_preset()

    try:
        ctk.set_widget_scaling(scaling)
        ctk.set_window_scaling(scaling)
    except Exception:
        pass
    apply_tree_style()
    return resolved


def apply_tree_style():
    """Configure the global ttk Treeview style for the active preset."""
    c = get_colors()
    style = ttk.Style()
    try:
        style.theme_use("clam")
    except Exception:
        pass

    if is_chalkboard_preset():
        style.configure("TEntry", relief="flat", borderwidth=1, fieldbackground=c["input"],
                        foreground=c["text"], bordercolor=c["input_border"])
        style.configure("TButton", relief="flat", borderwidth=1,
                        background=c["surface_container"], foreground=c["text"])
    elif is_carved_preset():
        style.configure("TEntry", relief="sunken", borderwidth=3,
                        fieldbackground=c["input"], foreground=c["text"],
                        bordercolor=c["input_border"])
        style.configure("TButton", relief="raised", borderwidth=3,
                        background=c["surface_container"], foreground=c["text"])
    else:
        style.configure("TEntry", relief="flat", borderwidth=1)
        style.configure("TButton", relief="flat", borderwidth=1)

    style.configure(
        "Treeview",
        background=c["table_bg"],
        foreground=c["table_text"],
        fieldbackground=c["table_bg"],
        bordercolor=c["border"],
        borderwidth=2 if get_active_preset() in ("traditional_wood", "stoned_wood") else
                    1 if get_active_preset() in ("paper", "ezhuththaani", "chalkwood") else 0,
        relief="raised" if get_active_preset() in ("traditional_wood", "stoned_wood") else
               "groove" if get_active_preset() in ("paper", "ezhuththaani", "chalkwood") else "flat",
        rowheight=30,
        font=(FONT_FAMILY, 11),
    )
    style.configure(
        "Treeview.Heading",
        background=c["table_heading"],
        foreground=c["table_heading_text"],
        relief="flat",
        padding=(8, 6),
        font=(FONT_FAMILY, 11, "bold"),
    )
    style.map(
        "Treeview",
        background=[("selected", c["selected"])],
        foreground=[("selected", c["selected_text"])],
    )
    style.map(
        "Treeview.Heading",
        background=[("active", c["surface_container_high"])],
        foreground=[("active", c["table_heading_text"])],
    )
    style.configure(
        "Vertical.TScrollbar",
        background=c["surface_container"],
        troughcolor=c["bg"],
        arrowcolor=c["text"],
        bordercolor=c["bg"],
    )
    style.configure(
        "Horizontal.TScrollbar",
        background=c["surface_container"],
        troughcolor=c["bg"],
        arrowcolor=c["text"],
        bordercolor=c["bg"],
    )


def style_treeview(tree: ttk.Treeview, row_tags=("low", "odd")):
    """Apply the global style + theme-aware row tags to one Treeview."""
    apply_tree_style()
    c = get_colors()
    if "low" in row_tags:
        tree.tag_configure(
            "low",
            background=c["row_low_bg"],
            foreground=c["row_low_fg"],
        )
    if "odd" in row_tags:
        tree.tag_configure("odd", background=c["row_odd"])
    if "even" in row_tags:
        tree.tag_configure("even", background=c["table_bg"])
