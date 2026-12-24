"""Minimal in-place XML cell editor for an unpacked xlsx (keeps pivots, charts, links)."""
import re
from lxml import etree

NS = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
N = '{%s}' % NS


def col2n(c):
    n = 0
    for ch in c:
        n = n * 26 + ord(ch) - 64
    return n


def split(ref):
    m = re.match(r'([A-Z]+)(\d+)$', ref)
    return m.group(1), int(m.group(2))


class SST:
    def __init__(self, path):
        self.path = path
        self.tree = etree.parse(path)
        self.root = self.tree.getroot()

    def add(self, text):
        si = etree.SubElement(self.root, N + 'si')
        t = etree.SubElement(si, N + 't')
        t.text = text
        if text != text.strip() or '\n' in text:
            t.set('{http://www.w3.org/XML/1998/namespace}space', 'preserve')
        n = len(self.root.findall(N + 'si'))
        self.root.set('uniqueCount', str(n))
        self.root.set('count', str(int(self.root.get('count', n)) + 1))
        return n - 1

    def save(self):
        self.tree.write(self.path, xml_declaration=True, encoding='UTF-8', standalone=True)


class Sheet:
    def __init__(self, path, sst):
        self.path, self.sst = path, sst
        self.tree = etree.parse(path)
        self.sd = self.tree.getroot().find(N + 'sheetData')

    def _row(self, r):
        rows = self.sd.findall(N + 'row')
        for row in rows:
            rn = int(row.get('r'))
            if rn == r:
                return row
            if rn > r:
                new = etree.Element(N + 'row', r=str(r))
                row.addprevious(new)
                return new
        new = etree.SubElement(self.sd, N + 'row', r=str(r))
        return new

    def cell(self, ref, create=True):
        c, r = split(ref)
        row = self._row(r)
        for el in row.findall(N + 'c'):
            if el.get('r') == ref:
                return el
            if col2n(split(el.get('r'))[0]) > col2n(c):
                if not create:
                    return None
                new = etree.Element(N + 'c', r=ref)
                el.addprevious(new)
                return new
        if not create:
            return None
        return etree.SubElement(row, N + 'c', r=ref)

    def style(self, ref):
        el = self.cell(ref, create=False)
        return el.get('s') if el is not None else None

    def _reset(self, el, style):
        for ch in list(el):
            el.remove(ch)
        for a in ('t',):
            if a in el.attrib:
                del el.attrib[a]
        if style is not None:
            el.set('s', str(style))

    def num(self, ref, v, style=None):
        el = self.cell(ref)
        self._reset(el, style)
        etree.SubElement(el, N + 'v').text = repr(v) if isinstance(v, float) else str(v)

    def formula(self, ref, f, style=None):
        el = self.cell(ref)
        self._reset(el, style)
        etree.SubElement(el, N + 'f').text = f.lstrip('=')

    def text(self, ref, s, style=None):
        el = self.cell(ref)
        self._reset(el, style)
        el.set('t', 's')
        etree.SubElement(el, N + 'v').text = str(self.sst.add(s))

    def blank(self, ref, style=None):
        el = self.cell(ref)
        self._reset(el, style)

    def snapshot(self, ref):
        el = self.cell(ref, create=False)
        if el is None:
            return None
        return etree.fromstring(etree.tostring(el))

    def put(self, ref, snap):
        el = self.cell(ref)
        self._reset(el, None)
        for k in list(el.attrib):
            if k != 'r':
                del el.attrib[k]
        if snap is None:
            return
        for k, v in snap.attrib.items():
            if k != 'r':
                el.set(k, v)
        for ch in snap:
            el.append(ch)

    def add_merge(self, ref):
        mc = self.tree.getroot().find(N + 'mergeCells')
        etree.SubElement(mc, N + 'mergeCell', ref=ref)
        mc.set('count', str(len(mc)))

    def save(self):
        self.tree.write(self.path, xml_declaration=True, encoding='UTF-8', standalone=True)
