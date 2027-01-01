"""
dashboard_page.py  —  Yuva Inventory System v3.5
Modern Fluent 2 / Material 3 KPI & chart dashboard using semantic theme tokens.
All database calls expect plain dicts (v3.1+ database).
"""

import io
import logging
import customtkinter as ctk
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from PIL import Image
import database as db
from theme import (
    BORDER_WIDTH,
    CORNER_RADIUS,
    CORNER_RADIUS_LG,
    SPACING,
    font,
    get_colors,
)
from ui.ui_kit import KpiCard

PALETTE = ["#2563EB", "#0F766E", "#7A1C33", "#D97706", "#4338CA", "#15803D", "#B91C1C", "#475569"]


def _fig_to_ctk(fig, w, h):
    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight", dpi=100)
    buf.seek(0)
    img = Image.open(buf, formats=("PNG",)).copy()
    buf.close()
    plt.close(fig)
    return ctk.CTkImage(light_image=img, dark_image=img, size=(w, h))


def _colors():
    c = get_colors()
    return {
        "bg":    c["surface"],
        "fg":    c["text"],
        "grid":  c["border"],
        "spine": c["border_strong"],
        "muted": c["secondary"],
        "accent": c["accent"],
        "success": c["success"],
    }


def _style(ax, fig, c):
    ax.set_facecolor(c["bg"])
    fig.patch.set_facecolor(c["bg"])
    ax.tick_params(colors=c["fg"], labelsize=8)
    ax.title.set_color(c["fg"])
    ax.xaxis.label.set_color(c["fg"])
    ax.yaxis.label.set_color(c["fg"])
    for sp in ax.spines.values():
        sp.set_edgecolor(c["spine"])


