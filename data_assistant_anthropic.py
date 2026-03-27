import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import pandas as pd
import matplotlib
matplotlib.use("TkAgg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
import json
import requests
import threading
import os
import re

# ============================================================================
# PALETTE COULEUR
# ============================================================================
BG         = "#0F1117"
SURFACE    = "#1A1D27"
SURFACE2   = "#22263A"
ACCENT     = "#6C63FF"
ACCENT2    = "#A78BFA"
GREEN      = "#22C55E"
RED        = "#EF4444"
YELLOW     = "#F59E0B"
TEXT       = "#E2E8F0"
TEXT_DIM   = "#64748B"
BORDER     = "#2D3148"

FONT_TITLE  = ("Consolas", 18, "bold")
FONT_LABEL  = ("Consolas", 10)
FONT_SMALL  = ("Consolas", 9)
FONT_MONO   = ("Consolas", 10)

# ============================================================================
# CLÉ API ANTHROPIC
# ============================================================================
ANTHROPIC_API_KEY = "VOTRE_CLE_API"

# ============================================================================
# APPEL API ANTHROPIC
# ============================================================================
def ask_claude(messages_history: list, system: str) -> str:
    """Appelle claude-sonnet via l'API Anthropic et renvoie le texte."""
    url = "https://api.anthropic.com/v1/messages"
    headers = {
        "x-api-key": ANTHROPIC_API_KEY,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    }
    body = {
        "model": "claude-sonnet-4-20250514",
        "max_tokens": 1024,
        "system": system,
        "messages": messages_history,
    }
    r = requests.post(url, headers=headers, json=body, timeout=30)
    r.raise_for_status()
    data = r.json()
    return data["content"][0]["text"]


def ask_claude_for_chart(prompt: str, columns: list, df_sample: str) -> dict:
    """Demande à Claude de choisir x, y et le type de graphique."""
    system = f"""Tu es un expert en visualisation de données.
Colonnes disponibles : {columns}
Voici un aperçu des données (5 premières lignes) :
{df_sample}

Réponds UNIQUEMENT en JSON strict, sans markdown, sans texte avant ou après.
Format :
{{"x": "colonne_x", "y": "colonne_y_ou_null", "type": "bar|line|scatter|pie", "message": "explication courte"}}
- type: bar, line, scatter ou pie uniquement
- Les colonnes DOIVENT exister dans la liste fournie
- y peut être null si non pertinent"""

    raw = ask_claude([{"role": "user", "content": prompt}], system)
    cleaned = re.sub(r"```(?:json)?|```", "", raw).strip()
    m = re.search(r'\{.*\}', cleaned, re.DOTALL)
    if m:
        cleaned = m.group()
    return json.loads(cleaned)


# ============================================================================
# WIDGETS UTILITAIRES
# ============================================================================
def dark_button(parent, text, command, color=ACCENT, fg=TEXT, width=None):
    cfg = dict(text=text, command=command, bg=color, fg=fg,
               font=FONT_LABEL, relief=tk.FLAT, cursor="hand2",
               padx=14, pady=7, activebackground=ACCENT2, activeforeground=TEXT)
    if width:
        cfg["width"] = width
    return tk.Button(parent, **cfg)


def dark_label(parent, text, font=FONT_LABEL, fg=TEXT, bg=SURFACE):
    return tk.Label(parent, text=text, font=font, fg=fg, bg=bg)


def separator(parent, bg=BORDER):
    return tk.Frame(parent, bg=bg, height=1)


# ============================================================================
# APP PRINCIPALE
# ============================================================================
class DataAnalyzerApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("DataSight — Analyse de données")
        self.root.geometry("1280x780")
        self.root.configure(bg=BG)
        self.root.resizable(True, True)

        self.df = None
        self.filename = None
        self._current_canvas = None        # FigureCanvasTkAgg actuel
        self._chart_job = None             # after() en attente pour resize
        self._chat_history = []            # historique multi-tour pour Claude

        self._configure_styles()
        self._build_ui()

    # ------------------------------------------------------------------
    # STYLES TTK
    # ------------------------------------------------------------------
    def _configure_styles(self): # Configure le thème sombre pour ttk (tabs, table, combobox…).
        style = ttk.Style()
        style.theme_use("clam")

        style.configure("TNotebook",
                        background=SURFACE, borderwidth=0, tabmargins=0)
        style.configure("TNotebook.Tab",
                        background=SURFACE2, foreground=TEXT_DIM,
                        font=FONT_SMALL, padding=[14, 6],
                        borderwidth=0)
        style.map("TNotebook.Tab",
                  background=[("selected", SURFACE)],
                  foreground=[("selected", ACCENT2)])

        style.configure("TCombobox",
                        fieldbackground=SURFACE2, background=SURFACE2,
                        foreground=TEXT, selectforeground=TEXT,
                        selectbackground=ACCENT, font=FONT_LABEL,
                        borderwidth=0)
        style.map("TCombobox", fieldbackground=[("readonly", SURFACE2)])

        style.configure("Treeview",
                        background=SURFACE, foreground=TEXT,
                        fieldbackground=SURFACE, font=FONT_SMALL,
                        rowheight=24, borderwidth=0)
        style.configure("Treeview.Heading",
                        background=SURFACE2, foreground=ACCENT2,
                        font=("Consolas", 9, "bold"), relief="flat")
        style.map("Treeview", background=[("selected", ACCENT)])

        style.configure("Vertical.TScrollbar",
                        background=SURFACE2, troughcolor=BG,
                        borderwidth=0, arrowsize=12)
        style.configure("Horizontal.TScrollbar",
                        background=SURFACE2, troughcolor=BG,
                        borderwidth=0, arrowsize=12)

    # ------------------------------------------------------------------
    # CONSTRUCTION UI
    # ------------------------------------------------------------------
    def _build_ui(self): # Construit toute l'interface (header + sidebar + centre)
        # ── Header ──────────────────────────────────────────────────────
        header = tk.Frame(self.root, bg=SURFACE, height=52)
        header.pack(fill=tk.X, side=tk.TOP)
        header.pack_propagate(False)

        tk.Label(header, text="◈ DataSight", font=("Consolas", 15, "bold"),
                 bg=SURFACE, fg=ACCENT2).pack(side=tk.LEFT, padx=20, pady=12)
        tk.Label(header, text="Analyse · Visualise · Interroge",
                 font=FONT_SMALL, bg=SURFACE, fg=TEXT_DIM).pack(side=tk.LEFT, padx=4, pady=12)

        self._status_var = tk.StringVar(value="Aucun fichier chargé")
        tk.Label(header, textvariable=self._status_var,
                 font=FONT_SMALL, bg=SURFACE, fg=TEXT_DIM).pack(side=tk.RIGHT, padx=20)

        separator(self.root, BORDER).pack(fill=tk.X)

        # ── Corps principal ──────────────────────────────────────────────
        body = tk.Frame(self.root, bg=BG)
        body.pack(fill=tk.BOTH, expand=True)

        # Sidebar gauche
        sidebar = tk.Frame(body, bg=SURFACE, width=240)
        sidebar.pack(side=tk.LEFT, fill=tk.Y)
        sidebar.pack_propagate(False)
        self._build_sidebar(sidebar)

        separator(body, BORDER).pack(side=tk.LEFT, fill=tk.Y)

        # Zone centrale (notebook)
        center = tk.Frame(body, bg=BG)
        center.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self._build_notebook(center)

    # ------------------------------------------------------------------
    # SIDEBAR
    # ------------------------------------------------------------------
    def _build_sidebar(self, parent): # Construit la barre latérale gauche (chargement, options graphique).
        pad = dict(padx=16)

        tk.Label(parent, text="FICHIER", font=("Consolas", 8, "bold"),
                 bg=SURFACE, fg=TEXT_DIM).pack(anchor=tk.W, pady=(20, 6), **pad)

        dark_button(parent, "📂  Charger un CSV / Excel / JSON",
                    self._load_file, color=ACCENT).pack(fill=tk.X, **pad)

        self._file_lbl = tk.Label(parent, text="—", font=FONT_SMALL,
                                  bg=SURFACE, fg=TEXT_DIM, wraplength=200,
                                  justify=tk.LEFT)
        self._file_lbl.pack(anchor=tk.W, pady=(6, 0), **pad)

        separator(parent).pack(fill=tk.X, pady=18)

        tk.Label(parent, text="GRAPHIQUE", font=("Consolas", 8, "bold"),
                 bg=SURFACE, fg=TEXT_DIM).pack(anchor=tk.W, pady=(0, 6), **pad)

        for lbl, attr in [("Type", "_type_cb"), ("Axe X", "_xcol_cb"), ("Axe Y", "_ycol_cb")]:
            tk.Label(parent, text=lbl, font=FONT_SMALL,
                     bg=SURFACE, fg=TEXT_DIM).pack(anchor=tk.W, **pad)
            cb = ttk.Combobox(parent, state="readonly", font=FONT_LABEL)
            cb.pack(fill=tk.X, pady=(2, 8), **pad)
            setattr(self, attr, cb)

        self._type_cb["values"] = ["Barres", "Lignes", "Nuage de points", "Camembert"]
        self._type_cb.set("Barres")

        for cb in (self._type_cb, self._xcol_cb, self._ycol_cb):
            cb.bind("<<ComboboxSelected>>", self._on_combo_change)

        self._gen_btn = dark_button(parent, "▶  Générer", self._generate_manual,
                                    color="#22263A", fg=ACCENT2)
        self._gen_btn.pack(fill=tk.X, **pad)
        self._gen_btn.config(state="disabled")

        separator(parent).pack(fill=tk.X, pady=18)

        self._export_btn = dark_button(parent, "💾  Exporter PNG",
                                       self._export_png, color="#22263A", fg=TEXT_DIM)
        self._export_btn.pack(fill=tk.X, **pad)
        self._export_btn.config(state="disabled")

    # ------------------------------------------------------------------
    # NOTEBOOK
    # ------------------------------------------------------------------
    def _build_notebook(self, parent): # Crée les trois onglets graphique, données, IA
        nb = ttk.Notebook(parent)
        nb.pack(fill=tk.BOTH, expand=True, padx=0, pady=0)

        # Tab 1 : Graphique
        self._chart_tab = tk.Frame(nb, bg=BG)
        nb.add(self._chart_tab, text="  📊  Visualisation  ")
        self._chart_placeholder()

        # Tab 2 : Données
        data_tab = tk.Frame(nb, bg=BG)
        nb.add(data_tab, text="  📋  Données  ")
        self._build_data_tab(data_tab)

        # Tab 3 : IA
        chat_tab = tk.Frame(nb, bg=BG)
        nb.add(chat_tab, text="  🤖  Assistant IA  ")
        self._build_chat_tab(chat_tab)

    # --- Graphique placeholder ---
    def _chart_placeholder(self): # Onglet Graphique : Affiche message "chargez un fichier" avant graphique.
        for w in self._chart_tab.winfo_children():
            w.destroy()
        f = tk.Frame(self._chart_tab, bg=SURFACE, relief=tk.FLAT)
        f.place(relx=0.5, rely=0.5, anchor=tk.CENTER, width=340, height=160)
        tk.Label(f, text="◈", font=("Consolas", 36), bg=SURFACE, fg=BORDER).pack(pady=(24, 4))
        tk.Label(f, text="Chargez un fichier et générez\nun graphique pour commencer.",
                 font=FONT_SMALL, bg=SURFACE, fg=TEXT_DIM, justify=tk.CENTER).pack()

    # --- Tab données ---
    def _build_data_tab(self, parent): # Onglet Données : Crée la table pour afficher les données.
        frame = tk.Frame(parent, bg=BG)
        frame.pack(fill=tk.BOTH, expand=True, padx=12, pady=12)

        self._tree = ttk.Treeview(frame, show="headings")
        sy = ttk.Scrollbar(frame, orient="vertical", command=self._tree.yview)
        sx = ttk.Scrollbar(frame, orient="horizontal", command=self._tree.xview)
        self._tree.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)

        self._tree.grid(row=0, column=0, sticky="nsew")
        sy.grid(row=0, column=1, sticky="ns")
        sx.grid(row=1, column=0, sticky="ew")
        frame.grid_rowconfigure(0, weight=1)
        frame.grid_columnconfigure(0, weight=1)

    # --- Tab chat ---
    def _build_chat_tab(self, parent): # Onglet Chat : Construit l’interface du chat IA.
        parent.configure(bg=BG)

        # Zone messages
        msg_frame = tk.Frame(parent, bg=BG)
        msg_frame.pack(fill=tk.BOTH, expand=True)

        self._chat_canvas = tk.Canvas(msg_frame, bg=BG, highlightthickness=0, bd=0)
        sb = ttk.Scrollbar(msg_frame, orient="vertical", command=self._chat_canvas.yview)
        self._chat_inner = tk.Frame(self._chat_canvas, bg=BG)

        self._chat_inner.bind("<Configure>",
                              lambda e: self._chat_canvas.configure(
                                  scrollregion=self._chat_canvas.bbox("all")))
        self._chat_win = self._chat_canvas.create_window(
            (0, 0), window=self._chat_inner, anchor="nw")
        self._chat_canvas.configure(yscrollcommand=sb.set)
        self._chat_canvas.bind("<Configure>",
                               lambda e: self._chat_canvas.itemconfig(
                                   self._chat_win, width=e.width))

        self._chat_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.RIGHT, fill=tk.Y)

        # Barre saisie
        bar = tk.Frame(parent, bg=SURFACE, pady=10)
        bar.pack(fill=tk.X, side=tk.BOTTOM)

        self._chat_entry = tk.Entry(bar, font=FONT_MONO, bg=SURFACE2, fg=TEXT,
                                    insertbackground=ACCENT2, relief=tk.FLAT,
                                    bd=0, highlightthickness=1,
                                    highlightbackground=BORDER,
                                    highlightcolor=ACCENT)
        self._chat_entry.pack(side=tk.LEFT, fill=tk.X, expand=True,
                              padx=(16, 8), ipady=8)
        self._chat_entry.bind("<Return>", lambda e: self._send_message())

        self._send_btn = dark_button(bar, "Envoyer →", self._send_message)
        self._send_btn.pack(side=tk.LEFT, padx=(0, 8))

        dark_button(bar, "✕ Effacer", self._clear_chat,
                    color="#22263A", fg=TEXT_DIM).pack(side=tk.LEFT, padx=(0, 16))

        # Message de bienvenue
        self._bot_msg("Bonjour ! Je suis votre assistant d'analyse.\n\n"
                      "Vous pouvez me demander :\n"
                      "• « Montre les ventes par mois en barres »\n"
                      "• « Quelles colonnes contiennent des nombres ? »\n"
                      "• « Fais un résumé statistique des données »\n"
                      "• N'importe quelle question sur vos données !\n\n"
                      "⚠️  Pensez à renseigner votre clé Anthropic dans le code (ANTHROPIC_API_KEY).")

    # ------------------------------------------------------------------
    # CHARGEMENT FICHIER
    # ------------------------------------------------------------------
    def _load_file(self): # Ouvre CSV/Excel/JSON et charge dans pandas.
        path = filedialog.askopenfilename(
            title="Sélectionner un fichier",
            filetypes=[("CSV", "*.csv"), ("Excel", "*.xlsx *.xls"), ("JSON", "*.json")])
        if not path:
            return

        try:
            ext = os.path.splitext(path)[1].lower()
            if ext == ".csv":
                self.df = pd.read_csv(path, sep=None, engine="python")
            elif ext in (".xlsx", ".xls"):
                self.df = pd.read_excel(path)
            elif ext == ".json":
                self.df = pd.read_json(path)
            else:
                raise ValueError("Format non supporté")

            self.df.columns = self.df.columns.str.strip()
            self.filename = os.path.basename(path)

            cols = list(self.df.columns)
            num_cols = self.df.select_dtypes(include="number").columns.tolist()

            self._xcol_cb["values"] = cols
            self._ycol_cb["values"] = cols
            self._xcol_cb.set(cols[0] if cols else "")
            self._ycol_cb.set(num_cols[0] if num_cols else (cols[1] if len(cols) > 1 else ""))

            n, c = len(self.df), len(cols)
            self._file_lbl.config(text=f"✓ {self.filename}\n{n} lignes · {c} colonnes",
                                  fg=GREEN)
            self._status_var.set(f"{self.filename}  —  {n}L × {c}C")
            self._gen_btn.config(state="normal")
            self._export_btn.config(state="normal")

            self._load_treeview()
            self._update_chart()

            self._bot_msg(f"Fichier chargé : {self.filename}\n"
                          f"{n} lignes, {c} colonnes.\n"
                          f"Colonnes : {', '.join(cols)}")

        except Exception as e:
            messagebox.showerror("Erreur", str(e))

    # ------------------------------------------------------------------
    # TREEVIEW
    # ------------------------------------------------------------------
    def _load_treeview(self): # Affiche les données dans le tableau.
        self._tree.delete(*self._tree.get_children())
        cols = list(self.df.columns)
        self._tree["columns"] = cols
        for col in cols:
            self._tree.heading(col, text=col)
            self._tree.column(col, width=110, minwidth=70, stretch=True)
        for _, row in self.df.head(200).iterrows():
            self._tree.insert("", "end", values=[str(v)[:80] for v in row])

    # ------------------------------------------------------------------
    # GRAPHIQUE
    # ------------------------------------------------------------------
    def _on_combo_change(self, _event=None): # Met à jour le graphique quand on change les options.
        if self.df is not None:
            self._update_chart()

    def _generate_manual(self): # Génère graphique quand on clique bouton.
        if self.df is not None:
            self._update_chart()

    def _update_chart(self): # Récupère les choix et appelle le dessin.
        if self.df is None:
            return
        chart_type = self._type_cb.get()
        x_col = self._xcol_cb.get()
        y_col = self._ycol_cb.get() or None
        self._draw_chart(chart_type, x_col, y_col)

    def _draw_chart(self, chart_type: str, x_col: str, y_col: str | None): # Dessine le graphique avec matplotlib
        """Dessine le graphique dans l'onglet Visualisation."""
        if self.df is None or x_col not in self.df.columns:
            return

        # Nettoyer
        for w in self._chart_tab.winfo_children():
            w.destroy()
        if self._current_canvas:
            plt.close("all")

        # Préparer les données
        try:
            if y_col and y_col in self.df.columns and pd.api.types.is_numeric_dtype(self.df[y_col]):
                data = self.df.groupby(x_col)[y_col].sum().sort_values(ascending=False)
                ylabel = y_col
            else:
                data = self.df[x_col].value_counts()
                ylabel = "Nombre"

            if len(data) > 20 and chart_type != "Camembert":
                other = data.iloc[20:].sum()
                data = data.iloc[:20]
                if other > 0:
                    data["Autres"] = other

            # ── Matplotlib dark theme ─────────────────────────────────
            plt.rcParams.update({
                "figure.facecolor": SURFACE,
                "axes.facecolor": SURFACE,
                "axes.edgecolor": BORDER,
                "axes.labelcolor": TEXT_DIM,
                "xtick.color": TEXT_DIM,
                "ytick.color": TEXT_DIM,
                "text.color": TEXT,
                "grid.color": BORDER,
                "grid.linewidth": 0.6,
                "axes.titlecolor": TEXT,
                "axes.titlesize": 11,
                "axes.titleweight": "bold",
                "font.family": "monospace",
            })

            fig, ax = plt.subplots()
            fig.set_tight_layout(True)

            colors = [ACCENT, ACCENT2, GREEN, YELLOW, "#EC4899", "#06B6D4",
                      "#F97316", "#84CC16", "#A855F7", "#14B8A6"]

            if chart_type == "Barres":
                c = [colors[i % len(colors)] for i in range(len(data))]
                ax.bar(range(len(data)), data.values, color=c, edgecolor="none", width=0.6)
                ax.set_xticks(range(len(data)))
                ax.set_xticklabels(data.index, rotation=40, ha="right", fontsize=8)
                ax.set_ylabel(ylabel)
                ax.set_xlabel(x_col)
                ax.grid(axis="y", alpha=0.4)

            elif chart_type == "Lignes":
                ax.plot(range(len(data)), data.values, color=ACCENT, linewidth=2,
                        marker="o", markersize=5, markerfacecolor=ACCENT2)
                ax.fill_between(range(len(data)), data.values, alpha=0.12, color=ACCENT)
                ax.set_xticks(range(len(data)))
                ax.set_xticklabels(data.index, rotation=40, ha="right", fontsize=8)
                ax.set_ylabel(ylabel)
                ax.set_xlabel(x_col)
                ax.grid(axis="y", alpha=0.4)

            elif chart_type == "Nuage de points":
                if y_col and y_col in self.df.columns and pd.api.types.is_numeric_dtype(self.df[y_col]):
                    ax.scatter(self.df[x_col], self.df[y_col],
                               color=ACCENT, alpha=0.6, edgecolors="none", s=30)
                    ax.set_xlabel(x_col)
                    ax.set_ylabel(y_col)
                    plt.xticks(rotation=40, ha="right", fontsize=8)
                    ax.grid(alpha=0.3)
                else:
                    ax.text(0.5, 0.5, "Deux colonnes numériques requises",
                            ha="center", va="center", transform=ax.transAxes, color=RED)

            elif chart_type == "Camembert":
                top = data.head(10)
                if len(data) > 10:
                    top["Autres"] = data.iloc[10:].sum()
                wedge_colors = colors[:len(top)]
                ax.pie(top.values, labels=top.index, autopct="%1.1f%%",
                       colors=wedge_colors, textprops={"fontsize": 8},
                       wedgeprops={"edgecolor": SURFACE, "linewidth": 1.5})

            title = f"{chart_type}  ·  {x_col}" + (f" / {y_col}" if y_col else "")
            ax.set_title(title, pad=12)

            # ── Intégration dans le tab ───────────────────────────────
            container = tk.Frame(self._chart_tab, bg=SURFACE)
            container.pack(fill=tk.BOTH, expand=True, padx=14, pady=14)

            canvas = FigureCanvasTkAgg(fig, master=container)
            canvas.draw()
            widget = canvas.get_tk_widget()
            widget.configure(bg=SURFACE)
            widget.pack(fill=tk.BOTH, expand=True)

            self._current_canvas = canvas
            self._current_fig = fig

        except Exception as e:
            lbl = tk.Label(self._chart_tab, text=f"❌ {e}",
                           font=FONT_LABEL, fg=RED, bg=BG)
            lbl.pack(expand=True)

    def _export_png(self):
        if not hasattr(self, "_current_fig"):
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".png",
            filetypes=[("PNG", "*.png")],
            initialfile="graphique.png")
        if path:
            self._current_fig.savefig(path, dpi=150,
                                      facecolor=SURFACE, bbox_inches="tight")
            messagebox.showinfo("Exporté", f"Graphique sauvegardé :\n{path}")

    # ------------------------------------------------------------------
    # CHAT
    # ------------------------------------------------------------------
    def _bot_msg(self, text: str):
        self._add_bubble(text, is_bot=True)

    def _user_msg(self, text: str):
        self._add_bubble(text, is_bot=False)

    def _add_bubble(self, text: str, is_bot: bool):
        row = tk.Frame(self._chat_inner, bg=BG)
        row.pack(fill=tk.X, padx=12, pady=4)

        bubble_bg = SURFACE if is_bot else SURFACE2
        anchor = tk.W if is_bot else tk.E
        side = tk.LEFT if is_bot else tk.RIGHT

        icon = "🤖" if is_bot else "👤"
        header_fg = ACCENT2 if is_bot else TEXT_DIM

        bubble = tk.Frame(row, bg=bubble_bg, padx=12, pady=8)
        bubble.pack(side=side, anchor=anchor)

        tk.Label(bubble, text=f"{icon} {'Assistant' if is_bot else 'Vous'}",
                 font=("Consolas", 8, "bold"), bg=bubble_bg, fg=header_fg).pack(anchor=tk.W)

        lines = text.count("\n") + 1
        t = tk.Text(bubble, wrap=tk.WORD, bg=bubble_bg, fg=TEXT,
                    font=FONT_SMALL, relief=tk.FLAT, bd=0,
                    height=min(lines, 25), width=60)
        t.insert("1.0", text)
        t.config(state="disabled")
        t.pack()

        self._chat_inner.update_idletasks()
        self._chat_canvas.configure(scrollregion=self._chat_canvas.bbox("all"))
        self._chat_canvas.after(60, lambda: self._chat_canvas.yview_moveto(1))

    def _clear_chat(self):
        for w in self._chat_inner.winfo_children():
            w.destroy()
        self._chat_history.clear()
        self._bot_msg("Chat effacé. Comment puis-je vous aider ?")

    def _send_message(self):
        msg = self._chat_entry.get().strip()
        if not msg:
            return
        self._chat_entry.delete(0, tk.END)
        self._user_msg(msg)
        self._send_btn.config(state="disabled", text="...")
        threading.Thread(target=self._process_message, args=(msg,), daemon=True).start()

    def _process_message(self, msg: str):
        """Traitement en thread secondaire."""
        try:
            response_text = self._handle_message(msg)
        except Exception as e:
            response_text = f"❌ Erreur : {e}"
        finally:
            self.root.after(0, lambda: self._send_btn.config(state="normal", text="Envoyer →"))
            self.root.after(0, lambda: self._bot_msg(response_text))

    def _handle_message(self, msg: str) -> str:
        """Logique de traitement : local ou via Claude."""

        # Commandes locales rapides (sans API)
        low = msg.lower()
        if not self.df is None:
            if any(w in low for w in ["colonnes", "liste des colonnes", "quelles colonnes"]):
                cols = list(self.df.columns)
                num = self.df.select_dtypes(include="number").columns.tolist()
                txt = self.df.select_dtypes(exclude="number").columns.tolist()
                return (f"Colonnes disponibles ({len(cols)}) :\n"
                        f"• Numériques : {', '.join(num) or '—'}\n"
                        f"• Texte/Cat.  : {', '.join(txt) or '—'}")

            if any(w in low for w in ["résumé", "stats", "statistiques", "describe"]):
                desc = self.df.describe(include="all").to_string()
                return f"Résumé statistique :\n\n{desc[:1800]}"

            if any(w in low for w in ["dimensions", "taille", "lignes"]):
                return (f"{len(self.df)} lignes · {len(self.df.columns)} colonnes\n"
                        f"Mémoire : {self.df.memory_usage(deep=True).sum() // 1024} Ko")

        # Appel Claude (avec historique multi-tour)
        if ANTHROPIC_API_KEY == "YOUR_ANTHROPIC_API_KEY":
            # Fallback local si pas de clé
            return ("⚠️  Clé API Anthropic non configurée.\n"
                    "Ajoutez votre clé dans ANTHROPIC_API_KEY au début du fichier.\n\n"
                    "En attendant, vous pouvez utiliser :\n"
                    "• « colonnes » · « stats » · « dimensions »\n"
                    "• Les contrôles manuels dans la sidebar.")

        # Construction du system prompt avec contexte données
        data_context = ""
        if self.df is not None:
            cols = list(self.df.columns)
            sample = self.df.head(5).to_string()
            data_context = (f"\nDonnées actuellement chargées : {self.filename}\n"
                            f"Colonnes : {cols}\n"
                            f"Aperçu (5 premières lignes) :\n{sample}\n")

        system = (
            "Tu es DataSight, un assistant expert en analyse de données.\n"
            "Réponds en français, de manière concise et utile.\n"
            "Si l'utilisateur veut un graphique, réponds en JSON strict avec les clés "
            "x, y, type (bar|line|scatter|pie), message — et RIEN d'autre.\n"
            "Sinon, réponds normalement en texte.\n"
            + data_context
        )

        self._chat_history.append({"role": "user", "content": msg})
        raw = ask_claude(self._chat_history, system)
        self._chat_history.append({"role": "assistant", "content": raw})

        # Si c'est du JSON → générer un graphique
        try:
            cleaned = re.sub(r"```(?:json)?|```", "", raw).strip()
            m = re.search(r'\{.*\}', cleaned, re.DOTALL)
            if m and self.df is not None:
                cfg = json.loads(m.group())
                if all(k in cfg for k in ("x", "type")):
                    chart_map = {"bar": "Barres", "line": "Lignes",
                                 "scatter": "Nuage de points", "pie": "Camembert"}
                    ct = chart_map.get(cfg["type"], "Barres")
                    xc = cfg["x"]
                    yc = cfg.get("y") or None

                    if xc in self.df.columns:
                        self._type_cb.set(ct)
                        self._xcol_cb.set(xc)
                        if yc and yc in self.df.columns:
                            self._ycol_cb.set(yc)
                        self.root.after(0, lambda: self._draw_chart(ct, xc, yc))
                        return f"✅ {cfg.get('message', 'Graphique généré.')}"
        except Exception:
            pass

        return raw


# ============================================================================
# POINT D'ENTRÉE
# ============================================================================
def main():
    root = tk.Tk()
    try:
        root.tk.call("tk", "scaling", 1.2)
    except Exception:
        pass
    app = DataAnalyzerApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
