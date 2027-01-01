"""Desktop dialogs for pre-enrolled offline recovery."""
import tkinter as tk
from tkinter import simpledialog, messagebox
import account_recovery


def recover(parent):
    username = simpledialog.askstring("Recover password",
        "Admins can use a saved recovery code. Staff should ask their Admin.\n"
        "Email and SMS recovery are unavailable.\n\nAdmin username", parent=parent)
    if not username:
        return
    code = simpledialog.askstring("Recover password", "Saved one-time recovery code",
                                  show="*", parent=parent)
    if not code:
        return
    password = simpledialog.askstring("Recover password", "New password (8–72 bytes)",
                                      show="*", parent=parent)
    if password is None:
        return
    confirm = simpledialog.askstring("Recover password", "Confirm new password",
                                     show="*", parent=parent)
    if confirm is None:
        return
    if password != confirm:
        messagebox.showerror("Recovery", "Passwords do not match.", parent=parent)
        return
    try:
        ok = account_recovery.redeem(username, code, password)
    except Exception:
        ok = False
    if ok:
        parent.password_entry.delete(0, "end")
        messagebox.showinfo("Recovery", "Password changed. Sign in and save a new recovery code in Settings.", parent=parent)
    else:
        messagebox.showerror("Recovery", "Unable to recover this account. Check your saved code or contact your administrator.", parent=parent)


def enroll(parent, session):
    password = simpledialog.askstring("Save recovery code",
                                      "This replaces any earlier code. Confirm your current password",
                                      show="*", parent=parent)
    if password is None:
        return
    try:
        code = account_recovery.enroll(session, password)
    except Exception:
        messagebox.showerror("Recovery", "Unable to create a recovery code. Sign in again or check recovery setup.", parent=parent)
        return
    dialog = tk.Toplevel(parent)
    dialog.title("Save your recovery code")
    dialog.transient(parent.winfo_toplevel())
    tk.Label(dialog, text="Save this code privately. It works once within 365 days. Changing your account invalidates it.",
             wraplength=360, justify="left").pack(padx=16, pady=12)
    entry = tk.Entry(dialog, width=46)
    entry.insert(0, code)
    entry.configure(state="readonly")
    entry.pack(padx=16, pady=8)
    tk.Button(dialog, text="Done", command=dialog.destroy).pack(pady=12)
    dialog.bind("<Escape>", lambda event: dialog.destroy())
    dialog.grab_set()
    entry.focus_set()
    def expire():
        if dialog.winfo_exists():
            dialog.destroy()
    timeout = dialog.after(120000, expire)
    dialog.bind("<Destroy>", lambda e: dialog.after_cancel(timeout) if e.widget is dialog else None)
    dialog.protocol("WM_DELETE_WINDOW", dialog.destroy)


def reset_staff(parent, session, user_id, expected):
    current = simpledialog.askstring("Reset staff password", "Confirm your Admin password",
                                     show="*", parent=parent)
    if current is None:
        return
    password = simpledialog.askstring("Reset staff password", "New staff password (8–72 bytes)",
                                      show="*", parent=parent)
    if password is None:
        return
    confirm = simpledialog.askstring("Reset staff password", "Confirm new staff password",
                                     show="*", parent=parent)
    if confirm is None:
        return
    if password != confirm:
        messagebox.showerror("Reset password", "Passwords do not match.", parent=parent)
        return
    if not messagebox.askyesno("Reset password", f"Reset the password for {expected[0]} and end their sessions?", parent=parent):
        return
    try:
        account_recovery.reset_staff(session, current, user_id, password, expected=expected)
    except Exception:
        messagebox.showerror("Reset password", "Unable to reset this account.", parent=parent)
        return
    messagebox.showinfo("Reset password", "Staff password changed.", parent=parent)
    return True
