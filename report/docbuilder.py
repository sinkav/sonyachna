"""Допоміжні функції для збирання звіту у форматі .docx (python-docx).

Оформлення за типовими вимогами до курсових робіт (ДСТУ 3008:2015):
A4, Times New Roman 14 пт, міжрядковий інтервал 1,5, абзацний відступ 1,25 см,
поля: ліве 30 мм, праве 10 мм, верхнє та нижнє 20 мм.
"""

import copy
import re
import subprocess
import tempfile
import zipfile
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_COLOR_INDEX, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

FONT = "Times New Roman"
M_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"

_math_cache: dict[tuple[str, bool], str] = {}


def latex_to_omml(latex: str, display: bool = False) -> str:
    """Перетворює LaTeX-формулу на XML рівняння Word (OMML) через pandoc."""
    key = (latex, display)
    # багатолітерні позначення (GHI, POA, STC…) – прямим шрифтом
    latex = re.sub(r"(?<![\\A-Za-z])(GHI|DNI|DHI|POA|STC|CAPEX|OPEX|LCOE|NPV|PR|DC0|DC|AC|inv|nom|ref|net|sc|ок)(?![A-Za-z])",
                   r"\\mathrm{\1}", latex)
    if key in _math_cache:
        return _math_cache[key]
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "m.docx"
        subprocess.run(
            ["pandoc", "-f", "markdown", "-o", str(out)],
            input=f"${latex}$", text=True, check=True,
        )
        xml = zipfile.ZipFile(out).read("word/document.xml").decode("utf-8")
    m = re.search(r"<m:oMath>.*?</m:oMath>", xml, re.S)
    if not m:
        raise ValueError(f"pandoc не повернув формулу для: {latex}")
    omml = m.group(0).replace("<m:oMath>", f'<m:oMath xmlns:m="{M_NS}" xmlns:w="{W_NS}">', 1)
    _math_cache[key] = omml
    return omml


