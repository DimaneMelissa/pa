"""Fenêtre principale de l'application desktop de détection de similarité."""

from __future__ import annotations

import os
import queue
import threading
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
import tkinter as tk
from typing import Any

from similarite import __version__
from similarite.languages import (
    available_languages,
    detect_language,
    is_supported_source,
    language_label,
)
from similarite.level1_text import DEFAULT_WEIGHTS as DEFAULT_WEIGHTS_L1
from similarite.level2_tokens import DEFAULT_WEIGHTS as DEFAULT_WEIGHTS_L2
from similarite.level3_structure import (
    DEFAULT_SAME_LANGUAGE_WEIGHT,
    DEFAULT_WEIGHTS as DEFAULT_WEIGHTS_L3,
)
from similarite.preprocess import read_source
from similarite.ranking import RankedResult, rank
from similarite.report import (
    WARNING,
    results_to_csv,
    results_to_html,
    results_to_json,
)

from .options_dialog import OptionsDialog
from .samples_catalog import (
    LABEL_TO_SCENARIO,
    SCENARIO_LABELS,
    default_candidates,
    default_reference,
    docs_dir,
    project_root,
    sample_labels,
    samples_dir,
)
from .source_view import SideBySideView
from .theme import COLORS, FONT_UI, card, setup_theme

LEVEL_LABELS: dict[int, str] = {
    1: "Niveau 1 · Texte",
    2: "Niveau 2 · Tokens",
    3: "Niveau 3 · Structure",
}

LEVEL_HELP: dict[int, str] = {
    1: "Comparaison des lignes, des n-grammes de mots et de la distance de Levenshtein.",
    2: "Tokens normalisés, Winnowing, Greedy String Tiling et appariement des fonctions.",
    3: "AST abstrait multi-langages : séquence, profil, fonctions et sous-arbres Merkle.",
}

SOURCE_TYPES = [
    (
        "Sources prises en charge",
        "*.py *.pyw *.pyi *.java *.c *.h *.cc *.cpp *.cxx *.hpp *.hh "
        "*.js *.mjs *.cjs *.jsx",
    ),
    ("Tous les fichiers", "*.*"),
]


def _default_settings(level: int) -> dict[str, Any]:
    if level == 1:
        return {"ngram_size": 3, "ignore_comments": False}
    if level == 2:
        return {
            "k": 5,
            "window": 4,
            "min_tile": None,
            "use_functions": True,
        }
    return {
        "k": 5,
        "window": 4,
        "min_tile": None,
        "same_language_weight": DEFAULT_SAME_LANGUAGE_WEIGHT,
        "combine_same_language": True,
    }


def _default_weights(level: int) -> dict[str, float]:
    if level == 1:
        return dict(DEFAULT_WEIGHTS_L1)
    if level == 2:
        return dict(DEFAULT_WEIGHTS_L2)
    return dict(DEFAULT_WEIGHTS_L3)


def _score_color(percent: float) -> str:
    if percent >= 70:
        return COLORS["green"]
    if percent >= 40:
        return COLORS["orange"]
    return COLORS["red"]


def _score_bucket(percent: float) -> str:
    if percent >= 70:
        return "high"
    if percent >= 40:
        return "medium"
    return "low"


def _format_value(value: Any) -> str:
    if isinstance(value, bool):
        return "oui" if value else "non"
    if isinstance(value, float):
        return f"{value:.4f}"
    return str(value)


def _format_lines(value: Any) -> str:
    if isinstance(value, (list, tuple)) and len(value) == 2:
        return f"{value[0]}–{value[1]}"
    return "—"


