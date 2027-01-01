"""Offline entitlement viewer. Pilot builds have no enforcement or signing key."""
import base64
import json
import os
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import load_pem_public_key


def verify(blob, public):
    if len(blob)>16384:
        raise ValueError("License too large")
    doc=json.loads(blob)
    claims=doc["claims"]
    key=load_pem_public_key(public)
    if not isinstance(key,Ed25519PublicKey):
        raise ValueError("Invalid publisher")
    key.verify(base64.b64decode(doc["signature"], validate=True),
               json.dumps(claims,sort_keys=True,separators=(",",":")).encode())
    if claims["product"]!="Yuva Biller" or not isinstance(claims["shop"],str) or not claims["shop"].strip():
        raise ValueError("Wrong product or shop")
    if date.fromisoformat(claims["expires"])<date.today():
        raise ValueError("Expired license")
    return claims


def _show_unconfigured_status(parent):
    import tkinter as tk
    from theme import get_colors
    colors = get_colors()
    window = tk.Toplevel(parent)
    window.title("KanakkuPillai — License status")
    window.transient(parent.winfo_toplevel())
    window.configure(background=colors["surface"])
    window.resizable(False, False)
    tk.Label(window, text="License status", font=("Segoe UI", 16, "bold"),
             background=colors["surface"], foreground=colors["text"]).pack(
                 anchor="w", padx=24, pady=(20, 8))
    tk.Label(window, text="No publisher key is configured.\nCommercial activation is unavailable in this build.",
             justify="left", background=colors["surface"], foreground=colors["text"],
             font=("Segoe UI", 11)).pack(anchor="w", padx=24, pady=(0, 16))
    tk.Button(window, text="Close", command=window.destroy,
              background=colors["surface_container"], foreground=colors["text"],
              activebackground=colors["hover_surface"], activeforeground=colors["text"]).pack(
                  anchor="e", padx=24, pady=(0, 20))
    return window


def manager(parent):
    import database as db
    from tkinter import filedialog, messagebox
    key=Path(__file__).parent/"assets"/"publisher.pem"
    target=Path(db.DB_PATH).parent/"license.json"
    if not key.is_file():
        return _show_unconfigured_status(parent)
    try:
        public=key.read_bytes()
        status="No valid license"
        if target.exists():
            try:
                data=verify(target.read_bytes(),public)
                status=f'{data["shop"]} • valid through {data["expires"]}'
            except Exception:
                status="License expired or invalid"
        if not messagebox.askyesno("License",status+"\nImport a signed license file?",parent=parent):
            return
        path=filedialog.askopenfilename(parent=parent,filetypes=[("License","*.json")])
        if not path:
            return
        with open(path,"rb") as source:
            blob=source.read(16385)
        data=verify(blob,public)
        if messagebox.askyesno("Activate",f'{data["shop"]} through {data["expires"]}?',parent=parent):
            with NamedTemporaryFile(dir=target.parent,delete=False) as f:
                f.write(blob)
            os.replace(f.name,target)
            messagebox.showinfo("License","License saved.",parent=parent)
    except Exception:
        messagebox.showerror("License","Could not verify or save this license.",parent=parent)
