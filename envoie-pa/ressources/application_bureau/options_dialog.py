"""Boîte de dialogue des options avancées (paramètres et poids)."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk
from typing import Callable

from .theme import COLORS, FONT_UI


class OptionsDialog(tk.Toplevel):
    """Édition des paramètres d'un niveau et des poids des métriques."""

    def __init__(
        self,
        master: tk.Misc,
        level: int,
        settings: dict[str, object],
        custom_weights: dict[str, float] | None,
        defaults: dict[str, float],
        on_apply: Callable[[int, dict[str, object], dict[str, float] | None], None],
    ) -> None:
        super().__init__(master)
        self.level = level
        self.settings = dict(settings)
        self.custom_weights = custom_weights
        self.defaults = dict(defaults)
        self.on_apply = on_apply
        self.vars: dict[str, tk.Variable] = {}

        self.title(f"Options avancées — niveau {level}")
        self.configure(bg=COLORS["bg"])
        self.resizable(False, False)
        self.transient(master)
        self.grab_set()

        container = ttk.Frame(self, padding=16)
        container.pack(fill="both", expand=True)

        ttk.Label(
            container,
            text=f"Réglages du niveau {level}",
            style="Section.TLabel",
        ).grid(row=0, column=0, columnspan=2, sticky="w")
        ttk.Label(
            container,
            text=(
                "Les valeurs par défaut conviennent à la plupart des usages. "
                "Modifiez-les pour une analyse spécifique."
            ),
            style="Muted.TLabel",
            wraplength=520,
            justify="left",
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(2, 10))

        params = ttk.Frame(container)
        params.grid(row=2, column=0, columnspan=2, sticky="ew")
        params.columnconfigure(1, weight=1)
        row = 0

        if level == 1:
            self._spin(
                params, row, "Taille des n-grammes", "ngram_size", 1, 20, "int"
            )
            row += 1
            self._check(
                params, row, "Ignorer les commentaires", "ignore_comments"
            )
            row += 1
        else:
            self._spin(params, row, "Taille des k-grammes", "k", 1, 20, "int")
            row += 1
            self._spin(params, row, "Fenêtre de Winnowing", "window", 1, 20, "int")
            row += 1
            self._spin(
                params,
                row,
                "Longueur minimale des tuiles (0 = auto)",
                "min_tile",
                0,
                100,
                "int",
            )
            row += 1
            if level == 2:
                self._check(
                    params, row, "Apparier les fonctions", "use_functions"
                )
                row += 1
            else:
                self._check(
                    params,
                    row,
                    "Combiner avec le niveau 2 (même langage)",
                    "combine_same_language",
                )
                row += 1
                ttk.Label(
                    params,
                    text="Poids du niveau 2 dans le niveau 3",
                ).grid(row=row, column=0, sticky="w", pady=(8, 2))
                self.scale_var = tk.DoubleVar(
                    value=float(self.settings.get("same_language_weight", 0.5))
                )
                scale_row = ttk.Frame(params)
                scale_row.grid(
                    row=row, column=1, sticky="ew", padx=(12, 0), pady=(8, 2)
                )
                scale_row.columnconfigure(0, weight=1)
                ttk.Scale(
                    scale_row,
                    from_=0.0,
                    to=1.0,
                    variable=self.scale_var,
                    orient="horizontal",
                    command=lambda _value: self._update_scale_label(),
                ).grid(row=0, column=0, sticky="ew")
                self.scale_label = ttk.Label(scale_row, text="", width=7)
                self.scale_label.grid(row=0, column=1, padx=(8, 0))
                self._update_scale_label()

        ttk.Separator(container, orient="horizontal").grid(
            row=3, column=0, columnspan=2, sticky="ew", pady=14
        )

        weights_frame = ttk.LabelFrame(
            container, text=" Poids des métriques ", padding=12
        )
        weights_frame.grid(row=4, column=0, columnspan=2, sticky="ew")
        weights_frame.columnconfigure(1, weight=1)

        self.use_default = tk.BooleanVar(value=custom_weights is None)
        ttk.Checkbutton(
            weights_frame,
            text="Utiliser les poids par défaut",
            variable=self.use_default,
            command=self._toggle_weights,
        ).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 8))

        source = custom_weights or self.defaults
        self.weight_vars: dict[str, tk.StringVar] = {}
        self.weight_entries: dict[str, ttk.Entry] = {}
        for index, (key, value) in enumerate(self.defaults.items(), start=1):
            ttk.Label(weights_frame, text=key).grid(
                row=index, column=0, sticky="w", pady=3
            )
            var = tk.StringVar(value=f"{float(source.get(key, value)):g}")
            var.trace_add("write", lambda *_args: self._update_sum())
            entry = ttk.Entry(weights_frame, textvariable=var, width=10)
            entry.grid(row=index, column=1, sticky="w", padx=(12, 0), pady=3)
            self.weight_vars[key] = var
            self.weight_entries[key] = entry

        self.sum_label = ttk.Label(weights_frame, text="", style="Muted.TLabel")
        self.sum_label.grid(
            row=len(self.defaults) + 1,
            column=0,
            columnspan=3,
            sticky="w",
            pady=(6, 0),
        )
        ttk.Label(
            weights_frame,
            text=(
                "Les poids sont renormalisés automatiquement. "
                "Une métrique à 0 est désactivée."
            ),
            style="Muted.TLabel",
            wraplength=470,
            justify="left",
        ).grid(
            row=len(self.defaults) + 2,
            column=0,
            columnspan=3,
            sticky="w",
            pady=(6, 0),
        )

        buttons = ttk.Frame(container)
        buttons.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(16, 0))
        ttk.Button(
            buttons, text="Réinitialiser", style="Secondary.TButton", command=self._reset
        ).pack(side="left")
        ttk.Button(
            buttons, text="Annuler", style="Secondary.TButton", command=self.destroy
        ).pack(side="right")
        ttk.Button(
            buttons, text="Appliquer", style="Primary.TButton", command=self._apply
        ).pack(side="right", padx=(0, 8))

        self._toggle_weights()
        self.update_idletasks()
        master_x = master.winfo_rootx() if master.winfo_exists() else 100
        master_y = master.winfo_rooty() if master.winfo_exists() else 100
        self.geometry(f"+{master_x + 140}+{master_y + 90}")
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.bind("<Escape>", lambda _event: self.destroy())

    # ------------------------------------------------------------------
    # Construction des champs
    # ------------------------------------------------------------------
    def _spin(
        self,
        parent: ttk.Frame,
        row: int,
        label: str,
        key: str,
        minimum: int,
        maximum: int,
        kind: str,
    ) -> None:
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", pady=4)
        value = self.settings.get(key)
        if kind == "int":
            value = 0 if value is None else int(value)  # type: ignore[arg-type]
        var = tk.StringVar(value=str(value))
        self.vars[key] = var
        ttk.Spinbox(
            parent,
            from_=minimum,
            to=maximum,
            textvariable=var,
            width=8,
            increment=1,
        ).grid(row=row, column=1, sticky="w", padx=(12, 0), pady=4)

    def _check(self, parent: ttk.Frame, row: int, label: str, key: str) -> None:
        var = tk.BooleanVar(value=bool(self.settings.get(key, False)))
        self.vars[key] = var
        ttk.Checkbutton(parent, text=label, variable=var).grid(
            row=row, column=0, columnspan=2, sticky="w", pady=4
        )

    # ------------------------------------------------------------------
    # Poids
    # ------------------------------------------------------------------
    def _toggle_weights(self) -> None:
        disabled = bool(self.use_default.get())
        for entry in self.weight_entries.values():
            entry.configure(state="disabled" if disabled else "normal")
        self._update_sum()

    def _update_sum(self) -> None:
        try:
            total = sum(float(var.get()) for var in self.weight_vars.values())
            valid = total > 0
            self.sum_label.configure(
                text=f"Somme des poids : {total:.2f}",
                foreground=COLORS["green"] if valid else COLORS["red"],
            )
        except ValueError:
            self.sum_label.configure(
                text="Somme des poids : valeurs invalides",
                foreground=COLORS["red"],
            )

    def _update_scale_label(self) -> None:
        self.scale_label.configure(text=f"{float(self.scale_var.get()):.0%}")

    def _reset(self) -> None:
        defaults = {
            1: {"ngram_size": 3, "ignore_comments": False},
            2: {
                "k": 5,
                "window": 4,
                "min_tile": None,
                "use_functions": True,
            },
            3: {
                "k": 5,
                "window": 4,
                "min_tile": None,
                "same_language_weight": 0.5,
                "combine_same_language": True,
            },
        }[self.level]
        for key, value in defaults.items():
            if key == "same_language_weight":
                self.scale_var.set(float(value))
                self._update_scale_label()
            elif key in self.vars:
                if isinstance(self.vars[key], tk.BooleanVar):
                    self.vars[key].set(bool(value))
                else:
                    self.vars[key].set("0" if value is None else str(value))
        self.use_default.set(True)
        for key, value in self.defaults.items():
            self.weight_vars[key].set(f"{value:g}")
        self._toggle_weights()

    # ------------------------------------------------------------------
    # Validation
    # ------------------------------------------------------------------
    def _collect_settings(self) -> dict[str, object]:
        if self.level == 1:
            ngram = int(self.vars["ngram_size"].get())
            if ngram <= 0:
                raise ValueError("La taille des n-grammes doit être positive.")
            return {
                "ngram_size": ngram,
                "ignore_comments": bool(self.vars["ignore_comments"].get()),
            }

        k = int(self.vars["k"].get())
        window = int(self.vars["window"].get())
        min_tile = int(self.vars["min_tile"].get())
        if k <= 0:
            raise ValueError("La taille des k-grammes doit être positive.")
        if window <= 0:
            raise ValueError("La fenêtre de Winnowing doit être positive.")
        if min_tile < 0:
            raise ValueError("La longueur minimale des tuiles ne peut pas être négative.")
        if self.level == 2:
            return {
                "k": k,
                "window": window,
                "min_tile": min_tile or None,
                "use_functions": bool(self.vars["use_functions"].get()),
            }
        return {
            "k": k,
            "window": window,
            "min_tile": min_tile or None,
            "same_language_weight": min(1.0, max(0.0, float(self.scale_var.get()))),
            "combine_same_language": bool(
                self.vars["combine_same_language"].get()
            ),
        }

    def _collect_weights(self) -> dict[str, float] | None:
        if self.use_default.get():
            return None
        weights: dict[str, float] = {}
        for key, var in self.weight_vars.items():
            try:
                value = float(var.get())
            except ValueError as exc:
                raise ValueError(f"Le poids « {key} » n'est pas un nombre.") from exc
            if value < 0:
                raise ValueError(f"Le poids « {key} » doit être positif ou nul.")
            weights[key] = value
        if sum(weights.values()) <= 0:
            raise ValueError("La somme des poids doit être strictement positive.")
        return weights

    def _apply(self) -> None:
        try:
            settings = self._collect_settings()
            weights = self._collect_weights()
        except ValueError as exc:
            messagebox.showerror("Options invalides", str(exc), parent=self)
            return
        self.on_apply(self.level, settings, weights)
        self.destroy()
