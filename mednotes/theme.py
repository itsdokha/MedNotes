"""Readable Windows 10/11 styling; older Windows keeps the classic Tk layout."""
from __future__ import annotations

import sys
import tkinter as tk
from tkinter import ttk


BG = "#F2F5FA"
SURFACE = "#FFFFFF"
SIDEBAR = "#EAF0F7"
TEXT = "#14233B"
MUTED = "#52657E"
BORDER = "#CDD8E6"
BLUE = "#1859B8"
BLUE_HOVER = "#0D478F"
BLUE_PALE = "#DCEAFE"
SUCCESS = "#167348"
DANGER = "#AF3040"
NOTE = "#FFF4DB"


def modern_windows() -> bool:
    """Windows 11 also reports major version 10 to desktop applications."""
    return sys.platform == "win32" and sys.getwindowsversion().major >= 10


def apply_modern_theme(root: tk.Tk) -> None:
    style = ttk.Style(root)
    if "clam" in style.theme_names():
        style.theme_use("clam")
    root.configure(background=BG)
    style.configure(".", font=("Segoe UI", 11), background=BG, foreground=TEXT)
    style.configure("TFrame", background=BG)
    style.configure("Surface.TFrame", background=SURFACE)
    style.configure("Sidebar.TFrame", background=SIDEBAR)
    style.configure("Card.TFrame", background=SURFACE, relief="solid", borderwidth=1, bordercolor=BORDER)
    style.configure("Note.TFrame", background=NOTE)

    style.configure("TLabel", background=BG, foreground=TEXT)
    style.configure("Brand.TLabel", background=SURFACE, foreground=TEXT, font=("Segoe UI", 19, "bold"))
    style.configure("Toolbar.TLabel", background=SURFACE, foreground=MUTED, font=("Segoe UI", 10))
    style.configure("Title.TLabel", background=BG, foreground=TEXT, font=("Segoe UI", 20, "bold"))
    style.configure("Section.TLabel", background=BG, foreground=TEXT, font=("Segoe UI", 14, "bold"))
    style.configure("SidebarTitle.TLabel", background=SIDEBAR, foreground=TEXT, font=("Segoe UI", 12, "bold"))
    style.configure("SidebarMuted.TLabel", background=SIDEBAR, foreground=MUTED, font=("Segoe UI", 10))
    style.configure("Muted.TLabel", background=BG, foreground=MUTED, font=("Segoe UI", 10))
    style.configure("Card.TLabel", background=SURFACE, foreground=TEXT)
    style.configure("CardTitle.TLabel", background=SURFACE, foreground=TEXT, font=("Segoe UI", 14, "bold"))
    style.configure("CardMuted.TLabel", background=SURFACE, foreground=MUTED, font=("Segoe UI", 10))
    style.configure("CardField.TLabel", background=SURFACE, foreground=MUTED, font=("Segoe UI", 10, "bold"))
    style.configure("NoteTitle.TLabel", background=NOTE, foreground=TEXT, font=("Segoe UI", 10, "bold"))
    style.configure("Note.TLabel", background=NOTE, foreground=TEXT)
    style.configure("Success.TLabel", background=BG, foreground=SUCCESS, font=("Segoe UI", 10))

    style.configure("TButton", padding=(13, 8), background=SURFACE, foreground=TEXT,
                    borderwidth=1, bordercolor=BORDER, relief="flat", focuscolor=BLUE_PALE)
    style.map("TButton", background=[("pressed", BLUE_PALE), ("active", "#F2F7FF")],
              foreground=[("disabled", "#8999AA")])
    style.configure("Primary.TButton", background=BLUE, foreground=SURFACE,
                    bordercolor=BLUE, padding=(16, 9), font=("Segoe UI", 11, "bold"))
    style.map("Primary.TButton", background=[("pressed", BLUE_HOVER), ("active", BLUE_HOVER)],
              foreground=[("disabled", "#EEF3FA"), ("active", SURFACE)])
    style.configure("Danger.TButton", background="#FDECEF", foreground=DANGER,
                    bordercolor="#E9BDC5")
    style.map("Danger.TButton", background=[("pressed", "#F5D6DC"), ("active", "#F8E1E5")])
    style.configure("Small.TButton", padding=(9, 5), font=("Segoe UI", 10),
                    background="#EAF2FD", foreground=BLUE, bordercolor="#B9CDE8")
    style.map("Small.TButton", background=[("pressed", "#CDE1FB"), ("active", BLUE_PALE)])

    style.configure("TEntry", padding=8, fieldbackground=SURFACE, foreground=TEXT,
                    bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER, insertcolor=TEXT)
    style.map("TEntry", bordercolor=[("focus", BLUE)])
    style.configure("TCombobox", padding=7, fieldbackground=SURFACE, foreground=TEXT,
                    bordercolor=BORDER, arrowcolor=TEXT)
    style.configure("TLabelframe", background=SURFACE, bordercolor=BORDER, padding=10)
    style.configure("TLabelframe.Label", background=SURFACE, foreground=TEXT,
                    font=("Segoe UI", 11, "bold"))
    style.configure("Treeview", background=SURFACE, fieldbackground=SURFACE,
                    foreground=TEXT, borderwidth=0, rowheight=39, font=("Segoe UI", 11))
    style.map("Treeview", background=[("selected", BLUE_PALE)], foreground=[("selected", TEXT)])
    style.configure("Treeview.Heading", background=SIDEBAR, foreground=MUTED,
                    font=("Segoe UI", 10, "bold"), padding=(8, 8), relief="flat")
    style.configure("TSeparator", background=BORDER)
    style.configure("TPanedwindow", background=BG)


def style_text(widget: tk.Text, modern: bool) -> None:
    if modern:
        widget.configure(background=SURFACE, foreground=TEXT, insertbackground=TEXT,
                         selectbackground=BLUE_PALE, selectforeground=TEXT,
                         relief="flat", borderwidth=0, highlightthickness=1,
                         highlightbackground=BORDER, highlightcolor=BLUE,
                         padx=10, pady=8)


def style_listbox(widget: tk.Listbox, modern: bool) -> None:
    if modern:
        widget.configure(background=SURFACE, foreground=TEXT, selectbackground=BLUE_PALE,
                         selectforeground=TEXT, activestyle="none", borderwidth=0,
                         highlightthickness=1, highlightbackground=BORDER,
                         highlightcolor=BLUE)
