"""One look for the whole workbook. Blue text is an input, black is a formula."""
FONT, ACCENT, SOFT, LINE = "Calibri", "#0057D9", "#EAF1FC", "#C9D6EA"
AMOUNT, PERCENT, DAY = '#,##0;(#,##0);"-"', '0%;-0%;"-"', "dd.mm.yyyy"

CELL = {"bottom": 1, "bottom_color": LINE}
STYLES = {
    "title": {"bold": True, "font_size": 18, "font_color": ACCENT},
    "section": {"bold": True, "font_size": 13, "bottom": 2, "bottom_color": ACCENT},
    "small": {"font_color": "#5B6472"},
    "head": {"bold": True, "font_color": "#FFFFFF", "bg_color": ACCENT, "text_wrap": True, "valign": "vcenter"},
    "head_num": {"bold": True, "font_color": "#FFFFFF", "bg_color": ACCENT, "text_wrap": True, "valign": "vcenter", "align": "right"},
    "head_note": {"bold": True, "font_color": "#FFFFFF", "bg_color": ACCENT, "valign": "vcenter", "indent": 1},
    "note": {"font_color": "#5B6472", "indent": 1},
    "plain": {},
    "months": CELL | {"num_format": "0.0"},
    "text": CELL, "wrap": CELL | {"text_wrap": True, "valign": "top"},
    "num": CELL | {"num_format": AMOUNT}, "pct": CELL | {"num_format": PERCENT}, "day": CELL | {"num_format": DAY},
    "rate": CELL | {"num_format": "0.0000%"},
    "input": CELL | {"num_format": AMOUNT, "font_color": "#0000FF"},
    "input_rate": CELL | {"num_format": "0.00%", "font_color": "#0000FF"},
    "plan": CELL | {"num_format": AMOUNT, "font_color": "#0000FF", "bg_color": "#FFF9DB"},
    "crore": CELL | {"num_format": "0.00"},
    "int": CELL | {"num_format": "0"},
    "total": {"bold": True, "bg_color": SOFT, "top": 1, "bottom": 1},
    "total_num": {"bold": True, "bg_color": SOFT, "top": 1, "bottom": 1, "num_format": AMOUNT},
    "total_pct": {"bold": True, "bg_color": SOFT, "top": 1, "bottom": 1, "num_format": PERCENT},
    "alert": {"font_color": "#C00000", "bold": True},
}