class DashboardPage(ctk.CTkFrame):
    def __init__(self, parent):
        c = get_colors()
        super().__init__(parent, fg_color=c["bg"])
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        self._chart_refs = {}
        self._build_header()
        self._build_scrollable_body()
        self.after(200, self.refresh)

    # ── HEADER ────────────────────────────────────────────────────────────
    def _build_header(self):
        c = get_colors()
        hdr = ctk.CTkFrame(self, fg_color="transparent")
        hdr.grid(row=0, column=0, sticky="ew", padx=SPACING["lg"], pady=(SPACING["md"], SPACING["xs"]))
        ctk.CTkLabel(
            hdr,
            text="📊  Dashboard",
            font=font("heading"),
            text_color=c["text"],
        ).pack(side="left")
        ctk.CTkButton(
            hdr,
            text="💾 Backup",
            width=104,
            height=32,
            corner_radius=CORNER_RADIUS,
            fg_color=c["surface_container"],
            hover_color=c["surface_container_high"],
            text_color=c["text"],
            border_width=BORDER_WIDTH,
            border_color=c["border"],
            font=font("caption"),
            command=self._backup,
        ).pack(side="right", padx=(SPACING["xs"], 0))
        ctk.CTkButton(
            hdr,
            text="⟳ Refresh",
            width=104,
            height=32,
            corner_radius=CORNER_RADIUS,
            fg_color=c["accent"],
            hover_color=c["accent_hover"],
            text_color=c["on_primary"],
            font=font("caption"),
            command=self.refresh,
        ).pack(side="right")

    # ── SCROLLABLE BODY ───────────────────────────────────────────────────
    def _build_scrollable_body(self):
        outer = ctk.CTkFrame(self, fg_color="transparent")
        outer.grid(row=1, column=0, sticky="nsew", padx=SPACING["sm"], pady=SPACING["xs"])
        outer.grid_columnconfigure(0, weight=1)
        outer.grid_rowconfigure(0, weight=1)

        self._scroll = ctk.CTkScrollableFrame(outer, fg_color="transparent", corner_radius=0)
        self._scroll.grid(row=0, column=0, sticky="nsew")
        self._scroll.grid_columnconfigure((0, 1, 2, 3), weight=1)

        self._build_kpi_row()
        self._build_chart_row1()
        self._build_chart_row2()
        self._build_text_panels()

    # ── KPI CARDS ─────────────────────────────────────────────────────────
    def _build_kpi_row(self):
        c = get_colors()
        kpi_frame = ctk.CTkFrame(self._scroll, fg_color="transparent")
        kpi_frame.grid(row=0, column=0, columnspan=4, sticky="ew", padx=SPACING["xs"], pady=SPACING["xs"])
        kpi_frame.grid_columnconfigure((0, 1, 2, 3), weight=1)

        kpis = [
            ("total_products",  "📦 Total Products",     c["info"]),
            ("low_stock",       "⚠️ Low Stock",           c["error"]),
            ("pending_service", "🔧 Pending Services",    c["warning"]),
            ("total_bills",     "🧾 Total Bills",         c["accent"]),
            ("total_sales",     "💰 Total Sales (₹)",     c["success"]),
            ("total_profit",    "📈 Total Profit (₹)",    c["success"]),
            ("total_loss",      "📉 Total Loss (₹)",      c["error"]),
            ("svc_revenue",     "🛠️ Service Revenue (₹)", c["info"]),
            ("stock_value",     "📦 Stock Value (₹)",     c["warning"]),
        ]
        self.kpi_frames = {}
        for i, (key, label, color) in enumerate(kpis):
            r, col = divmod(i, 4)
            card = KpiCard(kpi_frame, label=label, value="—", accent_color=color)
            card.grid(row=r, column=col, padx=SPACING["xs"], pady=SPACING["xs"], sticky="ew")
            self.kpi_frames[key] = card

    # ── CHARTS ────────────────────────────────────────────────────────────
    def _build_chart_row1(self):
        self._bar_lbl = self._chart_placeholder("Stock by Category (Bar)", 1, 0, colspan=2)
        self._pie_lbl = self._chart_placeholder("Category Distribution (Pie)", 1, 2, colspan=2)

    def _build_chart_row2(self):
        self._line_lbl = self._chart_placeholder(
            "Monthly Sales & Profit (Line)", 2, 0, colspan=4, h=240
        )

    def _build_text_panels(self):
        c = get_colors()
        panel_row = ctk.CTkFrame(self._scroll, fg_color="transparent")
        panel_row.grid(row=3, column=0, columnspan=4, sticky="ew", padx=SPACING["xs"], pady=SPACING["xs"])
        panel_row.grid_columnconfigure((0, 1), weight=1)

        for col, (title, attr) in enumerate([
            ("⚠️  Low Stock Alert",       "low_box"),
            ("🏆  Best Selling Products", "best_box"),
        ]):
            f = ctk.CTkFrame(
                panel_row,
                fg_color=c["surface"],
                border_width=BORDER_WIDTH,
                border_color=c["border"],
                corner_radius=CORNER_RADIUS_LG,
            )
            f.grid(row=0, column=col, padx=SPACING["xs"], pady=SPACING["xs"], sticky="nsew")
            f.grid_columnconfigure(0, weight=1)
            ctk.CTkLabel(
                f,
                text=title,
                font=font("subtitle"),
                text_color=c["text"],
            ).grid(row=0, column=0, sticky="w", padx=SPACING["md"], pady=(SPACING["sm"], SPACING["xs"]))
            box = ctk.CTkTextbox(
                f,
                height=130,
                font=font("caption"),
                fg_color=c["surface_container"],
                text_color=c["text"],
                border_width=0,
                state="disabled",
            )
            box.grid(row=1, column=0, sticky="ew", padx=SPACING["sm"], pady=(0, SPACING["sm"]))
            setattr(self, attr, box)

    def _chart_placeholder(self, title, row, col, colspan=1, h=220):
        c = get_colors()
        outer = ctk.CTkFrame(
            self._scroll,
            fg_color=c["surface"],
            border_width=BORDER_WIDTH,
            border_color=c["border"],
            corner_radius=CORNER_RADIUS_LG,
        )
        outer.grid(
            row=row, column=col, columnspan=colspan,
            padx=SPACING["xs"], pady=SPACING["xs"], sticky="nsew",
        )
        outer.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            outer,
            text=title,
            font=font("subtitle"),
            text_color=c["text"],
        ).grid(row=0, column=0, sticky="w", padx=SPACING["md"], pady=(SPACING["sm"], SPACING["xs"]))
        lbl = ctk.CTkLabel(
            outer,
            text="Loading…",
            height=h,
            font=font("caption"),
            text_color=c["muted"],
        )
        lbl.grid(row=1, column=0, sticky="nsew", padx=SPACING["sm"], pady=(0, SPACING["sm"]))
        lbl._h = h
        return lbl

    # ── REFRESH ───────────────────────────────────────────────────────────
    def refresh_theme(self):
        """Re-apply active theme colors to all DashboardPage widgets and charts."""
        c = get_colors()
        self.configure(fg_color=c["bg"])
        for w in list(self.winfo_children()):
            try:
                w.destroy()
            except Exception:
                pass
        self._build_header()
        self._build_scrollable_body()
        self.refresh()

    def refresh(self):
        try:
            self._refresh_kpis()
            self._draw_bar()
            self._draw_pie()
            self._draw_line()
            self._refresh_low_stock()
            self._refresh_best_sellers()
        except Exception as e:
            logging.error(f"Dashboard refresh: {e}", exc_info=True)

    def _refresh_kpis(self):
        ps  = db.get_product_summary()
        low = db.get_low_stock_products()
        ss  = db.get_service_summary()
        bs  = db.get_bill_summary()

        self.kpi_frames["total_products"]._val.configure(text=str(ps.get("total", 0)))
        self.kpi_frames["low_stock"]._val.configure(text=str(len(low)))
        self.kpi_frames["pending_service"]._val.configure(text=str(ss.get("pending", 0)))
        self.kpi_frames["total_bills"]._val.configure(text=str(bs.get("total_bills", 0)))
        self.kpi_frames["total_sales"]._val.configure(text=f"₹{bs.get('total_sales') or 0:,.0f}")
        self.kpi_frames["total_profit"]._val.configure(text=f"₹{bs.get('total_profit') or 0:,.0f}")
        self.kpi_frames["total_loss"]._val.configure(text=f"₹{abs(bs.get('total_loss') or 0):,.0f}")
        self.kpi_frames["svc_revenue"]._val.configure(text=f"₹{ss.get('total_revenue') or 0:,.0f}")
        self.kpi_frames["stock_value"]._val.configure(text=f"₹{db.get_stock_value():,.0f}")

    def _chart_w(self, lbl, colspan=1):
        self.update_idletasks()
        w = self._scroll.winfo_width()
        if w < 50:
            w = 900
        return max((w * colspan // 4) - 24, 320)

    def _draw_bar(self):
        data = db.get_stock_by_category()
        c = _colors()
        w = self._chart_w(self._bar_lbl, 2)
        h = self._bar_lbl._h
        fig, ax = plt.subplots(figsize=(w / 100, h / 100), dpi=100)
        if data:
            cats = [d[0] for d in data]
            qtys = [d[1] for d in data]
            bars = ax.bar(
                cats, qtys,
                color=[PALETTE[i % len(PALETTE)] for i in range(len(cats))],
                edgecolor="none", zorder=2,
            )
            ax.bar_label(bars, padding=2, fontsize=8, color=c["fg"])
        else:
            ax.text(0.5, 0.5, "No products yet", ha="center", va="center",
                    transform=ax.transAxes, fontsize=10, color=c["muted"])
        ax.set_ylabel("Quantity", fontsize=9)
        ax.grid(axis="y", color=c["grid"], alpha=0.5, zorder=1)
        ax.tick_params(axis="x", rotation=15)
        _style(ax, fig, c)
        fig.tight_layout(pad=1.2)
        img = _fig_to_ctk(fig, w, h)
        self._bar_lbl.configure(image=img, text="")
        self._bar_lbl._img = img

    def _draw_pie(self):
        dist = db.get_category_distribution()
        c = _colors()
        w = self._chart_w(self._pie_lbl, 2)
        h = self._pie_lbl._h
        fig, ax = plt.subplots(figsize=(w / 100, h / 100), dpi=100)
        if dist:
            labels = [d[0] for d in dist]
            sizes = [d[1] for d in dist]
            _, texts, autotexts = ax.pie(
                sizes, labels=labels, autopct="%1.0f%%",
                colors=PALETTE[:len(sizes)], startangle=140,
                textprops={"fontsize": 8},
            )
            for t in texts + autotexts:
                t.set_color(c["fg"])
        else:
            ax.text(0.5, 0.5, "No products yet", ha="center", va="center",
                    transform=ax.transAxes, fontsize=10, color=c["muted"])
        fig.patch.set_facecolor(c["bg"])
        fig.tight_layout(pad=1.2)
        img = _fig_to_ctk(fig, w, h)
        self._pie_lbl.configure(image=img, text="")
        self._pie_lbl._img = img

    def _draw_line(self):
        monthly = db.get_monthly_sales()
        c = _colors()
        w = self._chart_w(self._line_lbl, 4)
        h = self._line_lbl._h
        fig, ax = plt.subplots(figsize=(w / 100, h / 100), dpi=100)
        if monthly:
            data   = list(reversed(monthly))
            months = [d[0] for d in data]
            revs   = [d[1] for d in data]
            profs  = [d[2] for d in data]
            ax.plot(months, revs, marker="o", color=c["accent"],
                    linewidth=2, markersize=5, label="Sales ₹")
            ax.fill_between(months, revs, alpha=0.10, color=c["accent"])
            ax.plot(months, profs, marker="s", color=c["success"],
                    linewidth=2, markersize=5, label="Profit ₹")
            ax.legend(fontsize=8, facecolor=c["bg"], labelcolor=c["fg"])
        else:
            ax.text(0.5, 0.5, "No billing data yet\nCreate a bill to see chart",
                    ha="center", va="center", transform=ax.transAxes,
                    fontsize=10, color=c["muted"])
        ax.tick_params(axis="x", rotation=20, labelsize=8)
        ax.grid(color=c["grid"], alpha=0.4)
        _style(ax, fig, c)
        fig.tight_layout(pad=1.2)
        img = _fig_to_ctk(fig, w, h)
        self._line_lbl.configure(image=img, text="")
        self._line_lbl._img = img

    def _refresh_low_stock(self):
        low = db.get_low_stock_products()
        self.low_box.configure(state="normal")
        self.low_box.delete("1.0", "end")
        if low:
            for p in low:
                self.low_box.insert(
                    "end",
                    f"  • {p['name'][:28]:<28}  Qty:{p['quantity']}  (min:{p['low_stock_threshold']})\n",
                )
        else:
            self.low_box.insert("end", "  ✅ All products are well stocked.")
        self.low_box.configure(state="disabled")

    def _refresh_best_sellers(self):
        best = db.get_best_selling_products(8)
        self.best_box.configure(state="normal")
        self.best_box.delete("1.0", "end")
        if best:
            for name, qty, amt in best:
                self.best_box.insert(
                    "end",
                    f"  • {name[:24]:<24}  {qty} sold  ₹{amt:,.0f}\n",
                )
        else:
            self.best_box.insert("end", "  No sales recorded yet.")
        self.best_box.configure(state="disabled")

    def _backup(self):
        path = db.create_backup()
        from tkinter import messagebox
        if path:
            messagebox.showinfo("Backup", "Saved:\n" + path)
        else:
            messagebox.showerror("Error", "Backup failed — check app.log")
