"""Affichage côte à côte des sources avec fragments colorés."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Sequence

from similarite.highlight import PALETTE
from similarite.models import Match

from .theme import COLORS, FONT_MONO, FONT_UI

_BORDER_COLORS: tuple[str, ...] = (
    "#d4a017",
    "#2e8b57",
    "#2b6cb0",
    "#b83280",
    "#6b46c1",
    "#c05621",
    "#00838f",
    "#7a8b1e",
)


def _line_colors(matches: Sequence[Match], side: str) -> dict[int, int]:
    """Associe chaque ligne à l'indice de couleur du premier fragment."""
    colors: dict[int, int] = {}
    for index, match in enumerate(matches):
        start = match.ref_start if side == "ref" else match.cand_start
        end = match.ref_end if side == "ref" else match.cand_end
        for line in range(max(1, start), max(start, end) + 1):
            colors.setdefault(line, index % len(PALETTE))
    return colors


class CodePanel(tk.Frame):
    """Panneau de code en lecture seule avec numéros de ligne."""

    def __init__(self, master: tk.Misc, on_scroll) -> None:
        super().__init__(
            master,
            bg=COLORS["surface"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
            bd=0,
        )
        self._on_scroll = on_scroll

        header = tk.Frame(self, bg=COLORS["surface_alt"], height=34)
        header.pack(fill="x")
        header.pack_propagate(False)
        self.title_var = tk.StringVar(value="")
        self.lang_var = tk.StringVar(value="")
        tk.Label(
            header,
            textvariable=self.title_var,
            bg=COLORS["surface_alt"],
            fg=COLORS["navy"],
            font=(FONT_UI, 10, "bold"),
            anchor="w",
            padx=10,
        ).pack(side="left", fill="x", expand=True)
        tk.Label(
            header,
            textvariable=self.lang_var,
            bg=COLORS["surface_alt"],
            fg=COLORS["muted"],
            font=(FONT_UI, 9),
            anchor="e",
            padx=10,
        ).pack(side="right")

        body = tk.Frame(self, bg=COLORS["surface"])
        body.pack(fill="both", expand=True)
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=1)

        self.text = tk.Text(
            body,
            wrap="none",
            bg=COLORS["surface"],
            fg=COLORS["text"],
            insertwidth=0,
            selectbackground="#bcd7fb",
            selectforeground=COLORS["navy"],
            font=(FONT_MONO, 10),
            relief="flat",
            bd=0,
            padx=8,
            pady=6,
            spacing1=0,
            spacing3=0,
            undo=False,
            highlightthickness=0,
        )
        self.vsb = ttk.Scrollbar(body, orient="vertical", command=self.text.yview)
        self.hsb = ttk.Scrollbar(body, orient="horizontal", command=self.text.xview)
        self.text.configure(
            yscrollcommand=self._scroll_command, xscrollcommand=self.hsb.set
        )
        self.text.grid(row=0, column=0, sticky="nsew")
        self.vsb.grid(row=0, column=1, sticky="ns")
        self.hsb.grid(row=1, column=0, sticky="ew")

        self.text.tag_configure("ln", foreground="#94a3b8")
        self.text.tag_configure("code", foreground=COLORS["text"])
        for index, color in enumerate(PALETTE):
            self.text.tag_configure(f"hl{index}", background=color)
            self.text.tag_configure(
                f"ln{index}",
                foreground=_BORDER_COLORS[index],
            )
        self.text.configure(state="disabled")

    def _scroll_command(self, first: str, last: str) -> None:
        self.vsb.set(first, last)
        self._on_scroll(self, first, last)

    def render(
        self,
        text: str,
        matches: Sequence[Match],
        *,
        side: str,
        title: str,
        language: str,
    ) -> None:
        self.title_var.set(title)
        self.lang_var.set(language)
        colors = _line_colors(matches, side)
        source = text.rstrip("\r\n")
        lines = source.split("\n") if source else [""]
        width = max(2, len(str(len(lines)))) 
        max_length = max((len(line) for line in lines), default=0)
        target = max(48, min(max_length + 2, 160))

        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        for number, raw_line in enumerate(lines, start=1):
            line = raw_line.rstrip("\r").expandtabs(4)
            color_index = colors.get(number)
            number_tags: tuple[str, ...] = ("ln",)
            if color_index is not None:
                number_tags = ("ln", f"ln{color_index}")
            self.text.insert("end", f"{number:>{width}} ", number_tags)
            if color_index is None:
                self.text.insert("end", line, "code")
            else:
                padding = " " * max(0, target - len(line))
                self.text.insert("end", line + padding, ("code", f"hl{color_index}"))
            self.text.insert("end", "\n", "code")
        self.text.configure(state="disabled")
        self.text.yview_moveto(0)
        self.text.xview_moveto(0)


class SideBySideView(ttk.Frame):
    """Deux panneaux de code défilant ensemble."""

    def __init__(self, master: tk.Misc) -> None:
        super().__init__(master)
        self._syncing = False

        tk.Label(
            self,
            text=(
                "Les mêmes couleurs désignent un fragment apparié dans les deux "
                "fichiers. Les numéros de ligne sont ceux des fichiers d'origine."
            ),
            bg=COLORS["bg"],
            fg=COLORS["muted"],
            font=(FONT_UI, 9),
            anchor="w",
            justify="left",
        ).pack(fill="x", pady=(0, 6))

        paned = ttk.Panedwindow(self, orient="horizontal")
        paned.pack(fill="both", expand=True)
        self.left = CodePanel(paned, self._on_panel_scroll)
        self.right = CodePanel(paned, self._on_panel_scroll)
        paned.add(self.left, weight=1)
        paned.add(self.right, weight=1)

        for panel in (self.left, self.right):
            panel.text.bind(
                "<MouseWheel>", lambda event, p=panel: self._on_wheel(event, p)
            )

    def _on_panel_scroll(self, panel: CodePanel, first: str, last: str) -> None:
        if self._syncing:
            return
        other = self.right if panel is self.left else self.left
        self._syncing = True
        try:
            other.text.yview_moveto(first)
        finally:
            self._syncing = False

    def _on_wheel(self, event: tk.Event, panel: CodePanel) -> str:
        steps = -3 if event.delta > 0 else 3
        panel.text.yview_scroll(steps, "units")
        return "break"

    def show(
        self,
        ref_text: str,
        cand_text: str,
        matches: Sequence[Match],
        *,
        ref_title: str,
        cand_title: str,
        ref_language: str = "",
        cand_language: str = "",
    ) -> None:
        self._syncing = True
        try:
            self.left.render(
                ref_text,
                matches,
                side="ref",
                title=ref_title,
                language=ref_language,
            )
            self.right.render(
                cand_text,
                matches,
                side="cand",
                title=cand_title,
                language=cand_language,
            )
        finally:
            self._syncing = False

    def clear(self) -> None:
        self._syncing = True
        try:
            self.left.render("", [], side="ref", title="Référence", language="")
            self.right.render("", [], side="cand", title="Candidat", language="")
        finally:
            self._syncing = False