class Report:
    """Збирач документа з автоматичною нумерацією рисунків, таблиць, формул."""

    def __init__(self, labels: dict[str, str] | None = None, values: dict[str, str] | None = None):
        self.doc = Document()
        self.labels_in = labels or {}  # мітки з попереднього проходу
        self.labels: dict[str, str] = {}
        self.values = values or {}
        self.chapter = 0
        self.fig_n = self.tab_n = self.eq_n = 0
        self.headings: list[tuple[int, str]] = []  # для змісту
        self.counts = {"fig": 0, "tab": 0}
        self._setup()

    # ---------- оформлення ----------
    def _setup(self):
        sec = self.doc.sections[0]
        sec.page_height, sec.page_width = Cm(29.7), Cm(21.0)
        sec.left_margin, sec.right_margin = Cm(3.0), Cm(1.0)
        sec.top_margin, sec.bottom_margin = Cm(2.0), Cm(2.0)
        sec.header_distance = Cm(1.0)
        sec.different_first_page_header_footer = True

        styles = self.doc.styles
        normal = styles["Normal"]
        self._font(normal, 14)
        pf = normal.paragraph_format
        pf.line_spacing = 1.5
        pf.first_line_indent = Cm(1.25)
        pf.space_before = pf.space_after = Pt(0)
        pf.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        pf.widow_control = True

        for name, size in [("Heading 1", 14), ("Heading 2", 14), ("Heading 3", 14)]:
            st = styles[name]
            self._font(st, size, bold=True)
            st.font.color.rgb = None
            st.font.italic = False
            spf = st.paragraph_format
            spf.line_spacing = 1.5
            spf.keep_with_next = True
            spf.space_after = Pt(12)
            if name == "Heading 1":
                spf.alignment = WD_ALIGN_PARAGRAPH.CENTER
                spf.first_line_indent = Cm(0)
                spf.space_before = Pt(0)
                spf.page_break_before = True
                st.font.all_caps = True
            else:
                spf.alignment = WD_ALIGN_PARAGRAPH.LEFT
                spf.first_line_indent = Cm(1.25)
                spf.space_before = Pt(12)

        cap = styles.add_style("Caption UA", 1)
        cap.base_style = normal
        self._font(cap, 14)
        cap.paragraph_format.first_line_indent = Cm(0)
        cap.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER

        tbl = styles.add_style("Table Text", 1)
        tbl.base_style = normal
        self._font(tbl, 12)
        tbl.paragraph_format.first_line_indent = Cm(0)
        tbl.paragraph_format.line_spacing = 1.0
        tbl.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER

        code = styles.add_style("Code", 1)
        code.base_style = normal
        self._font(code, 10, name="Courier New")
        code.paragraph_format.first_line_indent = Cm(0)
        code.paragraph_format.line_spacing = 1.0
        code.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT

        # Нумерація сторінок угорі праворуч, крім титульної
        header = sec.header
        p = header.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        p.paragraph_format.first_line_indent = Cm(0)
        self._field(p, "PAGE", "1")

        # Word оновить зміст при відкритті (кешований зміст уже заповнено)
        settings = self.doc.settings.element
        upd = OxmlElement("w:updateFields")
        upd.set(qn("w:val"), "true")
        settings.append(upd)
        lang = parse_xml(
            f'<w:lang xmlns:w="{W_NS}" w:val="uk-UA" w:eastAsia="uk-UA" w:bidi="ar-SA"/>'
        )
        rpr = styles["Normal"].element.get_or_add_rPr()
        rpr.append(lang)

    @staticmethod
    def _font(style, size, bold=False, name=FONT):
        style.font.name = name
        style.font.size = Pt(size)
        style.font.bold = bold
        rpr = style.element.get_or_add_rPr()
        rfonts = rpr.find(qn("w:rFonts"))
        if rfonts is None:
            rfonts = OxmlElement("w:rFonts")
            rpr.insert(0, rfonts)
        for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
            rfonts.set(qn(attr), name)
        for attr in ("w:asciiTheme", "w:hAnsiTheme", "w:cstheme", "w:eastAsiaTheme"):
            rfonts.attrib.pop(qn(attr), None)

    @staticmethod
    def _field(paragraph, instr: str, cached: str = ""):
        def fld(kind):
            r = OxmlElement("w:r")
            f = OxmlElement("w:fldChar")
            f.set(qn("w:fldCharType"), kind)
            r.append(f)
            return r

        paragraph._p.append(fld("begin"))
        r = OxmlElement("w:r")
        t = OxmlElement("w:instrText")
        t.set(qn("xml:space"), "preserve")
        t.text = f" {instr} "
        r.append(t)
        paragraph._p.append(r)
        paragraph._p.append(fld("separate"))
        paragraph.add_run(cached)
        paragraph._p.append(fld("end"))

    # ---------- текст ----------
    def sub(self, text: str) -> str:
        """Підставляє значення @ключ@ та посилання [[fig:мітка]]."""
        text = re.sub(r"@(\w+)@", lambda m: self.values.get(m.group(1), f"@{m.group(1)}@"), text)
        return re.sub(r"\[\[([\w:.-]+)\]\]", lambda m: self.labels_in.get(m.group(1), "?"), text)

    def _runs(self, p, text: str, bold=False, italic=False, highlight=False):
        """Додає текст із вбудованими формулами $...$ та **жирним**."""
        text = self.sub(text)
        for part in re.split(r"(\$[^$]+\$|\*\*[^*]+\*\*)", text):
            if not part:
                continue
            if part.startswith("$"):
                p._p.append(parse_xml(latex_to_omml(part[1:-1])))
            elif part.startswith("**"):
                r = p.add_run(part[2:-2])
                r.bold = True
            else:
                r = p.add_run(part)
                r.bold, r.italic = bold, italic
                if highlight:
                    r.font.highlight_color = WD_COLOR_INDEX.YELLOW

    def p(self, text: str = "", align=None, indent=True, bold=False, italic=False,
          highlight=False, keep_next=False, space_after=None, style=None):
        par = self.doc.add_paragraph(style=style)
        if align == "center":
            par.alignment = WD_ALIGN_PARAGRAPH.CENTER
        elif align == "left":
            par.alignment = WD_ALIGN_PARAGRAPH.LEFT
        elif align == "right":
            par.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        if not indent:
            par.paragraph_format.first_line_indent = Cm(0)
        if keep_next:
            par.paragraph_format.keep_with_next = True
        if space_after is not None:
            par.paragraph_format.space_after = Pt(space_after)
        self._runs(par, text, bold=bold, italic=italic, highlight=highlight)
        return par

    def bullets(self, items: list[str], numbered=False):
        """Перелік із дефісом (або 1), 2)…) за українською традицією."""
        for i, item in enumerate(items, 1):
            mark = f"{i}) " if numbered else "– "
            self.p(mark + item)

    def page_break(self):
        self.doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

    # ---------- структура ----------
    def h1(self, title: str, numbered=True, toc=True):
        if numbered:
            self.chapter += 1
            self.fig_n = self.tab_n = self.eq_n = 0
            text = f"РОЗДІЛ {self.chapter}\n{title}"
        else:
            text = title
        par = self.doc.add_paragraph(style="Heading 1")
        lines = text.split("\n")
        for i, line in enumerate(lines):
            run = par.add_run(line)
            if i < len(lines) - 1:
                run.add_break()
        if toc:
            self.headings.append((1, text.replace("\n", " ")))
        return par

    def h2(self, title: str, toc=True):
        par = self.doc.add_paragraph(style="Heading 2")
        par.add_run(title)
        if toc:
            self.headings.append((2, title))
        return par

    def _label(self, kind: str, key: str | None, n: int, prefix: str | None = None) -> str:
        num = f"{prefix or self._prefix()}.{n}"
        if key:
            self.labels[f"{kind}:{key}"] = num
        return num

    def _prefix(self) -> str:
        return str(self.chapter) if self.chapter else "0"

    def figure(self, path: Path, caption: str, key: str | None = None, width_cm=16.0, prefix=None):
        self.fig_n += 1
        self.counts["fig"] += 1
        num = self._label("fig", key, self.fig_n, prefix)
        par = self.doc.add_paragraph(style="Caption UA")
        par.paragraph_format.keep_with_next = True
        par.paragraph_format.space_before = Pt(6)
        par.add_run().add_picture(str(path), width=Cm(width_cm))
        cap = self.doc.add_paragraph(style="Caption UA")
        cap.paragraph_format.space_after = Pt(12)
        self._runs(cap, f"Рисунок {num} – {caption}")
        return num

    def table(self, caption: str, header: list[str], rows: list[list[str]],
              widths_cm: list[float], key: str | None = None, prefix=None, first_col_left=True):
        self.tab_n += 1
        self.counts["tab"] += 1
        num = self._label("tab", key, self.tab_n, prefix)
        cap = self.p(f"Таблиця {num} – {caption}", align="left", indent=False, keep_next=True)
        cap.paragraph_format.space_before = Pt(6)
        t = self.doc.add_table(rows=1, cols=len(header))
        t.style = "Table Grid"
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        t.autofit = False
        total = sum(widths_cm)
        tblpr = t._tbl.tblPr
        tblw = tblpr.find(qn("w:tblW"))
        if tblw is None:
            tblw = OxmlElement("w:tblW")
            tblpr.append(tblw)
        tblw.set(qn("w:w"), str(int(Cm(total).twips)))
        tblw.set(qn("w:type"), "dxa")
        layout = OxmlElement("w:tblLayout")
        layout.set(qn("w:type"), "fixed")
        tblpr.append(layout)
        for i, gc in enumerate(t._tbl.tblGrid.findall(qn("w:gridCol"))):
            gc.set(qn("w:w"), str(int(Cm(widths_cm[i]).twips)))
        for i, h in enumerate(header):
            cell = t.rows[0].cells[i]
            cell.width = Cm(widths_cm[i])
            cell.paragraphs[0].style = "Table Text"
            self._runs(cell.paragraphs[0], h, bold=True)
        # шапка повторюється на кожній сторінці
        trpr = t.rows[0]._tr.get_or_add_trPr()
        th = OxmlElement("w:tblHeader")
        th.set(qn("w:val"), "true")
        trpr.append(th)
        for row in rows:
            cells = t.add_row().cells
            for i, val in enumerate(row):
                cells[i].width = Cm(widths_cm[i])
                par = cells[i].paragraphs[0]
                par.style = "Table Text"
                if i == 0 and first_col_left:
                    par.alignment = WD_ALIGN_PARAGRAPH.LEFT
                self._runs(par, val)
        after = self.doc.add_paragraph()
        after.paragraph_format.line_spacing = 1.0
        return num

    def equation(self, latex: str, key: str | None = None):
        """Формула по центру з номером праворуч: (розділ.номер)."""
        self.eq_n += 1
        num = self._label("eq", key, self.eq_n)
        par = self.doc.add_paragraph()
        pf = par.paragraph_format
        pf.first_line_indent = Cm(0)
        pf.alignment = WD_ALIGN_PARAGRAPH.LEFT
        pf.space_before = pf.space_after = Pt(6)
        pf.tab_stops.add_tab_stop(Cm(8.0), WD_TAB_ALIGNMENT.CENTER)
        pf.tab_stops.add_tab_stop(Cm(17.0), WD_TAB_ALIGNMENT.RIGHT)
        par.add_run("\t")
        par._p.append(parse_xml(latex_to_omml(latex)))
        par.add_run(f"\t({num})")
        return num

    def where(self, items: list[tuple[str, str]]):
        """Пояснення символів після формули: «де X – …;»."""
        for i, (sym, desc) in enumerate(items):
            end = "." if i == len(items) - 1 else ";"
            prefix = "де " if i == 0 else ""
            par = self.p(f"{prefix}${sym}$ – {desc}{end}", indent=False)
            par.paragraph_format.left_indent = Cm(0 if i == 0 else 0.75)

    def code(self, text: str):
        for line in text.rstrip("\n").split("\n"):
            par = self.doc.add_paragraph(style="Code")
            par.add_run(line if line else " ")

    def toc(self, entries: list[tuple[int, str, str]]):
        """Зміст: поле TOC з уже заповненими рядками (з номерами сторінок)."""
        first = None
        for i, (level, text, page) in enumerate(entries):
            par = self.doc.add_paragraph()
            pf = par.paragraph_format
            pf.first_line_indent = Cm(0)
            pf.left_indent = Cm(0 if level == 1 else 0.5)
            pf.alignment = WD_ALIGN_PARAGRAPH.LEFT
            pf.line_spacing = 1.25
            pf.tab_stops.add_tab_stop(Cm(17.0), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
            if i == 0:
                first = par
                self._field_begin(par, 'TOC \\o "1-2" \\h \\z \\u')
            par.add_run(f"{text}\t{page}")
            if i == len(entries) - 1:
                end = OxmlElement("w:r")
                f = OxmlElement("w:fldChar")
                f.set(qn("w:fldCharType"), "end")
                end.append(f)
                par._p.append(end)
        return first

    @staticmethod
    def _field_begin(paragraph, instr):
        for kind, payload in [("begin", None), (None, instr), ("separate", None)]:
            r = OxmlElement("w:r")
            if kind:
                f = OxmlElement("w:fldChar")
                f.set(qn("w:fldCharType"), kind)
                r.append(f)
            else:
                t = OxmlElement("w:instrText")
                t.set(qn("xml:space"), "preserve")
                t.text = f" {payload} "
                r.append(t)
            paragraph._p.append(r)

    def save(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.doc.save(str(path))
