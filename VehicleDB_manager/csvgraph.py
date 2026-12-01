"""CSV 읽기와 그래프 그리기. 화면(Qt) 없이도 동작한다."""
from __future__ import annotations

import io
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
from matplotlib import font_manager
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

ENCODINGS = ("utf-8-sig", "cp949", "euc-kr", "utf-8")
INDEX_X = "(행 번호)"
TIME_NAMES = {"time", "t", "timestamp", "datetime", "date", "time(s)", "time[s]", "시간", "시각", "일시", "날짜"}
FONT_CANDIDATES = ["Malgun Gothic", "맑은 고딕", "NanumGothic", "Noto Sans CJK KR", "Noto Sans CJK JP", "AppleGothic"]
KIND_AUTO, KIND_BAR, KIND_LINE = "자동", "막대", "선"


def setup_font() -> Optional[str]:
    available = {f.name for f in font_manager.fontManager.ttflist}
    for name in FONT_CANDIDATES:
        if name in available:
            import matplotlib
            matplotlib.rcParams["font.family"] = name
            matplotlib.rcParams["axes.unicode_minus"] = False
            return name
    import matplotlib
    matplotlib.rcParams["axes.unicode_minus"] = False
    return None


setup_font()


def read_csv(path: str, nrows: Optional[int] = None) -> Tuple[pd.DataFrame, str]:
    """문자 인코딩을 차례로 시도해서 읽는다. (DataFrame, 인코딩)"""
    for enc in ENCODINGS:
        try:
            df = pd.read_csv(path, encoding=enc, nrows=nrows)
            df.columns = [str(c).strip() for c in df.columns]
            return df, enc
        except UnicodeDecodeError:
            continue
    raise ValueError("CSV 문자 인코딩을 읽을 수 없습니다.")


@dataclass
class Spec:
    kind: str                     # "bar" 또는 "line"
    x: str
    ys: List[str]
    series: Optional[str] = None


def _numeric_cols(df: pd.DataFrame) -> List[str]:
    return [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c]) and not pd.api.types.is_bool_dtype(df[c])]


def find_time_col(df: pd.DataFrame) -> Optional[str]:
    """시간 열 찾기: 이름이 time·시간 등이거나 '시간(초)', 'Time [s]'처럼 시작하는 열."""
    import re

    for c in df.columns:
        name = str(c).strip().lower()
        if name in TIME_NAMES:
            return c
    for c in df.columns:
        base = re.split(r"[\s(\[_]", str(c).strip().lower(), maxsplit=1)[0]
        if base in TIME_NAMES:
            return c
    return None


def default_spec(df: pd.DataFrame) -> Spec:
    num = _numeric_cols(df)
    cat = [c for c in df.columns if c not in num]
    t = find_time_col(df)
    if t is not None:
        ys = [c for c in num if c != t][:5]
        if ys:
            return Spec("line", t, ys, None)
    if cat and num:
        return Spec("bar", cat[0], [num[0]], cat[1] if len(cat) > 1 else None)
    return Spec("line", INDEX_X, num[:5], None)


def _with_x(df: pd.DataFrame, x: str) -> pd.DataFrame:
    if x == INDEX_X:
        df = df.copy()
        df[INDEX_X] = np.arange(1, len(df) + 1)
    return df


def _label(prefix: str, name: str, multi: bool) -> str:
    return f"{prefix}·{name}" if multi else str(name)


# ---------------------------------------------------------------- 범례 색상·모양 (엑셀에서도 같은 모양을 낼 수 있는 것만 쓴다)
MARKERS = ["o", "s", "^", "D", "x", "*", "+"]
HATCHES = ["", "//", "\\\\", "xx", "--", "||", "++", ".."]
EXCEL_MARKER = {"o": "circle", "s": "square", "^": "triangle", "D": "diamond", "x": "x", "*": "star", "+": "plus"}
EXCEL_PATTERN = {"//": "wdUpDiag", "\\\\": "wdDnDiag", "xx": "diagCross", "--": "narHorz", "||": "narVert",
                 "++": "smGrid", "..": "pct30"}


PALETTE = ["#1f77b4", "#d62728", "#2ca02c", "#ff7f0e", "#9467bd", "#8c564b", "#e377c2", "#17becf",
           "#bcbd22", "#12355b", "#555555"]


