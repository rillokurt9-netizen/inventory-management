"""
Inventory Management System
============================
A complete desktop application built with tkinter (GUI) and sqlite3 (database).
Follows OOP principles with clean separation of concerns.
"""

import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
import sqlite3
import threading
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Optional
import os


# ---------------------------------------------------------------------------
# Data Model
# ---------------------------------------------------------------------------

@dataclass
class Product:
    name: str
    sku: str
    category: str
    quantity: int
    price: float
    low_stock_threshold: int
    id: Optional[int] = field(default=None)

    @property
    def total_value(self) -> float:
        return self.quantity * self.price

    @property
    def is_low_stock(self) -> bool:
        return self.quantity <= self.low_stock_threshold


# ---------------------------------------------------------------------------
# Database Layer
# ---------------------------------------------------------------------------

class DatabaseManager:
    """Thread-safe SQLite database manager with context manager support."""

    def __init__(self, db_path: str = "inventory.db"):
        self.db_path = db_path
        self._lock = threading.Lock()
        self._initialize_schema()

    @contextmanager
    def _get_connection(self):
        """Provides a transactional database connection."""
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")   # Better concurrency
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _initialize_schema(self):
        """Create tables if they do not already exist."""
        ddl = """
        CREATE TABLE IF NOT EXISTS products (
            id                  INTEGER PRIMARY KEY AUTOINCREMENT,
            sku                 TEXT    UNIQUE NOT NULL,
            name                TEXT    NOT NULL,
            category            TEXT    DEFAULT '',
            quantity            INTEGER NOT NULL DEFAULT 0
                                CHECK(quantity >= 0),
            price               REAL    NOT NULL
                                CHECK(price >= 0),
            low_stock_threshold INTEGER NOT NULL DEFAULT 5
                                CHECK(low_stock_threshold >= 0)
        );
        """
        with self._lock:
            with self._get_connection() as conn:
                conn.executescript(ddl)

    # ------------------------------------------------------------------
    # CRUD operations
    # ------------------------------------------------------------------

    def add_product(self, product: Product) -> int:
        sql = """
        INSERT INTO products (sku, name, category, quantity, price, low_stock_threshold)
        VALUES (?, ?, ?, ?, ?, ?)
        """
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.execute(
                    sql,
                    (product.sku, product.name, product.category,
                     product.quantity, product.price, product.low_stock_threshold)
                )
                return cursor.lastrowid

    def update_product(self, product: Product):
        sql = """
        UPDATE products
        SET sku=?, name=?, category=?, quantity=?, price=?, low_stock_threshold=?
        WHERE id=?
        """
        with self._lock:
            with self._get_connection() as conn:
                conn.execute(
                    sql,
                    (product.sku, product.name, product.category,
                     product.quantity, product.price, product.low_stock_threshold,
                     product.id)
                )

    def delete_product(self, product_id: int):
        with self._lock:
            with self._get_connection() as conn:
                conn.execute("DELETE FROM products WHERE id=?", (product_id,))

    def adjust_stock(self, product_id: int, delta: int) -> int:
        """
        Atomically adjust stock by `delta` (positive = add, negative = remove).
        Returns the new quantity.
        Raises ValueError if the result would be negative.
        """
        with self._lock:
            with self._get_connection() as conn:
                row = conn.execute(
                    "SELECT quantity FROM products WHERE id=?", (product_id,)
                ).fetchone()
                if row is None:
                    raise ValueError("Product not found.")
                new_qty = row["quantity"] + delta
                if new_qty < 0:
                    raise ValueError(
                        f"Insufficient stock. Available: {row['quantity']}, "
                        f"requested removal: {abs(delta)}."
                    )
                conn.execute(
                    "UPDATE products SET quantity=? WHERE id=?",
                    (new_qty, product_id)
                )
                return new_qty

    def get_all_products(self) -> list[Product]:
        with self._lock:
            with self._get_connection() as conn:
                rows = conn.execute(
                    "SELECT * FROM products ORDER BY name"
                ).fetchall()
        return [self._row_to_product(r) for r in rows]

    def get_product_by_id(self, product_id: int) -> Optional[Product]:
        with self._lock:
            with self._get_connection() as conn:
                row = conn.execute(
                    "SELECT * FROM products WHERE id=?", (product_id,)
                ).fetchone()
        return self._row_to_product(row) if row else None

    def get_low_stock_products(self) -> list[Product]:
        with self._lock:
            with self._get_connection() as conn:
                rows = conn.execute(
                    "SELECT * FROM products WHERE quantity <= low_stock_threshold ORDER BY quantity"
                ).fetchall()
        return [self._row_to_product(r) for r in rows]

    def get_summary(self) -> dict:
        with self._lock:
            with self._get_connection() as conn:
                row = conn.execute(
                    """
                    SELECT
                        COUNT(*)               AS total_items,
                        COALESCE(SUM(quantity * price), 0) AS total_value
                    FROM products
                    """
                ).fetchone()
        return {"total_items": row["total_items"], "total_value": row["total_value"]}

    @staticmethod
    def _row_to_product(row: sqlite3.Row) -> Product:
        return Product(
            id=row["id"],
            sku=row["sku"],
            name=row["name"],
            category=row["category"],
            quantity=row["quantity"],
            price=row["price"],
            low_stock_threshold=row["low_stock_threshold"],
        )


