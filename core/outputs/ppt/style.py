"""The look of the decks, and small helpers over python-pptx. Charts and tables stay native, so they can be edited."""
import re

from lxml import etree
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION, XL_TICK_LABEL_POSITION
from pptx.enum.dml import MSO_THEME_COLOR as T
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml import parse_xml
from pptx.oxml.ns import nsdecls, qn
from pptx.util import Emu, Inches, Pt

WIDE, HIGH, LEFT, FULL = 13.333, 7.5, 0.6, 12.13
COLOURS = dict(dk1="0F172A", lt1="FFFFFF", dk2="082758", lt2="EAF1FC", accent1="0057D9", accent2="B9CDEE", accent3="F59E0B",
               accent4="0D9488", accent5="7C3AED", accent6="B91C1C", hlink="0057D9", folHlink="5B6474")
MUTED = RGBColor(0x5B, 0x64, 0x74)
TABLE = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"  # no style, no grid
BAR, COLUMN, STACK = XL_CHART_TYPE.BAR_CLUSTERED, XL_CHART_TYPE.COLUMN_CLUSTERED, XL_CHART_TYPE.COLUMN_STACKED


def _place(shape, x, y, w, h):
    shape.left, shape.top, shape.width, shape.height = (Inches(v) for v in (x, y, w, h))


def new_deck(footer: str, title: str):
    """An empty wide deck with two layouts, a title page and a page with a title."""
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(WIDE), Inches(HIGH)
    prs.core_properties.title, prs.core_properties.author = title, "F&A, CIIE Initiatives"
    master = prs.slide_master
    theme = master.part.part_related_by(RT.THEME)
    root = etree.fromstring(theme.blob)
    root.set("name", "Budget Vs Actual")
    for name, value in COLOURS.items():
        slot = root.find(f".//{qn('a:clrScheme')}/{qn('a:' + name)}")
        for old in list(slot):
            slot.remove(old)
        etree.SubElement(slot, qn("a:srgbClr")).set("val", value)
    theme._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)

    keep = {"Title Slide", "Title Only"}
    for layout in list(prs.slide_layouts):
        if layout.name not in keep:
            prs.slide_layouts.remove(layout)
    for part in (master, *prs.slide_layouts):
        for shape in list(part.placeholders):
            if shape.placeholder_format.type in (13, 15, 16):  # slide number, footer and date of the default template
                shape._element.getparent().remove(shape._element)
            elif shape.placeholder_format.type in (1, 3) or shape.placeholder_format.idx == 0:
                _place(shape, LEFT, 0.4, FULL, 0.95)
            else:
                _place(shape, LEFT, 1.6, FULL, 5.2)
    cover, page = prs.slide_layouts.get_by_name("Title Slide"), prs.slide_layouts.get_by_name("Title Only")
    style = master._element.find(f".//{qn('p:titleStyle')}/{qn('a:lvl1pPr')}")
    style.set("algn", "l")
    run = style.find(qn("a:defRPr"))
    run.set("sz", "2800")
    run.set("b", "1")
    for shape in (*master.placeholders, *page.placeholders):
        if shape.placeholder_format.idx == 0:
            shape.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
            shape.text_frame.margin_left = 0
    cover.background.fill.solid()
    cover.background.fill.fore_color.theme_color = T.TEXT_2
    for shape in cover.placeholders:
        first = shape.placeholder_format.idx == 0
        _place(shape, 0.9, 2.3 if first else 4.1, 11.5, 1.7 if first else 1.4)
        shape.text_frame.vertical_anchor = MSO_ANCHOR.BOTTOM if first else MSO_ANCHOR.TOP
        body = shape._element.txBody
        old = body.find(qn("a:lstStyle"))
        new = parse_xml(f'<a:lstStyle {nsdecls("a")}><a:lvl1pPr marL="0" indent="0" algn="l"><a:buNone/><a:defRPr sz="{4400 if first else 2000}" '
                        f'b="{int(first)}"><a:solidFill><a:schemeClr val="{"bg1" if first else "accent2"}"/></a:solidFill></a:defRPr></a:lvl1pPr></a:lstStyle>')
        body.replace(old, new)
    tree = page.shapes._spTree  # text on the layout, so it is the same on every page
    for n, (x, w, align, inner) in enumerate((
            (LEFT, 9, "l", f"<a:r><a:rPr lang='en-IN' sz='1000'>{{c}}</a:rPr><a:t>{footer.replace('&', '&amp;')}</a:t></a:r>"),
            (11.73, 1, "r", "<a:fld id='{{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}}' type='slidenum'><a:rPr lang='en-IN' sz='1000'>{c}</a:rPr><a:t>1</a:t></a:fld>"))):
        colour = "<a:solidFill><a:srgbClr val='5B6474'/></a:solidFill>"
        tree.append(parse_xml(
            f"<p:sp {nsdecls('p', 'a')}><p:nvSpPr><p:cNvPr id='{90 + n}' name='{'Footer' if n == 0 else 'Page number'}'/><p:cNvSpPr txBox='1'/><p:nvPr userDrawn='1'/>"
            f"</p:nvSpPr><p:spPr><a:xfrm><a:off x='{Inches(x)}' y='{Inches(7.0)}'/><a:ext cx='{Inches(w)}' cy='{Inches(0.3)}'/></a:xfrm>"
            f"<a:prstGeom prst='rect'><a:avLst/></a:prstGeom><a:noFill/></p:spPr><p:txBody><a:bodyPr lIns='0' rIns='0' tIns='0' bIns='0' anchor='ctr'/>"
            f"<a:p><a:pPr algn='{align}'/>{inner.format(c=colour)}</a:p></p:txBody></p:sp>"))
    return prs


