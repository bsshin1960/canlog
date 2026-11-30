"""그래프를 엑셀 파일로 저장한다.

- 시트 이름은 그래프(1), 그래프(2) … 이다. 같은 파일에 다시 저장하면 다음 번호의 시트가 추가된다.
- 각 시트에는 차트가 참조하는 값 표(첫 열 = X축, 다음 열 = 범례별 Y값)와 엑셀 자체 차트가 들어간다.
  그림이 아니라 엑셀 차트이므로 엑셀에서 값·색·제목을 그대로 고칠 수 있다.
- 범례별 색상·마커는 차트 자체에 들어 있고, 프로그램은 마지막 그래프 시트의 차트에서 다시 읽는다.
"""
from __future__ import annotations

import os
import re
from typing import Optional, Sequence, Tuple

import pandas as pd
from openpyxl import Workbook, load_workbook
from openpyxl.chart import BarChart, LineChart, Reference, ScatterChart, Series
from openpyxl.chart.marker import Marker
from openpyxl.chart.layout import Layout, ManualLayout
from openpyxl.chart.legend import Legend
from openpyxl.chart.axis import ChartLines
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.drawing.line import LineProperties
from openpyxl.drawing.spreadsheet_drawing import AbsoluteAnchor, AnchorMarker, OneCellAnchor
from openpyxl.drawing.xdr import XDRPoint2D, XDRPositiveSize2D
from openpyxl.chart.text import RichText, Text
from openpyxl.chart.title import Title
from openpyxl.drawing.text import CharacterProperties, Paragraph, ParagraphProperties, RegularTextRun
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from . import csvgraph

HEAD_FILL = PatternFill("solid", fgColor="D9D9D9")          # 첨부 양식: 흰색 배경 1 (15% 어둡게)
HEAD_FONT = Font(name="맑은 고딕", size=10, bold=True, color="12355B")
BODY_FONT = Font(name="맑은 고딕", size=10)
THIN = Side(style="thin", color="000000")
HAIR = Side(style="hair", color="000000")
TABLE_MIN_COLS = 6   # 첨부 양식: 값 표는 최소 A~F열
SHEET_RE = re.compile(r"^그래프\((\d+)\)$")
MARKER_BACK = {v: k for k, v in csvgraph.EXCEL_MARKER.items()}


def _hex(color: str) -> str:
    return color.lstrip("#").upper()


def _style_series(ser, st: dict, kind: str) -> None:
    color = _hex(st["color"])
    if kind == "bar":
        ser.graphicalProperties.solidFill = color  # 막대는 색상만으로 구분
        ser.graphicalProperties.line.solidFill = color
    else:
        ser.graphicalProperties.line.solidFill = color
        ser.graphicalProperties.line.width = 19050  # 1.5pt
        ser.marker = Marker(symbol=csvgraph.EXCEL_MARKER.get(st.get("marker"), "circle"), size=6)
        gp = GraphicalProperties(solidFill=color)
        gp.line.solidFill = color
        ser.marker.graphicalProperties = gp
        ser.smooth = False


def _next_sheet_name(wb) -> str:
    nums = [int(m.group(1)) for m in (SHEET_RE.match(n) for n in wb.sheetnames) if m]
    return f"그래프({max(nums, default=0) + 1})"


def _cell(ws, r, c, v, head=False, fmt=None):
    if isinstance(v, pd.Timestamp):
        v = v.to_pydatetime()
    cell = ws.cell(row=r, column=c, value=v)
    if fmt:
        cell.number_format = fmt
    return cell


def _format_table(ws, ncols: int, nrows: int) -> None:
    """첨부 양식의 표: 바깥 테두리 실선, 안쪽 가는 점선(hair), 1행은 회색 바탕·굵은 남색 글씨·가운데.
    테두리는 데이터가 있는 마지막 행까지만 긋는다."""
    for r in range(1, nrows + 1):
        for c in range(1, ncols + 1):
            cell = ws.cell(row=r, column=c)
            cell.border = Border(
                left=THIN if c == 1 else HAIR,
                right=THIN if c == ncols else HAIR,
                top=THIN if r == 1 else HAIR,
                bottom=THIN if r == nrows else HAIR,
            )
            if r == 1:
                cell.fill = HEAD_FILL
                cell.font = HEAD_FONT
                cell.alignment = Alignment(horizontal="center", vertical="center")
            else:
                cell.font = BODY_FONT


