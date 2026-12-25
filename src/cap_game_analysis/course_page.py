"""コースとフォームの関係のページ（reports/course.html）。"""

from __future__ import annotations

import html
from typing import Sequence

import numpy as np

from .camera import PLATE_M
from .course import METRICS, MIN_PITCHES, needed_pitches
from .insights import LEVEL

AXES = {"x": "左右", "z": "高さ"}
LABELS = {key: label for key, label, _ in METRICS}
SIDES = ("右打者", "左打者")
SHAPES = ("circle", "square", "triangle", "diamond")
GROUPS = {"strike": "ストライク（空振り・ファウル・打球を含む）", "ball": "ボール・死球", "other": "その他"}
TOP = 3
_PAGE = """<!DOCTYPE html>
<html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>コースとフォーム: {title}</title>
<style>
:root {{ color-scheme: light; --page: #f5f5f5; --surface: #fff; --text: #191919; --sub: #666; --line: #ddd;
  --strike: #257de0; --ball: #f47230; --other: #00b894; }}
@media (prefers-color-scheme: dark) {{ :root {{ color-scheme: dark; --page: #101010; --surface: #191919; --text: #efefef;
  --sub: #9c9c9c; --line: #383838; --strike: #338ced; --ball: #e76624; --other: #00a888; }} }}
body {{ font-family: system-ui, sans-serif; margin: 0 auto; max-width: 1120px; padding: 16px; background: var(--page); color: var(--text); }}
h1 {{ font-size: 22px; }} h2 {{ font-size: 18px; margin: 28px 0 8px; }} h3 {{ font-size: 15px; margin: 0 0 6px; }}
p, .sub {{ color: var(--sub); font-size: 13px; margin: 4px 0; }} .answer {{ color: var(--text); font-size: 15px; }}
.charts {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 340px), 1fr)); gap: 12px; margin-top: 12px; }}
.card {{ background: var(--surface); border-radius: 8px; padding: 12px; }}
svg {{ display: block; width: 100%; height: auto; }} svg text {{ fill: var(--sub); font-size: 11px; }}
.strike {{ fill: var(--strike); }} .ball {{ fill: var(--ball); }} .other {{ fill: var(--other); }}
.scroll {{ overflow-x: auto; background: var(--surface); border-radius: 8px; margin-top: 12px; }}
table {{ border-collapse: collapse; width: 100%; font-size: 13px; }}
th, td {{ padding: 6px 10px; text-align: left; border-bottom: 1px solid var(--line); white-space: nowrap; }}
td.n, th.n {{ text-align: right; font-variant-numeric: tabular-nums; }}
</style></head><body>
<h1>コースとフォーム: {title}</h1>
<p>コースは、投手板とホームベースの位置から求めたカメラの位置を使い、ベースの上の面での位置（m）に直した値。投手側から見て右がプラス、高さは床から。</p>
<p>関係があっても、フォームがコースを決めたとは限らない。直すべき点を示すものでもない。</p>
{body}
</body></html>
"""


def _mark(shape: str, x: float, y: float, group: str, title: str) -> str:
    body = {"circle": f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5"',
            "square": f'<rect x="{x - 4.5:.1f}" y="{y - 4.5:.1f}" width="9" height="9"',
            "triangle": f'<path d="M{x:.1f} {y - 6:.1f}l6 10h-12z"',
            "diamond": f'<path d="M{x:.1f} {y - 6.5:.1f}l6.5 6.5l-6.5 6.5l-6.5 -6.5z"'}[shape]
    return f'{body} class="{group}" stroke="var(--surface)"><title>{html.escape(title)}</title></{body[1:].split()[0]}>'


def _plot(points: Sequence[tuple[float, float, str, str, str]], label: str, extra=None, limits=None) -> str:
    """points は (横, 縦, 形, 色分け, 説明)。"""
    width, height, left, bottom, top = 340, 300, 38, 24, 8
    if not points:
        return ""
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    (x0, x1), (y0, y1) = ((min(v) - pad, max(v) + pad) for v in (xs, ys) for pad in [(max(v) - min(v)) * 0.08 or 0.1])
    (x0, x1), (y0, y1) = limits or ((x0, x1), (y0, y1))

    def px(v: float) -> float:
        return left + (v - x0) / (x1 - x0) * (width - left - 18)

    def py(v: float) -> float:
        return height - bottom - (v - y0) / (y1 - y0) * (height - bottom - top)

    parts = []
    for v in np.linspace(x0, x1, 5):
        parts.append(f'<line x1="{px(v):.1f}" x2="{px(v):.1f}" y1="{top}" y2="{height - bottom}" stroke="var(--line)"/>'
                     f'<text x="{px(v):.1f}" y="{height - 8}" text-anchor="middle">{v:.2f}</text>')
    for v in np.linspace(y0, y1, 5):
        parts.append(f'<line x1="{left}" x2="{width - 18}" y1="{py(v):.1f}" y2="{py(v):.1f}" stroke="var(--line)"/>'
                     f'<text x="{left - 4}" y="{py(v) + 4:.1f}" text-anchor="end">{v:.2f}</text>')
    parts += [extra(px, py)] if extra else []
    parts += [_mark(shape, px(x), py(y), group, title) for x, y, shape, group, title in points]
    return f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{html.escape(label)}">{"".join(parts)}</svg>'


