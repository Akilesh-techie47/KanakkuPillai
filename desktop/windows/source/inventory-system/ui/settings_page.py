"""
Settings Page
- Change password
- Change username
- Theme switcher (Dark/Light + color theme)
- Shop info (name, address, phone, GST)
- Bill format: auto PDF or manual template upload
- Bill footer, proprietor label, currency
- Bill numbering format
- Printer & backup settings
- Dashboard widget toggles
"""
import customtkinter as ctk
from tkinter import messagebox, filedialog
import settings_manager as cfg
import database as db
import shutil, os, sys
from constants import CANDIDATE_DATA_DIR
from theme import (
    BORDER_WIDTH,
    CORNER_RADIUS,
    CORNER_RADIUS_LG,
    SPACING,
    THEME_PRESETS,
    apply_app_theme,
    available_presets,
    font,
    get_active_preset,
    get_colors,
    normalize_preset,
)
from ui.ui_kit import SectionHeader, StatusBadge, ToastBanner, apply_focus_ring

COLOR_THEMES = ["blue", "green", "dark-blue"]


class SettingsPage(ctk.CTkFrame):
    def __init__(self, parent):
        c = get_colors()
        super().__init__(parent, fg_color=c["bg"])
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)
        self._build_header()
        self._toast = ToastBanner(self)
        self._toast.grid(row=1, column=0, sticky="ew", padx=SPACING["lg"], pady=(0, SPACING["xs"]))
        self._toast.hide()
        self._build_body()

    def _build_header(self):
        c = get_colors()
        self._hdr = ctk.CTkFrame(self, fg_color="transparent")
        self._hdr.grid(row=0, column=0, sticky="ew", padx=SPACING["lg"], pady=(SPACING["md"], SPACING["xs"]))
        self._hdr_lbl = ctk.CTkLabel(
            self._hdr,
            text="⚙️  Settings",
            font=font("heading"),
            text_color=c["text"],
        )
        self._hdr_lbl.pack(side="left")

    def _build_body(self):
        self._scroll = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self._scroll.grid(row=2, column=0, sticky="nsew", padx=SPACING["lg"], pady=SPACING["xs"])
        self._scroll.grid_columnconfigure(0, weight=1)
        scroll = self._scroll

        row = 0
        row = self._section_shop(scroll, row)
        row = self._section_bill_config(scroll, row)
        row = self._section_account(scroll, row)
        row = self._section_theme(scroll, row)
        row = self._section_bill_format(scroll, row)
        row = self._section_printer_backup(scroll, row)
        row = self._section_dashboard(scroll, row)
        row = self._section_about(scroll, row)
        row = self._section_user_management(scroll, row)

    # ============================================================
    # SECTION HELPERS
    # ============================================================
    def _section_title(self, parent, text, row):
        SectionHeader(parent, title=text.strip()).grid(
            row=row, column=0, sticky="ew", pady=(SPACING["lg"], SPACING["xs"])
        )
        return row + 1

    def _card(self, parent, row):
        c = get_colors()
        f = ctk.CTkFrame(
            parent,
            fg_color=c["surface"],
            border_width=BORDER_WIDTH,
            border_color=c["border"],
            corner_radius=CORNER_RADIUS_LG,
        )
        f.grid(row=row, column=0, sticky="ew", pady=SPACING["xs"])
        f.grid_columnconfigure(1, weight=1)
        return f, row + 1

    # ============================================================
    # SHOP INFO
    # ============================================================
    def _section_shop(self, parent, row):
        row = self._section_title(parent, "  Shop Information", row)
        card, row = self._card(parent, row)
        s = cfg.get_all()

        def lbl_entry(label, r, key, w=300):
            ctk.CTkLabel(card, text=label, font=ctk.CTkFont(size=12)).grid(
                row=r, column=0, sticky="w", padx=14, pady=4)
            e = ctk.CTkEntry(card, width=w, height=34, corner_radius=8)
            e.insert(0, s.get(key, ""))
            e.grid(row=r, column=1, sticky="w", padx=(8, 14), pady=4)
            return e

        self.e_shopname = lbl_entry("Shop Name", 0, "shop_name")
        self.e_shopaddr = lbl_entry("Address", 1, "shop_address")
        self.e_shopphone = lbl_entry("Phone", 2, "shop_phone", 200)
        self.e_shopgst = lbl_entry("GST Number", 3, "shop_gst", 200)

        c = get_colors()
        ctk.CTkButton(card, text="\U0001f4be Save Shop Info", width=160, height=34,
                      fg_color=c["success"], hover_color=c["success_fg"],
                      text_color=c["on_primary"],
                      command=self._save_shop).grid(row=4, column=0, columnspan=2,
                                                     padx=14, pady=(4, 12), sticky="w")
        return row

    def _save_shop(self):
        cfg.set_many({
            "shop_name": self.e_shopname.get().strip(),
            "shop_address": self.e_shopaddr.get().strip(),
            "shop_phone": self.e_shopphone.get().strip(),
            "shop_gst": self.e_shopgst.get().strip(),
        })
        messagebox.showinfo(
            "Success",
            "Shop information saved successfully."
        )

    # ============================================================
    # BILL CONFIGURATION
    # ============================================================
    def _section_bill_config(self, parent, row):
        row = self._section_title(parent, "  Bill Configuration", row)
        card, row = self._card(parent, row)
        s = cfg.get_all()

        def lbl_entry(label, r, key, w=300):
            ctk.CTkLabel(card, text=label, font=ctk.CTkFont(size=12)).grid(
                row=r, column=0, sticky="w", padx=14, pady=4)
            e = ctk.CTkEntry(card, width=w, height=34, corner_radius=8)
            e.insert(0, s.get(key, ""))
            e.grid(row=r, column=1, sticky="w", padx=(8, 14), pady=4)
            return e

        # Bill footer text
        self.e_footer = lbl_entry("Bill Footer Text", 0, "bill_footer_text", 400)
        # Proprietor label
        self.e_proprietor = lbl_entry("Proprietor Label", 1, "bill_proprietor_label", 200)
        # Currency
        self.e_currency = lbl_entry("Currency Code", 2, "currency", 100)
        self.e_currency_sym = lbl_entry("Currency Symbol", 3, "currency_symbol", 50)
        # UPI ID for QR on UPI bills
        self.e_upi_id = lbl_entry("UPI ID (for QR)", 4, "shop_upi_id", 200)
        # Default payment mode
        ctk.CTkLabel(card, text="Default Payment Mode", font=ctk.CTkFont(size=12)).grid(
            row=5, column=0, sticky="w", padx=14, pady=4)
        self.e_pay_mode = ctk.CTkOptionMenu(card, values=["Cash", "UPI", "Cash+UPI", "Card"],
                                             variable=ctk.StringVar(value=s.get("default_payment_mode", "Cash")),
                                             width=160, height=34,
                                             command=lambda v: cfg.set("default_payment_mode", v))
        self.e_pay_mode.grid(row=5, column=1, sticky="w", padx=(8, 14), pady=4)
        # Duplicate invoice
        dup_var = ctk.BooleanVar(value=s.get("duplicate_invoice", True))
        ctk.CTkCheckBox(card, text="Print Duplicate Copy (Original + Duplicate)",
                        variable=dup_var, font=ctk.CTkFont(size=12),
                        command=lambda: cfg.set("duplicate_invoice", dup_var.get())).grid(
            row=6, column=0, columnspan=2, sticky="w", padx=14, pady=4)

        c = get_colors()
        ctk.CTkButton(card, text="\U0001f4be Save Bill Config", width=160, height=34,
                      fg_color=c["success"], hover_color=c["success_fg"],
                      text_color=c["on_primary"],
                      command=self._save_bill_config).grid(row=7, column=0, columnspan=2,
                                                          padx=14, pady=(4, 12), sticky="w")
        return row

    def _save_bill_config(self):
        cfg.set_many({
            "bill_footer_text": self.e_footer.get().strip(),
            "bill_proprietor_label": self.e_proprietor.get().strip(),
            "currency": self.e_currency.get().strip(),
            "currency_symbol": self.e_currency_sym.get().strip(),
            "shop_upi_id": self.e_upi_id.get().strip(),
            "default_payment_mode": self.e_pay_mode.get(),
        })
        messagebox.showinfo("Success", "Bill configuration saved successfully.")

    # ============================================================
    # ACCOUNT
    # ============================================================
    def _section_account(self, parent, row):
        row = self._section_title(parent, "  Account", row)
        card, row = self._card(parent, row)

        # Change username
        ctk.CTkLabel(card, text="New Username:", font=ctk.CTkFont(size=12)).grid(
            row=0, column=0, sticky="w", padx=14, pady=4)
        self.e_new_user = ctk.CTkEntry(card, width=220, height=34, corner_radius=8)
        self.e_new_user.grid(row=0, column=1, sticky="w", padx=(8, 14), pady=4)

        # Change password
        ctk.CTkLabel(card, text="Current Password:", font=ctk.CTkFont(size=12)).grid(
            row=1, column=0, sticky="w", padx=14, pady=4)
        self.e_cur_pw = ctk.CTkEntry(card, width=220, height=34, show="*", corner_radius=8)
        self.e_cur_pw.grid(row=1, column=1, sticky="w", padx=(8, 14), pady=4)

        ctk.CTkLabel(card, text="New Password:", font=ctk.CTkFont(size=12)).grid(
            row=2, column=0, sticky="w", padx=14, pady=4)
        self.e_new_pw = ctk.CTkEntry(card, width=220, height=34, show="*", corner_radius=8)
        self.e_new_pw.grid(row=2, column=1, sticky="w", padx=(8, 14), pady=4)

        ctk.CTkLabel(card, text="Confirm Password:", font=ctk.CTkFont(size=12)).grid(
            row=3, column=0, sticky="w", padx=14, pady=4)
        self.e_conf_pw = ctk.CTkEntry(card, width=220, height=34, show="*", corner_radius=8)
        self.e_conf_pw.grid(row=3, column=1, sticky="w", padx=(8, 14), pady=4)

        c = get_colors()
        ctk.CTkButton(card, text=" Update Account", width=160, height=34,
                      fg_color=c["accent"], hover_color=c["accent_hover"],
                      text_color=c["on_primary"],
                      command=self._update_account).grid(row=4, column=0, columnspan=2,
                                                          padx=14, pady=(4, 12), sticky="w")
        def save_recovery_code():
            from helpers import session_user
            from recovery_ui import enroll
            enroll(self, session_user(self))
        if self._is_session_admin():
            ctk.CTkButton(card, text="Save recovery code", command=save_recovery_code).grid(
                row=5, column=0, columnspan=2, padx=14, pady=(0, 12), sticky="w")
        return row

    def _update_account(self):
        new_user = self.e_new_user.get().strip()
        cur_pw = self.e_cur_pw.get()
        new_pw = self.e_new_pw.get()
        conf_pw = self.e_conf_pw.get()

        if new_pw != conf_pw:
            messagebox.showerror("Error", "New passwords do not match.")
            return
        from account_recovery import update_own_account
        try:
            update_own_account(self._session_user(), cur_pw, new_user, new_pw)
        except ValueError as exc:
            messagebox.showerror("Account", str(exc))
            return
        except Exception:
            messagebox.showerror("Account", "Unable to verify or update this account.")
            return
        for entry in (self.e_cur_pw, self.e_new_pw, self.e_conf_pw):
            entry.delete(0, "end")
        logout = getattr(self.winfo_toplevel(), "_logout", None)
        if logout:
            logout()
        messagebox.showinfo("Updated", "Sign in again and save a new recovery code in Settings.")

    # ============================================================
    # THEME
    # ============================================================
    def _section_theme(self, parent, row):
        c = get_colors()
        row = self._section_title(parent, "Appearance & Theme", row)
        card, row = self._card(parent, row)

        # Theme Preset Selector (swatch grid)
        ctk.CTkLabel(card, text="Theme Preset:", font=font("body_bold"), text_color=c["text"]).grid(
            row=0, column=0, sticky="nw", padx=SPACING["md"], pady=(SPACING["md"], SPACING["xs"])
        )
        preset_grid = ctk.CTkFrame(card, fg_color="transparent")
        preset_grid.grid(row=0, column=1, sticky="ew", padx=(SPACING["sm"], SPACING["md"]), pady=(SPACING["md"], SPACING["xs"]))
        preset_grid.grid_columnconfigure((0, 1, 2), weight=1)

        current_preset = normalize_preset(cfg.get("theme_preset"), cfg.get("theme", "Light"))
        self.preset_var = ctk.StringVar(value=current_preset)
        self._preset_buttons = {}

        for idx, (pkey, plabel) in enumerate(available_presets().items()):
            pdata = THEME_PRESETS[pkey]
            is_sel = pkey == current_preset
            r_idx, c_idx = divmod(idx, 3)

            btn_frame = ctk.CTkFrame(
                preset_grid,
                fg_color=pdata["bg"],
                border_width=2 if is_sel else 1,
                border_color=pdata["accent"] if is_sel else pdata["border"],
                corner_radius=CORNER_RADIUS,
            )
            btn_frame.grid(row=r_idx, column=c_idx, padx=SPACING["xs"], pady=SPACING["xs"], sticky="ew")
            btn_frame.grid_columnconfigure(1, weight=1)

            swatch = ctk.CTkFrame(
                btn_frame,
                width=16,
                height=16,
                fg_color=pdata["accent"],
                corner_radius=4,
            )
            swatch.grid(row=0, column=0, padx=(SPACING["sm"], SPACING["xs"]), pady=SPACING["sm"])

            lbl = ctk.CTkLabel(
                btn_frame,
                text=plabel,
                font=font("caption"),
                text_color=pdata["text"],
                anchor="w",
            )
            lbl.grid(row=0, column=1, sticky="ew", padx=(0, SPACING["sm"]), pady=SPACING["sm"])

            for w in (btn_frame, swatch, lbl):
                w.bind("<Button-1>", lambda _e, k=pkey: self._apply_preset(k), add="+")
            self._preset_buttons[pkey] = btn_frame

        ctk.CTkLabel(card, text="Mode:", font=font("body"), text_color=c["text"]).grid(
            row=1, column=0, sticky="w", padx=SPACING["md"], pady=SPACING["sm"]
        )
        mode_f = ctk.CTkFrame(card, fg_color="transparent")
        mode_f.grid(row=1, column=1, sticky="w", padx=(SPACING["sm"], SPACING["md"]), pady=SPACING["sm"])
        self.theme_var = ctk.StringVar(value=cfg.get("theme", "Light"))
        for mode in ("Dark", "Light", "System"):
            ctk.CTkRadioButton(
                mode_f, text=mode, variable=self.theme_var, value=mode,
                command=self._apply_theme
            ).pack(side="left", padx=SPACING["sm"])

        ctk.CTkLabel(card, text="Color Theme:", font=font("body"), text_color=c["text"]).grid(
            row=2, column=0, sticky="w", padx=SPACING["md"], pady=SPACING["sm"]
        )
        self.color_var = ctk.StringVar(value=cfg.get("color_theme", "blue"))
        ctk.CTkOptionMenu(
            card, values=COLOR_THEMES, variable=self.color_var,
            width=180, height=34, command=self._apply_color
        ).grid(row=2, column=1, sticky="w", padx=(SPACING["sm"], SPACING["md"]), pady=SPACING["sm"])

        # Language selector
        ctk.CTkLabel(card, text="Language:", font=font("body"), text_color=c["text"]).grid(
            row=3, column=0, sticky="w", padx=SPACING["md"], pady=SPACING["sm"]
        )
        try:
            from i18n import available_languages, set_language, get_language
            lang_names = list(available_languages().values())
            lang_codes = list(available_languages().keys())
            current_code = get_language()
            current_name = available_languages().get(current_code, "English")
            self.lang_var = ctk.StringVar(value=current_name)
            ctk.CTkOptionMenu(
                card, values=lang_names, variable=self.lang_var,
                width=180, height=34, command=self._apply_language
            ).grid(row=3, column=1, sticky="w", padx=(SPACING["sm"], SPACING["md"]), pady=SPACING["sm"])
            self._lang_codes = lang_codes
            self._lang_names = lang_names
        except Exception:
            pass

        ctk.CTkLabel(
            card,
            text="Theme preset applies immediately; language takes full effect on restart.",
            font=font("micro"),
            text_color=c["muted"],
        ).grid(row=4, column=0, columnspan=2, padx=SPACING["md"], pady=(0, SPACING["md"]), sticky="w")
        return row

    def refresh_theme(self):
        """Rebuild SettingsPage body with active theme tokens (no stale colors)."""
        c = get_colors()
        self.configure(fg_color=c["bg"])
        if hasattr(self, "_hdr_lbl") and self._hdr_lbl.winfo_exists():
            self._hdr_lbl.configure(text_color=c["text"])
        if hasattr(self, "_scroll") and self._scroll is not None:
            try:
                self._scroll.destroy()
            except Exception:
                pass
        self._build_body()

    def _apply_preset(self, preset_key: str):
        resolved = normalize_preset(preset_key)
        pdata = THEME_PRESETS[resolved]
        self.preset_var.set(resolved)
        self.theme_var.set(pdata["appearance_mode"])
        self.color_var.set(pdata["ctk_theme"])

        cfg.set_many({
            "theme_preset": resolved,
            "theme": pdata["appearance_mode"],
            "color_theme": pdata["ctk_theme"],
        })

        top = self.winfo_toplevel()
        if hasattr(top, "apply_theme_preset"):
            top.apply_theme_preset(resolved)
        else:
            apply_app_theme(preset=resolved, scaling=1.0)
            self.refresh_theme()

        if hasattr(top, "apply_theme_preset") and not hasattr(top, "_dashboard_home"):
            self.refresh_theme()

        self._toast.show(f"Theme applied: {pdata['label']}", kind="success")

    def _apply_theme(self):
        mode = self.theme_var.get()
        preset_key = "dark" if mode == "Dark" else "light"
        self.preset_var.set(preset_key)
        cfg.set("theme", mode)
        cfg.set("theme_preset", preset_key)
        top = self.winfo_toplevel()
        if hasattr(top, "apply_theme_preset"):
            top.apply_theme_preset(preset_key)
        else:
            ctk.set_appearance_mode(mode)
            apply_app_theme(mode=mode, scaling=1.0)

    def _apply_color(self, val):
        cfg.set("color_theme", val)

    def _apply_language(self, name):
        """Persist language selection from the Appearance dropdown."""
        try:
            from i18n import set_language, available_languages
            codes = list(available_languages().keys())
            names = list(available_languages().values())
            if name in names:
                idx = names.index(name)
                set_language(codes[idx])
        except Exception as e:
            import logging; logging.error(f"Language change failed: {e}")

    # ============================================================
    # BILL FORMAT (auto/manual + template)
    # ============================================================
    def _section_bill_format(self, parent, row):
        row = self._section_title(parent, "  Bill / Print Format", row)
        card, row = self._card(parent, row)

        ctk.CTkLabel(card, text="Bill Generation:", font=ctk.CTkFont(size=12)).grid(
            row=0, column=0, sticky="w", padx=14, pady=8)
        self.bill_fmt_var = ctk.StringVar(value=cfg.get("bill_format", "auto"))
        fmt_f = ctk.CTkFrame(card, fg_color="transparent")
        fmt_f.grid(row=0, column=1, sticky="w", padx=(8, 14))
        ctk.CTkRadioButton(fmt_f, text="Auto (PDF -- recommended)",
                           variable=self.bill_fmt_var, value="auto",
                           command=lambda: cfg.set("bill_format", "auto")).pack(side="left", padx=8)
        ctk.CTkRadioButton(fmt_f, text="Manual Template",
                           variable=self.bill_fmt_var, value="manual",
                           command=lambda: cfg.set("bill_format", "manual")).pack(side="left", padx=8)

        c = get_colors()
        # Template upload
        self.tmpl_lbl = ctk.CTkLabel(card,
            text=f"Template: {cfg.get('bill_template_path', '(none)')[:50]}",
            font=font("caption"), text_color=c["muted"])
        self.tmpl_lbl.grid(row=1, column=0, columnspan=2, sticky="w", padx=14, pady=4)

        ctk.CTkButton(card, text="\U0001f4c2 Upload Template File", width=180, height=34,
                      fg_color=c["surface_container"], hover_color=c["surface_container_high"],
                      text_color=c["text"], border_width=BORDER_WIDTH, border_color=c["border"],
                      command=self._upload_template).grid(
            row=2, column=0, columnspan=2, padx=14, pady=(4, 12), sticky="w")

        ctk.CTkLabel(card,
            text="Auto mode uses built-in layout with shop details from settings.\n"
                 "Manual mode uses uploaded template file.",
            font=font("micro"), text_color=c["muted"], justify="left").grid(
            row=3, column=0, columnspan=2, padx=14, pady=(0, 10), sticky="w")
        return row

    def _upload_template(self):
        path = filedialog.askopenfilename(
            title="Select Bill Template",
            filetypes=[("Text/Word/PDF", "*.txt *.docx *.pdf"), ("All", "*.*")])
        if not path:
            return
        # RC-F7: template uploads land in %APPDATA% when frozen (the assets
        # dir next to the EXE is read-only under Program Files).
        if getattr(sys, "frozen", False):
            dest_dir = os.path.join(
                os.environ.get("APPDATA", os.path.expanduser("~")),
                CANDIDATE_DATA_DIR, "assets")
        else:
            dest_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                    "..", "assets")
        os.makedirs(dest_dir, exist_ok=True)
        dest = os.path.join(dest_dir, os.path.basename(path))
        shutil.copy2(path, dest)
        cfg.set("bill_template_path", dest)
        cfg.set("bill_format", "manual")
        self.bill_fmt_var.set("manual")
        self.tmpl_lbl.configure(text=f"Template: {dest[-50:]}")
        messagebox.showinfo("Uploaded", f"Template saved:\n{dest}")

    # ============================================================
    # PRINTER & BACKUP
    # ============================================================
    def _section_printer_backup(self, parent, row):
        row = self._section_title(parent, "  Printer & Backup", row)
        card, row = self._card(parent, row)
        s = cfg.get_all()

        def lbl_entry(label, r, key, w=300):
            ctk.CTkLabel(card, text=label, font=ctk.CTkFont(size=12)).grid(
                row=r, column=0, sticky="w", padx=14, pady=4)
            e = ctk.CTkEntry(card, width=w, height=34, corner_radius=8)
            e.insert(0, s.get(key, ""))
            e.grid(row=r, column=1, sticky="w", padx=(8, 14), pady=4)
            return e

        # Printer name
        self.e_printer = lbl_entry("Printer Name", 0, "printer_name", 300)
        # Backup location
        self.e_backup = lbl_entry("Backup Location", 1, "backup_location", 300)
        # Auto backup
        auto_var = ctk.BooleanVar(value=s.get("auto_backup", True))
        ctk.CTkCheckBox(card, text="Auto Backup on Exit",
                        variable=auto_var, font=ctk.CTkFont(size=12),
                        command=lambda: cfg.set("auto_backup", auto_var.get())).grid(
            row=2, column=0, columnspan=2, sticky="w", padx=14, pady=4)
        # Backup interval
        ctk.CTkLabel(card, text="Backup Interval (days)", font=ctk.CTkFont(size=12)).grid(
            row=3, column=0, sticky="w", padx=14, pady=4)
        self.e_bk_interval = ctk.CTkEntry(card, width=80, height=34, corner_radius=8)
        self.e_bk_interval.insert(0, str(s.get("backup_interval_days", 1)))
        self.e_bk_interval.grid(row=3, column=1, sticky="w", padx=(8, 14), pady=4)

        c = get_colors()
        ctk.CTkButton(card, text="\U0001f4be Save Printer/Backup", width=180, height=34,
                      fg_color=c["success"], hover_color=c["success_fg"],
                      text_color=c["on_primary"],
                      command=self._save_printer_backup).grid(row=4, column=0, columnspan=2,
                                                              padx=14, pady=(4, 12), sticky="w")

        ctk.CTkButton(card, text="💾 Backup Now", width=150, height=34,
                      fg_color=c["accent"], hover_color=c["accent_hover"],
                      text_color=c["on_primary"],
                      command=self._backup_now).grid(row=5, column=0,
                                                     padx=14, pady=(0, 4),
                                                     sticky="w")
        ctk.CTkButton(card, text="♻️ Restore…", width=150, height=34,
                      fg_color=c["warning"], hover_color=c["warning_fg"],
                      text_color=c["on_primary"],
                      command=self._restore_backup).grid(row=5, column=1,
                                                         padx=(8, 14),
                                                         pady=(0, 4),
                                                         sticky="w")
        self.backup_lbl = ctk.CTkLabel(card, text="", wraplength=420,
                                       font=font("caption"),
                                       text_color=c["muted"], justify="left")
        self.backup_lbl.grid(row=6, column=0, columnspan=2, sticky="w",
                             padx=14, pady=(0, 12))
        self._refresh_backup_label()
        return row

    def _backup_location(self):
        loc = (self.e_backup.get().strip() if hasattr(self, "e_backup")
               else "") or cfg.get("backup_location", "").strip()
        return loc or None

    def _refresh_backup_label(self):
        try:
            backups = db.list_backups(self._backup_location())
            if backups:
                latest = backups[0]
                self.backup_lbl.configure(
                    text=f"Backups: {len(backups)}  •  Latest: {latest['name']}")
            else:
                self.backup_lbl.configure(text="No backups yet.")
        except Exception:
            pass

    def _backup_now(self):
        from helpers import require_admin
        if not require_admin(self, "create backups"):
            return
        from helpers import session_user
        user = (session_user(self) or {}).get("username", "")
        dest = db.create_backup(self._backup_location(), created_by=user)
        if dest:
            messagebox.showinfo("Backup", f"Backup saved:\n{dest}")
        else:
            messagebox.showerror("Error", "Backup failed — check app.log.")
        self._refresh_backup_label()

    def _restore_backup(self):
        from helpers import require_admin, session_user
        if not require_admin(self, "restore backups"):
            return
        server = getattr(self.winfo_toplevel(), "_billing_host", None)
        if server and server.running:
            messagebox.showwarning("Shared checkout", "Stop the billing server before restoring a backup.")
            return
        user = session_user(self) or {}
        start = self._backup_location() or ""
        path = filedialog.askopenfilename(
            title="Select Backup to Restore",
            initialdir=start if start else None,
            filetypes=[("SQLite Database", "*.db"), ("All", "*.*")])
        if not path:
            return
        if not messagebox.askyesno(
                "Confirm Restore",
                "Restore this backup over the LIVE database?\n\n"
                f"{path}\n\n"
                "• A safety copy of the current database is kept first.\n"
                "• The app MUST be restarted afterwards."):
            return
        ok, info = db.restore_backup(path, created_by=user.get("username", ""))
        if ok:
            messagebox.showinfo(
                "Restored",
                f"Database restored.\nSafety copy kept at:\n{info}\n\n"
                "Please restart the application now.")
        else:
            messagebox.showerror("Restore Failed", f"Nothing was changed.\n\n{info}")
        self._refresh_backup_label()

    def _save_printer_backup(self):
        cfg.set_many({
            "printer_name": self.e_printer.get().strip(),
            "backup_location": self.e_backup.get().strip(),
            "backup_interval_days": int(self.e_bk_interval.get().strip() or "1"),
        })
        messagebox.showinfo("Success", "Printer & Backup settings saved successfully.")

    # ============================================================
    # DASHBOARD WIDGETS
    # ============================================================
    def _section_dashboard(self, parent, row):
        row = self._section_title(parent, "  Dashboard Customization", row)
        card, row = self._card(parent, row)

        ctk.CTkLabel(card, text="Enable / Disable Dashboard Widgets:",
                     font=ctk.CTkFont(size=12)).grid(
            row=0, column=0, columnspan=2, sticky="w", padx=14, pady=(10, 6))

        widgets = [
            ("kpi_cards", "KPI Summary Cards"),
            ("bar_chart", "Bar Chart -- Stock by Category"),
            ("pie_chart", "Pie Chart -- Category Distribution"),
            ("line_chart", "Line Chart -- Monthly Sales & Profit"),
            ("low_stock", "Low Stock Alert Panel"),
            ("best_sellers", "Best Selling Products Panel"),
            ("today_sales", "Accounts: Today's Sales KPI"),
            ("service_completed", "Accounts: Service Completed (MTD) KPI"),
            ("xerox_revenue", "Accounts: Xerox Revenue KPI"),
        ]
        enabled = cfg.get("dashboard_widgets", [w for w, _ in widgets])
        self._widget_vars = {}
        for i, (key, label) in enumerate(widgets):
            var = ctk.BooleanVar(value=(key in enabled))
            self._widget_vars[key] = var
            ctk.CTkCheckBox(card, text=label, variable=var,
                            font=ctk.CTkFont(size=12)).grid(
                row=i + 1, column=0, columnspan=2, sticky="w", padx=24, pady=3)

        c = get_colors()
        ctk.CTkButton(card, text="\U0001f4be Save Dashboard Settings", width=200, height=34,
                      fg_color=c["accent"], hover_color=c["accent_hover"],
                      text_color=c["on_primary"],
                      command=self._save_dashboard).grid(
            row=len(widgets) + 1, column=0, columnspan=2, padx=14, pady=(8, 14), sticky="w")
        return row

    def _save_dashboard(self):
        enabled = [k for k, v in self._widget_vars.items() if v.get()]
        cfg.set("dashboard_widgets", enabled)
        messagebox.showinfo("Saved", "Dashboard settings saved.\nRefresh dashboard to see changes.")

    # ============================================================
    # ABOUT / VERSION (single authoritative version from constants)
    # ============================================================
    def _section_about(self, parent, row):
        from constants import APP_NAME, APP_VERSION, BUILD_DATE, BUILD_ID
        import settings_manager as cfg
        shop = cfg.get("shop_name", APP_NAME)
        row = self._section_title(parent, "  About", row)
        card, row = self._card(parent, row)
        ctk.CTkLabel(card, text=f"{APP_NAME} | {shop}",
                      font=ctk.CTkFont(size=13, weight="bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", padx=14, pady=(10, 2))
        ctk.CTkLabel(card, text=f"Version {APP_VERSION}  (Early access)",
                      font=ctk.CTkFont(size=12)).grid(
            row=1, column=0, columnspan=2, sticky="w", padx=14, pady=(0, 2))
        c = get_colors()
        ctk.CTkLabel(card, text=f"Build {BUILD_ID}  ·  {BUILD_DATE}",
                      font=font("caption"), text_color=c["muted"]).grid(
            row=2, column=0, columnspan=2, sticky="w", padx=14, pady=(0, 10))
        ctk.CTkButton(card, text="Privacy information", width=150,
                      command=self._show_privacy_information).grid(
            row=3, column=0, sticky="w", padx=14, pady=(0, 10))
        return row

    def _show_privacy_information(self):
        from privacy_notice import show_desktop_privacy
        show_desktop_privacy(self)

    # ============================================================
    # USER MANAGEMENT (ADMIN only)
    # ============================================================
    def _session_user(self):
        """Return the live session user dict, or None (see helpers)."""
        from helpers import session_user
        return session_user(self)

    def _session_username(self):
        user = self._session_user()
        return user.get("username", "") if user else ""

    def _is_session_admin(self):
        from helpers import is_session_admin
        return is_session_admin(self)

    def _section_user_management(self, parent, row):
        row = self._section_title(parent, "  User Management", row)
        card, row = self._card(parent, row)

        # Gate on the LIVE session role (not persisted settings).
        session_user = self._session_user()
        is_admin = self._is_session_admin()

        c = get_colors()
        if not is_admin:
            ctk.CTkLabel(card, text="Access restricted to Administrators.",
                        font=font("body"), text_color=c["error"]).grid(
                                row=0, column=0, columnspan=2, padx=14, pady=14)
            return row

        # Available actions
        ctk.CTkLabel(card, text="Manage system users:",
                    font=ctk.CTkFont(size=13, weight="bold")).grid(
                        row=0, column=0, columnspan=2, sticky="w", padx=14, pady=(8, 4))

        # Available users display
        ctk.CTkLabel(card, text="Current users:",
                    font=ctk.CTkFont(size=11)).grid(
                        row=1, column=0, sticky="w", padx=14, pady=(4, 2))

        # List users frame
        users_frame = ctk.CTkFrame(card)
        users_frame.grid(row=2, column=0, columnspan=2, sticky="nsew", padx=14, pady=4)
        users_frame.grid_columnconfigure(0, weight=1)

        # Load users from database
        try:
            conn = db.get_connection()
            cur = conn.cursor()
            cur.execute("SELECT id, username, role, auth_version FROM users ORDER BY role, username")
            users = cur.fetchall()
            conn.close()

            if users:
                for i, (uid, uname, urole, version) in enumerate(users):
                    uframe = ctk.CTkFrame(users_frame, fg_color="transparent")
                    uframe.grid(row=i, column=0, sticky="ew", padx=2, pady=2)
                    uframe.grid_columnconfigure(0, weight=1)

                    # Username and role display
                    role_color = c["error"] if urole == "admin" else c["info"]
                    role_text = (urole or "disabled").replace("_", " ").upper()
                    ctk.CTkLabel(uframe, text=f"{uname}  ({role_text})",
                                font=font("caption"), text_color=role_color).grid(
                                    row=0, column=0, sticky="w", padx=8, pady=2)

                    # Action buttons
                    btn_frame = ctk.CTkFrame(uframe, fg_color="transparent")
                    btn_frame.grid(row=0, column=1, sticky="e", padx=8, pady=2)

                    if urole in ("user", "stock_manager") and uname != self._session_username():
                        def reset(uid=uid, expected=(uname, urole, version)):
                            from recovery_ui import reset_staff
                            if reset_staff(self, self._session_user(), uid, expected):
                                self._scroll.destroy()
                                self._build_body()
                        ctk.CTkButton(btn_frame, text="Reset password", width=100, height=24,
                                      command=reset).pack(side="left", padx=2)
                    if urole is not None and uname != self._session_username():
                        ctk.CTkButton(btn_frame, text="Disable", width=60, height=24,
                                      fg_color=c["error"], hover_color=c["error_fg"],
                                      text_color=c["on_primary"],
                                      font=font("micro"),
                                      command=lambda uid=uid: self._toggle_user_status(uid, False)).pack(
                                          side="left", padx=2)
                    if uname != self._session_username():
                        ctk.CTkButton(btn_frame, text="Role…", width=60, height=24,
                                  fg_color=c["success"], hover_color=c["success_fg"],
                                  text_color=c["on_primary"],
                                  font=font("micro"),
                                      command=lambda uid=uid: self._toggle_user_status(uid, True)).pack(
                                          side="left", padx=2)
                    if uname != self._session_username():
                        ctk.CTkButton(btn_frame, text="Delete", width=60, height=24,
                                      fg_color=c["error"], hover_color=c["error_fg"],
                                      text_color=c["on_primary"],
                                      font=font("micro"),
                                      command=lambda uid=uid: self._delete_user(uid)).pack(
                                          side="left", padx=2)
            else:
                ctk.CTkLabel(users_frame, text="No users found.",
                            font=font("caption"), text_color=c["muted"]).grid(
                                row=0, column=0, padx=14, pady=20)
        except Exception as e:
            import logging; logging.error(f"Load users: {e}")
            ctk.CTkLabel(users_frame, text=f"Error loading users: {e}",
                        font=font("caption"), text_color=c["error"]).grid(
                            row=0, column=0, padx=14, pady=20)

        # Form to create new user
        ctk.CTkLabel(card, text="Create new user:",
                    font=ctk.CTkFont(size=13, weight="bold")).grid(
                        row=3, column=0, sticky="w", padx=14, pady=(12, 4))

        new_user_entry = ctk.CTkEntry(card, width=200, height=34, corner_radius=8)
        ctk.CTkLabel(card, text="Username").grid(row=4, column=0, sticky="w", padx=14, pady=4)
        new_user_entry.grid(row=4, column=1, sticky="w", padx=8, pady=4)

        ctk.CTkLabel(card, text="Password:", font=ctk.CTkFont(size=11)).grid(
            row=5, column=0, sticky="w", padx=14, pady=4)
        new_pw_entry = ctk.CTkEntry(card, width=200, height=34, show="*", corner_radius=8)
        new_pw_entry.grid(row=5, column=1, sticky="w", padx=8, pady=4)

        ctk.CTkLabel(card, text="Role:", font=ctk.CTkFont(size=11)).grid(
            row=6, column=0, sticky="w", padx=14, pady=4)
        role_var = ctk.StringVar(value="user")
        role_menu = ctk.CTkOptionMenu(card, values=["user", "stock_manager", "admin"],
                                      variable=role_var, width=100)
        role_menu.grid(row=6, column=1, sticky="w", padx=8, pady=4)

        ctk.CTkButton(card, text="\U0001f50e  Create User", width=160, height=34,
                      fg_color=c["success"], hover_color=c["success_fg"],
                      text_color=c["on_primary"],
                      command=lambda: self._create_user(new_user_entry.get().strip(),
                                                        new_pw_entry.get(),
                                                        role_var.get())).grid(
                          row=7, column=0, columnspan=2, padx=14, pady=(8, 4))

        return row

    def _account_action(self, operation):
        try:
            operation()
            messagebox.showinfo("Account management", "Account change saved.")
            self._scroll.destroy()
            self._build_body()
        except (PermissionError, ValueError) as exc:
            messagebox.showerror("Account management", str(exc))
        except Exception:
            messagebox.showerror("Account management", "Account change failed.")

    def _toggle_user_status(self, user_id, enable):
        if not self._is_session_admin():
            messagebox.showerror("Access denied", "Admin only."); return
        import account_admin
        role = None
        if enable:
            from tkinter import simpledialog
            role = simpledialog.askstring("Set role", "Role: admin, user, or stock_manager", parent=self)
            if role is None: return
            role = role.strip().lower()
        self._account_action(lambda: account_admin.change_role(self._session_user(), user_id, role))

    def _delete_user(self, user_id):
        if not self._is_session_admin():
            messagebox.showerror("Access denied", "Admin only."); return
        if messagebox.askyesno("Confirm delete", "Delete this account?"):
            import account_admin
            self._account_action(lambda: account_admin.delete(self._session_user(), user_id))

    def _create_user(self, username, password, role):
        if not self._is_session_admin():
            messagebox.showerror("Access denied", "Admin only."); return
        import account_admin
        self._account_action(lambda: account_admin.create(self._session_user(), username, password, role))