def _rich(text: str, size: int = None, bold: bool = None) -> Text:
    cp = CharacterProperties(sz=size, b=bold)
    return Text(rich=RichText(p=[Paragraph(pPr=ParagraphProperties(defRPr=cp), r=[RegularTextRun(rPr=cp, t=text)])]))


def _manual(x: float, y: float, w: float = None, h: float = None, inner: bool = False) -> Layout:
    return Layout(manualLayout=ManualLayout(layoutTarget="inner" if inner else None, xMode="edge", yMode="edge",
                                            x=x, y=y, w=w, h=h))


CHART_W_CM = 21.88
PAD = "\u00a0"


def _em(text: str) -> float:
    """글자 폭 추정(em): 한글·한자 1.0, 영문 대문자·숫자 약 0.6, 그 밖 0.5, 공백 0.3."""
    w = 0.0
    for ch in text:
        if ch in " \u00a0":
            w += 0.3
        elif ord(ch) > 0x2E80:
            w += 1.0
        elif ch.isupper() or ch.isdigit():
            w += 0.6
        else:
            w += 0.5
    return w


def _wide_title(title: str) -> str:
    """제목 상자와 글씨 사이 간격을 약 3mm로 맞추기 위해 글자 양옆에 줄바꿈 없는 공백을 1칸씩 둔다."""
    return PAD + title.strip(" \u00a0") + PAD


def _line(color: str, w: int) -> GraphicalProperties:
    gp = GraphicalProperties(ln=LineProperties(solidFill=color, w=w))
    return gp


def _apply_layout(chart, title: str, xlabel: str, ylabel: str, nseries: int = None, labels=None) -> None:
    """첨부 양식: 둥근 모서리, 제목은 그래프 안 왼쪽 위(14pt, 흰 바탕·검정 테두리), 범례는 제목 왼쪽 아래,
    그림 영역 검정 테두리, 세로 격자 BFBFBF·가로 격자 D9D9D9, X축 선 808080, 눈금 표시 없음."""
    chart.style = 2
    chart.roundedCorners = True
    n = len(chart.series) if nseries is None else nseries
    # 첨부 배치: 제목 상자는 안쪽 차트 박스 위(왼쪽 정렬), 범례는 안쪽 차트 박스 오른쪽 바깥
    px, py, ph = 0.097, 0.12, 0.73
    leg_w = 0.0
    if n > 1:
        longest = max((_em(str(x)) for x in (labels or [])), default=8.0)
        leg_w = min(0.8 + longest * 10 * 0.03528 + 0.25, 8.0) / CHART_W_CM  # 표시선 + 가장 긴 이름 + 여백
        pw = max(0.5, 0.975 - leg_w - 0.012 - px)
    else:
        pw = 0.85
    chart.title = Title(tx=_rich(_wide_title(title), 1400), overlay=True, layout=_manual(px, 0.027))
    chart.title.spPr = GraphicalProperties(solidFill="FFFFFF", ln=LineProperties(solidFill="000000"))
    chart.layout = _manual(px, py, pw, ph, inner=True)  # 안쪽 차트 박스 (openpyxl은 chart.layout을 plot_area에 쓴다)
    chart.plot_area.spPr = _line("000000", 12700)
    chart.x_axis.title = Title(tx=_rich(xlabel), overlay=True, layout=_manual(px + pw / 2 - 0.03, 0.925))
    chart.y_axis.title = Title(tx=_rich(ylabel), overlay=True, layout=_manual(0.02, py + ph / 2 - 0.03))  # 숫자 왼쪽 바깥
    chart.x_axis.majorGridlines = ChartLines(spPr=_line("BFBFBF", 3175))
    chart.y_axis.majorGridlines = ChartLines(spPr=_line("D9D9D9", 3175))
    chart.x_axis.spPr = _line("808080", 3175)
    chart.x_axis.axPos = "b"
    chart.y_axis.axPos = "l"
    for ax in (chart.x_axis, chart.y_axis):
        ax.delete = False
        ax.majorTickMark = "none"
        ax.minorTickMark = "none"
    # 범례별로 색을 나누므로 점마다 색을 바꾸지 않는다 (켜져 있으면 엑셀이 점 1·2·3…을 범례로 보여 준다)
    try:
        chart.varyColors = False
    except Exception:  # noqa: BLE001
        pass
    if n <= 1:
        chart.legend = None  # 그래프가 1개면 범례가 필요 없다
    else:
        leg = Legend()
        leg.overlay = True
        leg.layout = _manual(px + pw + 0.012, py, leg_w, min(0.04 * n + 0.02, 0.45))  # 안쪽 차트 박스 오른쪽
        leg.spPr = GraphicalProperties(solidFill="FFFFFF", ln=LineProperties(solidFill="000000"))
        chart.legend = leg
    chart.display_blanks = "span"


