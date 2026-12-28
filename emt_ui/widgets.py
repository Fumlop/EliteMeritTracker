"""Small Tk building blocks of the Overview window: its font, RoundedButton and clickable rows."""
import tkinter as tk
from tkinter import font as tkfont

FONT = "Segoe UI"


class RoundedButton(tk.Canvas):
    """The plugin's button, in RhinoSpotter's look: a flat panel-coloured face with a
    1 px edge, lit and accent-edged under the pointer. Drawn on a canvas, because
    tk.Button has no corner radius.

    `width` is the least width: a longer label widens the button to fit.
    """

    HEIGHT = 34                 # px; was 26
    PAD_X = 18                  # px each side of the label
    RADIUS = 5

    def __init__(self, parent, text, command, colors, width=100, **kwargs):
        self.label_font = tkfont.Font(family=FONT, size=10)
        width = max(width, self.label_font.measure(text) + 2 * self.PAD_X)
        super().__init__(parent, width=width, height=self.HEIGHT, highlightthickness=0,
                         background=colors['bg'], **kwargs)

        self.text = text
        self.command = command
        self.colors = colors
        self.btn_width = width
        self.hover = False
        self._draw_button()

        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_click)
        self.configure(cursor="hand2")

    def _draw_rounded_rect(self, x1, y1, x2, y2, r, fill):
        self.create_arc(x1, y1, x1 + 2 * r, y1 + 2 * r, start=90, extent=90,
                        fill=fill, outline=fill)
        self.create_arc(x2 - 2 * r, y1, x2, y1 + 2 * r, start=0, extent=90,
                        fill=fill, outline=fill)
        self.create_arc(x1, y2 - 2 * r, x1 + 2 * r, y2, start=180, extent=90,
                        fill=fill, outline=fill)
        self.create_arc(x2 - 2 * r, y2 - 2 * r, x2, y2, start=270, extent=90,
                        fill=fill, outline=fill)
        self.create_rectangle(x1 + r, y1, x2 - r, y2, fill=fill, outline=fill)
        self.create_rectangle(x1, y1 + r, x2, y2 - r, fill=fill, outline=fill)

    def _draw_button(self):
        colors = self.colors
        edge = colors.get('highlight') if self.hover else colors.get('edge', colors['muted'])
        face = colors.get('lit') if self.hover else colors.get('panel', colors['button_bg'])
        right, bottom = self.btn_width - 1, self.HEIGHT - 1
        self.delete("all")

        # The edge is the outer shape, the face the same shape 1 px inside it.
        self._draw_rounded_rect(0, 0, right, bottom, self.RADIUS, edge)
        self._draw_rounded_rect(1, 1, right - 1, bottom - 1, self.RADIUS - 1, face)
        self.create_text(self.btn_width / 2, self.HEIGHT / 2, text=self.text,
                         fill=colors['fg'], font=self.label_font)

    def _on_enter(self, event):
        self.hover = True
        self._draw_button()

    def _on_leave(self, event):
        self.hover = False
        self._draw_button()

    def _on_click(self, event):
        if self.command:
            self.command()


def clickable(widget, command):
    """A whole row, clickable.

    Tk hands a click to the widget under the pointer and does not pass it to
    the parent, so a row only responds if every label in it does.
    """
    def press(event):
        command()

    pending = [widget]
    while pending:
        current = pending.pop()
        current.configure(cursor="hand2")
        current.bind("<Button-1>", press)
        pending.extend(current.winfo_children())