def _function_pairs(details: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    for key in ("functions", "function_details"):
        block = details.get(key)
        if isinstance(block, dict):
            pairs = block.get("pairs")
            if isinstance(pairs, list):
                return block, pairs
    return {}, []


class SimilarityApp(tk.Tk):
    """Application Tkinter complète."""

    def __init__(self) -> None:
        super().__init__()
        setup_theme(self)
        self.title("Détecteur de similarité de codes sources")
        self.minsize(1080, 720)
        self._center_window(1320, 840)
        try:
            icon_path = project_root() / "assets" / "icon.png"
            if icon_path.is_file():
                self._window_icon = tk.PhotoImage(file=str(icon_path))
                self.iconphoto(True, self._window_icon)
        except Exception:
            pass

        self.level_var = tk.IntVar(value=2)
        self.mode_var = tk.StringVar(value="sample")
        self.scenario_label_var = tk.StringVar(value=SCENARIO_LABELS[0])
        self.sample_ref_var = tk.StringVar()
        self.file_ref_var = tk.StringVar()
        self.status_var = tk.StringVar(value="Prêt.")
        self.summary_var = tk.StringVar(value="Aucune analyse lancée.")

        self.level_settings: dict[int, dict[str, Any]] = {
            level: _default_settings(level) for level in (1, 2, 3)
        }
        self.custom_weights: dict[int, dict[str, float] | None] = {
            1: None,
            2: None,
            3: None,
        }
        self._sample_maps: dict[str, dict[str, Path]] = {}
        self.results: list[RankedResult] = []
        self.last_state: dict[str, Any] | None = None
        self._result_by_iid: dict[str, RankedResult] = {}
        self._file_candidates: list[Path] = []
        self.busy = False
        self._queue: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._poll_job: str | None = None

        self._build_menu()
        self._build_layout()
        self._refresh_scenarios()
        self._update_options_summary()
        self._clear_detail()
        self._on_mode_change()

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.bind("<Control-Return>", lambda _event: self._start_compare())
        self.bind("<F5>", lambda _event: self._start_compare())
        self._poll_events()

    # ------------------------------------------------------------------
    # Fenêtre
    # ------------------------------------------------------------------
    def _center_window(self, width: int, height: int) -> None:
        self.update_idletasks()
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        width = min(width, screen_w - 60)
        height = min(height, screen_h - 80)
        x = max(0, (screen_w - width) // 2)
        y = max(0, (screen_h - height) // 2 - 20)
        self.geometry(f"{width}x{height}+{x}+{y}")

    def _build_menu(self) -> None:
        menubar = tk.Menu(self)

        file_menu = tk.Menu(menubar, tearoff=False)
        file_menu.add_command(
            label="Exporter les résultats en JSON…",
            command=lambda: self.export_results("json"),
        )
        file_menu.add_command(
            label="Exporter les résultats en CSV…",
            command=lambda: self.export_results("csv"),
        )
        file_menu.add_command(
            label="Exporter le rapport HTML…",
            command=lambda: self.export_results("html"),
        )
        file_menu.add_separator()
        file_menu.add_command(label="Quitter", command=self._on_close)
        menubar.add_cascade(label="Fichier", menu=file_menu)

        help_menu = tk.Menu(menubar, tearoff=False)
        help_menu.add_command(
            label="Guide d'utilisation",
            command=lambda: self._open_document("LISEZMOI.md", "Guide d'utilisation"),
        )
        help_menu.add_command(
            label="Méthodologie et formules",
            command=lambda: self._open_document(
                "documentation/methodologie.md", "Méthodologie et formules"
            ),
        )
        help_menu.add_command(
            label="Ouvrir le dossier des échantillons",
            command=self._open_samples_folder,
        )
        help_menu.add_separator()
        help_menu.add_command(label="À propos", command=self._show_about)
        menubar.add_cascade(label="Aide", menu=help_menu)

        self.configure(menu=menubar)

    def _build_layout(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        self._build_header()
        self._build_warning()
        self._build_content()
        self._build_status_bar()

    def _build_header(self) -> None:
        header = ttk.Frame(self, style="Header.TFrame", padding=(24, 16))
        header.grid(row=0, column=0, sticky="ew")

        left = ttk.Frame(header, style="Header.TFrame")
        left.pack(side="left", fill="x", expand=True)
        ttk.Label(
            left,
            text="Détecteur de similarité de codes sources",
            style="HeaderTitle.TLabel",
        ).pack(anchor="w")
        ttk.Label(
            left,
            text=(
                "Niveaux 1 (texte), 2 (tokens normalisés) et 3 (structure "
                "multi-langages) · Python, Java, C, C++ et JavaScript"
            ),
            style="HeaderSub.TLabel",
        ).pack(anchor="w", pady=(4, 0))
        ttk.Label(
            header,
            text=f"version {__version__}",
            style="HeaderVersion.TLabel",
        ).pack(side="right", anchor="ne")

    def _build_warning(self) -> None:
        wrapper = tk.Frame(
            self,
            bg=COLORS["warning_bg"],
            highlightbackground=COLORS["warning_border"],
            highlightthickness=1,
        )
        wrapper.grid(row=1, column=0, sticky="ew", padx=16, pady=(12, 0))
        label = tk.Label(
            wrapper,
            text=f"⚠  {WARNING}",
            bg=COLORS["warning_bg"],
            fg=COLORS["warning_text"],
            font=(FONT_UI, 9),
            anchor="w",
            justify="left",
            padx=12,
            pady=8,
        )
        label.pack(fill="x")
        wrapper.bind(
            "<Configure>",
            lambda event: label.configure(wraplength=max(400, event.width - 40)),
        )

    def _build_status_bar(self) -> None:
        bar = tk.Frame(self, bg="#dfe6f0", height=34)
        bar.grid(row=3, column=0, sticky="ew")
        bar.grid_propagate(False)
        tk.Label(
            bar,
            textvariable=self.status_var,
            bg="#dfe6f0",
            fg=COLORS["muted"],
            font=(FONT_UI, 9),
            anchor="w",
            padx=16,
        ).pack(side="left", fill="x", expand=True)
        self.progress = ttk.Progressbar(
            bar, mode="indeterminate", length=220, style="Horizontal.TProgressbar"
        )
        self.progress.pack(side="right", padx=16, pady=7)

    def _build_content(self) -> None:
        content = ttk.Frame(self, padding=(16, 12, 16, 8))
        content.grid(row=2, column=0, sticky="nsew")
        content.grid_columnconfigure(0, weight=1)
        content.grid_rowconfigure(1, weight=1)

        self._build_source_card(content)
        self._build_results_panel(content)

    # ------------------------------------------------------------------
    # Carte des sources
    # ------------------------------------------------------------------
    def _build_source_card(self, parent: ttk.Frame) -> None:
        outer = card(parent)
        outer.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        inner = ttk.Frame(outer, style="Card.TFrame", padding=14)
        inner.pack(fill="both", expand=True)
        inner.columnconfigure(0, weight=1)

        toolbar = ttk.Frame(inner, style="Card.TFrame")
        toolbar.grid(row=0, column=0, sticky="ew")

        ttk.Label(
            toolbar, text="Sources", style="CardSection.TLabel"
        ).pack(side="left", padx=(0, 14))

        for text, value in (
            ("Échantillons", "sample"),
            ("Fichiers", "files"),
        ):
            ttk.Radiobutton(
                toolbar,
                text=text,
                value=value,
                variable=self.mode_var,
                style="Card.TRadiobutton",
                command=self._on_mode_change,
            ).pack(side="left", padx=(0, 8))

        tk.Frame(toolbar, width=1, bg=COLORS["border"], height=24).pack(
            side="left", padx=10, fill="y"
        )

        ttk.Label(toolbar, text="Niveau", style="CardMuted.TLabel").pack(
            side="left", padx=(0, 8)
        )
        for level in (1, 2, 3):
            ttk.Radiobutton(
                toolbar,
                text=LEVEL_LABELS[level],
                value=level,
                variable=self.level_var,
                style="Card.TRadiobutton",
                command=self._on_level_change,
            ).pack(side="left", padx=(0, 10))

        self.compare_button = ttk.Button(
            toolbar,
            text="Comparer",
            style="Primary.TButton",
            command=self._start_compare,
        )
        self.compare_button.pack(side="right")
        ttk.Button(
            toolbar,
            text="Options avancées…",
            style="Secondary.TButton",
            command=self._open_options,
        ).pack(side="right", padx=(0, 10))

        self.input_host = ttk.Frame(inner, style="Card.TFrame")
        self.input_host.grid(row=1, column=0, sticky="ew", pady=(12, 0))
        self.input_host.columnconfigure(0, weight=1)

        self.sample_frame = ttk.Frame(self.input_host, style="Card.TFrame")
        self.file_frame = ttk.Frame(self.input_host, style="Card.TFrame")
        for frame in (self.sample_frame, self.file_frame):
            frame.grid(row=0, column=0, sticky="ew")
        self._build_sample_frame()
        self._build_file_frame()

        self.options_summary_var = tk.StringVar(value="")
        ttk.Label(
            inner,
            textvariable=self.options_summary_var,
            style="CardMuted.TLabel",
            wraplength=1200,
            justify="left",
        ).grid(row=2, column=0, sticky="w", pady=(10, 0))

    def _build_sample_frame(self) -> None:
        frame = self.sample_frame
        frame.columnconfigure(0, weight=0)
        frame.columnconfigure(1, weight=1)

        left = ttk.Frame(frame, style="Card.TFrame")
        left.grid(row=0, column=0, sticky="nw", padx=(0, 24))

        ttk.Label(left, text="Scénario", style="CardMuted.TLabel").grid(
            row=0, column=0, sticky="w"
        )
        self.scenario_box = ttk.Combobox(
            left,
            textvariable=self.scenario_label_var,
            values=SCENARIO_LABELS,
            state="readonly",
            width=34,
        )
        self.scenario_box.grid(row=1, column=0, sticky="w", pady=(2, 10))
        self.scenario_box.bind(
            "<<ComboboxSelected>>", lambda _event: self._on_scenario_change()
        )

        ttk.Label(left, text="Fichier de référence", style="CardMuted.TLabel").grid(
            row=2, column=0, sticky="w"
        )
        ref_row = ttk.Frame(left, style="Card.TFrame")
        ref_row.grid(row=3, column=0, sticky="w", pady=(2, 0))
        self.sample_ref_box = ttk.Combobox(
            ref_row,
            textvariable=self.sample_ref_var,
            state="readonly",
            width=30,
        )
        self.sample_ref_box.pack(side="left")
        self.sample_ref_box.bind(
            "<<ComboboxSelected>>", lambda _event: self._on_sample_ref_change()
        )
        ttk.Button(
            ref_row,
            text="Aperçu",
            style="Secondary.TButton",
            command=self._preview_sample_reference,
        ).pack(side="left", padx=(6, 0))

        right = ttk.Frame(frame, style="Card.TFrame")
        right.grid(row=0, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)

        head = ttk.Frame(right, style="Card.TFrame")
        head.grid(row=0, column=0, sticky="ew")
        ttk.Label(
            head, text="Fichiers candidats (sélection multiple)", style="CardMuted.TLabel"
        ).pack(side="left")
        ttk.Button(
            head,
            text="Tout sélectionner",
            style="Secondary.TButton",
            command=lambda: self.sample_candidates.selection_set(0, "end"),
        ).pack(side="right", padx=(6, 0))
        ttk.Button(
            head,
            text="Tout désélectionner",
            style="Secondary.TButton",
            command=lambda: self.sample_candidates.selection_clear(0, "end"),
        ).pack(side="right")

        list_frame = ttk.Frame(right, style="Card.TFrame")
        list_frame.grid(row=1, column=0, sticky="nsew", pady=(4, 0))
        list_frame.columnconfigure(0, weight=1)
        self.sample_candidates = tk.Listbox(
            list_frame,
            selectmode="extended",
            exportselection=False,
            height=7,
            activestyle="none",
            bg=COLORS["surface"],
            fg=COLORS["text"],
            selectbackground=COLORS["accent_soft"],
            selectforeground=COLORS["navy"],
            font=(FONT_UI, 9),
            relief="flat",
            highlightthickness=1,
            highlightbackground=COLORS["border"],
            highlightcolor=COLORS["accent"],
        )
        sample_scroll = ttk.Scrollbar(
            list_frame, orient="vertical", command=self.sample_candidates.yview
        )
        self.sample_candidates.configure(yscrollcommand=sample_scroll.set)
        self.sample_candidates.grid(row=0, column=0, sticky="nsew")
        sample_scroll.grid(row=0, column=1, sticky="ns")

    def _build_file_frame(self) -> None:
        frame = self.file_frame
        frame.columnconfigure(0, weight=1)

        ttk.Label(frame, text="Fichier de référence", style="CardMuted.TLabel").grid(
            row=0, column=0, sticky="w"
        )
        ref_row = ttk.Frame(frame, style="Card.TFrame")
        ref_row.grid(row=1, column=0, sticky="ew", pady=(2, 10))
        ref_row.columnconfigure(0, weight=1)
        ttk.Entry(ref_row, textvariable=self.file_ref_var).grid(
            row=0, column=0, sticky="ew"
        )
        ttk.Button(
            ref_row,
            text="Parcourir…",
            style="Secondary.TButton",
            command=self._browse_reference,
        ).grid(row=0, column=1, padx=(8, 0))
        ttk.Button(
            ref_row,
            text="Aperçu",
            style="Secondary.TButton",
            command=self._preview_file_reference,
        ).grid(row=0, column=2, padx=(6, 0))

        head = ttk.Frame(frame, style="Card.TFrame")
        head.grid(row=2, column=0, sticky="ew")
        ttk.Label(
            head, text="Fichiers candidats", style="CardMuted.TLabel"
        ).pack(side="left")
        for text, command in (
            ("Tout sélectionner", lambda: self.file_candidates.selection_set(0, "end")),
            ("Vider", self._clear_file_candidates),
            ("Retirer", self._remove_file_candidates),
            ("Ajouter un dossier…", self._add_folder),
            ("Ajouter des fichiers…", self._add_files),
        ):
            ttk.Button(
                head, text=text, style="Secondary.TButton", command=command
            ).pack(side="right", padx=(6, 0))

        list_frame = ttk.Frame(frame, style="Card.TFrame")
        list_frame.grid(row=3, column=0, sticky="nsew", pady=(4, 0))
        list_frame.columnconfigure(0, weight=1)
        self.file_candidates = tk.Listbox(
            list_frame,
            selectmode="extended",
            exportselection=False,
            height=6,
            activestyle="none",
            bg=COLORS["surface"],
            fg=COLORS["text"],
            selectbackground=COLORS["accent_soft"],
            selectforeground=COLORS["navy"],
            font=(FONT_UI, 9),
            relief="flat",
            highlightthickness=1,
            highlightbackground=COLORS["border"],
            highlightcolor=COLORS["accent"],
        )
        file_scroll = ttk.Scrollbar(
            list_frame, orient="vertical", command=self.file_candidates.yview
        )
        self.file_candidates.configure(yscrollcommand=file_scroll.set)
        self.file_candidates.grid(row=0, column=0, sticky="nsew")
        file_scroll.grid(row=0, column=1, sticky="ns")

    # ------------------------------------------------------------------
    # Résultats et détail
    # ------------------------------------------------------------------
    def _build_results_panel(self, parent: ttk.Frame) -> None:
        paned = ttk.Panedwindow(parent, orient="horizontal")
        paned.grid(row=1, column=0, sticky="nsew")
        self._results_paned = paned

        left = ttk.Frame(paned, padding=(0, 0, 10, 0))
        right = ttk.Frame(paned, padding=(10, 0, 0, 0))
        paned.add(left, weight=3)
        paned.add(right, weight=4)
        self.after(250, self._position_sash)

        left.columnconfigure(0, weight=1)
        left.rowconfigure(2, weight=1)

        ttk.Label(left, text="Résultats", style="Section.TLabel").grid(
            row=0, column=0, sticky="w"
        )
        ttk.Label(
            left,
            textvariable=self.summary_var,
            style="Muted.TLabel",
            wraplength=520,
            justify="left",
        ).grid(row=1, column=0, sticky="w", pady=(2, 8))

        table_frame = ttk.Frame(left)
        table_frame.grid(row=2, column=0, sticky="nsew")
        table_frame.columnconfigure(0, weight=1)
        table_frame.rowconfigure(0, weight=1)

        columns = ("rang", "candidat", "langage", "score", "fragments")
        self.result_tree = ttk.Treeview(
            table_frame, columns=columns, show="headings", selectmode="browse"
        )
        headings = {
            "rang": "Rang",
            "candidat": "Candidat",
            "langage": "Langage",
            "score": "Score",
            "fragments": "Fragments",
        }
        widths = {
            "rang": 44,
            "candidat": 178,
            "langage": 78,
            "score": 82,
            "fragments": 70,
        }
        for column in columns:
            self.result_tree.heading(column, text=headings[column])
            self.result_tree.column(
                column,
                width=widths[column],
                minwidth=40,
                anchor="center" if column != "candidat" else "w",
                stretch=column == "candidat",
            )
        self.result_tree.tag_configure("high", background="#e8f7ed")
        self.result_tree.tag_configure("medium", background="#fff4e5")
        self.result_tree.tag_configure("low", background="#fdecec")

        tree_scroll = ttk.Scrollbar(
            table_frame, orient="vertical", command=self.result_tree.yview
        )
        self.result_tree.configure(yscrollcommand=tree_scroll.set)
        self.result_tree.grid(row=0, column=0, sticky="nsew")
        tree_scroll.grid(row=0, column=1, sticky="ns")
        self.result_tree.bind("<<TreeviewSelect>>", self._on_select_result)
        self.result_tree.bind("<Double-1>", self._on_select_result)

        export_bar = ttk.Frame(left)
        export_bar.grid(row=3, column=0, sticky="ew", pady=(8, 0))
        ttk.Label(export_bar, text="Exporter :", style="Muted.TLabel").pack(
            side="left", padx=(0, 8)
        )
        for fmt, text in (("json", "JSON"), ("csv", "CSV"), ("html", "Rapport HTML")):
            ttk.Button(
                export_bar,
                text=text,
                style="Secondary.TButton",
                command=lambda value=fmt: self.export_results(value),
            ).pack(side="left", padx=(0, 6))

        notebook = ttk.Notebook(right)
        notebook.pack(fill="both", expand=True)
        self._build_summary_tab(notebook)
        self._build_functions_tab(notebook)
        self._build_fragments_tab(notebook)
        self._build_side_tab(notebook)

    def _position_sash(self) -> None:
        try:
            width = self._results_paned.winfo_width()
            if width > 300:
                self._results_paned.sashpos(0, max(430, int(width * 0.42)))
        except tk.TclError:
            pass

    def _build_summary_tab(self, notebook: ttk.Notebook) -> None:
        tab = ttk.Frame(notebook, padding=14)
        notebook.add(tab, text="Synthèse")
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(4, weight=1)

        self.detail_name_var = tk.StringVar(value="Aucun candidat sélectionné")
        self.detail_path_var = tk.StringVar(value="")
        self.detail_lang_var = tk.StringVar(value="")
        self.detail_info_var = tk.StringVar(value="")

        ttk.Label(
            tab, textvariable=self.detail_name_var, style="Section.TLabel"
        ).grid(row=0, column=0, sticky="w")
        ttk.Label(
            tab,
            textvariable=self.detail_path_var,
            style="Muted.TLabel",
            wraplength=650,
            justify="left",
        ).grid(row=1, column=0, sticky="w", pady=(2, 10))

        score_row = ttk.Frame(tab)
        score_row.grid(row=2, column=0, sticky="ew", pady=(0, 8))
        self.detail_score_label = tk.Label(
            score_row,
            text="—",
            font=(FONT_UI, 30, "bold"),
            bg=COLORS["bg"],
            fg=COLORS["muted"],
        )
        self.detail_score_label.pack(side="left")
        info_frame = ttk.Frame(score_row)
        info_frame.pack(side="left", padx=(18, 0), fill="x", expand=True)
        ttk.Label(
            info_frame,
            textvariable=self.detail_lang_var,
            style="Muted.TLabel",
        ).pack(anchor="w")
        ttk.Label(
            info_frame,
            textvariable=self.detail_info_var,
            style="Muted.TLabel",
            wraplength=470,
            justify="left",
        ).pack(anchor="w", pady=(2, 0))

        metrics_frame = ttk.Frame(tab)
        metrics_frame.grid(row=4, column=0, sticky="nsew", pady=(6, 0))
        metrics_frame.columnconfigure(0, weight=1)
        metrics_frame.rowconfigure(1, weight=1)
        ttk.Label(metrics_frame, text="Décomposition du score", style="Section.TLabel").grid(
            row=0, column=0, sticky="w", pady=(0, 6)
        )
        self.metrics_tree = ttk.Treeview(
            metrics_frame,
            columns=("metrique", "valeur"),
            show="headings",
            selectmode="none",
        )
        self.metrics_tree.heading("metrique", text="Métrique")
        self.metrics_tree.heading("valeur", text="Valeur")
        self.metrics_tree.column("metrique", width=260, anchor="w", stretch=True)
        self.metrics_tree.column("valeur", width=110, anchor="center", stretch=False)
        metrics_scroll = ttk.Scrollbar(
            metrics_frame, orient="vertical", command=self.metrics_tree.yview
        )
        self.metrics_tree.configure(yscrollcommand=metrics_scroll.set)
        self.metrics_tree.grid(row=1, column=0, sticky="nsew")
        metrics_scroll.grid(row=1, column=1, sticky="ns")

    def _build_functions_tab(self, notebook: ttk.Notebook) -> None:
        tab = ttk.Frame(notebook, padding=14)
        notebook.add(tab, text="Fonctions")
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(1, weight=1)

        self.functions_info_var = tk.StringVar(value="")
        ttk.Label(
            tab,
            textvariable=self.functions_info_var,
            style="Muted.TLabel",
            wraplength=680,
            justify="left",
        ).grid(row=0, column=0, sticky="w", pady=(0, 8))

        columns = ("ref", "cand", "similarite", "ref_lines", "cand_lines")
        self.functions_tree = ttk.Treeview(
            tab, columns=columns, show="headings", selectmode="browse"
        )
        for column, title, width in (
            ("ref", "Fonction référence", 150),
            ("cand", "Fonction candidat", 150),
            ("similarite", "Similarité", 90),
            ("ref_lines", "Lignes réf.", 90),
            ("cand_lines", "Lignes cand.", 90),
        ):
            self.functions_tree.heading(column, text=title)
            self.functions_tree.column(
                column,
                width=width,
                anchor="w" if column in ("ref", "cand") else "center",
                stretch=column in ("ref", "cand"),
            )
        functions_scroll = ttk.Scrollbar(
            tab, orient="vertical", command=self.functions_tree.yview
        )
        self.functions_tree.configure(yscrollcommand=functions_scroll.set)
        self.functions_tree.grid(row=1, column=0, sticky="nsew")
        functions_scroll.grid(row=1, column=1, sticky="ns")

        self.functions_empty = ttk.Label(
            tab,
            text="Aucune fonction appariée.",
            style="Muted.TLabel",
        )
        self.functions_empty.grid(row=1, column=0, sticky="nw")

    def _build_fragments_tab(self, notebook: ttk.Notebook) -> None:
        tab = ttk.Frame(notebook, padding=14)
        notebook.add(tab, text="Fragments")
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(1, weight=1)

        self.fragments_info_var = tk.StringVar(value="")
        ttk.Label(
            tab,
            textvariable=self.fragments_info_var,
            style="Muted.TLabel",
            wraplength=680,
            justify="left",
        ).grid(row=0, column=0, sticky="w", pady=(0, 8))

        columns = (
            "ref_start",
            "ref_end",
            "cand_start",
            "cand_end",
            "similarite",
            "tokens",
            "label",
        )
        self.fragments_tree = ttk.Treeview(
            tab, columns=columns, show="headings", selectmode="browse"
        )
        for column, title, width in (
            ("ref_start", "Réf. début", 75),
            ("ref_end", "Réf. fin", 65),
            ("cand_start", "Cand. début", 80),
            ("cand_end", "Cand. fin", 70),
            ("similarite", "Similarité", 80),
            ("tokens", "Tokens", 65),
            ("label", "Libellé", 120),
        ):
            self.fragments_tree.heading(column, text=title)
            self.fragments_tree.column(
                column,
                width=width,
                anchor="w" if column == "label" else "center",
                stretch=column == "label",
            )
        fragments_scroll = ttk.Scrollbar(
            tab, orient="vertical", command=self.fragments_tree.yview
        )
        self.fragments_tree.configure(yscrollcommand=fragments_scroll.set)
        self.fragments_tree.grid(row=1, column=0, sticky="nsew")
        fragments_scroll.grid(row=1, column=1, sticky="ns")

    def _build_side_tab(self, notebook: ttk.Notebook) -> None:
        tab = ttk.Frame(notebook, padding=8)
        notebook.add(tab, text="Côte à côte")
        self.side_view = SideBySideView(tab)
        self.side_view.pack(fill="both", expand=True)

    # ------------------------------------------------------------------
    # Échantillons et fichiers
    # ------------------------------------------------------------------
    def _scenario(self) -> str:
        return LABEL_TO_SCENARIO.get(self.scenario_label_var.get(), "identical")

    def _refresh_scenarios(self) -> None:
        self._on_scenario_change()

    def _on_scenario_change(self) -> None:
        scenario = self._scenario()
        mapping = sample_labels(scenario)
        self._sample_maps[scenario] = mapping
        labels = list(mapping)
        self.sample_ref_box.configure(values=labels)
        reference = default_reference(scenario, labels)
        self.sample_ref_var.set(reference)
        self._fill_sample_candidates(scenario, labels, reference)

    def _fill_sample_candidates(
        self, scenario: str, labels: list[str], reference: str
    ) -> None:
        self.sample_candidates.delete(0, "end")
        for label in labels:
            self.sample_candidates.insert("end", label)
        selected = set(default_candidates(scenario, labels, reference))
        for index, label in enumerate(labels):
            if label in selected:
                self.sample_candidates.selection_set(index)

    def _on_sample_ref_change(self) -> None:
        scenario = self._scenario()
        mapping = self._sample_maps.get(scenario, {})
        labels = list(mapping)
        self._fill_sample_candidates(
            scenario, labels, self.sample_ref_var.get()
        )

    def _preview_sample_reference(self) -> None:
        scenario = self._scenario()
        mapping = self._sample_maps.get(scenario, {})
        path = mapping.get(self.sample_ref_var.get())
        if path is None:
            messagebox.showwarning("Aperçu", "Sélectionnez une référence.")
            return
        try:
            text = read_source(path)
        except Exception as exc:
            messagebox.showerror("Lecture impossible", str(exc))
            return
        self._show_text_window(
            f"Aperçu — {self.sample_ref_var.get()}", text, mono=True
        )

    def _browse_reference(self) -> None:
        path = filedialog.askopenfilename(
            parent=self,
            title="Choisir le fichier de référence",
            filetypes=SOURCE_TYPES,
        )
        if path:
            self.file_ref_var.set(path)

    def _preview_file_reference(self) -> None:
        raw = self.file_ref_var.get().strip()
        if not raw:
            messagebox.showwarning("Aperçu", "Sélectionnez une référence.")
            return
        try:
            text = read_source(raw)
        except Exception as exc:
            messagebox.showerror("Lecture impossible", str(exc))
            return
        self._show_text_window(f"Aperçu — {Path(raw).name}", text, mono=True)

    def _add_files(self) -> None:
        paths = filedialog.askopenfilenames(
            parent=self,
            title="Ajouter des fichiers candidats",
            filetypes=SOURCE_TYPES,
        )
        if not paths:
            return
        known = {path.resolve() for path in self._file_candidates}
        for raw in paths:
            path = Path(raw)
            if path.resolve() in known:
                continue
            self._file_candidates.append(path)
            known.add(path.resolve())
        self._refresh_file_candidates(select_all=True)

    def _add_folder(self) -> None:
        folder = filedialog.askdirectory(
            parent=self, title="Ajouter un dossier de candidats"
        )
        if not folder:
            return
        known = {path.resolve() for path in self._file_candidates}
        for path in sorted(Path(folder).rglob("*")):
            if path.is_file() and is_supported_source(path):
                resolved = path.resolve()
                if resolved not in known:
                    self._file_candidates.append(path)
                    known.add(resolved)
        self._refresh_file_candidates(select_all=True)

    def _remove_file_candidates(self) -> None:
        indices = sorted(self.file_candidates.curselection(), reverse=True)
        for index in indices:
            del self._file_candidates[index]
        self._refresh_file_candidates(select_all=True)

    def _clear_file_candidates(self) -> None:
        self._file_candidates.clear()
        self._refresh_file_candidates()

    def _refresh_file_candidates(self, *, select_all: bool = False) -> None:
        self.file_candidates.delete(0, "end")
        for path in self._file_candidates:
            self.file_candidates.insert("end", str(path))
        if select_all and self._file_candidates:
            self.file_candidates.selection_set(0, "end")

    def _on_mode_change(self) -> None:
        if self.mode_var.get() == "sample":
            self.file_frame.grid_remove()
            self.sample_frame.grid()
            self.status_var.set("Mode échantillons : choisissez un scénario et une référence.")
        else:
            self.sample_frame.grid_remove()
            self.file_frame.grid()
            self.status_var.set("Mode fichiers : choisissez une référence et des candidats.")

    def _on_level_change(self) -> None:
        self._update_options_summary()
        level = self.level_var.get()
        self.status_var.set(f"{LEVEL_LABELS[level]} — {LEVEL_HELP[level]}")

    # ------------------------------------------------------------------
    # Options
    # ------------------------------------------------------------------
    def _update_options_summary(self) -> None:
        level = self.level_var.get()
        settings = self.level_settings[level]
        if level == 1:
            parts = [
                f"n-grammes = {settings['ngram_size']}",
                "commentaires "
                + ("ignorés" if settings.get("ignore_comments") else "conservés"),
            ]
        elif level == 2:
            parts = [
                f"k = {settings['k']}",
                f"fenêtre = {settings['window']}",
                f"tuiles = {settings['min_tile'] or 'auto'}",
                "fonctions "
                + ("appariées" if settings.get("use_functions") else "ignorées"),
            ]
        else:
            parts = [
                f"k = {settings['k']}",
                f"fenêtre = {settings['window']}",
                f"tuiles = {settings['min_tile'] or 'auto'}",
                "combinaison L2 = "
                f"{float(settings.get('same_language_weight', 0.0)):.0%}",
            ]
        parts.append(
            "poids personnalisés"
            if self.custom_weights[level] is not None
            else "poids par défaut"
        )
        self.options_summary_var.set(
            f"{LEVEL_LABELS[level]} · " + " · ".join(parts) + f" — {LEVEL_HELP[level]}"
        )

    def _open_options(self) -> None:
        if self.busy:
            return
        level = self.level_var.get()
        OptionsDialog(
            self,
            level,
            dict(self.level_settings[level]),
            dict(self.custom_weights[level])
            if self.custom_weights[level] is not None
            else None,
            _default_weights(level),
            self._apply_options,
        )

    def _apply_options(
        self,
        level: int,
        settings: dict[str, Any],
        weights: dict[str, float] | None,
    ) -> None:
        self.level_settings[level] = dict(settings)
        self.custom_weights[level] = dict(weights) if weights is not None else None
        self._update_options_summary()
        self.status_var.set("Options mises à jour.")

    def _effective_options(self, level: int) -> dict[str, Any]:
        options = dict(self.level_settings[level])
        weights = self.custom_weights[level]
        if weights is not None:
            options["weights"] = dict(weights)
        return options

    # ------------------------------------------------------------------
    # Comparaison
    # ------------------------------------------------------------------
    def _collect_inputs(
        self,
    ) -> tuple[Path, list[Path], str] | None:
        if self.mode_var.get() == "sample":
            scenario = self._scenario()
            mapping = self._sample_maps.get(scenario, {})
            reference_label = self.sample_ref_var.get()
            reference_path = mapping.get(reference_label)
            if reference_path is None:
                messagebox.showwarning(
                    "Référence manquante", "Sélectionnez un fichier de référence."
                )
                return None
            labels = list(mapping)
            selected = [
                labels[index]
                for index in self.sample_candidates.curselection()
                if 0 <= index < len(labels)
            ]
            if not selected:
                messagebox.showwarning(
                    "Candidats manquants",
                    "Sélectionnez au moins un fichier candidat.",
                )
                return None
            candidates = [mapping[label] for label in selected if label in mapping]
            display_reference = f"{scenario}/{reference_label}"
            return reference_path, candidates, display_reference

        raw_reference = self.file_ref_var.get().strip()
        if not raw_reference:
            messagebox.showwarning(
                "Référence manquante", "Choisissez un fichier de référence."
            )
            return None
        reference_path = Path(raw_reference)
        if not reference_path.is_file():
            messagebox.showerror(
                "Référence introuvable", f"Le fichier n'existe pas :\n{reference_path}"
            )
            return None
        if not self._file_candidates:
            messagebox.showwarning(
                "Candidats manquants", "Ajoutez au moins un fichier candidat."
            )
            return None
        return reference_path, list(self._file_candidates), str(reference_path)

    def _start_compare(self) -> None:
        if self.busy:
            return
        payload = self._collect_inputs()
        if payload is None:
            return
        reference_path, candidate_paths, display_reference = payload
        level = self.level_var.get()
        options = self._effective_options(level)

        self._set_busy(True, f"Analyse au {LEVEL_LABELS[level].lower()} en cours…")
        thread = threading.Thread(
            target=self._worker,
            args=(
                reference_path,
                candidate_paths,
                level,
                options,
                display_reference,
            ),
            daemon=True,
        )
        thread.start()

    def _worker(
        self,
        reference_path: Path,
        candidate_paths: list[Path],
        level: int,
        options: dict[str, Any],
        display_reference: str,
    ) -> None:
        """Exécute l'analyse hors du fil Tkinter.

        Aucun appel Tk n'est effectué ici : le résultat est déposé dans une
        file et récupéré par ``_poll_events`` sur le fil principal.
        """
        try:
            results = rank(
                reference_path,
                candidate_paths,
                level=level,
                **options,
            )
            ref_text = read_source(reference_path)
            sources: dict[str, str] = {}
            for item in results:
                if item.error:
                    continue
                try:
                    sources[item.path] = read_source(item.path)
                except Exception:
                    continue
            self._queue.put(
                (
                    "done",
                    (
                        results,
                        ref_text,
                        sources,
                        display_reference,
                        level,
                        options,
                        str(reference_path),
                    ),
                )
            )
        except Exception as exc:  # garde-fou : l'interface reste utilisable
            self._queue.put(("error", exc))

    def _poll_events(self) -> None:
        """Récupère sur le fil principal les résultats du fil d'analyse."""
        while True:
            try:
                kind, payload = self._queue.get_nowait()
            except queue.Empty:
                break
            if kind == "done":
                self._finish_comparison(*payload)
            elif kind == "error":
                self._fail_comparison(payload)
        try:
            self._poll_job = self.after(120, self._poll_events)
        except tk.TclError:
            self._poll_job = None

    def _set_busy(self, busy: bool, message: str = "") -> None:
        self.busy = busy
        if busy:
            self.compare_button.configure(state="disabled")
            self.progress.configure(mode="indeterminate")
            self.progress.start(12)
            self.status_var.set(message)
        else:
            self.progress.stop()
            self.progress.configure(mode="determinate", value=0)
            self.compare_button.configure(state="normal")

    def _finish_comparison(
        self,
        results: list[RankedResult],
        ref_text: str,
        sources: dict[str, str],
        display_reference: str,
        level: int,
        options: dict[str, Any],
        reference_path: str,
    ) -> None:
        self._set_busy(False)
        self.results = results
        self.last_state = {
            "results": results,
            "reference": display_reference,
            "ref_text": ref_text,
            "sources": sources,
            "level": level,
            "options": options,
            "reference_path": reference_path,
        }
        self._populate_results(results, display_reference, level, ref_text)

    def _fail_comparison(self, exc: Exception) -> None:
        self._set_busy(False)
        self.status_var.set("L'analyse a échoué.")
        messagebox.showerror(
            "Erreur d'analyse",
            f"L'analyse n'a pas pu aboutir :\n\n{type(exc).__name__}: {exc}",
        )

    def _populate_results(
        self,
        results: list[RankedResult],
        reference: str,
        level: int,
        ref_text: str,
    ) -> None:
        for iid in self.result_tree.get_children():
            self.result_tree.delete(iid)
        self._result_by_iid.clear()

        for item in results:
            iid = self.result_tree.insert(
                "",
                "end",
                values=(
                    item.rank,
                    item.name,
                    language_label(item.language),
                    f"{item.percent:.2f} %",
                    len(item.matches),
                ),
                tags=(_score_bucket(item.percent),),
            )
            self._result_by_iid[iid] = item

        if results:
            best = results[0]
            ref_language = language_label(
                detect_language(reference, ref_text)
            )
            self.summary_var.set(
                f"Référence : {reference} · Langage : {ref_language} · "
                f"{len(results)} candidat(s) · meilleur score : "
                f"{best.percent:.2f} % ({best.name})"
            )
            self.status_var.set(
                f"Analyse terminée — {len(results)} candidat(s) comparé(s) au niveau {level}."
            )
            first = self.result_tree.get_children()[0]
            self.result_tree.selection_set(first)
            self.result_tree.focus(first)
            self._display_result(results[0])
        else:
            self.summary_var.set(
                "Aucun candidat comparé (la référence est peut-être le seul fichier)."
            )
            self.status_var.set("Aucun résultat.")
            self._clear_detail()

    def _on_select_result(self, _event: tk.Event | None = None) -> None:
        selection = self.result_tree.selection()
        if not selection:
            return
        item = self._result_by_iid.get(selection[0])
        if item is not None:
            self._display_result(item)

    def _clear_detail(self) -> None:
        self.detail_name_var.set("Aucun candidat sélectionné")
        self.detail_path_var.set("")
        self.detail_lang_var.set("")
        self.detail_info_var.set("Lancez une comparaison pour afficher le détail.")
        self.detail_score_label.configure(text="—", fg=COLORS["muted"])
        for tree in (self.metrics_tree, self.functions_tree, self.fragments_tree):
            for iid in tree.get_children():
                tree.delete(iid)
        self.functions_info_var.set("")
        self.fragments_info_var.set("")
        self.functions_tree.grid_remove()
        self.functions_empty.configure(text="Aucune fonction appariée.")
        self.functions_empty.grid()
        self.side_view.clear()

    def _display_result(self, item: RankedResult) -> None:
        details = item.result.details
        self.detail_name_var.set(f"{item.rank}. {item.name}")
        self.detail_path_var.set(item.path)
        self.detail_lang_var.set(
            f"Langage : {language_label(item.language)} · "
            f"Niveau {item.level} · "
            f"{len(item.matches)} fragment(s)"
        )
        self.detail_score_label.configure(
            text=f"{item.percent:.2f} %", fg=_score_color(item.percent)
        )

        if item.error:
            self.detail_info_var.set(f"Erreur : {item.error}")
            for iid in self.metrics_tree.get_children():
                self.metrics_tree.delete(iid)
            self._show_functions({}, [])
            self._show_fragments([])
            self.side_view.clear()
            return

        languages = details.get("languages")
        info_parts: list[str] = []
        if isinstance(languages, dict):
            info_parts.append(
                "Référence : "
                + language_label(languages.get("ref"))
                + " · candidat : "
                + language_label(languages.get("cand"))
            )
        fallback = details.get("fallback")
        if fallback:
            info_parts.append(f"Repli : {fallback}")
        self.detail_info_var.set(" · ".join(info_parts))

        for iid in self.metrics_tree.get_children():
            self.metrics_tree.delete(iid)
        metrics = details.get("metrics")
        if isinstance(metrics, dict) and metrics:
            for key, value in metrics.items():
                if isinstance(value, (int, float, bool)):
                    self.metrics_tree.insert(
                        "", "end", values=(key, _format_value(value))
                    )
        else:
            self.metrics_tree.insert(
                "", "end", values=("—", "Aucune métrique détaillée")
            )

        block, pairs = _function_pairs(details)
        self._show_functions(block, pairs)
        self._show_fragments(item.matches)
        self._show_sources(item)

    def _show_functions(
        self, block: dict[str, Any], pairs: list[dict[str, Any]]
    ) -> None:
        for iid in self.functions_tree.get_children():
            self.functions_tree.delete(iid)
        if pairs:
            for pair in pairs:
                similarity = pair.get("similarity")
                self.functions_tree.insert(
                    "",
                    "end",
                    values=(
                        pair.get("ref", "—"),
                        pair.get("cand", "—"),
                        f"{float(similarity) * 100:.1f} %"
                        if isinstance(similarity, (int, float))
                        else "—",
                        _format_lines(pair.get("ref_lines")),
                        _format_lines(pair.get("cand_lines")),
                    ),
                )
            info = (
                f"{block.get('matched_functions', len(pairs))} fonction(s) appariée(s) "
                f"sur {block.get('ref_functions', '?')} (référence) et "
                f"{block.get('cand_functions', '?')} (candidat)"
            )
            if block.get("assignment"):
                info += f" · affectation : {block['assignment']}"
            self.functions_info_var.set(info)
            self.functions_empty.grid_remove()
            self.functions_tree.grid()
        else:
            self.functions_info_var.set("")
            self.functions_tree.grid_remove()
            self.functions_empty.configure(
                text=(
                    "Aucune fonction appariée pour ce candidat."
                    if block
                    else "L'appariement des fonctions n'est pas disponible pour ce niveau."
                )
            )
            self.functions_empty.grid()

    def _show_fragments(self, matches: list[Any]) -> None:
        for iid in self.fragments_tree.get_children():
            self.fragments_tree.delete(iid)
        for match in matches:
            self.fragments_tree.insert(
                "",
                "end",
                values=(
                    match.ref_start,
                    match.ref_end,
                    match.cand_start,
                    match.cand_end,
                    f"{float(match.similarity) * 100:.1f} %",
                    match.tokens,
                    match.label,
                ),
            )
        self.fragments_info_var.set(
            f"{len(matches)} fragment(s) apparié(s) — les mêmes couleurs sont "
            "utilisées dans l'onglet « Côte à côte »."
        )

    def _show_sources(self, item: RankedResult) -> None:
        if self.last_state is None:
            self.side_view.clear()
            return
        candidate_text = self.last_state["sources"].get(item.path)
        if candidate_text is None:
            self.side_view.clear()
            return
        languages = item.result.details.get("languages")
        ref_language = ""
        if isinstance(languages, dict):
            ref_language = language_label(languages.get("ref"))
        self.side_view.show(
            self.last_state["ref_text"],
            candidate_text,
            item.matches,
            ref_title=self.last_state["reference"],
            cand_title=item.name,
            ref_language=ref_language,
            cand_language=language_label(item.language),
        )

    # ------------------------------------------------------------------
    # Exports et aide
    # ------------------------------------------------------------------
    def export_results(self, fmt: str) -> None:
        if self.last_state is None or not self.results:
            messagebox.showinfo(
                "Aucun résultat",
                "Lancez d'abord une comparaison avant d'exporter.",
            )
            return
        state = self.last_state
        if fmt == "json":
            content = results_to_json(
                self.results,
                reference=state["reference"],
                level=state["level"],
            )
            extension, initial, filetypes = (
                ".json",
                "similarite.json",
                [("JSON", "*.json"), ("Tous les fichiers", "*.*")],
            )
        elif fmt == "csv":
            content = results_to_csv(self.results)
            extension, initial, filetypes = (
                ".csv",
                "similarite.csv",
                [("CSV", "*.csv"), ("Tous les fichiers", "*.*")],
            )
        else:
            content = results_to_html(
                self.results,
                reference=state["reference"],
                level=state["level"],
                include_snippets=True,
                sources=state["sources"],
                ref_text=state["ref_text"],
            )
            extension, initial, filetypes = (
                ".html",
                "rapport_similarite.html",
                [("Rapport HTML", "*.html"), ("Tous les fichiers", "*.*")],
            )

        destination = filedialog.asksaveasfilename(
            parent=self,
            title="Enregistrer le rapport",
            defaultextension=extension,
            initialfile=initial,
            initialdir=str(project_root() / "rapports"),
            filetypes=filetypes,
        )
        if not destination:
            return
        path = Path(destination)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        except OSError as exc:
            messagebox.showerror(
                "Écriture impossible", f"Impossible d'écrire le fichier :\n{exc}"
            )
            return
        self.status_var.set(f"Rapport écrit : {path}")
        if fmt == "html" and messagebox.askyesno(
            "Rapport HTML", "Le rapport a été généré. Voulez-vous l'ouvrir ?"
        ):
            webbrowser.open(path.resolve().as_uri())

    def _open_document(self, relative: str, title: str) -> None:
        path = project_root() / relative
        if not path.is_file():
            messagebox.showinfo(
                "Document indisponible",
                f"Le document n'a pas été trouvé :\n{path}",
            )
            return
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            messagebox.showerror("Lecture impossible", str(exc))
            return
        self._show_text_window(title, text, mono=False)

    def _open_samples_folder(self) -> None:
        folder = samples_dir()
        if not folder.is_dir():
            messagebox.showinfo(
                "Dossier introuvable", f"Le dossier n'existe pas :\n{folder}"
            )
            return
        try:
            os.startfile(str(folder))  # type: ignore[attr-defined]
        except Exception as exc:
            messagebox.showerror("Ouverture impossible", str(exc))

    def _show_text_window(self, title: str, text: str, *, mono: bool = False) -> None:
        window = tk.Toplevel(self)
        window.title(title)
        window.geometry("920x660")
        window.configure(bg=COLORS["bg"])
        window.transient(self)

        frame = ttk.Frame(window, padding=10)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)

        body = tk.Text(
            frame,
            wrap="word" if not mono else "none",
            bg=COLORS["surface"],
            fg=COLORS["text"],
            font=(FONT_MONO if mono else FONT_UI, 10),
            relief="flat",
            padx=10,
            pady=10,
        )
        scroll = ttk.Scrollbar(frame, orient="vertical", command=body.yview)
        body.configure(yscrollcommand=scroll.set)
        body.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        body.insert("1.0", text)
        body.configure(state="disabled")
        ttk.Button(
            frame,
            text="Fermer",
            style="Secondary.TButton",
            command=window.destroy,
        ).grid(row=1, column=0, columnspan=2, sticky="e", pady=(8, 0))
        window.bind("<Escape>", lambda _event: window.destroy())

    def _show_about(self) -> None:
        languages = ", ".join(
            language_label(lang) for lang in available_languages()
        ) or "aucun"
        messagebox.showinfo(
            "À propos",
            (
                "Détecteur de similarité de codes sources\n"
                f"Version {__version__}\n\n"
                "Trois niveaux d'analyse :\n"
                "  • niveau 1 — comparaison textuelle ;\n"
                "  • niveau 2 — tokens normalisés ;\n"
                "  • niveau 3 — structure multi-langages.\n\n"
                f"Grammaires tree-sitter disponibles : {languages}.\n\n"
                f"{WARNING}"
            ),
        )

    def _on_close(self) -> None:
        if self.busy and not messagebox.askyesno(
            "Quitter", "Une analyse est en cours. Voulez-vous vraiment quitter ?"
        ):
            return
        if self._poll_job is not None:
            try:
                self.after_cancel(self._poll_job)
            except tk.TclError:
                pass
            self._poll_job = None
        self.destroy()