def _zone_box(rows: list[dict]):
    zones = [r["zone"] for r in rows if r["zone"] is not None]
    if not zones:
        return None
    bottom, top = (float(np.median([getattr(z, k) for z in zones])) for k in ("bottom", "top"))
    half = PLATE_M / 2
    return lambda px, py: (f'<rect x="{px(-half):.1f}" y="{py(top):.1f}" width="{px(half) - px(-half):.1f}" '
                           f'height="{py(bottom) - py(top):.1f}" fill="none" stroke="var(--text)" stroke-width="1.5"/>')


def _direction(t: dict) -> str:
    return {"x": ("左に", "右に"), "z": ("低く", "高く")}[t["axis"]][t["r"] > 0]


def _answer(result: dict) -> list[str]:
    table = result["table"]
    if not table:
        return [f"球が少なく、関係は調べられません（{MIN_PITCHES}球以上で調べます）。"]
    found = [t for t in table if t["p"] < LEVEL]
    solid = [f"「{LABELS[t['metric']]}」の値が大きい球ほど、{_direction(t)}行っています（相関 {t['r']:+.2f}）。" for t in found if t["reliable"]]
    doubtful = [f"「{LABELS[t['metric']]}」と{AXES[t['axis']]}にも相関（{t['r']:+.2f}）が出ましたが、測り方の誤差が球ごとの差より大きく、関係があるとは言えません。"
                for t in found if not t["reliable"]]
    if solid or doubtful:
        return solid + doubtful
    top = table[0]
    return [f"偶然と区別できる関係は見つかりませんでした。最も近いのは「{LABELS[top['metric']]}」と{AXES[top['axis']]}です"
            f"（相関 {top['r']:+.2f}、偶然でも出る確率 {top['p']:.0%}）。",
            f"相関0.5の関係を8割の確率で見つけるには、同じ球種で約{needed_pitches(0.5, len(table))}球が要ります。"]


def _title(r: dict) -> str:
    return f"{r['game']}・{r['pitch_id']}・{r['pitch_type']}・{r['side']}・{r['outcome'] or '結果未入力'}"


def _centered(points: list[tuple], games: list[str]) -> list[tuple]:
    """試合の間の差を除いて並べるため、試合ごとの中央値を引く。"""
    middle = {g: np.median([p[:2] for p, own in zip(points, games) if own == g], axis=0) for g in set(games)}
    return [(p[0] - middle[g][0], p[1] - middle[g][1], *p[2:]) for p, g in zip(points, games)]


def _limits(rows: list[dict]) -> tuple[tuple[float, float], tuple[float, float]]:
    """左右打者の図を見比べられるように、目盛りをそろえる。"""
    xs, zs = zip(*(r["courses"][0] for r in rows))
    side = max(0.5, *(abs(x) for x in xs)) + 0.1
    return (-side, side), (min(0.0, *zs), max(1.4, *zs) + 0.1)


def _side_table(rows: list[dict], types: list[str]) -> str:
    lines = []
    for kind in types:
        for side in SIDES:
            own = np.array([r["courses"][0] for r in rows if r["pitch_type"] == kind and r["side"] == side])
            if len(own):
                x, z = np.median(own, axis=0)
                lines.append(f"<tr><td>{html.escape(kind)}</td><td>{side}</td><td class=n>{len(own)}</td><td class=n>{x:+.2f}</td><td class=n>{z:.2f}</td></tr>")
    return ("<div class='scroll'><table><tr><th>球種</th><th>打者</th><th class=n>球数</th><th class=n>左右の中央値（m）</th>"
            f"<th class=n>高さの中央値（m）</th></tr>{''.join(lines)}</table></div>"
            "<p>打者の左右の差には、投げた順番や相手打者の違いも混ざる。</p>")


