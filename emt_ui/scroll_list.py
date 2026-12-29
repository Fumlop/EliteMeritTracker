"""The Overview's scrolling lists, and how far each had been scrolled across redraws."""
import tkinter as tk

canvases = {}            # the scrolling canvases of the draw on screen
positions = {}           # how far each of them had been scrolled, by name


def remember_scroll():
    """Where each list had been scrolled to, before the draw throws it away."""
    for name, canvas in canvases.items():
        try:
            if canvas.winfo_exists():
                positions[name] = canvas.yview()[0]
        except tk.TclError:                      # destroyed between the two calls
            pass

    canvases.clear()


def scrollable(parent, name, colors):
    """A canvas with a frame in it, because Tk has no scrolling frame.

    Returns the inner frame. `name` is what the scroll position is remembered
    under, so a redraw puts the list back where it was rather than at the top.
    """
    box = tk.Frame(parent, background=colors['bg'])
    box.pack(side="top", fill="both", expand=True, padx=(18, 0), pady=(4, 0))
    canvas = tk.Canvas(box, background=colors['bg'], highlightthickness=0)
    bar = tk.Scrollbar(box, orient="vertical", command=canvas.yview)
    inner = tk.Frame(canvas, background=colors['bg'])

    inner.bind("<Configure>",
               lambda event: canvas.configure(scrollregion=canvas.bbox("all")))
    window = canvas.create_window((0, 0), window=inner, anchor="nw")
    canvas.bind("<Configure>", lambda event: canvas.itemconfig(window, width=event.width))
    canvas.configure(yscrollcommand=bar.set)

    # The bar first: pack gives space in the order asked, and a canvas wider than
    # a narrow box would leave the bar none.
    bar.pack(side="right", fill="y")
    canvas.pack(side="left", fill="both", expand=True)

    canvases[name] = canvas
    _wheel(canvas)
    # After the layout, not now: the scrollregion is set by the <Configure> the
    # rows above are about to fire, and moving to a fraction of nothing is a
    # move to the top.
    canvas.after_idle(lambda: _restore_scroll(canvas, name))

    return inner


def _restore_scroll(canvas, name):
    try:
        if canvas.winfo_exists():
            # The rows were packed after this was queued: lay them out first, or the
            # scrollregion is still empty and every position lands at the top.
            canvas.update_idletasks()
            canvas.yview_moveto(positions.get(name, 0.0))
    except tk.TclError:
        pass


def _wheel(canvas):
    """The wheel scrolls whichever list the pointer is over.

    bind_all while the pointer is inside, because the rows live in frames
    inside the canvas and the event goes to the widget under the pointer.
    Whatever was bound is put back on the way out: EDMC and other plugins bind
    the wheel the same way, and unbind_all takes theirs with it.
    """
    def scroll(event):
        canvas.yview_scroll(-int(event.delta / 120), "units")

    def enter(event):
        canvas.emt_previous = canvas.bind_all("<MouseWheel>")
        canvas.bind_all("<MouseWheel>", scroll)

    def leave(event):
        canvas.unbind_all("<MouseWheel>")
        if getattr(canvas, "emt_previous", None):
            canvas.bind_all("<MouseWheel>", canvas.emt_previous)
            canvas.emt_previous = None

    canvas.bind("<Enter>", enter, add="+")
    canvas.bind("<Leave>", leave, add="+")
    canvas.bind("<Destroy>", leave, add="+")
