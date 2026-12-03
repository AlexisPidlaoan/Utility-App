"""One look for the whole app: a light grey canvas, white cards and tables, one blue accent.

`apply(root)` is called once by the window. Widgets opt in with a style name, for example
    ttk.Button(..., style="Accent.TButton")       the filled blue button for a screen's main action
    ttk.Label(..., style="Muted.TLabel")           small grey text
    ttk.Frame(..., style="Card.TFrame")            a white box with a thin border
Table rows are coloured by widgets.add_row() using the status tags defined here.
"""
from tkinter import font as tkfont
from tkinter import ttk

BG = "#f3f4f6"            # window background
SURFACE = "#ffffff"       # cards, tables, text boxes
STRIPE = "#f8f9fb"        # every second table row
TEXT = "#111827"
MUTED = "#6b7280"
BORDER = "#d1d5db"
ACCENT = "#2563eb"
ACCENT_DARK = "#1d4ed8"
ACCENT_SOFT = "#dbeafe"   # selected rows
GOOD, BAD, WARN = "#15803d", "#b91c1c", "#a16207"

# colours of the four kinds of activity in the Overview chart
CHART_COLORS = {"links": "#2563eb", "records": "#7c3aed", "sms": "#f59e0b", "emails": "#10b981"}

_FONT_CHOICES = ("Segoe UI", "SF Pro Text", "Helvetica Neue", "Inter", "Noto Sans", "DejaVu Sans", "Arial")
family = "TkDefaultFont"


def font(size=10, weight="normal"):
    """A font tuple in the app's typeface (so every screen uses the same one)."""
    return (family, size, weight)


