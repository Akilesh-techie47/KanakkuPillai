"""
ui/ui_kit.py — Reusable Fluent 2 + Material 3 presentation helpers.

Lightweight, zero-heavy-blur components optimized for 1366x768 POS screens
and lower-end Windows laptops:
  - StatusBadge: semantic pill badge (success, warning, error, info, neutral)
  - KpiCard: compact scannable KPI summary card
  - SectionHeader: consistent section title + subtitle + action slot
  - ToastBanner: non-blocking inline feedback banner with optional auto-dismiss
  - EmptyState / LoadingState: clear placeholder states
  - apply_focus_ring: subtle keyboard focus highlight for entries/buttons
"""

from __future__ import annotations

import customtkinter as ctk
import tkinter as tk
from theme import (
    BORDER_WIDTH,
    BORDER_WIDTH_FOCUS,
    CORNER_RADIUS,
    CORNER_RADIUS_LG,
    CORNER_RADIUS_PILL,
    SPACING,
    font,
    get_colors,
    get_active_preset,
    status_tokens,
)


def apply_focus_ring(widget, normal_color: str | None = None, focus_color: str | None = None):
    """Attach lightweight FocusIn/FocusOut border highlights for keyboard nav."""
    c = get_colors()
    base = normal_color or c["input_border"]
    ring = focus_color or c["focus_ring"]

    def _on_in(_event=None):
        try:
            widget.configure(border_color=ring, border_width=BORDER_WIDTH_FOCUS)
        except Exception:
            pass

    def _on_out(_event=None):
        try:
            widget.configure(border_color=base, border_width=BORDER_WIDTH)
        except Exception:
            pass

    widget.bind("<FocusIn>", _on_in, add="+")
    widget.bind("<FocusOut>", _on_out, add="+")


class StatusBadge(ctk.CTkFrame):
    """Compact semantic status pill (success | warning | error | info | neutral)."""

    def __init__(self, parent, text: str, kind: str = "neutral", **kwargs):
        fg, bg, accent = status_tokens(kind)
        super().__init__(
            parent,
            fg_color=bg,
            border_width=1,
            border_color=accent if kind != "neutral" else get_colors()["border"],
            corner_radius=CORNER_RADIUS_PILL,
            **kwargs,
        )
        self._label = ctk.CTkLabel(
            self,
            text=text,
            text_color=fg,
            font=font("badge"),
        )
        self._label.pack(padx=10, pady=2)

    def set_status(self, text: str, kind: str = "neutral"):
        fg, bg, accent = status_tokens(kind)
        self.configure(
            fg_color=bg,
            border_color=accent if kind != "neutral" else get_colors()["border"],
        )
        self._label.configure(text=text, text_color=fg)


class KpiCard(ctk.CTkFrame):
    """Scannable compact KPI card with neutral surface & subtle accent strip."""

    def __init__(
        self,
        parent,
        label: str,
        value: str = "—",
        accent_color: str | None = None,
        subtitle: str | None = None,
        **kwargs,
    ):
        c = get_colors()
        accent = accent_color or c["accent"]
        super().__init__(
            parent,
            fg_color=c["surface"],
            border_width=BORDER_WIDTH,
            border_color=c["border"],
            corner_radius=CORNER_RADIUS_LG,
            **kwargs,
        )
        self.grid_columnconfigure(0, weight=1)

        # Top thin accent indicator bar (2px)
        bar = ctk.CTkFrame(self, height=3, fg_color=accent, corner_radius=2)
        bar.grid(row=0, column=0, sticky="ew", padx=SPACING["md"], pady=(SPACING["sm"], 0))

        self._title_lbl = ctk.CTkLabel(
            self,
            text=label,
            font=font("kpi_label"),
            text_color=c["secondary"],
            anchor="w",
        )
        self._title_lbl.grid(row=1, column=0, sticky="w", padx=SPACING["md"], pady=(SPACING["xs"], 0))

        self._val = ctk.CTkLabel(
            self,
            text=value,
            font=font("kpi_value"),
            text_color=c["text"],
            anchor="w",
        )
        self._val.grid(row=2, column=0, sticky="w", padx=SPACING["md"], pady=(0, SPACING["xs"]))

        self._sub_lbl = None
        if subtitle:
            self._sub_lbl = ctk.CTkLabel(
                self,
                text=subtitle,
                font=font("micro"),
                text_color=c["muted"],
                anchor="w",
            )
            self._sub_lbl.grid(row=3, column=0, sticky="w", padx=SPACING["md"], pady=(0, SPACING["sm"]))
        else:
            self._val.grid_configure(pady=(0, SPACING["sm"]))

    def set_value(self, value: str, subtitle: str | None = None):
        self._val.configure(text=value)
        if subtitle is not None and self._sub_lbl is not None:
            self._sub_lbl.configure(text=subtitle)


