"""Palette de couleurs, polices et styles ttk de l'application."""

from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

COLORS: dict[str, str] = {
    "bg": "#eef2f7",
    "surface": "#ffffff",
    "surface_alt": "#f8fafc",
    "border": "#d7dee8",
    "text": "#1f2933",
    "muted": "#64748b",
    "navy": "#0f2744",
    "navy_soft": "#17395f",
    "accent": "#2563eb",
    "accent_hover": "#1d4ed8",
    "accent_soft": "#dbeafe",
    "green": "#2f9e44",
    "orange": "#e8590c",
    "red": "#c92a2a",
    "warning_bg": "#fff4e5",
    "warning_border": "#f0b429",
    "warning_text": "#7a4b00",
    "selection": "#dbeafe",
}

FONT_UI = "Segoe UI"
FONT_MONO = "Consolas"


def setup_theme(root: tk.Misc) -> None:
    """Configure la police par défaut et les styles ttk de l'application."""
    root.configure(bg=COLORS["bg"])
    root.option_add("*tearOff", False)

    for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont"):
        try:
            tkfont.nametofont(name).configure(family=FONT_UI, size=10)
        except tk.TclError:
            pass
    try:
        tkfont.nametofont("TkHeadingFont").configure(
            family=FONT_UI, size=10, weight="bold"
        )
    except tk.TclError:
        pass

    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    style.configure(
        ".",
        background=COLORS["bg"],
        foreground=COLORS["text"],
        font=(FONT_UI, 10),
        borderwidth=0,
    )
    style.configure("TFrame", background=COLORS["bg"])
    style.configure("TLabel", background=COLORS["bg"], foreground=COLORS["text"])
    style.configure("Muted.TLabel", foreground=COLORS["muted"])
    style.configure("Section.TLabel", font=(FONT_UI, 11, "bold"))
    style.configure("Title.TLabel", font=(FONT_UI, 20, "bold"))
    style.configure("Subtitle.TLabel", font=(FONT_UI, 11))
    style.configure("Metric.TLabel", font=(FONT_UI, 16, "bold"))
    style.configure("Small.TLabel", font=(FONT_UI, 9))

    style.configure("Header.TFrame", background=COLORS["navy"])
    style.configure(
        "HeaderTitle.TLabel",
        background=COLORS["navy"],
        foreground="#ffffff",
        font=(FONT_UI, 19, "bold"),
    )
    style.configure(
        "HeaderSub.TLabel",
        background=COLORS["navy"],
        foreground="#b9c7d8",
        font=(FONT_UI, 10),
    )
    style.configure(
        "HeaderVersion.TLabel",
        background=COLORS["navy"],
        foreground="#8fa8c4",
        font=(FONT_UI, 9),
    )

    style.configure("Card.TFrame", background=COLORS["surface"])
    style.configure(
        "Card.TLabel", background=COLORS["surface"], foreground=COLORS["text"]
    )
    style.configure(
        "CardMuted.TLabel", background=COLORS["surface"], foreground=COLORS["muted"]
    )
    style.configure(
        "CardSection.TLabel",
        background=COLORS["surface"],
        foreground=COLORS["text"],
        font=(FONT_UI, 11, "bold"),
    )
    style.configure(
        "CardTitle.TLabel",
        background=COLORS["surface"],
        foreground=COLORS["navy"],
        font=(FONT_UI, 12, "bold"),
    )
    style.configure(
        "Card.TRadiobutton",
        background=COLORS["surface"],
        foreground=COLORS["text"],
    )
    style.map(
        "Card.TRadiobutton",
        background=[("active", COLORS["surface"])],
    )
    style.configure(
        "Card.TCheckbutton",
        background=COLORS["surface"],
        foreground=COLORS["text"],
    )
    style.map(
        "Card.TCheckbutton",
        background=[("active", COLORS["surface"])],
    )

    style.configure(
        "Primary.TButton",
        background=COLORS["accent"],
        foreground="#ffffff",
        font=(FONT_UI, 10, "bold"),
        padding=(18, 9),
    )
    style.map(
        "Primary.TButton",
        background=[
            ("active", COLORS["accent_hover"]),
            ("pressed", COLORS["accent_hover"]),
            ("disabled", "#9bb4e8"),
        ],
        foreground=[("disabled", "#f1f5f9")],
    )
    style.configure(
        "Secondary.TButton",
        background=COLORS["surface_alt"],
        foreground=COLORS["text"],
        padding=(10, 6),
        borderwidth=1,
        relief="solid",
    )
    style.map(
        "Secondary.TButton",
        background=[("active", COLORS["accent_soft"])],
    )
    style.configure("Link.TButton", padding=(4, 2))

    style.configure(
        "Treeview",
        background=COLORS["surface"],
        fieldbackground=COLORS["surface"],
        foreground=COLORS["text"],
        rowheight=28,
        borderwidth=0,
        font=(FONT_UI, 10),
    )
    style.configure(
        "Treeview.Heading",
        background="#e8eef7",
        foreground=COLORS["navy"],
        font=(FONT_UI, 10, "bold"),
        padding=(6, 6),
        relief="flat",
    )
    style.map(
        "Treeview",
        background=[("selected", COLORS["selection"])],
        foreground=[("selected", COLORS["navy"])],
    )
    style.map("Treeview.Heading", background=[("active", "#dce6f4")])

    style.configure("TNotebook", background=COLORS["bg"], borderwidth=0)
    style.configure(
        "TNotebook.Tab",
        padding=(16, 8),
        font=(FONT_UI, 10),
        background="#dfe6f0",
        foreground=COLORS["muted"],
    )
    style.map(
        "TNotebook.Tab",
        background=[("selected", COLORS["surface"])],
        foreground=[("selected", COLORS["navy"])],
    )

    style.configure(
        "Horizontal.TProgressbar",
        troughcolor="#dde5ef",
        background=COLORS["accent"],
        bordercolor=COLORS["border"],
        lightcolor=COLORS["accent"],
        darkcolor=COLORS["accent"],
    )
    style.configure(
        "TCombobox",
        fieldbackground=COLORS["surface"],
        background=COLORS["surface"],
        arrowsize=14,
        padding=4,
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", COLORS["surface"])],
        selectbackground=[("readonly", COLORS["surface"])],
        selectforeground=[("readonly", COLORS["text"])],
    )
    style.configure("TSpinbox", fieldbackground=COLORS["surface"], padding=3)
    style.configure("TEntry", fieldbackground=COLORS["surface"], padding=4)
    style.configure(
        "TPanedwindow", background=COLORS["bg"], sashwidth=8, sashrelief="flat"
    )


def card(parent: tk.Misc, **kwargs: object) -> tk.Frame:
    """Crée un panneau blanc avec une fine bordure."""
    options: dict[str, object] = {
        "bg": COLORS["surface"],
        "highlightbackground": COLORS["border"],
        "highlightcolor": COLORS["border"],
        "highlightthickness": 1,
        "bd": 0,
    }
    options.update(kwargs)
    return tk.Frame(parent, **options)  # type: ignore[arg-type]