TABLE_GAP = 447674    # 첨부 양식: 데이터 표 오른쪽 끝 ~ 첫 차트 1.24 cm
DUAL_COLORS = ("FF0000", "00FF00")   # 첨부 양식: 2중 차트 왼쪽 축 빨강, 오른쪽 축 초록


def _tick_chars(values) -> int:
    """Y축 눈금 숫자의 최대 글자 수(엑셀이 고르는 눈금과 비슷하게 추정)."""
    try:
        import numpy as np
        from matplotlib.ticker import MaxNLocator
        v = np.array([float(x) for x in values if x is not None and x == x], dtype=float)
        if not len(v):
            return 4
        lo, hi = min(0.0, v.min()), max(0.0, v.max())
        ticks = MaxNLocator(nbins=7, steps=[1, 2, 2.5, 5, 10]).tick_values(lo, hi)
        return max(len(f"{t:g}") for t in ticks if lo - 1e-9 <= t <= hi + (ticks[1] - ticks[0]))
    except Exception:  # noqa: BLE001
        return 4


def _left_cm(chars: int) -> float:
    """첨부 양식에서 읽은 안쪽 박스 왼쪽 위치(cm): 눈금 숫자 2자리 1.72, 3자리 2.08, 4자리 2.12."""
    table = {1: 1.62, 2: 1.72, 3: 2.08, 4: 2.12}
    return table.get(chars, 2.12 + 0.2 * (chars - 4))


def _ytitle_y(text: str, py: float, ph: float, h_cm: float) -> float:
    """세로로 쓴 Y축 제목을 안쪽 박스 세로 가운데에 맞춘 윗변 위치."""
    length = _em(text) * 0.3528 * 1.4
    return max(0.02, py + ph / 2 - length / 2 / h_cm)


def _apply_single_layout(chart, title: str, xlabel: str, ylabel: str, chars: int, w_emu: int, h_emu: int) -> None:
    """항목별 차트(첨부 양식): 오른쪽 끝 0.947 고정, 왼쪽은 눈금 숫자 폭만큼, 제목 상자는 안쪽 박스 왼쪽 맞춤."""
    _apply_layout(chart, title, xlabel, ylabel, nseries=1)
    w_cm, h_cm = w_emu / 360000, h_emu / 360000
    px, py, ph = _left_cm(chars) / w_cm, 0.12, 0.73
    pw = 0.947 - px
    chart.layout = _manual(px, py, pw, ph, inner=True)
    chart.title.layout = _manual(px, 0.027)
    chart.x_axis.title = Title(tx=_rich(xlabel), overlay=True, layout=_manual(0.492, 0.925))
    chart.y_axis.title = Title(tx=_rich(ylabel), overlay=True, layout=_manual(0.02, _ytitle_y(ylabel, py, ph, h_cm)))


SEC_AX_ID = 200       # 2중 차트의 오른쪽(보조) Y축 번호
EACH_W, EACH_H = 6400800, 3931920   # 첨부 양식: 항목별·2중 차트 크기 17.8 × 10.9 cm
EACH_GAP = 228600                   # 차트 사이 간격 0.64 cm


