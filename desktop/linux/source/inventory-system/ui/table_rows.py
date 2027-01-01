"""Incremental Treeview population on the Tk thread, with cancellation."""
import logging
import time
from tkinter import Misc, ttk


class TableRows:
    def __init__(self, owner, tree):
        self.owner = owner
        self.tree = tree
        self.ready = False
        self._generation = 0
        self._job = None
        self._key = None
        self._label = None
        # CTkFrame.bind targets its inner canvas. Bind the actual frame so
        # destruction cancels the frame's scheduled callbacks.
        Misc.bind(owner, "<Destroy>", self._destroy, add="+")

    def _destroy(self, event):
        if event.widget is self.owner:
            self.cancel()

    def cancel(self):
        self._generation += 1
        self.ready = False
        if self._job is not None:
            self.owner.after_cancel(self._job)
            self._job = None

    def fail(self):
        self.cancel()
        children = self.tree.get_children()
        if children:
            self.tree.delete(*children)
        if self._label is None:
            self._label = ttk.Label(self.tree.master, padding=4)
            self._label.place(relx=1, rely=1, anchor="se")
        self._label.configure(text="Unable to load results. Refresh to retry.")
        logging.exception("Table loading failed")

    def start(self, rows, insert, key, complete=None, valid=None):
        same_view = self.ready and self._key == key
        selected = self.tree.selection() if same_view else ()
        position = self.tree.yview()[0] if same_view else 0
        self.cancel()
        generation = self._generation
        self._key = key
        children = self.tree.get_children()
        if children:
            self.tree.delete(*children)
        if self._label is not None:
            self._label.destroy()
            self._label = None
        if len(rows) > 150:
            self._label = ttk.Label(self.tree.master, text="Loading…", padding=4)
            self._label.place(relx=1, rely=1, anchor="se")

        def render(index=0):
            if generation != self._generation:
                return
            self._job = None
            if valid is not None and not valid():
                self.cancel()
                children = self.tree.get_children()
                if children:
                    self.tree.delete(*children)
                if self._label is not None:
                    self._label.configure(text="Refresh required")
                return
            try:
                end = len(rows) if len(rows) <= 150 else min(index + 100, len(rows))
                deadline = time.perf_counter() + .008
                while index < end:
                    insert(index, rows[index])
                    index += 1
                    if len(rows) > 150 and time.perf_counter() >= deadline:
                        break
                if index < len(rows):
                    if self._label is not None:
                        self._label.configure(text=f"Loading {index:,} / {len(rows):,}")
                    self._job = self.owner.after(1, lambda: render(index))
                    return
                self.ready = True
                if self._label is not None:
                    self._label.destroy()
                    self._label = None
                restored = selected[0] if selected and self.tree.exists(selected[0]) else None
                if restored:
                    self.tree.selection_set(restored)
                if same_view:
                    self.tree.yview_moveto(position)
                if complete is not None:
                    complete(restored)
            except Exception:
                self.fail()

        render()