# ---------------------------------------------------------------------------
# Reusable UI Helpers
# ---------------------------------------------------------------------------

PALETTE = {
    "bg":           "#0F1117",
    "panel":        "#1A1D27",
    "card":         "#21253A",
    "border":       "#2E3250",
    "accent":       "#4F8EF7",
    "accent_dark":  "#2D5FC4",
    "danger":       "#E05555",
    "danger_dark":  "#A83030",
    "success":      "#3EC97A",
    "warning":      "#F5A623",
    "text":         "#E8EAF6",
    "subtext":      "#8892B0",
    "header_bg":    "#141726",
    "row_even":     "#1E2235",
    "row_odd":      "#191C2D",
    "select":       "#2C3A70",
}

FONT_TITLE  = ("Consolas", 18, "bold")
FONT_HEADER = ("Consolas", 11, "bold")
FONT_BODY   = ("Consolas", 10)
FONT_SMALL  = ("Consolas", 9)
FONT_BIG    = ("Consolas", 22, "bold")


def styled_button(parent, text, command, color=None, width=14, **kwargs):
    bg   = color or PALETTE["accent"]
    dark = PALETTE["accent_dark"] if bg == PALETTE["accent"] else PALETTE["danger_dark"]
    btn  = tk.Button(
        parent, text=text, command=command,
        bg=bg, fg=PALETTE["text"],
        activebackground=dark, activeforeground=PALETTE["text"],
        font=FONT_BODY, relief="flat", cursor="hand2",
        width=width, padx=8, pady=6, bd=0,
        **kwargs
    )
    btn.bind("<Enter>", lambda _: btn.configure(bg=dark))
    btn.bind("<Leave>", lambda _: btn.configure(bg=bg))
    return btn


def labeled_entry(parent, label_text, row, col=0, width=22, col_span=1):
    tk.Label(parent, text=label_text, bg=PALETTE["panel"],
             fg=PALETTE["subtext"], font=FONT_SMALL
             ).grid(row=row, column=col, sticky="w", padx=(6, 2), pady=3)
    var = tk.StringVar()
    ent = tk.Entry(parent, textvariable=var, width=width,
                   bg=PALETTE["card"], fg=PALETTE["text"],
                   insertbackground=PALETTE["text"],
                   relief="flat", font=FONT_BODY,
                   highlightthickness=1,
                   highlightcolor=PALETTE["accent"],
                   highlightbackground=PALETTE["border"])
    ent.grid(row=row, column=col + 1, sticky="ew",
             padx=(2, 8), pady=3, columnspan=col_span)
    return var, ent


# ---------------------------------------------------------------------------
# Main Application
# ---------------------------------------------------------------------------