def _hue(color: str) -> float:
    import colorsys

    c = color.lstrip("#")
    r, g, b = (int(c[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return colorsys.rgb_to_hsv(r, g, b)[0]


def random_styles(labels, base: Optional[dict] = None, seed=None) -> dict:
    """범례 항목마다 색상·마커·무늬를 임의로 만든다.
    이미 쓰고 있는 색상·마커·무늬와 겹치지 않게 고르므로 범례끼리 색과 모양이 모두 다르다."""
    import colorsys
    import random

    rnd = random.Random(seed)
    out = {lb: dict(st) for lb, st in (base or {}).items() if lb in set(labels)}  # 지금 그래프에 있는 범례만 이어 쓴다
    used_c = [st["color"].lower() for st in out.values()]
    used_m = [st["marker"] for st in out.values()]
    used_h = [st["hatch"] for st in out.values()]
    colors = [c for c in PALETTE if c not in used_c]
    rnd.shuffle(colors)
    markers = [m for m in MARKERS if m not in used_m]
    hatches = [h for h in HATCHES if h not in used_h]
    rnd.shuffle(markers)
    rnd.shuffle(hatches)
    for lb in labels:
        if lb in out:
            continue
        if colors:
            color = colors.pop()
        else:  # 준비한 색을 다 쓰면, 이미 쓴 색과 색상(hue)이 가장 먼 색을 만든다
            hues = [_hue(c) for c in used_c]
            cand = max((rnd.random() for _ in range(40)),
                       key=lambda h: min((min(abs(h - u), 1 - abs(h - u)) for u in hues), default=1))
            r, g, b = colorsys.hsv_to_rgb(cand, rnd.uniform(0.6, 0.85), rnd.uniform(0.55, 0.8))
            color = "#%02x%02x%02x" % (int(r * 255), int(g * 255), int(b * 255))
        if not markers:
            markers = MARKERS[:]
            rnd.shuffle(markers)
        if not hatches:
            hatches = HATCHES[:]
            rnd.shuffle(hatches)
        st = {"color": color, "marker": markers.pop(), "hatch": hatches.pop()}
        out[lb] = st
        used_c.append(color)
    return out


# ---------------------------------------------------------------- 그릴 값 표 (화면·PNG·엑셀이 같은 값을 쓴다)
@dataclass
class PlotData:
    kind: str                 # "bar" | "line"
    xkind: str                # "cat" | "num" | "time"
    series: list              # [(범례 이름, [x...], [y...])]
    xlabel: str
    ylabel: str

    @property
    def labels(self) -> List[str]:
        return [s[0] for s in self.series]


def build_plot(datasets: Sequence[Tuple[str, pd.DataFrame]], spec: Spec) -> PlotData:
    multi = len(datasets) > 1
    ylabel = spec.ys[0] if len(spec.ys) == 1 else "값"
    if spec.kind == "bar":
        groups: List[Tuple[str, pd.Series]] = []
        for label, df in datasets:
            df = _with_x(df, spec.x)
            if spec.x not in df.columns:
                continue
            if spec.series and spec.series in df.columns and spec.ys and spec.ys[0] in df.columns:
                pv = df.pivot_table(index=spec.x, columns=spec.series, values=spec.ys[0], aggfunc="sum", sort=False)
                for sname in pv.columns:
                    groups.append((_label(label, sname, multi), pv[sname]))
            else:
                for y in spec.ys:
                    if y in df.columns and pd.api.types.is_numeric_dtype(df[y]):
                        groups.append((_label(label, y, multi), df.groupby(spec.x, sort=False)[y].sum()))
        cats: List = []
        for _, sr in groups:
            for c in sr.index:
                if c not in cats:
                    cats.append(c)
        series = [(lb, [str(c) for c in cats], [_num(sr.get(c, np.nan)) for c in cats]) for lb, sr in groups]
        return PlotData("bar", "cat", series, spec.x, ylabel)
    series = []
    xkind = "num"
    for label, df in datasets:
        df = _with_x(df, spec.x)
        if spec.x not in df.columns:
            continue
        xs = df[spec.x]
        if pd.api.types.is_numeric_dtype(xs):
            kind_here = "num"
        else:
            conv = pd.to_datetime(xs, errors="coerce", format="mixed") if len(xs) else xs
            if len(xs) and conv.notna().mean() > 0.8:
                xs, kind_here = conv, "time"
            else:
                xs, kind_here = xs.astype(str), "cat"
        if kind_here == "cat" or (kind_here == "time" and xkind != "cat"):
            xkind = kind_here if xkind != "cat" else "cat"
        for y in spec.ys:
            if y in df.columns and pd.api.types.is_numeric_dtype(df[y]):
                series.append((_label(label, y, multi), list(xs), [_num(v) for v in df[y]]))
    return PlotData("line", xkind, series, spec.x, ylabel)


def _num(v):
    try:
        f = float(v)
        return None if np.isnan(f) else f
    except (TypeError, ValueError):
        return None


def draw(ax, datasets: Sequence[Tuple[str, pd.DataFrame]], spec: Spec, title: str = "", styles: Optional[dict] = None) -> PlotData:
    """datasets=[(이름, DataFrame), ...]를 ax에 그린다. styles={범례: {color, marker, hatch}}"""
    ax.clear()
    pdata = build_plot(datasets, spec)
    styles = random_styles(pdata.labels, styles, seed=0 if styles is None else None)
    if not pdata.series:
        ax.text(0.5, 0.5, "그릴 수 있는 숫자 열이 없습니다.", ha="center", va="center", transform=ax.transAxes)
    elif pdata.kind == "bar":
        _draw_bar(ax, pdata, styles)
    else:
        _draw_line(ax, pdata, styles)
    if title:
        # 제목: 15.4pt(22pt의 70%) 굵게, 왼쪽 범례 상자 왼쪽 선에 맞춰 그 바로 위(그래프 위쪽)에 둔다
        ax.annotate(title, xy=(0, 1), xycoords="axes fraction", xytext=(LEG_PAD_PT, 6), textcoords="offset points",
                    ha="left", va="bottom", fontsize=15.4, fontweight="bold")
    ax.spines[["top", "right"]].set_visible(False)
    return pdata


LEG_PAD_PT = 4.0  # 범례 상자와 그래프 왼쪽·위 선 사이 간격(pt)


def _legend(ax) -> None:
    """범례는 항상 그래프 왼쪽 위에 둔다(제목이 그 바로 위에 왼쪽 맞춤으로 온다)."""
    fs = 10.0
    ax.legend(loc="upper left", bbox_to_anchor=(0, 1), fontsize=fs, borderaxespad=LEG_PAD_PT / fs)


def _draw_bar(ax, pdata: PlotData, styles: dict) -> None:
    cats = pdata.series[0][1]
    n = len(pdata.series)
    width = 0.8 / n
    xs = np.arange(len(cats))
    for i, (lab, _x, vals) in enumerate(pdata.series):
        st = styles[lab]
        v = [np.nan if y is None else y for y in vals]
        bars = ax.bar(xs + (i - (n - 1) / 2) * width, v, width, label=lab, color=st["color"],
                      edgecolor="white", linewidth=0.8)  # 막대는 색상만으로 구분 (무늬 없음)
        if len(cats) * n <= 40:
            ax.bar_label(bars, fmt="%g", padding=2, fontsize=8)
    ax.set_xticks(xs, cats)
    ax.set_xlabel(pdata.xlabel)
    ax.set_ylabel(pdata.ylabel)
    ax.set_ylim(bottom=0)
    if n > 1:
        _legend(ax)


def _draw_line(ax, pdata: PlotData, styles: dict) -> None:
    for lab, xs, ys in pdata.series:
        st = styles[lab]
        ax.plot(xs, [np.nan if y is None else y for y in ys], label=lab, color=st["color"], linewidth=1.3,
                marker=st["marker"], markersize=6, markevery=max(1, len(xs) // 25),
                markerfacecolor="white" if st["marker"] not in ("x", "+") else st["color"],
                markeredgecolor=st["color"], markeredgewidth=1.4)
    ax.set_xlabel(pdata.xlabel)
    ax.set_ylabel(pdata.ylabel)
    ax.grid(True, alpha=0.3)
    if len(pdata.series) > 1:
        _legend(ax)


def make_png(path_or_buf, datasets, spec: Spec, title: str = "", size=(9, 5.2), dpi: int = 150, styles=None) -> None:
    fig = Figure(figsize=size, dpi=dpi)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    draw(ax, datasets, spec, title, styles)
    fig.tight_layout()
    fig.savefig(path_or_buf, format="png")


def png_bytes(datasets, spec: Spec, title: str = "", size=(8, 4.4), dpi: int = 130) -> bytes:
    buf = io.BytesIO()
    make_png(buf, datasets, spec, title, size, dpi)
    return buf.getvalue()