def apply(root):
    """Install the theme on the window and on every ttk widget created afterwards."""
    global family
    available = set(tkfont.families(root))
    family = next((name for name in _FONT_CHOICES if name in available), family)

    style = ttk.Style(root)
    style.theme_use("clam")                      # the only built-in theme that allows custom colours everywhere
    root.configure(background=BG)
    # Do NOT set the catch-all option "*Font": it would override the bold/large fonts of the label styles.
    for named in ("TkDefaultFont", "TkTextFont"):          # classic Tk widgets and message boxes
        tkfont.nametofont(named, root).configure(family=family, size=10)
    root.option_add("*TCombobox*Listbox.font", font())
    root.option_add("*TCombobox*Listbox.background", SURFACE)
    root.option_add("*TCombobox*Listbox.selectBackground", ACCENT_SOFT)
    root.option_add("*TCombobox*Listbox.selectForeground", TEXT)
    for option, value in (("background", SURFACE), ("foreground", TEXT), ("relief", "flat"), ("borderWidth", 0),
                          ("highlightThickness", 1), ("highlightBackground", BORDER), ("highlightColor", ACCENT),
                          ("padX", 8), ("padY", 6), ("selectBackground", ACCENT_SOFT), ("selectForeground", TEXT)):
        root.option_add(f"*Text.{option}", value)        # the multi-line message boxes

    flat = {"lightcolor": BG, "darkcolor": BG, "bordercolor": BG}
    style.configure(".", background=BG, foreground=TEXT, font=font(), troughcolor=BG, focuscolor=BG,
                    bordercolor=BORDER, lightcolor=BG, darkcolor=BG)
    style.configure("TFrame", background=BG)
    style.configure("Card.TFrame", background=SURFACE, relief="solid", borderwidth=1,
                    bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER)

    # ----- text -----
    style.configure("TLabel", background=BG, foreground=TEXT)
    style.configure("Brand.TLabel", font=font(15, "bold"))
    style.configure("Title.TLabel", font=font(22, "bold"))
    style.configure("Heading.TLabel", font=font(11, "bold"))
    style.configure("Muted.TLabel", foreground=MUTED)
    style.configure("Good.TLabel", foreground=GOOD, font=font(10, "bold"))
    style.configure("Warn.TLabel", foreground=WARN, font=font(10, "bold"))
    style.configure("Bad.TLabel", foreground=BAD, font=font(10, "bold"))
    style.configure("Card.TLabel", background=SURFACE)
    style.configure("CardTitle.TLabel", background=SURFACE, font=font(20, "bold"))
    style.configure("CardMuted.TLabel", background=SURFACE, foreground=MUTED)
    style.configure("CardError.TLabel", background=SURFACE, foreground=BAD)
    style.configure("StatNumber.TLabel", background=SURFACE, font=font(24, "bold"))
    style.configure("StatName.TLabel", background=SURFACE, foreground=MUTED, font=font(9))
    style.configure("Card.TCheckbutton", background=SURFACE)

    # ----- buttons -----
    style.configure("TButton", padding=(14, 7), relief="flat", borderwidth=0, background="#e5e7eb",
                    foreground=TEXT, **{k: "#e5e7eb" for k in flat})
    style.map("TButton", background=[("disabled", "#eceef1"), ("pressed", "#c9ced6"), ("active", "#d8dce2")],
              foreground=[("disabled", "#9ca3af")],
              lightcolor=[("pressed", "#c9ced6"), ("active", "#d8dce2")],
              darkcolor=[("pressed", "#c9ced6"), ("active", "#d8dce2")],
              bordercolor=[("pressed", "#c9ced6"), ("active", "#d8dce2")])
    style.configure("Accent.TButton", background=ACCENT, foreground="white", font=font(10, "bold"),
                    **{k: ACCENT for k in flat})
    style.map("Accent.TButton", background=[("disabled", "#93b4f5"), ("pressed", ACCENT_DARK), ("active", ACCENT_DARK)],
              foreground=[("disabled", "white")],
              lightcolor=[("disabled", "#93b4f5"), ("active", ACCENT_DARK)],
              darkcolor=[("disabled", "#93b4f5"), ("active", ACCENT_DARK)],
              bordercolor=[("disabled", "#93b4f5"), ("active", ACCENT_DARK)])

    # ----- inputs -----
    entry = {"fieldbackground": SURFACE, "background": SURFACE, "padding": 7, "bordercolor": BORDER,
             "lightcolor": SURFACE, "darkcolor": SURFACE}
    style.configure("TEntry", **entry)
    style.configure("TCombobox", arrowsize=14, **entry)
    style.configure("TSpinbox", arrowsize=12, **entry)
    for name in ("TEntry", "TCombobox", "TSpinbox"):
        style.map(name, bordercolor=[("focus", ACCENT)], lightcolor=[("focus", ACCENT)], darkcolor=[("focus", ACCENT)],
                  fieldbackground=[("readonly", SURFACE), ("disabled", "#f3f4f6")])
    style.configure("TCheckbutton", background=BG)
    style.map("TCheckbutton", background=[("active", BG)])
    style.configure("TLabelframe", background=BG, bordercolor=BORDER, lightcolor=BG, darkcolor=BG, relief="solid")
    style.configure("TLabelframe.Label", background=BG, foreground=MUTED, font=font(10, "bold"))

    # ----- tabs -----
    style.configure("TNotebook", background=BG, borderwidth=0, tabmargins=(0, 0, 0, 0))
    style.configure("TNotebook.Tab", padding=(18, 9), background="#e5e7eb", foreground=MUTED, borderwidth=0,
                    lightcolor="#e5e7eb", darkcolor="#e5e7eb", bordercolor="#e5e7eb", font=font(10, "bold"))
    style.map("TNotebook.Tab", background=[("selected", BG), ("active", "#eef0f3")],
              foreground=[("selected", ACCENT), ("active", TEXT)],       # the selected tab merges with the page
              lightcolor=[("selected", BG)], darkcolor=[("selected", BG)], bordercolor=[("selected", BG)])

    # ----- tables -----
    style.configure("Treeview", background=SURFACE, fieldbackground=SURFACE, foreground=TEXT, rowheight=29,
                    borderwidth=1, bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER)
    style.map("Treeview", background=[("selected", ACCENT_SOFT)], foreground=[("selected", TEXT)])
    style.configure("Treeview.Heading", background="#eef0f4", foreground=TEXT, relief="flat", padding=(8, 7),
                    font=font(10, "bold"), borderwidth=0, lightcolor="#eef0f4", darkcolor="#eef0f4",
                    bordercolor="#eef0f4")
    style.map("Treeview.Heading", background=[("active", "#e2e6ec")])
    for name in ("Vertical.TScrollbar", "Horizontal.TScrollbar"):
        style.configure(name, background="#c9ced6", troughcolor=BG, bordercolor=BG, lightcolor="#c9ced6",
                        darkcolor="#c9ced6", arrowcolor=MUTED, relief="flat")
        style.map(name, background=[("active", "#aab0ba")])


def tag_table(tree):
    """Give a Treeview the striped rows and the status colours that widgets.add_row() uses."""
    tree.tag_configure("stripe", background=STRIPE)
    tree.tag_configure("ok", foreground=TEXT)          # fine rows stay plain so problems stand out
    tree.tag_configure("bad", foreground=BAD)
    tree.tag_configure("warn", foreground=WARN)
    tree.tag_configure("muted", foreground=MUTED)
