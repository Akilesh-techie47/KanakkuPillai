import customtkinter as ctk
import database as db
from constants import APP_NAME


class FirstRunSetupPage(ctk.CTkFrame):
    """First-run setup page to create admin account and configure shop."""
    def __init__(self, parent, on_complete):
        super().__init__(parent, fg_color="transparent")
        self.on_complete = on_complete
        self._build_ui()

    def _build_ui(self):
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        # Scrollable container for the entire setup form
        scroll = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self._setup_scroll = scroll
        scroll.grid(row=0, column=0, sticky="nsew")
        scroll.grid_columnconfigure(0, weight=1)

        # Logo / Title area
        ctk.CTkLabel(scroll, text="🖨️", font=ctk.CTkFont(size=52)).grid(row=0, column=0, pady=(30, 0))
        ctk.CTkLabel(scroll, text=f"Welcome to {APP_NAME}",
                     font=ctk.CTkFont(size=26, weight="bold")).grid(row=1, column=0, pady=(6, 2))
        ctk.CTkLabel(scroll, text="First-time setup — Create your admin account",
                     font=ctk.CTkFont(size=13),
                     text_color="gray").grid(row=2, column=0, pady=(0, 30))

        # Admin Account Section
        ctk.CTkLabel(scroll, text="👤  Admin Account",
                     font=ctk.CTkFont(size=16, weight="bold")).grid(row=3, column=0, padx=50, pady=(0, 8), sticky="w")

        ctk.CTkLabel(scroll, text="Username", anchor="w",
                     font=ctk.CTkFont(size=13)).grid(row=4, column=0, padx=50, sticky="w")
        self.username_entry = ctk.CTkEntry(scroll, width=400, height=42, placeholder_text="Choose a username (e.g., owner, manager)",
                                           corner_radius=10, font=ctk.CTkFont(size=13))
        self.username_entry.grid(row=5, column=0, padx=50, pady=(4, 12))

        ctk.CTkLabel(scroll, text="Password", anchor="w",
                     font=ctk.CTkFont(size=13)).grid(row=6, column=0, padx=50, sticky="w")
        self.password_entry = ctk.CTkEntry(scroll, width=400, height=42, placeholder_text="Create a strong password",
                                           show="*", corner_radius=10, font=ctk.CTkFont(size=13))
        self.password_entry.grid(row=7, column=0, padx=50, pady=(4, 12))

        ctk.CTkLabel(scroll, text="Confirm Password", anchor="w",
                     font=ctk.CTkFont(size=13)).grid(row=8, column=0, padx=50, sticky="w")
        self.confirm_entry = ctk.CTkEntry(scroll, width=400, height=42, placeholder_text="Re-enter password",
                                          show="*", corner_radius=10, font=ctk.CTkFont(size=13))
        self.confirm_entry.grid(row=9, column=0, padx=50, pady=(4, 16))
        self.confirm_entry.bind("<Return>", lambda e: self._create_admin())

        # Shop Configuration Section
        ctk.CTkLabel(scroll, text="🏪  Shop Details (Optional)",
                     font=ctk.CTkFont(size=16, weight="bold")).grid(row=10, column=0, padx=50, pady=(16, 8), sticky="w")

        ctk.CTkLabel(scroll, text="Shop Name", anchor="w",
                     font=ctk.CTkFont(size=13)).grid(row=11, column=0, padx=50, sticky="w")
        self.shop_name_entry = ctk.CTkEntry(scroll, width=400, height=42, placeholder_text="Your shop name",
                                            corner_radius=10, font=ctk.CTkFont(size=13))
        self.shop_name_entry.grid(row=12, column=0, padx=50, pady=(4, 12))

        ctk.CTkLabel(scroll, text="Shop Phone", anchor="w",
                     font=ctk.CTkFont(size=13)).grid(row=13, column=0, padx=50, sticky="w")
        self.shop_phone_entry = ctk.CTkEntry(scroll, width=400, height=42, placeholder_text="Phone number for bills",
                                             corner_radius=10, font=ctk.CTkFont(size=13))
        self.shop_phone_entry.grid(row=14, column=0, padx=50, pady=(4, 12))

        ctk.CTkLabel(scroll, text="Shop Address", anchor="w",
                     font=ctk.CTkFont(size=13)).grid(row=15, column=0, padx=50, sticky="w")
        self.shop_address_entry = ctk.CTkEntry(scroll, width=400, height=42, placeholder_text="Address for bills",
                                               corner_radius=10, font=ctk.CTkFont(size=13))
        self.shop_address_entry.grid(row=16, column=0, padx=50, pady=(4, 20))

        # Error/Success label
        self.status_label = ctk.CTkLabel(scroll, text="", font=ctk.CTkFont(size=12))
        self.status_label.grid(row=17, column=0)

        # Create button
        ctk.CTkButton(scroll, text="Create Account & Continue", width=400, height=48, corner_radius=10,
                      font=ctk.CTkFont(size=14, weight="bold"),
                      command=self._create_admin).grid(row=18, column=0, padx=50, pady=(0, 20))

        # Configure scrollable rows
        for i in range(19):
            scroll.grid_rowconfigure(i, weight=0)

        # Mouse wheel scrolling - bind to the scrollable frame
        def _on_mouse_wheel(event):
            scroll._parent_canvas.yview_scroll(int(-1*(event.delta/120)), "units")
        scroll.bind("<Enter>", lambda e: scroll.bind_all("<MouseWheel>", _on_mouse_wheel))
        scroll.bind("<Leave>", lambda e: scroll.unbind_all("<MouseWheel>"))

        # Keyboard navigation - Tab/Shift+Tab through all fields
        self.username_entry.bind("<FocusIn>", lambda e: self._scroll_to_field(self.username_entry))
        self.password_entry.bind("<FocusIn>", lambda e: self._scroll_to_field(self.password_entry))
        self.confirm_entry.bind("<FocusIn>", lambda e: self._scroll_to_field(self.confirm_entry))
        self.shop_name_entry.bind("<FocusIn>", lambda e: self._scroll_to_field(self.shop_name_entry))
        self.shop_phone_entry.bind("<FocusIn>", lambda e: self._scroll_to_field(self.shop_phone_entry))
        self.shop_address_entry.bind("<FocusIn>", lambda e: self._scroll_to_field(self.shop_address_entry))

        # Configure focus order - ensure all entries receive focus in grid order
        self.username_entry.focus_set()

    def _create_admin(self):
        username = self.username_entry.get().strip()
        password = self.password_entry.get()
        confirm = self.confirm_entry.get()
        shop_name = self.shop_name_entry.get().strip()
        shop_phone = self.shop_phone_entry.get().strip()
        shop_address = self.shop_address_entry.get().strip()

        if not username or not password:
            self.status_label.configure(text="❌ Username and password are required.", text_color="#e74c3c")
            return
        if not 3 <= len(username) <= 128:
            self.status_label.configure(text="Use a username of 3–128 characters.", text_color="#e74c3c")
            return
        if not password.strip() or not 8 <= len(password.encode()) <= 72:
            self.status_label.configure(text="Use a nonblank password of 8–72 UTF-8 bytes.", text_color="#e74c3c")
            return
        if password != confirm:
            self.status_label.configure(text="❌ Passwords do not match.", text_color="#e74c3c")
            return

        self.status_label.configure(text="Creating account...", text_color="gray")
        self.update()

        success = db.create_first_admin(username, password)
        if success:
            # Save shop details
            if shop_name:
                from settings_manager import set as cfg_set
                cfg_set("shop_name", shop_name)
            if shop_phone:
                from settings_manager import set as cfg_set
                cfg_set("shop_phone", shop_phone)
            if shop_address:
                from settings_manager import set as cfg_set
                cfg_set("shop_address", shop_address)

            self.status_label.configure(text="✅ Account created successfully!", text_color="#27ae60")
            self.after(1000, self._on_success)
        else:
            self.status_label.configure(text="❌ Admin account already exists or error occurred.", text_color="#e74c3c")

    def _on_success(self):
        self.on_complete()

    def _scroll_to_field(self, field):
        """Automatically scroll the form to make the given field visible."""
        try:
            scroll = self._setup_scroll
            # Get widget's y position relative to the scrollable frame
            widget_y = field.winfo_y()
            if widget_y is None:
                return

            # Force geometry update
            scroll.update_idletasks()

            # Get the canvas
            canvas = scroll._parent_canvas
            if canvas is None:
                return

            # Get scroll region and viewport height
            canvas.update_idletasks()
            sr = canvas.cget("scrollregion")
            if sr and sr != "0 0 0 0":
                parts = sr.split()
                if len(parts) >= 4:
                    total_h = float(parts[3])
                else:
                    total_h = 1000.0
            else:
                total_h = 1000.0

            viewport_h = max(1, canvas.winfo_height())

            # Calculate fraction to make widget visible at top of viewport
            if total_h > viewport_h:
                frac = widget_y / max(1, total_h - viewport_h)
            else:
                frac = 0.0

            # Clamp to valid range [0, 1]
            frac = max(0, min(1, frac))
            canvas.yview_moveto(frac)
        except Exception:
            pass
