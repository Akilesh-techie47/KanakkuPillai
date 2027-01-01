"""Stock-only desktop workspace. Every data operation rechecks the live account."""
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk
from pathlib import Path
import uuid

import customtkinter as ctk
from helpers import session_user
import stock_management as stock
from theme import get_colors, font


class StockManagerPage(ctk.CTkFrame):
    def __init__(self, parent):
        colors = get_colors()
        super().__init__(parent, fg_color=colors['surface'])
        self.grid_columnconfigure(0, weight=1); self.grid_rowconfigure(2, weight=1)
        self._rows = {}; self._last = 0
        self.heading = ctk.CTkLabel(self, text='Stock workspace', font=font('title'), text_color=colors['text'])
        self.heading.grid(
            row=0, column=0, sticky='w', padx=14, pady=10)
        bar = ctk.CTkFrame(self, fg_color='transparent'); bar.grid(row=1, column=0, sticky='ew', padx=10)
        self.search = ctk.CTkEntry(bar, placeholder_text='Search name or code', width=220,
                                  fg_color=colors['surface_container'], text_color=colors['text'],
                                  border_color=colors['border'])
        self.search.pack(side='left', padx=4); self.search.bind('<Return>', lambda _: self.load())
        for label, fn in [('Search', self.load), ('Low stock', lambda: self.load(low=True)), ('Refresh', self.load)]:
            ctk.CTkButton(bar, text=label, width=80, command=fn).pack(side='left', padx=4)
        self.table = ttk.Treeview(self, columns=('id','name','code','qty','low','tracking'), show='headings', selectmode='browse')
        for key, label, width in [('id','ID',55),('name','Product',240),('code','Code',110),
                                  ('qty','Stock',65),('low','Alert at',70),('tracking','Tracking',90)]:
            self.table.heading(key, text=label); self.table.column(key, width=width, minwidth=45)
        self.table.grid(row=2, column=0, sticky='nsew', padx=12, pady=8)
        scroll = ttk.Scrollbar(self, orient='vertical', command=self.table.yview)
        scroll.grid(row=2, column=1, sticky='ns'); self.table.configure(yscrollcommand=scroll.set)
        actions = ctk.CTkFrame(self, fg_color='transparent'); actions.grid(row=3, column=0, sticky='ew', padx=8, pady=8)
        for label, fn in [('Count', self.adjust), ('Lots', self.show_lots), ('Expiry', self.expiry),
                          ('Tracking', self.configure_tracking), ('Alert level', self.alert_level),
                          ('Movements', self.show_movements), ('Import', self.import_counts),
                          ('Export', self.export), ('More', self.more)]:
            ctk.CTkButton(actions, text=label, width=85, command=lambda f=fn: self.run(f)).pack(side='left', padx=3)
        self.status = ctk.CTkLabel(self, text='', text_color=colors['secondary']); self.status.grid(row=4, column=0, sticky='w', padx=12, pady=4)
        self.load()

    def session(self): return session_user(self)
    def run(self, fn):
        try: fn()
        except (ValueError, PermissionError) as exc: messagebox.showerror('Stock workspace', str(exc), parent=self)
        except Exception: messagebox.showerror('Stock workspace', 'Operation failed. Refresh before retrying.', parent=self)

    def load(self, low=False, append=False):
        try:
            rows = stock.catalogue(self.session(), self.search.get(), self._last if append else 0, low_only=low)
            if not append:
                self.table.delete(*self.table.get_children()); self._rows = {}
            self._low = low
            for r in rows:
                self._rows[r['id']] = r
                self.table.insert('', 'end', iid=str(r['id']), values=(r['id'],r['name'],r['product_code'],
                    r['quantity'],r['low_stock_threshold'],r['tracking'] or 'None'))
            self._last = rows[-1]['id'] if rows else self._last
            self.status.configure(text=f'{len(self._rows)} products shown')
        except Exception:
            self.table.delete(*self.table.get_children()); self._rows = {}
            self.status.configure(text='Stock unavailable or access revoked.')

    def more(self): self.load(getattr(self, '_low', False), True)
    def selected(self):
        selection = self.table.selection()
        if not selection: raise ValueError('Select a product first.')
        return self._rows[int(selection[0])]

    def adjust(self):
        row = self.selected(); expected = row['quantity']
        counted = simpledialog.askinteger('Stock count', f"Count for {row['name']} (current {expected})", minvalue=0, parent=self)
        if counted is None: return
        reason = simpledialog.askstring('Reason', 'Reason for count adjustment', parent=self)
        if reason is None: return
        lot_id = label = None
        if row['tracking'] and counted < expected:
            lot_id = simpledialog.askinteger('Lot', 'Lot ID to reduce (see Lots)', minvalue=1, parent=self)
            if lot_id is None: return
        elif row['tracking'] and counted > expected:
            label = simpledialog.askstring('Lot', 'Lot or serial label', parent=self)
            if label is None: return
        if messagebox.askyesno('Confirm count', f'{expected} → {counted}. Save this audited count?', parent=self):
            stock.count(self.session(), uuid.uuid4().hex, row['id'], expected, counted, reason, lot_id=lot_id, lot_label=label)
            self.load()

    def configure_tracking(self):
        row = self.selected()
        if row['tracking']: raise ValueError('Tracking is already configured.')
        mode = simpledialog.askstring('Tracking', 'Enter batch or serial', parent=self)
        if mode is None: return
        if mode not in ('batch', 'serial'): raise ValueError('Use batch or serial.')
        prompt = 'Enter label:quantity pairs separated by ;' if mode == 'batch' else 'Enter serial labels separated by ;'
        raw = simpledialog.askstring('Opening stock', prompt, parent=self)
        if raw is None: return
        entries = [s.strip() for s in raw.split(';') if s.strip()]
        try:
            lots = [(s.rsplit(':', 1)[0].strip(), int(s.rsplit(':', 1)[1])) for s in entries] if mode == 'batch' else [(s, 1) for s in entries]
        except (ValueError, IndexError): raise ValueError('Invalid opening lots.') from None
        reason = simpledialog.askstring('Reason', 'Reason for enabling tracking', parent=self)
        if reason is None: return
        if messagebox.askyesno('Confirm tracking', 'Enable tracking with this opening breakdown? This cannot be undone here.', parent=self):
            stock.configure_tracking(self.session(), uuid.uuid4().hex, row['id'], row['quantity'], mode, lots, reason)
            self.load()

    def alert_level(self):
        row = self.selected()
        level = simpledialog.askinteger('Stock alert', 'Low-stock threshold', initialvalue=row['low_stock_threshold'], minvalue=0, parent=self)
        if level is None: return
        reason = simpledialog.askstring('Reason', 'Reason for changing the alert level', parent=self)
        if reason is None: return
        if messagebox.askyesno('Confirm alert', 'Save the new alert level?', parent=self):
            stock.set_alert(self.session(), uuid.uuid4().hex, row['id'], row['low_stock_threshold'], level, reason)
            self.load()

    def show_lots(self):
        row = self.selected(); items = stock.lots(self.session(), row['id'])
        messagebox.showinfo('Lots and serials', '\n'.join(
            f"ID {r['id']} · {r['label']} · {r['quantity']} · {r['expiry_date'] or 'No expiry'}" for r in items)
            or 'No tracked lots.', parent=self)

    def expiry(self):
        row = self.selected(); items = stock.lots(self.session(), row['id'])
        if not items: raise ValueError('No tracked lots for this product.')
        lot = simpledialog.askinteger('Expiry', 'Lot ID (see Lots)', minvalue=1, parent=self)
        if lot is None: return
        value = simpledialog.askstring('Expiry', 'Date YYYY-MM-DD', parent=self)
        if value and messagebox.askyesno('Confirm expiry', 'Save this expiry date?', parent=self):
            stock.set_expiry(self.session(), uuid.uuid4().hex, row['id'], lot, value); self.load()

    def show_movements(self):
        row = self.selected(); items = stock.movements(self.session(), row['id'])
        messagebox.showinfo('Stock movements', '\n'.join(
            f"{r['created_at']} · {r['change_qty']:+d} · {r['balance_after']} · {r['ref_type']}" for r in items)
            or 'No movements.', parent=self)

    def import_counts(self):
        path = filedialog.askopenfilename(parent=self, filetypes=[('CSV counts','*.csv')])
        if not path: return
        with Path(path).open('rb') as f: data = f.read(1_000_001)
        if len(data) > 1_000_000: raise ValueError('CSV too large.')
        text = data.decode('utf-8-sig')
        if messagebox.askyesno('Confirm import', 'Apply the count file as one audited transaction?', parent=self):
            stock.import_counts(self.session(), uuid.uuid4().hex, text); self.load()

    def export(self):
        text = stock.export_csv(self.session())
        path = filedialog.asksaveasfilename(parent=self, defaultextension='.csv', filetypes=[('CSV','*.csv')])
        if path: Path(path).write_text(text, encoding='utf-8-sig')