def _apply_dual_layout(chart, title: str, xlabel: str, left: str, right: str, labels=None, chars: int = 4,
                       w_emu: int = None, h_emu: int = None) -> None:
    """2중 차트(첨부 양식): 왼쪽 Y축 = 첫 항목(빨강), 오른쪽 보조 Y축 = 마지막 항목(초록).
    안쪽 박스 오른쪽 끝 0.906(오른쪽 숫자 자리), 레전드는 안쪽 박스 오른쪽 위 모서리 안쪽."""
    w_emu = w_emu or EACH_W
    h_emu = h_emu or EACH_H
    w_cm, h_cm = w_emu / 360000, h_emu / 360000
    _apply_layout(chart, title, xlabel, left, nseries=1)
    px, py, ph = _left_cm(chars) / w_cm, 0.12, 0.73
    pw = 0.906 - px
    chart.layout = _manual(px, py, pw, ph, inner=True)
    chart.title.layout = _manual(px, 0.027)
    chart.x_axis.title = Title(tx=_rich(xlabel), overlay=True, layout=_manual(0.4715, 0.925))
    chart.y_axis.title = Title(tx=_rich(left), overlay=True, layout=_manual(0.024, _ytitle_y(left, py, ph, h_cm)))
    subs = getattr(chart, "_charts", [chart])
    if len(subs) > 1:
        sec = subs[1]
        ax = sec.y_axis
        ax.axId = SEC_AX_ID
        ax.crosses = "max"
        ax.axPos = "r"
        ax.delete = False
        ax.majorGridlines = None
        ax.majorTickMark = "none"
        ax.minorTickMark = "none"
        ax.title = Title(tx=_rich(right), overlay=True, layout=_manual(0.944, _ytitle_y(right, py, ph, h_cm)))
    longest = max((_em(str(x)) for x in (labels or [])), default=8.0)
    leg_w = min(0.8 + longest * 0.3528 + 0.45, 8.0) / w_cm
    n = len(labels or []) or 2
    leg = Legend()
    leg.overlay = True
    leg.layout = _manual(0.903 - leg_w, py + 0.003, leg_w, min(0.04 * n + 0.04, 0.45))  # 안쪽 박스 오른쪽 위
    leg.spPr = GraphicalProperties(solidFill="FFFFFF", ln=LineProperties(solidFill="000000"))
    chart.legend = leg


def _ref_values(ws, ref: str):
    """'시트'!$B$2:$B$30 형태의 참조에서 값 목록을 읽는다."""
    try:
        rng = ref.split("!")[-1].replace("$", "")
        return [c.value for row in ws[rng] for c in (row if isinstance(row, tuple) else (row,))]
    except Exception:  # noqa: BLE001
        return []


def _col_px(ws, c: int) -> int:
    """열 폭(글자 수)을 화면 픽셀로 바꾼다(기본 글꼴 숫자 폭 7px 기준)."""
    w = ws.column_dimensions[get_column_letter(c)].width or 8.43
    return int(w * 7 + 5)


def _title_text(t) -> str:
    try:
        return "".join(r.t or "" for p in t.tx.rich.p for r in (p.r or []))
    except Exception:  # noqa: BLE001
        return ""


def _repair_existing(wb) -> None:
    """기존 그래프(n) 시트를 다시 저장할 때, 읽기 과정에서 빠지는 차트 서식(그림 영역 위치·테두리,
    둥근 모서리, X축 위치 등)을 양식대로 다시 넣는다. 데이터·제목·범례 색상·마커는 그대로 둔다."""
    for ws in wb.worksheets:
        if not SHEET_RE.match(ws.title):
            continue
        for ch in ws._charts:
            title = _title_text(ch.title) if ch.title is not None else ""
            xl = _title_text(ch.x_axis.title) if ch.x_axis.title is not None else ""
            yl = _title_text(ch.y_axis.title) if ch.y_axis.title is not None else ""
            labs = []
            for ser in ch.series:
                try:
                    ref = ser.tx.strRef.f.split("!")[-1].replace("$", "")
                    labs.append(str(ws[ref].value or ""))
                except Exception:  # noqa: BLE001
                    pass
            subs = getattr(ch, "_charts", [ch])
            if len(subs) > 1:  # 2중 차트
                yr = _title_text(subs[1].y_axis.title) if subs[1].y_axis.title is not None else ""
                labs2 = []
                for sub in subs:
                    for ser in sub.series:
                        try:
                            labs2.append(ser.tx.v or str(ws[ser.tx.strRef.f.split("!")[-1].replace("$", "")].value or ""))
                        except Exception:  # noqa: BLE001
                            pass
                try:
                    chars = _tick_chars(_ref_values(ws, subs[0].series[0].yVal.numRef.f))
                except Exception:  # noqa: BLE001
                    chars = 4
                _apply_dual_layout(ch, title, xl, yl, yr, labels=labs2, chars=chars)
            elif len(ch.series) == 1 and isinstance(ch, ScatterChart):
                try:
                    chars = _tick_chars(_ref_values(ws, ch.series[0].yVal.numRef.f))
                except Exception:  # noqa: BLE001
                    chars = 4
                _apply_single_layout(ch, title, xl, yl, chars, EACH_W, EACH_H)
            else:
                _apply_layout(ch, title, xl, yl, labels=labs)
            ch.x_axis.axPos = "b"
            ch.y_axis.axPos = "l"
        ws.sheet_view.showGridLines = False
        ws.freeze_panes = "A21"


