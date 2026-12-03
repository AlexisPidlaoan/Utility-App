"""The Overview tab: totals, a 7-day activity chart, your most clicked links and a recent-activity feed.

All numbers come from insights.py. This file only draws them.
"""
import tkinter as tk
from datetime import datetime
from tkinter import ttk

import insights

from .. import theme
from ..widgets import add_row, make_table
from .base import BaseTab

KINDS = ("links", "records", "sms", "emails")
KIND_NAMES = {"links": "Links created", "records": "Fake records", "sms": "SMS sent", "emails": "Emails sent"}
STAT_CARDS = (("links", "Short links"), ("clicks", "Total clicks"), ("records", "Fake records"),
              ("sms", "SMS messages"), ("emails", "Emails"))
FEED_NAMES = {"link": "Link", "records": "Records", "sms": "SMS", "email": "Email"}


def nice_scale(peak):
    """Pick a tidy top value and grid step for a chart whose tallest bar is `peak` (never more than 5 steps).

    The step follows 1, 2, 5, 10, 20, 50, 100 ... and the top is `peak` rounded up to a whole step.
    """
    magnitude = 1
    while True:
        for base in (1, 2, 5):
            step = base * magnitude
            if peak <= step * 5:
                return -(-peak // step) * step, step
        magnitude *= 10


class ActivityChart(tk.Canvas):
    """Stacked bars: one column per day, one colour per kind of activity. Redraws itself when resized."""
    LEFT, RIGHT, TOP, BOTTOM = 38, 14, 14, 30

    def __init__(self, master):
        super().__init__(master, height=170, background=theme.SURFACE, highlightthickness=0)
        self.series = []
        self.bind("<Configure>", lambda _e: self.draw())

    def set_data(self, series):
        self.series = series
        self.draw()

    def draw(self):
        self.delete("all")
        width, height = self.winfo_width(), self.winfo_height()
        if width < 80 or height < 80:
            return
        totals = [sum(day[kind] for kind in KINDS) for day in self.series]
        if not any(totals):
            self.create_text(width / 2, height / 2, text="No activity in the last 7 days yet",
                             fill=theme.MUTED, font=theme.font(10))
            return
        top, step = nice_scale(max(totals))
        left, right = self.LEFT, width - self.RIGHT
        upper, lower = self.TOP, height - self.BOTTOM
        for value in range(0, top + 1, step):                       # grid lines and the numbers on the left
            y = lower - (lower - upper) * value / top
            self.create_line(left, y, right, y, fill="#eceff3")
            self.create_text(left - 8, y, text=str(value), anchor="e", fill=theme.MUTED, font=theme.font(8))
        slot = (right - left) / len(self.series)
        bar = min(slot * 0.55, 54)
        for index, day in enumerate(self.series):
            x0 = left + index * slot + (slot - bar) / 2
            y = lower
            for kind in KINDS:
                if day[kind]:
                    rise = (lower - upper) * day[kind] / top
                    self.create_rectangle(x0, y - rise, x0 + bar, y, fill=theme.CHART_COLORS[kind], outline="white")
                    y -= rise
            label = datetime.strptime(day["day"], "%Y-%m-%d").strftime("%a %d")
            self.create_text(x0 + bar / 2, lower + 14, text=label, fill=theme.MUTED, font=theme.font(8))


class OverviewTab(BaseTab):
    def __init__(self, master, db, user_id, on_change):
        super().__init__(master, db, user_id, on_change)
        self.numbers = {key: tk.StringVar(value="0") for key, _name in STAT_CARDS}

        cards = ttk.Frame(self)
        cards.pack(fill="x")
        for column, (key, name) in enumerate(STAT_CARDS):
            card = ttk.Frame(cards, style="Card.TFrame", padding=(16, 12))
            card.grid(row=0, column=column, sticky="nsew", padx=(0 if column == 0 else 8, 0))
            cards.columnconfigure(column, weight=1, uniform="stat")
            ttk.Label(card, textvariable=self.numbers[key], style="StatNumber.TLabel").pack(anchor="w")
            ttk.Label(card, text=name, style="StatName.TLabel").pack(anchor="w")

        chart_card = ttk.Frame(self, style="Card.TFrame", padding=(16, 12))
        chart_card.pack(fill="x", pady=(10, 8))
        ttk.Label(chart_card, text="Last 7 days", style="Card.TLabel", font=theme.font(11, "bold")).pack(anchor="w")
        self.chart = ActivityChart(chart_card)
        self.chart.pack(fill="x", pady=(6, 4))
        legend = ttk.Frame(chart_card, style="Card.TFrame")
        legend.configure(borderwidth=0)
        legend.pack(anchor="w")
        for kind in KINDS:
            tk.Label(legend, text="\u25a0", fg=theme.CHART_COLORS[kind], bg=theme.SURFACE,
                     font=theme.font(11)).pack(side="left")
            ttk.Label(legend, text=KIND_NAMES[kind], style="CardMuted.TLabel").pack(side="left", padx=(2, 14))

        lists = ttk.Frame(self)
        lists.pack(fill="both", expand=True)
        lists.columnconfigure(0, weight=2, uniform="lists")
        lists.columnconfigure(1, weight=3, uniform="lists")
        lists.rowconfigure(1, weight=1)
        ttk.Label(lists, text="Most clicked links", style="Heading.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(lists, text="Recent activity", style="Heading.TLabel").grid(row=0, column=1, sticky="w", padx=(10, 0))
        top_table, self.top_tree = make_table(lists, [("code", "Code"), ("clicks", "Clicks"), ("url", "Original URL")],
                                              [70, 55, 200])
        feed_table, self.feed_tree = make_table(lists, [("kind", "Type"), ("detail", "What happened"), ("at", "When")],
                                                [70, 330, 140])
        top_table.grid(row=1, column=0, sticky="nsew", pady=(4, 0))
        feed_table.grid(row=1, column=1, sticky="nsew", padx=(10, 0), pady=(4, 0))
        for tree in (self.top_tree, self.feed_tree):
            tree.configure(height=6)
        self.refresh()

    def refresh(self):
        data = insights.overview(self.db, self.user_id)
        for key, _name in STAT_CARDS:
            self.numbers[key].set(f"{data['totals'][key]:,}")
        self.chart.set_data(data["activity"])
        self.top_tree.delete(*self.top_tree.get_children())
        for link in data["top_links"]:
            add_row(self.top_tree, (link["short_code"], link["clicks"], link["original_url"]))
        if not data["top_links"]:
            self.top_tree.insert("", "end", values=("", "", "No clicked links yet"), tags=("muted",))
        self.feed_tree.delete(*self.feed_tree.get_children())
        for item in data["recent"]:
            add_row(self.feed_tree, (FEED_NAMES[item["kind"]], item["detail"], item["at"]))
        if not data["recent"]:
            self.feed_tree.insert("", "end", values=("", "Nothing yet. Shorten a link or send a message!", ""),
                                  tags=("muted",))