def cover(prs, title: str, under: str):
    s = prs.slides.add_slide(prs.slide_layouts.get_by_name("Title Slide"))
    s.shapes.title.text = title
    s.placeholders[1].text = under
    return s


def page(prs, title: str):
    s = prs.slides.add_slide(prs.slide_layouts.get_by_name("Title Only"))
    s.shapes.title.text = title
    return s


def write(slide, name: str, paragraphs: list[str], x, y, w, h, size=16, muted=False, bold=False, gap=10):
    box = slide.shapes.add_textbox(*(Inches(v) for v in (x, y, w, h)))
    box.name = name
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    for n, text in enumerate(paragraphs):
        p = tf.paragraphs[0] if n == 0 else tf.add_paragraph()
        p.space_after = Pt(gap)
        r = p.add_run()
        r.text, r.font.size, r.font.bold = text, Pt(size), bold
        if muted:
            r.font.color.rgb = MUTED
        else:
            r.font.color.theme_color = T.TEXT_1
    return box


def fit(paragraphs: list[str], width: float, height: float, size: int = 16, least: int = 14, gap: int = 10) -> tuple[list[str], int]:
    """The largest size at which the text fits, by a safe count of letters. What does not fit even at the least size is left out."""
    def need(items, pt):
        per_line = width * 72 / (pt * 0.48)
        return sum(-(-len(t) // per_line) * pt * 1.2 + gap for t in items) / 72
    items = list(paragraphs)
    while items:
        for pt in range(size, least - 1, -1):
            if need(items, pt) <= height:
                return items, pt
        items.pop()
    return [], size


def stat(slide, label: str, value: str, x, y, w, strong=False):
    card = slide.shapes.add_shape(1, *(Inches(v) for v in (x, y, w, 1.35)))
    card.name = label
    card._element.find(qn('p:style')).find(qn('a:effectRef')).set("idx", "0")
    card.line.fill.background()
    card.fill.solid()
    card.fill.fore_color.theme_color = T.ACCENT_1 if strong else T.BACKGROUND_2
    tf = card.text_frame
    tf.word_wrap, tf.vertical_anchor = True, MSO_ANCHOR.MIDDLE
    tf.margin_left = tf.margin_right = Inches(0.15)
    for n, (text, size) in enumerate(((value, 24), (label, 13))):
        p = tf.paragraphs[0] if n == 0 else tf.add_paragraph()
        p.alignment = PP_ALIGN.LEFT
        r = p.add_run()
        r.text, r.font.size, r.font.bold = text, Pt(size), n == 0
        r.font.color.theme_color = T.BACKGROUND_1 if strong else T.TEXT_1


def _line(tc, colour: str, width: int):
    pr = tc.get_or_add_tcPr()
    line = parse_xml(f'<a:lnB {nsdecls("a")} w="{width}"><a:solidFill><a:schemeClr val="{colour}"/></a:solidFill></a:lnB>')
    pr.insert(0, line)


def table(slide, name: str, rows: list[list[str]], x, y, widths: list[float], total=False, size=13, row=0.36, text=1, alert=()):
    """rows[0] is the header. text: how many columns from the left are text. alert: (row, column) to show in red."""
    frame = slide.shapes.add_table(len(rows), len(widths), Inches(x), Inches(y), Inches(sum(widths)), Inches(row * len(rows)))
    frame.name = name
    t = frame.table
    t._tbl.tblPr.find(qn("a:tableStyleId")).text = TABLE
    t.horz_banding = False
    for c, w in enumerate(widths):
        t.columns[c].width = Inches(w)
    for r, values in enumerate(rows):
        t.rows[r].height = Inches(row)
        last = total and r == len(rows) - 1
        for c, value in enumerate(values):
            cell = t.cell(r, c)
            cell.margin_top = cell.margin_bottom = Inches(0.03)
            cell.margin_left = cell.margin_right = Inches(0.08)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            p = cell.text_frame.paragraphs[0]
            p.alignment = PP_ALIGN.LEFT if c < text else PP_ALIGN.RIGHT
            run = p.add_run()
            run.text, run.font.size, run.font.bold = value, Pt(size), r == 0 or last
            run.font.color.theme_color = T.BACKGROUND_1 if r == 0 else T.ACCENT_6 if (r, c) in alert else T.TEXT_1
            if r == 0 or last:
                cell.fill.solid()
                cell.fill.fore_color.theme_color = T.ACCENT_1 if r == 0 else T.BACKGROUND_2
            if r:
                _line(cell._tc, "accent2", 6350)
    return t


def chart(slide, name: str, kind, categories: list[str], series: list[tuple[str, list[float], object]], x, y, w, h, form='0.0', size=12, gap=60):
    """Native chart with data labels, so the value axis is left out."""
    data = CategoryChartData(number_format=form)
    data.categories = categories
    for label, values, _ in series:
        data.add_series(label, values)
    frame = slide.shapes.add_chart(kind, *(Inches(v) for v in (x, y, w, h)), data)
    frame.name = name
    frame._element.nvGraphicFramePr.cNvPr.set("descr", name)
    c = frame.chart
    c.has_title = False
    c.font.size = Pt(size)
    c.font.color.theme_color = T.TEXT_1
    c.has_legend = len(series) > 1
    if c.has_legend:
        c.legend.position, c.legend.include_in_layout = XL_LEGEND_POSITION.TOP, False
    c.value_axis.visible = False
    c.value_axis.has_major_gridlines = False
    every = [v for _, vs, _ in series for v in vs]
    if kind != STACK and min(every) < 0:  # room below the bars, so a label does not run into the month
        c.value_axis.minimum_scale = min(every) - 0.15 * (max(0, *every) - min(every))
    c.category_axis.format.line.color.theme_color = T.ACCENT_2
    c.category_axis.has_major_gridlines = False
    c.category_axis.tick_label_position = XL_TICK_LABEL_POSITION.LOW
    if kind == BAR:
        c.category_axis.reverse_order = True
    plot = c.plots[0]
    plot.gap_width, plot.overlap = gap, 100 if kind == STACK else 0
    plot.has_data_labels = True
    labels = plot.data_labels
    labels.number_format, labels.number_format_is_linked, labels.show_value = form, False, True
    if kind != STACK:
        labels.position = XL_LABEL_POSITION.OUTSIDE_END
    for s, (_, _, colour) in zip(plot.series, series):
        s.format.fill.solid()
        s.format.fill.fore_color.theme_color = colour
        s.invert_if_negative = False
    return c


def texts(prs) -> list[str]:
    """Every text of a deck, tables included."""
    out = []
    for s in prs.slides:
        for shape in s.shapes:
            if shape.has_text_frame:
                out += [p.text for p in shape.text_frame.paragraphs if p.text]
            elif shape.has_table:
                out += [c.text for r in shape.table.rows for c in r.cells if c.text]
    return [re.sub(r"\s+", " ", x) for x in out]