def save_chart_xlsx(path: str, datasets: Sequence[Tuple[str, pd.DataFrame]], spec: csvgraph.Spec,
                    title: str, styles: Optional[dict]) -> Tuple[dict, str]:
    """그래프 시트를 만든다(파일이 있으면 그래프(n) 시트를 추가). (실제로 쓴 styles, 시트 이름)을 돌려준다."""
    pdata = csvgraph.build_plot(datasets, spec)
    if not pdata.series:
        raise ValueError("그릴 수 있는 숫자 열이 없습니다.")
    styles = csvgraph.random_styles(pdata.labels, styles)

    if os.path.isfile(path):
        wb = load_workbook(path)
        _repair_existing(wb)
        ws = wb.create_sheet(_next_sheet_name(wb))
    else:
        wb = Workbook()
        ws = wb.active
        ws.title = "그래프(1)"

    xfmt = "yyyy-mm-dd hh:mm:ss" if pdata.xkind == "time" else None
    same_x = all(list(s[1]) == list(pdata.series[0][1]) for s in pdata.series)
    if pdata.kind == "bar" or pdata.xkind == "cat" or same_x:
        # X축 열 하나 + 범례별 Y열
        xs0 = pdata.series[0][1] if (pdata.kind == "bar" or same_x) else max((s[1] for s in pdata.series), key=len)
        _cell(ws, 1, 1, pdata.xlabel, head=True)
        for j, lab in enumerate(pdata.labels, 2):
            _cell(ws, 1, j, lab, head=True)
        for r, x in enumerate(xs0, 2):
            _cell(ws, r, 1, x, fmt=xfmt)
        for j, (_lab, _xs, ys) in enumerate(pdata.series, 2):
            for r, y in enumerate(ys[: len(xs0)], 2):
                _cell(ws, r, j, y)
        last = len(xs0) + 1
        xref = Reference(ws, min_col=1, min_row=2, max_row=last)
        if pdata.kind == "bar" or pdata.xkind == "cat":
            chart = BarChart() if pdata.kind == "bar" else LineChart()
            if pdata.kind == "bar":
                chart.type = "col"
                chart.grouping = "clustered"
                chart.overlap = 0
            for j, lab in enumerate(pdata.labels, 2):
                ser = Series(Reference(ws, min_col=j, min_row=2, max_row=last), title=lab)
                _style_series(ser, styles[lab], pdata.kind)
                chart.series.append(ser)
            chart.set_categories(xref)
        else:
            chart = None
            items = [(lab, Reference(ws, min_col=j, min_row=2, max_row=last), xref)
                     for j, lab in enumerate(pdata.labels, 2)]
        data_cols = len(pdata.labels) + 1
    else:
        # 범례마다 X값이 다른 경우(여러 id 비교): X열·Y열 한 쌍씩
        chart = None
        items = []
        for k, (lab, xs, ys) in enumerate(pdata.series):
            cx, cy = 2 * k + 1, 2 * k + 2
            _cell(ws, 1, cx, pdata.xlabel, head=True)
            _cell(ws, 1, cy, lab, head=True)
            for r, (x, y) in enumerate(zip(xs, ys), 2):
                _cell(ws, r, cx, x, fmt=xfmt)
                _cell(ws, r, cy, y)
            n = len(xs) + 1
            items.append((lab, Reference(ws, min_col=cy, min_row=2, max_row=n),
                          Reference(ws, min_col=cx, min_row=2, max_row=n)))
        data_cols = 2 * len(pdata.labels)
    ncols = max(TABLE_MIN_COLS, data_cols)
    nrows = ws.max_row
    _format_table(ws, ncols, nrows)
    for c in range(1, ncols + 1):
        head = str(ws.cell(row=1, column=c).value or "")
        need = sum(2 if ord(ch) > 0x2E80 else 1.1 for ch in head) + 2  # 한글은 2칸으로 계산
        base = 20 if (xfmt and c == 1) else (10 if c == 1 else (11.5 if c <= data_cols else 9))
        ws.column_dimensions[get_column_letter(c)].width = max(base, need)

    def scatter(its):
        ch = ScatterChart()
        ch.style = 13
        for lab, yref, xr in its:
            ser = Series(yref, xr, title=lab)
            _style_series(ser, styles[lab], "line")
            ch.series.append(ser)
        if pdata.xkind == "time":
            ch.x_axis.number_format = "yyyy-mm-dd hh:mm"
        return ch

    yvals = {lab: ys for lab, _xs, ys in pdata.series}
    charts = []
    if chart is not None:            # 막대·항목 X: 한 차트에 모두
        if pdata.xkind == "time":
            chart.x_axis.number_format = "yyyy-mm-dd hh:mm"
        _apply_layout(chart, title, pdata.xlabel, pdata.ylabel, labels=pdata.labels)
        charts.append((chart, 7877175, 4019550))
    else:                            # 항목별 차트를 차례로 만들고, 여러 항목이면 마지막에 2중 차트
        for it in items:
            ch = scatter([it])
            _apply_single_layout(ch, title, pdata.xlabel, it[0], _tick_chars(yvals.get(it[0], [])), EACH_W, EACH_H)
            charts.append((ch, EACH_W, EACH_H))
        if len(items) > 1:
            # 첨부 양식: 2중 차트는 앞 항목마다 하나씩(왼쪽 축, 빨강) + 마지막 항목(오른쪽 축, 초록)
            # 예) 모터·차량·연비 → [모터 vs 연비], [차량 vs 연비] 순서로 맨 오른쪽에 붙인다
            last = items[-1]
            for first in items[:-1]:
                main = scatter([first])
                sec = scatter([last])
                for ch, col in ((main, DUAL_COLORS[0]), (sec, DUAL_COLORS[1])):
                    _style_series(ch.series[0], {"color": col, "marker": styles[ch.series[0].tx.v]["marker"]}, "line")
                sec.y_axis.axId = SEC_AX_ID
                sec.idx_base = 1          # 보조 축 계열 번호를 1부터: 겹치면 레전드에 한 항목만 보인다
                main += sec
                _apply_dual_layout(main, title, pdata.xlabel, first[0], last[0], labels=[first[0], last[0]],
                                   chars=_tick_chars(yvals.get(first[0], [])))
                charts.append((main, EACH_W, EACH_H))
    # 첨부 양식: 표 오른쪽에서 1.24cm 띄워 왼쪽부터 0.64cm 간격으로(위 0.32cm) 놓는다
    x = sum(_col_px(ws, c) for c in range(1, ncols + 1)) * 9525 + TABLE_GAP
    for ch, w, h in charts:
        ch.anchor = AbsoluteAnchor(pos=XDRPoint2D(x, 114300), ext=XDRPositiveSize2D(w, h))
        ws.add_chart(ch)
        x += w + EACH_GAP
    ws.sheet_view.showGridLines = False   # 눈금선 해제
    ws.freeze_panes = "A21"               # 20행 아래 틀 고정 (그래프는 스크롤해도 고정)
    wb.active = wb.sheetnames.index(ws.title)
    wb.save(path)
    return styles, ws.title


