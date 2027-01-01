import time
import tkinter as tk
import customtkinter as ctk
from privacy_notice import show_desktop_privacy
import database as db
import settings_manager as cfg
from i18n import t
from constants import APP_NAME
from theme import (
    BORDER_WIDTH,
    CORNER_RADIUS,
    CORNER_RADIUS_LG,
    SPACING,
    font,
    get_colors,
    is_textured_preset,
    is_carved_preset,
    WoodGrainCanvas,
)
from ui.ui_kit import StatusBadge, apply_focus_ring


class LoginPage(ctk.CTkFrame):
    # S3 fix: simple brute-force protection — in-session failed counter
    # with an increasing delay. Resets on successful login.
    _MAX_FREE_ATTEMPTS = 5
    _DELAY_STEPS = (0, 2, 5, 10, 30, 60)  # seconds after N failures

    def __init__(self, parent, on_login_success):
        c = get_colors()
        super().__init__(parent, fg_color=c["bg"])
        self.on_login_success = on_login_success
        self._failed_attempts = 0
        self._locked_until = 0.0
        if is_textured_preset():
            self._wood_background = WoodGrainCanvas(self)
            self._wood_background.place(x=0, y=0, relwidth=1, relheight=1)
        self._build_ui()

    def _build_ui(self):
        c = get_colors()
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        host = self
        if is_carved_preset():
            host = tk.Frame(self, background=c["surface_container"], relief="raised", bd=5)
            host.grid(row=0, column=0, padx=SPACING["lg"], pady=SPACING["lg"])
        card = ctk.CTkFrame(
            host,
            width=420,
            fg_color=c["surface"],
            border_width=BORDER_WIDTH,
            border_color=c["border"],
            corner_radius=CORNER_RADIUS_LG,
        )
        margin = 2 if is_carved_preset() else SPACING["lg"]
        card.grid(row=0, column=0, padx=margin, pady=margin)
        card.grid_columnconfigure(0, weight=1)

        # Top brand accent strip
        ctk.CTkFrame(
            card, height=4, fg_color=c["accent"], corner_radius=2
        ).grid(row=0, column=0, sticky="ew", padx=SPACING["xl"], pady=(SPACING["lg"], 0))

        # Brand / Shop header
        hdr = ctk.CTkFrame(card, fg_color="transparent")
        hdr.grid(row=1, column=0, sticky="ew", padx=SPACING["xl"], pady=(SPACING["lg"], SPACING["md"]))
        hdr.grid_columnconfigure(0, weight=1)

        shop_name = cfg.get("shop_name", APP_NAME) or APP_NAME
        StatusBadge(hdr, text="POS · BILLING · INVENTORY", kind="info").grid(
            row=0, column=0, sticky="w", pady=(0, SPACING["sm"])
        )
        ctk.CTkLabel(
            hdr,
            text=shop_name,
            font=font("hero"),
            text_color=c["text"],
            anchor="w",
        ).grid(row=1, column=0, sticky="w")
        ctk.CTkLabel(
            hdr,
            text=f"{APP_NAME} | Sign in to start your shift",
            font=font("body"),
            text_color=c["secondary"],
            anchor="w",
        ).grid(row=2, column=0, sticky="w", pady=(2, 0))

        # Username
        ctk.CTkLabel(
            card,
            text=t("login.username"),
            anchor="w",
            font=font("body_bold"),
            text_color=c["text"],
        ).grid(row=2, column=0, padx=SPACING["xl"], sticky="w")
        self.username_entry = ctk.CTkEntry(
            card,
            width=340,
            height=40,
            placeholder_text="Enter username",
            corner_radius=CORNER_RADIUS,
            fg_color=c["input"],
            border_color=c["input_border"],
            border_width=BORDER_WIDTH,
            text_color=c["text"],
            font=font("body"),
        )
        self.username_entry.grid(
            row=3, column=0, padx=SPACING["xl"], pady=(SPACING["xs"], SPACING["md"]), sticky="ew"
        )
        apply_focus_ring(self.username_entry)
        self.username_entry.bind("<Return>", lambda _e: self.password_entry.focus_set())

        # Password
        ctk.CTkLabel(
            card,
            text=t("login.password"),
            anchor="w",
            font=font("body_bold"),
            text_color=c["text"],
        ).grid(row=4, column=0, padx=SPACING["xl"], sticky="w")
        self.password_entry = ctk.CTkEntry(
            card,
            width=340,
            height=40,
            placeholder_text="Enter password",
            show="*",
            corner_radius=CORNER_RADIUS,
            fg_color=c["input"],
            border_color=c["input_border"],
            border_width=BORDER_WIDTH,
            text_color=c["text"],
            font=font("body"),
        )
        self.password_entry.grid(
            row=5, column=0, padx=SPACING["xl"], pady=(SPACING["xs"], SPACING["sm"]), sticky="ew"
        )
        apply_focus_ring(self.password_entry)
        self.password_entry.bind("<Return>", lambda _e: self._attempt_login())

        # Error label
        self.error_label = ctk.CTkLabel(
            card,
            text="",
            text_color=c["error"],
            font=font("caption"),
            wraplength=340,
            justify="left",
            anchor="w",
        )
        self.error_label.grid(row=6, column=0, padx=SPACING["xl"], sticky="ew", pady=(0, SPACING["xs"]))

        # Login button
        self._login_btn = ctk.CTkButton(
            card,
            text=t("login.submit"),
            width=340,
            height=42,
            corner_radius=CORNER_RADIUS,
            fg_color=c["accent"],
            hover_color=c["accent_hover"],
            text_color=c["on_primary"],
            font=font("subtitle"),
            command=self._attempt_login,
        )
        self._login_btn.grid(
            row=7, column=0, padx=SPACING["xl"], pady=(SPACING["xs"], SPACING["sm"]), sticky="ew"
        )

        # Keyboard hint footer
        ctk.CTkLabel(
            card,
            text="Press Enter to sign in",
            font=font("micro"),
            text_color=c["muted"],
        ).grid(row=8, column=0, padx=SPACING["xl"], pady=(0, SPACING["lg"]))

        ctk.CTkButton(
            card, text="Change password", fg_color="transparent",
            text_color=c["accent_text"], hover_color=c["surface_container"],
            command=self._change_password,
        ).grid(row=9, column=0, padx=SPACING["xl"])
        self._recovery_btn = ctk.CTkButton(
            card, text="Forgot password? (Alt+R)", fg_color="transparent",
            text_color=c["accent_text"], hover_color=c["surface_container"],
            command=self._forgot_password,
        )
        self._recovery_btn.grid(row=10, column=0, padx=SPACING["xl"])
        for field in (self.username_entry, self.password_entry):
            field.bind("<Alt-r>", lambda event: self._forgot_password())
        self.username_entry.focus_set()
        ctk.CTkButton(
            card, text="Privacy information", fg_color="transparent",
            text_color=c["accent_text"], hover_color=c["surface_container"],
            command=lambda: show_desktop_privacy(self),
        ).grid(row=11, column=0, padx=SPACING["xl"], pady=(0, SPACING["lg"]))

    def _forgot_password(self):
        from recovery_ui import recover
        recover(self)

    def _change_password(self):
        colors = get_colors()
        dialog = ctk.CTkToplevel(self)
        dialog.title("Change password")
        dialog.geometry("390x360")
        dialog.transient(self.winfo_toplevel())
        dialog.grab_set()
        fields = []
        for label in ("Username", "Current password", "New password", "Confirm new password"):
            ctk.CTkLabel(dialog, text=label, anchor="w").pack(fill="x", padx=24)
            entry = ctk.CTkEntry(dialog, show="" if label == "Username" else "*")
            entry.pack(fill="x", padx=24, pady=(0, 7))
            fields.append(entry)
        status = ctk.CTkLabel(dialog, text="", text_color=colors["error"], wraplength=340)
        status.pack()
        attempts = 0

        def submit():
            nonlocal attempts
            username, current, new, confirm = (field.get() for field in fields)
            if not username.strip() or not current:
                status.configure(text="Enter your username and current password.")
                return
            if not new.strip() or not 8 <= len(new.encode("utf-8")) <= 72 or new != confirm:
                status.configure(text="Use matching passwords of 8–72 UTF-8 bytes.")
                return
            attempts += 1
            if db.change_password_with_verification(username.strip(), current, new):
                dialog.destroy()
                self.error_label.configure(text="Password changed. Sign in with your new password.",
                                           text_color=colors["success"])
                self.password_entry.delete(0, "end")
                return
            fields[1].delete(0, "end")
            if attempts >= 5:
                save_button.configure(state="disabled")
                status.configure(text="Too many attempts. Close this window and contact your administrator.")
            else:
                status.configure(text="Unable to verify credentials or change password.")

        save_button = ctk.CTkButton(dialog, text="Save password", command=submit)
        save_button.pack(pady=8)
        fields[0].insert(0, self.username_entry.get())
        fields[0].focus_set()

    def _attempt_login(self):
        # Enforce lockout delay if still active
        now = time.monotonic()
        if now < self._locked_until:
            remaining = int(self._locked_until - now)
            self.error_label.configure(
                text=f"⏳ Too many failed attempts. Try again in {remaining}s."
            )
            return

        username = self.username_entry.get().strip()
        password = self.password_entry.get()
        if not username or not password:
            self.error_label.configure(text="Please enter username and password.")
            return
        user = db.validate_user(username, password)
        if user:
            self.error_label.configure(text="")
            self._failed_attempts = 0
            self._locked_until = 0.0
            # The desktop session carries an opaque process-local handle.
            from authorization import issue
            try:
                session_user = issue(user)
            except PermissionError:
                self.error_label.configure(text="Account changed. Sign in again.")
                return
            db.log_activity(username, "login", "", 0, "")
            self.on_login_success(session_user)
        else:
            self._failed_attempts += 1
            db.log_activity(username, "login_failed", "", 0, "")
            if self._failed_attempts >= self._MAX_FREE_ATTEMPTS:
                delay = self._DELAY_STEPS[
                    min(
                        self._failed_attempts - self._MAX_FREE_ATTEMPTS + 1,
                        len(self._DELAY_STEPS) - 1,
                    )
                ]
                self._locked_until = time.monotonic() + delay
                self.error_label.configure(
                    text=f"⛔ Too many failed attempts. Locked for {delay}s."
                )
            else:
                self.error_label.configure(text="✖ Invalid username or password.")
            self.password_entry.delete(0, "end")
