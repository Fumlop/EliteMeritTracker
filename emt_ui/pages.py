"""The Settings tab's layout: a list of sections at the left, the rows of the picked one beside it.

RhinoSpotter's rs_ui/pages.py, ported (user, 2026-12-29). All pages share one grid cell of
the size of the largest, so the window keeps its size from page to page. Widgets come from
`nb`, EDMC's myNotebook or tkinter in a test. Grid only: nb.Frame grids a child of its own,
and Tk refuses pack beside it - EDMC would drop the whole tab.
"""
import sys
from tkinter import ttk

try:
    from theme import theme
except ImportError:      # running outside EDMC
    theme = None

PX_PER_POINT = 96 / 72
NOTE = "#5f6670"                # on EDMC's white Settings page, 5.9:1
STYLE = "EliteMeritTracker.Treeview"


def px(n):
    """`n` px at 100 % of EDMC's UI scale (Settings > Appearance), at the running scale.

    EDMC scales Tk once at start, before plugins load; point-sized fonts grow with it,
    pixel sizes do not. 1.0 outside EDMC.
    """
    scale = getattr(theme, "startup_ui_scale", None)
    if not isinstance(scale, (int, float)) or not scale:
        return n

    default = getattr(theme, "default_ui_scale", None)
    windows = max(1.0, (default if isinstance(default, (int, float)) else 0) / PX_PER_POINT)

    return int(round(n * scale / 100.0 * windows))


LABELS = px(118)                # px, least width of a page's label column
LIST = px(124)                  # px, width of the list
NOTE_WRAP = px(400)             # px


class Pages:
    """`frame` goes into Settings; add() makes a Page, show() brings one up."""

    def __init__(self, parent, nb):
        self.nb = nb
        self.frame = nb.Frame(parent)
        self.pages = {}
        self.shown = None
        self._sized = False

        ttk.Style(self.frame).configure(STYLE, rowheight=px(26))
        self.list = ttk.Treeview(self.frame, show="tree", selectmode="browse", style=STYLE)
        self.list.column("#0", width=LIST, stretch=False)
        self.list.grid(row=1, column=0, sticky="ns", padx=px(10), pady=px(8))
        self.list.bind("<<TreeviewSelect>>", self._picked)

        self.stage = nb.Frame(self.frame)
        self.stage.grid(row=1, column=1, sticky="nw", padx=(0, px(10)), pady=px(4))
        self.stage.bind("<Map>", self._size, add="+")

    def add(self, name):
        """A new Page at the end of the list, its name as its heading. The first one is shown."""
        page = Page(self.nb.Frame(self.stage), self.nb)
        page.frame.grid(row=0, column=0, sticky="nsew")
        page.heading(name)
        self.pages[name] = page
        self.list.insert("", "end", iid=name, text=name)
        self.list.config(height=len(self.pages))
        self.show(self.shown or name)

        return page

    def show(self, name):
        self.shown = name
        if self.list.selection() != (name,):
            self.list.selection_set(name)
            self.list.focus(name)               # where the arrow keys start
        page = self.pages[name].frame
        if not self._sized:
            page.tkraise()
            return

        for other in self.pages.values():       # gone, not below: Tab would go through them
            if other.frame is not page:
                other.frame.grid_remove()
        page.grid()

    def _picked(self, _event):
        picked = self.list.selection()
        if picked and picked[0] != self.shown:
            self.show(picked[0])

    def _size(self, _event):
        """On screen for the first time: the cell keeps the size of the largest page."""
        if self._sized:
            return

        self._sized = True
        pages = [page.frame for page in self.pages.values()]
        self.stage.columnconfigure(0, minsize=max(page.winfo_reqwidth() for page in pages))
        self.stage.rowconfigure(0, minsize=max(page.winfo_reqheight() for page in pages))
        self.show(self.shown)


class Page:
    """Rows on `frame`, from the top: labels in column 0, what they name in column 1."""

    def __init__(self, frame, nb):
        self.frame, self.nb = frame, nb
        frame.columnconfigure(0, minsize=LABELS)
        frame.columnconfigure(1, weight=1)      # takes what a long note needs, not the labels

    def heading(self, text):
        self._wide(self.nb.Label(self.frame, text=text, font=("Segoe UI", 10, "bold")))

    def tick(self, text, variable, note=None):
        """A checkbox, `note` in grey under it."""
        self._wide(self.nb.Checkbutton(self.frame, text=text, variable=variable))
        if note:
            self.note(note, indent=px(20))

    def note(self, text, indent=0):
        """Grey text across the page. Returns the label, for a note that changes."""
        note = self.nb.Label(self.frame, text=text, justify="left", wraplength=NOTE_WRAP)
        if sys.platform == "win32":             # elsewhere the page may be dark
            note.config(foreground=NOTE)
        self._wide(note, indent, pady=0)

        return note

    def row(self, label, *make):
        """`label`, then side by side what each of `make` returns for the frame it is given."""
        at = self._next()
        self.nb.Label(self.frame, text=label).grid(row=at, column=0, sticky="w",
                                                   padx=(0, px(10)), pady=px(3))
        return self._cells(at, 1, 1, make)

    def buttons(self, *make):
        """As row(), without a label and from the left edge."""
        return self._cells(self._next(), 0, 2, make)

    def _cells(self, at, column, span, make):
        box = self.nb.Frame(self.frame)
        box.grid(row=at, column=column, columnspan=span, sticky="w", pady=px(3))
        made = [one(box) for one in make]
        for place, widget in enumerate(made):
            widget.grid(row=0, column=place, sticky="w", padx=(0, px(8)))

        return made

    def _wide(self, widget, indent=0, pady=None):
        widget.grid(row=self._next(), column=0, columnspan=2, sticky="w", padx=(indent, 0),
                    pady=px(3) if pady is None else pady)

    def _next(self):
        return self.frame.grid_size()[1]