class InventoryApp(tk.Tk):
    """Root application window."""

    def __init__(self):
        super().__init__()
        self.db = DatabaseManager()
        self.title("Inventory Management System")
        self.configure(bg=PALETTE["bg"])
        self.minsize(1100, 720)

        # Attempt to open maximized
        try:
            self.state("zoomed")
        except tk.TclError:
            self.attributes("-zoomed", True)

        self._build_ui()
        self.refresh_all()

    # ------------------------------------------------------------------
    # Layout construction
    # ------------------------------------------------------------------

    def _build_ui(self):
        # ── Title bar ──────────────────────────────────────────────────
        header = tk.Frame(self, bg=PALETTE["header_bg"], height=54)
        header.pack(fill="x", side="top")
        tk.Label(
            header, text="◈  INVENTORY MANAGEMENT SYSTEM",
            bg=PALETTE["header_bg"], fg=PALETTE["accent"],
            font=FONT_TITLE, pady=10
        ).pack(side="left", padx=20)

        # ── Main body ──────────────────────────────────────────────────
        body = tk.Frame(self, bg=PALETTE["bg"])
        body.pack(fill="both", expand=True, padx=12, pady=10)
        body.columnconfigure(0, weight=3)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)

        # Left column: product management + stock adjustment
        left = tk.Frame(body, bg=PALETTE["bg"])
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        left.rowconfigure(1, weight=1)
        left.columnconfigure(0, weight=1)

        self._build_form_panel(left)
        self._build_product_table(left)
        self._build_stock_panel(left)

        # Right column: dashboard
        right = tk.Frame(body, bg=PALETTE["bg"])
        right.grid(row=0, column=1, sticky="nsew")
        right.rowconfigure(1, weight=1)
        right.columnconfigure(0, weight=1)

        self._build_dashboard(right)

    # ------------------------------------------------------------------
    # Product Form Panel
    # ------------------------------------------------------------------

    def _build_form_panel(self, parent):
        panel = tk.LabelFrame(
            parent, text="  Product Details",
            bg=PALETTE["panel"], fg=PALETTE["accent"],
            font=FONT_HEADER, bd=1, relief="flat",
            highlightthickness=1, highlightbackground=PALETTE["border"]
        )
        panel.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        panel.columnconfigure(1, weight=1)
        panel.columnconfigure(3, weight=1)

        # Row 0
        self._var_sku,      _ = labeled_entry(panel, "SKU *",            0, col=0)
        self._var_name,     _ = labeled_entry(panel, "Product Name *",   0, col=2)
        # Row 1
        self._var_category, _ = labeled_entry(panel, "Category",         1, col=0)
        self._var_price,    _ = labeled_entry(panel, "Unit Price (₱) *", 1, col=2)
        # Row 2
        self._var_quantity, _ = labeled_entry(panel, "Quantity *",       2, col=0)
        self._var_threshold,_ = labeled_entry(panel, "Low Stock Alert ≤",2, col=2)

        # Buttons row
        btn_row = tk.Frame(panel, bg=PALETTE["panel"])
        btn_row.grid(row=3, column=0, columnspan=4, pady=(6, 8), padx=6, sticky="w")

        self._btn_add = styled_button(btn_row, "＋ Add Product",   self._on_add_product)
        self._btn_add.pack(side="left", padx=(0, 6))

        self._btn_update = styled_button(btn_row, "✎  Update",     self._on_update_product,
                                         color=PALETTE["success"])
        self._btn_update.pack(side="left", padx=(0, 6))
        self._btn_update.configure(state="disabled")

        self._btn_delete = styled_button(btn_row, "✕  Delete",     self._on_delete_product,
                                         color=PALETTE["danger"])
        self._btn_delete.pack(side="left", padx=(0, 6))
        self._btn_delete.configure(state="disabled")

        self._btn_clear  = styled_button(btn_row, "⟳  Clear Form", self._clear_form,
                                         color=PALETTE["card"], width=12)
        self._btn_clear.pack(side="left")

        self._selected_id: Optional[int] = None

    # ------------------------------------------------------------------
    # Product Treeview Table
    # ------------------------------------------------------------------

    def _build_product_table(self, parent):
        frame = tk.LabelFrame(
            parent, text="  All Products",
            bg=PALETTE["panel"], fg=PALETTE["accent"],
            font=FONT_HEADER, bd=1, relief="flat",
            highlightthickness=1, highlightbackground=PALETTE["border"]
        )
        frame.grid(row=1, column=0, sticky="nsew", pady=(0, 6))
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)

        cols = ("id", "sku", "name", "category", "quantity", "price", "threshold", "value", "status")
        self._tree = ttk.Treeview(frame, columns=cols, show="headings",
                                  selectmode="browse", height=14)

        # Configure Treeview style
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("Treeview",
                         background=PALETTE["row_even"],
                         foreground=PALETTE["text"],
                         fieldbackground=PALETTE["row_even"],
                         rowheight=24,
                         font=FONT_SMALL)
        style.configure("Treeview.Heading",
                         background=PALETTE["header_bg"],
                         foreground=PALETTE["accent"],
                         font=FONT_HEADER,
                         relief="flat")
        style.map("Treeview",
                  background=[("selected", PALETTE["select"])],
                  foreground=[("selected", PALETTE["text"])])

        headers = {
            "id":        ("ID",        50),
            "sku":       ("SKU",       90),
            "name":      ("Name",     160),
            "category":  ("Category", 110),
            "quantity":  ("Qty",       60),
            "price":     ("Price",     80),
            "threshold": ("Alert ≤",   70),
            "value":     ("Value",     90),
            "status":    ("Status",    80),
        }
        for col, (heading, width) in headers.items():
            self._tree.heading(col, text=heading,
                               command=lambda c=col: self._sort_tree(c))
            self._tree.column(col, width=width, anchor="center", minwidth=40)

        self._tree.tag_configure("low",    foreground=PALETTE["warning"])
        self._tree.tag_configure("ok",     foreground=PALETTE["success"])
        self._tree.tag_configure("row_odd", background=PALETTE["row_odd"])

        vsb = ttk.Scrollbar(frame, orient="vertical",   command=self._tree.yview)
        hsb = ttk.Scrollbar(frame, orient="horizontal", command=self._tree.xview)
        self._tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        self._tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")

        self._tree.bind("<<TreeviewSelect>>", self._on_tree_select)

        self._sort_col   = None
        self._sort_asc   = True

    # ------------------------------------------------------------------
    # Stock Adjustment Panel
    # ------------------------------------------------------------------

    def _build_stock_panel(self, parent):
        panel = tk.LabelFrame(
            parent, text="  Quick Stock Adjustment",
            bg=PALETTE["panel"], fg=PALETTE["accent"],
            font=FONT_HEADER, bd=1, relief="flat",
            highlightthickness=1, highlightbackground=PALETTE["border"]
        )
        panel.grid(row=2, column=0, sticky="ew")

        tk.Label(panel, text="Selected: ", bg=PALETTE["panel"],
                 fg=PALETTE["subtext"], font=FONT_SMALL
                 ).grid(row=0, column=0, padx=(8, 2), pady=8, sticky="w")

        self._lbl_selected = tk.Label(panel, text="— none —",
                                      bg=PALETTE["panel"],
                                      fg=PALETTE["text"], font=FONT_BODY)
        self._lbl_selected.grid(row=0, column=1, padx=(0, 20), sticky="w")

        tk.Label(panel, text="Quantity:", bg=PALETTE["panel"],
                 fg=PALETTE["subtext"], font=FONT_SMALL
                 ).grid(row=0, column=2, padx=(0, 4), sticky="w")

        self._var_adj_qty = tk.StringVar()
        adj_entry = tk.Entry(panel, textvariable=self._var_adj_qty, width=8,
                             bg=PALETTE["card"], fg=PALETTE["text"],
                             insertbackground=PALETTE["text"],
                             relief="flat", font=FONT_BODY,
                             highlightthickness=1,
                             highlightcolor=PALETTE["accent"],
                             highlightbackground=PALETTE["border"])
        adj_entry.grid(row=0, column=3, padx=(0, 14), pady=8)

        styled_button(panel, "＋ Add Stock",    self._on_add_stock,
                      color=PALETTE["success"], width=12
                      ).grid(row=0, column=4, padx=(0, 6), pady=8)
        styled_button(panel, "－ Remove Stock", self._on_remove_stock,
                      color=PALETTE["danger"],  width=14
                      ).grid(row=0, column=5, padx=(0, 10), pady=8)

    # ------------------------------------------------------------------
    # Dashboard (right column)
    # ------------------------------------------------------------------

    def _build_dashboard(self, parent):
        # ── Summary cards ─────────────────────────────────────────────
        summary_frame = tk.Frame(parent, bg=PALETTE["bg"])
        summary_frame.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        summary_frame.columnconfigure(0, weight=1)
        summary_frame.columnconfigure(1, weight=1)

        self._card_value = self._make_stat_card(summary_frame, "TOTAL VALUE",   "₱0.00",    0, 0)
        self._card_items = self._make_stat_card(summary_frame, "UNIQUE ITEMS",  "0",         0, 1)

        # ── Low stock alerts ──────────────────────────────────────────
        alert_frame = tk.LabelFrame(
            parent, text="  ⚠  Low Stock Alerts",
            bg=PALETTE["panel"], fg=PALETTE["warning"],
            font=FONT_HEADER, bd=1, relief="flat",
            highlightthickness=1, highlightbackground=PALETTE["border"]
        )
        alert_frame.grid(row=1, column=0, sticky="nsew")
        alert_frame.rowconfigure(0, weight=1)
        alert_frame.columnconfigure(0, weight=1)

        alert_cols = ("name", "sku", "quantity", "threshold")
        self._alert_tree = ttk.Treeview(alert_frame, columns=alert_cols,
                                        show="headings", height=20)
        for col, heading, w in [("name", "Product", 140),
                                 ("sku",  "SKU",      80),
                                 ("quantity",  "Qty", 50),
                                 ("threshold", "Alert ≤", 60)]:
            self._alert_tree.heading(col, text=heading)
            self._alert_tree.column(col, width=w, anchor="center")

        self._alert_tree.tag_configure("critical", foreground=PALETTE["danger"])
        self._alert_tree.tag_configure("warning",  foreground=PALETTE["warning"])

        vsb2 = ttk.Scrollbar(alert_frame, orient="vertical",
                              command=self._alert_tree.yview)
        self._alert_tree.configure(yscrollcommand=vsb2.set)
        self._alert_tree.grid(row=0, column=0, sticky="nsew", padx=(4, 0), pady=4)
        vsb2.grid(row=0, column=1, sticky="ns", pady=4)

    def _make_stat_card(self, parent, label, value, row, col):
        card = tk.Frame(parent, bg=PALETTE["card"],
                        highlightthickness=1,
                        highlightbackground=PALETTE["border"])
        card.grid(row=row, column=col, sticky="ew", padx=(0 if col else 0, 4 if col == 0 else 0),
                  pady=2, ipadx=10, ipady=10)
        tk.Label(card, text=label, bg=PALETTE["card"],
                 fg=PALETTE["subtext"], font=FONT_SMALL).pack()
        lbl = tk.Label(card, text=value, bg=PALETTE["card"],
                       fg=PALETTE["accent"], font=FONT_BIG)
        lbl.pack()
        return lbl

    # ------------------------------------------------------------------
    # Data refresh
    # ------------------------------------------------------------------

    def refresh_all(self):
        self._refresh_table()
        self._refresh_dashboard()

    def _refresh_table(self):
        for item in self._tree.get_children():
            self._tree.delete(item)

        products = self.db.get_all_products()
        for i, p in enumerate(products):
            tag    = ("low",) if p.is_low_stock else ("ok",)
            status = "⚠ LOW" if p.is_low_stock else "✔ OK"
            if i % 2 == 1:
                tag = tag + ("row_odd",)
            self._tree.insert(
                "", "end",
                iid=str(p.id),
                values=(
                    p.id,
                    p.sku,
                    p.name,
                    p.category,
                    p.quantity,
                    f"₱{p.price:,.2f}",
                    p.low_stock_threshold,
                    f"₱{p.total_value:,.2f}",
                    status,
                ),
                tags=tag,
            )

    def _refresh_dashboard(self):
        summary       = self.db.get_summary()
        low_products  = self.db.get_low_stock_products()

        self._card_value.configure(text=f"₱{summary['total_value']:,.2f}")
        self._card_items.configure(text=str(summary["total_items"]))

        for item in self._alert_tree.get_children():
            self._alert_tree.delete(item)

        for p in low_products:
            tag = ("critical",) if p.quantity == 0 else ("warning",)
            self._alert_tree.insert(
                "", "end",
                values=(p.name, p.sku, p.quantity, p.low_stock_threshold),
                tags=tag,
            )

    # ------------------------------------------------------------------
    # Form helpers
    # ------------------------------------------------------------------

    def _clear_form(self):
        self._var_sku.set("")
        self._var_name.set("")
        self._var_category.set("")
        self._var_price.set("")
        self._var_quantity.set("")
        self._var_threshold.set("")
        self._selected_id = None
        self._btn_update.configure(state="disabled")
        self._btn_delete.configure(state="disabled")
        self._btn_add.configure(state="normal")
        self._lbl_selected.configure(text="— none —")
        if self._tree.selection():
            self._tree.selection_remove(self._tree.selection())

    def _populate_form(self, product: Product):
        self._var_sku.set(product.sku)
        self._var_name.set(product.name)
        self._var_category.set(product.category)
        self._var_price.set(str(product.price))
        self._var_quantity.set(str(product.quantity))
        self._var_threshold.set(str(product.low_stock_threshold))
        self._selected_id = product.id
        self._btn_update.configure(state="normal")
        self._btn_delete.configure(state="normal")
        self._btn_add.configure(state="disabled")
        self._lbl_selected.configure(text=f"{product.name} (ID {product.id})")

    def _parse_form(self) -> Optional[Product]:
        """Parse and validate form fields. Returns Product or None on error."""
        sku       = self._var_sku.get().strip()
        name      = self._var_name.get().strip()
        category  = self._var_category.get().strip()
        price_str = self._var_price.get().strip()
        qty_str   = self._var_quantity.get().strip()
        thr_str   = self._var_threshold.get().strip() or "5"

        if not sku:
            messagebox.showerror("Validation Error", "SKU is required.")
            return None
        if not name:
            messagebox.showerror("Validation Error", "Product Name is required.")
            return None
        try:
            price = float(price_str)
            if price < 0:
                raise ValueError
        except ValueError:
            messagebox.showerror("Validation Error", "Price must be a non-negative number.")
            return None
        try:
            quantity = int(qty_str)
            if quantity < 0:
                raise ValueError
        except ValueError:
            messagebox.showerror("Validation Error", "Quantity must be a non-negative integer.")
            return None
        try:
            threshold = int(thr_str)
            if threshold < 0:
                raise ValueError
        except ValueError:
            messagebox.showerror("Validation Error", "Low Stock Threshold must be a non-negative integer.")
            return None

        return Product(
            id=self._selected_id,
            sku=sku, name=name, category=category,
            quantity=quantity, price=price,
            low_stock_threshold=threshold,
        )

    # ------------------------------------------------------------------
    # Event handlers – CRUD
    # ------------------------------------------------------------------

    def _on_tree_select(self, _event=None):
        selection = self._tree.selection()
        if not selection:
            return
        product_id = int(selection[0])
        product    = self.db.get_product_by_id(product_id)
        if product:
            self._populate_form(product)

    def _on_add_product(self):
        product = self._parse_form()
        if product is None:
            return
        try:
            self.db.add_product(product)
        except sqlite3.IntegrityError:
            messagebox.showerror("Duplicate SKU",
                                 f"A product with SKU '{product.sku}' already exists.")
            return
        self._clear_form()
        self.refresh_all()
        self._check_low_stock_popup()

    def _on_update_product(self):
        if self._selected_id is None:
            return
        product = self._parse_form()
        if product is None:
            return
        try:
            self.db.update_product(product)
        except sqlite3.IntegrityError:
            messagebox.showerror("Duplicate SKU",
                                 f"Another product with SKU '{product.sku}' already exists.")
            return
        self.refresh_all()
        self._check_low_stock_popup()
        messagebox.showinfo("Updated", f"Product '{product.name}' updated successfully.")

    def _on_delete_product(self):
        if self._selected_id is None:
            return
        name = self._var_name.get() or f"ID {self._selected_id}"
        if not messagebox.askyesno(
            "Confirm Delete",
            f"Permanently delete '{name}'?\nThis action cannot be undone.",
            icon="warning"
        ):
            return
        self.db.delete_product(self._selected_id)
        self._clear_form()
        self.refresh_all()

    # ------------------------------------------------------------------
    # Event handlers – Stock Adjustment
    # ------------------------------------------------------------------

    def _on_add_stock(self):
        self._adjust_stock(positive=True)

    def _on_remove_stock(self):
        self._adjust_stock(positive=False)

    def _adjust_stock(self, positive: bool):
        if self._selected_id is None:
            messagebox.showwarning("No Selection",
                                   "Please select a product from the table first.")
            return
        qty_str = self._var_adj_qty.get().strip()
        try:
            qty = int(qty_str)
            if qty <= 0:
                raise ValueError
        except ValueError:
            messagebox.showerror("Invalid Quantity",
                                 "Please enter a positive integer quantity.")
            return

        delta = qty if positive else -qty
        try:
            new_qty = self.db.adjust_stock(self._selected_id, delta)
        except ValueError as exc:
            messagebox.showerror("Stock Adjustment Failed", str(exc))
            return

        self._var_adj_qty.set("")
        self.refresh_all()

        # Re-select the same row
        try:
            self._tree.selection_set(str(self._selected_id))
            self._tree.see(str(self._selected_id))
        except tk.TclError:
            pass

        action = "added to" if positive else "removed from"
        product = self.db.get_product_by_id(self._selected_id)
        if product:
            self._lbl_selected.configure(
                text=f"{product.name} (ID {product.id}) — Qty now: {new_qty}"
            )
            self._var_quantity.set(str(new_qty))

        self._check_low_stock_popup()

    # ------------------------------------------------------------------
    # Low stock notification
    # ------------------------------------------------------------------

    def _check_low_stock_popup(self):
        low = self.db.get_low_stock_products()
        if not low:
            return
        lines   = "\n".join(f"  • {p.name}  (Qty: {p.quantity})" for p in low[:10])
        suffix  = f"\n  … and {len(low) - 10} more." if len(low) > 10 else ""
        messagebox.showwarning(
            "⚠  Low Stock Alert",
            f"The following items are at or below their alert threshold:\n\n{lines}{suffix}"
        )

    # ------------------------------------------------------------------
    # Table sorting
    # ------------------------------------------------------------------

    def _sort_tree(self, col: str):
        items = [(self._tree.set(k, col), k) for k in self._tree.get_children("")]
        if self._sort_col == col:
            self._sort_asc = not self._sort_asc
        else:
            self._sort_asc = True
        self._sort_col = col

        def sort_key(item):
            val = item[0]
            try:
                return (0, float(val.replace("₱", "").replace(",", "")))
            except ValueError:
                return (1, val.lower())

        items.sort(key=sort_key, reverse=not self._sort_asc)
        for index, (_, k) in enumerate(items):
            self._tree.move(k, "", index)
            tags = list(self._tree.item(k, "tags"))
            tags = [t for t in tags if t != "row_odd"]
            if index % 2 == 1:
                tags.append("row_odd")
            self._tree.item(k, tags=tags)


# ---------------------------------------------------------------------------
# Entry Point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    app = InventoryApp()
    app.mainloop()