def load_styles(path: str) -> dict:
    """저장한 엑셀의 마지막 그래프(n) 시트 차트에서 범례별 색상·마커를 읽는다 (없으면 빈 사전)."""
    out = {}
    try:
        wb = load_workbook(path)
        names = [n for n in wb.sheetnames if SHEET_RE.match(n)]
        if not names:
            return out
        ws = wb[max(names, key=lambda n: int(SHEET_RE.match(n).group(1)))]
        for ch0 in ws._charts:
          for ch in getattr(ch0, "_charts", [ch0]):
            for s in ch.series:
                lab = None
                if s.tx is not None:
                    lab = s.tx.v
                    if lab is None and s.tx.strRef is not None and s.tx.strRef.strCache is not None:
                        pts = s.tx.strRef.strCache.pt
                        lab = pts[0].v if pts else None
                if not lab:
                    continue
                color = None
                gp = s.graphicalProperties
                if gp is not None:
                    if gp.solidFill is not None and gp.solidFill.srgbClr is not None:
                        color = gp.solidFill.srgbClr
                    elif gp.line is not None and gp.line.solidFill is not None and gp.line.solidFill.srgbClr is not None:
                        color = gp.line.solidFill.srgbClr
                if color is not None and not isinstance(color, str):
                    color = getattr(color, "val", None)
                if not color:
                    continue
                marker = "o"
                if s.marker is not None and s.marker.symbol:
                    marker = MARKER_BACK.get(s.marker.symbol, "o")
                out[str(lab)] = {"color": "#" + str(color).lower(), "marker": marker, "hatch": ""}
    except Exception:  # noqa: BLE001
        return {}
    return out
