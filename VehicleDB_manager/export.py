"""표를 엑셀로, 표와 그래프를 PDF로 내보낸다."""
from __future__ import annotations

import io
import os
from pathlib import Path
from typing import Callable, List, Optional

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from . import csvgraph
from .db import COLUMNS

NAVY = "12355B"


def _cell(v):
    return v.isoformat() if hasattr(v, "isoformat") else ("" if v is None else v)


def export_excel(path: str, rows: List[dict], issues: List) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "vehicle2"
    ws.append(COLUMNS)
    for r in rows:
        ws.append([_cell(r.get(c)) for c in COLUMNS])
    _style(ws, [8, 12, 12, 18, 14, 16, 12, 18, 46, 46, 70])
    ws2 = wb.create_sheet("점검")
    ws2.append(["수준", "id", "내용", "위치"])
    for i in issues:
        ws2.append([i.level, str(i.vid), i.message, i.path])
    _style(ws2, [8, 8, 70, 70])
    wb.save(path)


def _style(ws, widths):
    head = PatternFill("solid", fgColor=NAVY)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = head
        c.alignment = Alignment(horizontal="center")
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"


FONT_FILES = [
    r"C:\Windows\Fonts\malgun.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
]


def _register_font() -> str:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    for f in FONT_FILES:
        if os.path.exists(f):
            try:
                pdfmetrics.registerFont(TTFont("KR", f, subfontIndex=0) if f.lower().endswith(".ttc") else TTFont("KR", f))
                return "KR"
            except Exception:  # noqa: BLE001
                continue
    return "Helvetica"


def export_pdf(path: str, rows: List[dict], issues: List, with_graphs: bool = False,
               load_dataset: Optional[Callable[[dict], tuple]] = None, today_text: str = "") -> None:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle, PageBreak

    font = _register_font()
    navy = colors.HexColor("#" + NAVY)
    h1 = ParagraphStyle("h1", fontName=font, fontSize=18, textColor=navy, leading=24)
    h2 = ParagraphStyle("h2", fontName=font, fontSize=12, textColor=navy, leading=18, spaceBefore=8)
    body = ParagraphStyle("b", fontName=font, fontSize=8.5, leading=12)

    doc = SimpleDocTemplate(path, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm,
                            topMargin=16 * mm, bottomMargin=18 * mm, title="차량 DB 보고서")

    def footer(canvas, d):
        canvas.setFont(font, 8)
        canvas.drawCentredString(A4[0] / 2, 10 * mm, str(canvas.getPageNumber()))

    story = [Paragraph("차량 데이터베이스 보고서", h1), Paragraph(today_text, body), Spacer(1, 6)]
    cols = ["id", "차량명", "제조사", "대상", "구분", "DBC", "평가일", "차수", "폴더명"]
    data = [cols] + [[str(_cell(r.get(c))) for c in cols] for r in rows]
    widths = [11 * mm, 16 * mm, 14 * mm, 23 * mm, 17 * mm, 17 * mm, 17 * mm, 16 * mm, 49 * mm]
    t = Table([[Paragraph(str(x), body) for x in row] for row in data], colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8eef7")),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c9d3e2")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    story += [t]
    story += [Paragraph(f"점검 결과 ({len(issues)}건)", h2)]
    if issues:
        idata = [["수준", "id", "내용"]] + [[i.level, i.vid, i.message] for i in issues]
        it = Table([[Paragraph(str(x), body) for x in row] for row in idata],
                   colWidths=[14 * mm, 14 * mm, 152 * mm], repeatRows=1)
        it.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#fff4e5")),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#f3c889")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        story.append(it)
    else:
        story.append(Paragraph("경고·오류가 없습니다.", body))

    if with_graphs and load_dataset is not None:
        for r in rows:
            try:
                label, df = load_dataset(r)
                spec = csvgraph.default_spec(df)
                png = csvgraph.png_bytes([(label, df)], spec, f"id {r['id']}  {r.get('폴더명', '')[5:]}")
            except Exception:  # noqa: BLE001
                continue
            story.append(PageBreak() if False else Spacer(1, 8))
            story.append(KeepTogether([Paragraph(f"id {r['id']} 그래프", h2),
                                       Image(io.BytesIO(png), width=170 * mm, height=170 * mm * 4.4 / 8)]))
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