def _type_section(result: dict, rows: list[dict], shape: str, fraction: float) -> str:
    own = [r for r in rows if r["pitch_type"] == result["type"]]
    answer = "".join(f'<p class="answer">{html.escape(a)}</p>' for a in _answer(result))
    head = f"<h2>{html.escape(result['type'])}（{result['count']}球）</h2>{answer}"
    if not result["table"]:
        return head
    cards, several = [], len({r["game"] for r in own}) > 1
    axes = "横軸がフォーム、縦軸がコース" + ("（どちらも試合ごとの中央値との差）" if several else "")
    for t in result["table"][:TOP]:
        i = "xz".index(t["axis"])
        used = [r for r in own if r["values"][fraction][t["metric"]] is not None]
        points = [(r["values"][fraction][t["metric"]], r["courses"][0][i], shape, r["group"], _title(r)) for r in used]
        points = _centered(points, [r["game"] for r in used]) if several else points
        cards.append(f'<div class="card"><h3>{LABELS[t["metric"]]} と {AXES[t["axis"]]}</h3>{_plot(points, LABELS[t["metric"]])}'
                     f'<div class="sub">{axes}。相関 {t["r"]:+.2f}</div></div>')
    lines = "".join(f"<tr><td>{LABELS[t['metric']]}</td><td>{AXES[t['axis']]}</td><td class=n>{t['r']:+.2f}</td>"
                    f"<td class=n>{t['within_side']:+.2f}</td><td class=n>{t['range'][0]:+.2f}〜{t['range'][1]:+.2f}</td>"
                    f"<td class=n>{t['p_alone']:.3f}</td><td class=n>{t['p']:.2f}</td>"
                    f"<td class=n>{t['spread']:.3f}</td><td class=n>{'—' if t['error'] is None else format(t['error'], '.3f')}</td>"
                    f"<td>{'' if t['reliable'] else '測り方の誤差のほうが大きい'}</td></tr>" for t in result["table"])
    return (f"{head}<div class='charts'>{''.join(cards)}</div>"
            "<div class='scroll'><table><tr><th>フォームの数値</th><th>コース</th><th class=n>相関</th><th class=n>打者の左右をそろえた相関</th>"
            "<th class=n>測る時刻をずらしたときの相関</th><th class=n>偶然でも出る確率（この組だけ）</th>"
            f"<th class=n>偶然でも出る確率（全部の組）</th><th class=n>球ごとのばらつき</th>"
            f"<th class=n>リリースが1コマずれたときの変化</th><th>注意</th></tr>{lines}</table></div>")


def _section(name: str, rows: list[dict], results: list[dict], fraction: float) -> str:
    types = [r["type"] for r in results]
    shape = {t: SHAPES[i % len(SHAPES)] for i, t in enumerate(types)}
    seen = [r for r in rows if r["courses"][0] is not None]
    games = list(dict.fromkeys(r["game"] for r in rows))
    head = f"<h2>{html.escape(name)}（{len(rows)}球）</h2>"
    if len(games) > 1:
        each = "、".join(f"{html.escape(g)} {sum(r['game'] == g for r in rows)}球" for g in games)
        head += f"<p>{each}。関係は、同じ試合の球どうしだけを比べて求めた。</p>"
    if bounced := sum(r["bounced"] for r in rows):
        head += f"<p>ベースに届く前に床に着いた{bounced}球は、コースが決まらないので図と関係から除いた。</p>"
    if not seen:
        return head + "<p>ベースに届く時刻の位置が読めた球がありません。</p>"
    key = "　".join(f"{'●■▲◆'[i % 4]} {html.escape(t)}" for i, t in enumerate(types))
    colors = "　".join(f'<svg style="display:inline;width:10px;height:10px" viewBox="0 0 10 10"><circle cx="5" cy="5" r="5" class="{g}"/></svg> {label}'
                      for g, label in GROUPS.items() if any(r["group"] == g for r in seen))
    limits, cards = _limits(seen), []
    for side in SIDES:
        own = [r for r in seen if r["side"] == side]
        if own:
            points = [(*r["courses"][0], shape[r["pitch_type"]], r["group"], _title(r)) for r in own]
            cards.append(f'<div class="card"><h3>{side}（{len(own)}球）</h3>{_plot(points, side + "へのコース", _zone_box(own), limits)}'
                         '<div class="sub">枠はゾーンの目安。打者の肩、腰、膝の高さから求めた</div></div>')
    return (f"{head}<p>{key}　{colors}</p><div class='charts'>{''.join(cards)}</div>{_side_table(seen, types)}"
            + "".join(_type_section(r, seen, shape[r["type"]], fraction) for r in results))


def render(title: str, pitchers: Sequence[tuple[str, list[dict], list[dict]]], fraction: float) -> str:
    notes = "".join(f"<p>{label}: {note}</p>" for _, label, note in METRICS)
    body = "".join(_section(*p, fraction) for p in pitchers)
    return _PAGE.format(title=html.escape(title), body=f"{body}<h2>フォームの数値</h2>{notes}")