class SectionHeader(ctk.CTkFrame):
    """Consistent section header with title, optional subtitle, and divider."""

    def __init__(self, parent, title: str, subtitle: str | None = None, **kwargs):
        c = get_colors()
        super().__init__(parent, fg_color="transparent", **kwargs)
        self.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            self,
            text=title,
            font=font("subtitle"),
            text_color=c["text"],
            anchor="w",
        ).grid(row=0, column=0, sticky="w")

        if subtitle:
            ctk.CTkLabel(
                self,
                text=subtitle,
                font=font("caption"),
                text_color=c["secondary"],
                anchor="w",
            ).grid(row=1, column=0, sticky="w", pady=(1, 0))

        if get_active_preset() == "paper":
            divider = tk.Canvas(self, height=7, background=c["bg"],
                                highlightthickness=0, borderwidth=0)
            divider.grid(row=2, column=0, sticky="ew", pady=(SPACING["xs"], 0))

            def draw_pencil(event):
                divider.delete("all")
                width = event.width
                divider.create_line(1, 3, width * .38, 2, width * .72, 4,
                                    width - 1, 3, fill=c["border_strong"], width=1)
                divider.create_line(3, 5, width * .55, 4, width - 3, 5,
                                    fill=c["border"], width=1)

            divider.bind("<Configure>", draw_pencil)
        else:
            ctk.CTkFrame(self, height=1, fg_color=c["border"]).grid(
                row=2, column=0, sticky="ew", pady=(SPACING["xs"], 0)
            )


class ToastBanner(ctk.CTkFrame):
    """Non-blocking inline status/toast banner with optional auto-dismiss."""

    def __init__(self, parent, **kwargs):
        c = get_colors()
        super().__init__(
            parent,
            fg_color=c["surface_container"],
            border_width=BORDER_WIDTH,
            border_color=c["border"],
            corner_radius=CORNER_RADIUS,
            **kwargs,
        )
        self.grid_columnconfigure(0, weight=1)
        self._after_id = None
        self._msg_lbl = ctk.CTkLabel(
            self,
            text="",
            font=font("caption"),
            text_color=c["text"],
            anchor="w",
        )
        self._msg_lbl.grid(row=0, column=0, sticky="ew", padx=SPACING["md"], pady=SPACING["xs"])
        self._close_btn = ctk.CTkButton(
            self,
            text="✕",
            width=26,
            height=22,
            corner_radius=6,
            fg_color="transparent",
            hover_color=c["surface_container_high"],
            text_color=c["secondary"],
            font=font("caption"),
            command=self.hide,
        )
        self._close_btn.grid(row=0, column=1, padx=(0, SPACING["xs"]), pady=SPACING["xs"])

    def show(self, message: str, kind: str = "info", duration_ms: int = 4000):
        if self._after_id is not None:
            try:
                self.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None

        fg, bg, accent = status_tokens(kind)
        self.configure(fg_color=bg, border_color=accent)
        self._msg_lbl.configure(text=message, text_color=fg)
        self._close_btn.configure(text_color=fg)
        self.grid()
        if duration_ms > 0:
            self._after_id = self.after(duration_ms, self.hide)

    def hide(self):
        self._after_id = None
        self.grid_remove()


class EmptyState(ctk.CTkFrame):
    """Clean empty-state placeholder for tables, lists, or panels."""

    def __init__(self, parent, icon: str = "📭", title: str = "No items yet", subtitle: str = "", **kwargs):
        c = get_colors()
        super().__init__(
            parent,
            fg_color=c["surface_container"],
            border_width=BORDER_WIDTH,
            border_color=c["border"],
            corner_radius=CORNER_RADIUS_LG,
            **kwargs,
        )
        self.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(self, text=icon, font=font("display")).grid(row=0, column=0, pady=(SPACING["lg"], SPACING["xs"]))
        ctk.CTkLabel(self, text=title, font=font("subtitle"), text_color=c["text"]).grid(row=1, column=0)
        if subtitle:
            ctk.CTkLabel(
                self,
                text=subtitle,
                font=font("caption"),
                text_color=c["secondary"],
                wraplength=320,
            ).grid(row=2, column=0, padx=SPACING["lg"], pady=(SPACING["xs"], SPACING["lg"]))
        else:
            ctk.CTkFrame(self, height=SPACING["md"], fg_color="transparent").grid(row=2, column=0)


class LoadingState(ctk.CTkFrame):
    """Lightweight loading placeholder without heavy animations."""

    def __init__(self, parent, message: str = "Loading…", **kwargs):
        c = get_colors()
        super().__init__(parent, fg_color="transparent", **kwargs)
        self.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            self,
            text=f"⏳  {message}",
            font=font("body"),
            text_color=c["secondary"],
        ).grid(row=0, column=0, pady=SPACING["lg"])
