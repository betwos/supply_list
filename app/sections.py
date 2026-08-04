"""Routing an item to a store section.

Why sections instead of real aisle numbers: Walmart's API does not return
aisle numbers, and the public product page only shows a real aisle label once
a store is pinned in a live browser session -- which trips their anti-bot wall
and, even when it works, usually returns nothing. Grouping by product category
gives a reliable, no-scraping walking order that maps closely to how a store
is laid out.
"""

# Store sections in the order you'd realistically walk them, each with the
# keywords that route an item here. Checked top-to-bottom, first match wins,
# so more specific sections (bags, art) sit above the generic ones (writing,
# paper) to catch phrases like "pencil case" or "construction paper" before
# the bare words "pencil"/"paper" grab them.
SECTIONS = [
    ("Bags & Storage",
     ["backpack", "pencil box", "pencil case", "pencil pouch", "lunch box",
      "lunch bag", "tote", "duffel", "storage box", "storage bin"]),
    ("Art & Craft",
     ["glue", "scissor", "construction paper", "paint", "brush", "clay",
      "playdough", "play-doh", "craft", "marker", "crayon", "colored pencil",
      "watercolor", "chalk", "easel"]),
    ("Folders & Binders",
     ["folder", "binder", "divider", "portfolio", "sheet protector",
      "page protector", "report cover"]),
    ("Paper & Notebooks",
     ["notebook", "composition", "index card", "sticky note", "post-it",
      "notepad", "note pad", "loose leaf", "loose-leaf", "filler paper",
      "cardstock", "card stock", "journal", "graph paper", "legal pad",
      "paper"]),
    ("Writing & Highlighters",
     ["pencil", "pen", "highlighter", "ink", "lead", "stylus"]),
    ("Desk Accessories",
     ["eraser", "ruler", "sharpener", "stapler", "staple", "paper clip",
      "binder clip", "clip", "calculator", "protractor", "compass", "tape",
      "rubber band", "hole punch", "correction"]),
    ("Other", []),
]


def classify_section(text: str) -> tuple[str, int]:
    """Return (section_name, walk_order_index) for a piece of text."""
    t = (text or "").lower()
    for i, (name, keywords) in enumerate(SECTIONS):
        if any(k in t for k in keywords):
            return name, i
    return SECTIONS[-1][0], len(SECTIONS) - 1  # "Other"
