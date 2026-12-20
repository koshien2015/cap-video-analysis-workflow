"""form-report: 投手ごとに、フォームの数値を球種・結果と並べた一覧を作る。

    form-report --out analysis-workspace/games/c1516   # reports/form.csv と reports/form.html

骨格（pose.json）だけを使うので、元の試合動画は要らない。
球種と結果は label-pitches で入力した reports/pitch-results.csv から取る。
投手は config.json の pitchers で分ける。
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import sys
from dataclasses import asdict
from pathlib import Path

from .config import ConfigError, GameConfig, PitcherSpan, load_config, parse_config
from .console import tolerate_unprintable
from .evaluate import TruthError, read_events, true_pitch_ids
from .form import FORM_VERSION, METRICS, measure_form
from .keyframes import find_release, home_direction
from .pitch_label import OUTCOMES, PITCH_TYPES
from .posetrack import from_pose_json
from .workspace import Workspace, read_json

OUTCOME_LABELS = {key: label for key, label, _ in OUTCOMES}
GROUPS = {"ball": "ball", "hit_by_pitch": "ball", "no_batter": "other", "unknown": "other", "": "other"}
"""図の色分け。ここに無い結果（見送り・空振り・ファウル・打球）はストライク"""


def game_config(ws: Workspace) -> GameConfig:
    """人が直した config.json を優先し、無ければ解析で使った設定を読む。"""
    path = ws.root / "config.json"
    if path.is_file():
        return load_config(path)
    return parse_config({k: v for k, v in (read_json(ws.root / "config.used.json") or {}).items() if k != "game_id"})


def _labels(ws: Workspace) -> dict[str, dict[str, str]]:
    path = ws.reports / "pitch-results.csv"
    if not path.is_file():
        return {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = {r["pitch_id"]: r for r in csv.DictReader(f)}
    for pid, row in rows.items():
        kind = row.get("pitch_type") or ""
        if row["outcome"] and row["outcome"] not in OUTCOME_LABELS:
            raise TruthError(f"{pid} の結果が分かりません: {row['outcome']}")
        if kind and not (kind.isdigit() and int(kind) < len(PITCH_TYPES)):
            raise TruthError(f"{pid} の球種が分かりません: {kind}")
    return rows


def pitcher_of(pid: str, spans: tuple[PitcherSpan, ...]) -> str:
    names = [s.name for s in spans if s.from_pitch <= pid]
    return names[-1] if names else "投手"


def build_rows(ws: Workspace) -> list[dict]:
    config, labels = game_config(ws), _labels(ws)
    direction, events = home_direction(config.roles), read_events(ws)["events"]
    times = {e["pitch_id"]: e["start_sec"] for e in events}
    rows = []
    for pid in true_pitch_ids(ws, events):
        track = from_pose_json(read_json(ws.pitch_dir(pid) / "pitcher.pose.json"))
        release = find_release(track, direction)
        form = asdict(measure_form(track, release.frame, release.throwing_hand))
        label = labels.get(pid, {})
        kind, outcome = label.get("pitch_type") or "", label.get("outcome") or ""
        rows.append({
            "pitcher": pitcher_of(pid, config.pitchers), "pitch_id": pid, "start_sec": times[pid],
            "pitch_type": PITCH_TYPES[int(kind)] if kind else "", "outcome": OUTCOME_LABELS.get(outcome, ""),
            "group": GROUPS.get(outcome, "strike"), "release_frame": release.frame,
            "throwing_hand_estimate": release.throwing_hand,
            **form, "reason": form["reason"] or "", "memo": label.get("memo") or "",
        })
    return rows


def write_csv(ws: Workspace, rows: list[dict]) -> Path:
    path = ws.reports / "form.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=[k for k in rows[0] if k != "group"], extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    return path


_PAGE = """<!DOCTYPE html>
<html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>フォームの一覧: {title}</title>
<style>
:root {{ color-scheme: light; --page: #f5f5f5; --surface: #fff; --text: #191919; --sub: #666; --line: #ddd;
  --strike: #257de0; --ball: #f47230; --other: #00b894; }}
@media (prefers-color-scheme: dark) {{ :root {{ color-scheme: dark; --page: #101010; --surface: #191919; --text: #efefef;
  --sub: #9c9c9c; --line: #383838; --strike: #338ced; --ball: #e76624; --other: #00a888; }} }}
body {{ font-family: system-ui, sans-serif; margin: 0 auto; max-width: 1120px; padding: 16px; background: var(--page); color: var(--text); }}
h1 {{ font-size: 22px; }} h2 {{ font-size: 18px; margin: 28px 0 8px; }} h3 {{ font-size: 15px; margin: 0; }}
p, .sub {{ color: var(--sub); font-size: 13px; margin: 4px 0; }}
.bar {{ display: flex; flex-wrap: wrap; gap: 16px; align-items: center; font-size: 14px; }}
.key i {{ display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-right: 5px; }}
.charts {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 440px), 1fr)); gap: 12px; }}
.card {{ background: var(--surface); border-radius: 8px; padding: 12px; }}
svg {{ display: block; width: 100%; height: auto; }} svg text {{ fill: var(--sub); font-size: 12px; }}
.scroll {{ overflow-x: auto; background: var(--surface); border-radius: 8px; margin-top: 12px; }}
table {{ border-collapse: collapse; width: 100%; font-size: 13px; }}
th, td {{ padding: 6px 10px; text-align: left; border-bottom: 1px solid var(--line); white-space: nowrap; }}
td.n, th.n {{ text-align: right; font-variant-numeric: tabular-nums; }}
a {{ color: inherit; }}
#tip {{ position: fixed; pointer-events: none; background: var(--text); color: var(--surface); padding: 6px 10px; border-radius: 6px; font-size: 13px; display: none; }}
</style></head><body>
<h1>フォームの一覧: {title}</h1>
<p>長さは胴の長さを 1 とした値。点が1球、縦の線が中央値。点を押すと、その球の動画を開く。</p>
<p>フォームの良し悪しを示す表ではない。画面に写った動きなので、撮る位置が違う試合とは比べない。</p>
<div class="bar"><label>投手 <select id="pitcher"></select></label>
<span class="key"><i style="background:var(--strike)"></i>ストライク（空振り・ファウル・打球を含む）</span>
<span class="key"><i style="background:var(--ball)"></i>ボール・死球</span>
<span class="key"><i style="background:var(--other)"></i>投球練習・未入力</span></div>
<h2>球ごとの値</h2><div class="charts" id="charts"></div>
<h2>球種ごとのまとめ</h2><div class="scroll"><table id="summary"></table></div>
<h2>全球</h2><div class="scroll"><table id="all"></table></div>
<div id="tip" role="status"></div>
<script type="application/json" id="data">{data}</script>
<script>
const {{ rows, metrics }} = JSON.parse(document.getElementById("data").textContent);
const $ = id => document.getElementById(id), NS = "http://www.w3.org/2000/svg";
const median = a => {{ const s = [...a].sort((x, y) => x - y), m = s.length >> 1; return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; }};
const sd = a => {{ if (a.length < 2) return null; const m = a.reduce((x, y) => x + y, 0) / a.length; return Math.sqrt(a.reduce((s, x) => s + (x - m) ** 2, 0) / (a.length - 1)); }};
const fmt = v => v === null || v === undefined ? "—" : v.toFixed(2);
const typeOf = r => r.pitch_type || "球種未入力";
function el(name, attrs = {{}}, text) {{ const e = document.createElementNS(NS, name); for (const k in attrs) e.setAttribute(k, attrs[k]); if (text !== undefined) e.textContent = text; return e; }}
function cell(tag, text, number) {{ const c = document.createElement(tag); c.textContent = text; if (number) c.className = "n"; return c; }}
function tip(event, row, metric) {{
  const t = $("tip");
  t.textContent = fmt(row[metric.key]) + "　" + row.pitch_id + "・" + typeOf(row) + "・" + (row.outcome || "結果未入力");
  t.style.display = "block";
  const box = event.target.getBoundingClientRect();
  t.style.left = Math.max(8, Math.min(box.left, innerWidth - t.offsetWidth - 8)) + "px";
  t.style.top = Math.max(8, box.top - t.offsetHeight - 8) + "px";
}}
function chart(list, types, metric) {{
  const card = document.createElement("div"); card.className = "card";
  const h = document.createElement("h3"); h.textContent = metric.label;
  const p = document.createElement("div"); p.className = "sub"; p.textContent = metric.note;
  card.append(h, p);
  // 目盛りは全投手で共通にして、投手を切り替えても比べられるようにする
  const all = rows.map(r => r[metric.key]).filter(v => v !== null);
  const left = 100, width = 480, lane = 46, height = types.length * lane + 26;
  if (!all.length) return card;
  const pad = (Math.max(...all) - Math.min(...all)) * 0.06 || 0.1, lo = Math.min(...all) - pad, hi = Math.max(...all) + pad;
  const x = v => left + (v - lo) / (hi - lo) * (width - left - 14);
  const svg = el("svg", {{ viewBox: `0 0 ${{width}} ${{height}}`, role: "img", "aria-label": metric.label }});
  for (let i = 0; i <= 4; i++) {{
    const v = lo + (hi - lo) * i / 4;
    svg.append(el("line", {{ x1: x(v), x2: x(v), y1: 4, y2: height - 22, stroke: "var(--line)" }}), el("text", {{ x: x(v), y: height - 6, "text-anchor": "middle" }}, v.toFixed(2)));
  }}
  types.forEach((type, i) => {{
    const own = list.filter(r => typeOf(r) === type && r[metric.key] !== null), mid = i * lane + lane / 2 + 2;
    svg.append(el("text", {{ x: 0, y: mid + 4 }}, type));
    if (own.length) svg.append(el("line", {{ x1: x(median(own.map(r => r[metric.key]))), x2: x(median(own.map(r => r[metric.key]))), y1: mid - 19, y2: mid + 19, stroke: "var(--text)", "stroke-width": 2 }}));
    own.forEach((r, k) => {{
      const cy = mid + (k % 5 - 2) * 6;
      svg.append(el("circle", {{ cx: x(r[metric.key]), cy, r: 4.5, fill: `var(--${{r.group}})`, stroke: "var(--surface)", "stroke-width": 1.5 }}));
      const link = el("a", {{ href: "../pitches/" + r.pitch_id + "/overlay.mp4", target: "_blank", "aria-label": r.pitch_id + " " + fmt(r[metric.key]) }});
      const hit = el("circle", {{ cx: x(r[metric.key]), cy, r: 9, fill: "transparent" }});
      for (const n of ["pointerenter", "focus"]) link.addEventListener(n, () => tip({{ target: hit }}, r, metric));
      for (const n of ["pointerleave", "blur"]) link.addEventListener(n, () => $("tip").style.display = "none");
      link.append(hit); svg.append(link);
    }});
  }});
  card.append(svg); return card;
}}
function paint() {{
  const list = rows.filter(r => r.pitcher === $("pitcher").value), types = [...new Set(list.map(typeOf))].sort();
  $("charts").replaceChildren(...metrics.map(m => chart(list, types, m)));
  const head = document.createElement("tr");
  head.append(cell("th", "球種"), cell("th", "結果"), cell("th", "球数", true), ...metrics.map(m => cell("th", m.label + "（ばらつき）", true)));
  const body = types.flatMap(type => [["全体", () => true], ["ストライク", r => r.group === "strike"], ["ボール・死球", r => r.group === "ball"]].flatMap(([name, test]) => {{
    const own = list.filter(r => typeOf(r) === type && test(r));
    if (!own.length) return [];
    const tr = document.createElement("tr");
    tr.append(cell("td", type), cell("td", name), cell("td", own.length, true), ...metrics.map(m => {{
      const v = own.map(r => r[m.key]).filter(q => q !== null);
      return cell("td", v.length ? fmt(median(v)) + "（" + fmt(sd(v)) + "）" : "—", true);
    }}));
    return [tr];
  }}));
  $("summary").replaceChildren(head, ...body);
  const top = document.createElement("tr");
  top.append(cell("th", "球"), cell("th", "球種"), cell("th", "結果"), ...metrics.map(m => cell("th", m.label, true)), cell("th", "注意"));
  $("all").replaceChildren(top, ...list.map(r => {{
    const tr = document.createElement("tr"), id = document.createElement("td"), a = document.createElement("a");
    a.href = "../pitches/" + r.pitch_id + "/overlay.mp4"; a.target = "_blank"; a.textContent = r.pitch_id; id.append(a);
    tr.append(id, cell("td", typeOf(r)), cell("td", r.outcome || "未入力"), ...metrics.map(m => cell("td", fmt(r[m.key]), true)), cell("td", r.reason));
    return tr;
  }}));
}}
[...new Set(rows.map(r => r.pitcher))].forEach(name => {{ const o = document.createElement("option"); o.value = name; o.textContent = name + "（" + rows.filter(r => r.pitcher === name).length + "球）"; $("pitcher").append(o); }});
$("pitcher").onchange = paint; paint();
</script></body></html>
"""


def write_page(ws: Workspace, rows: list[dict]) -> Path:
    data = {"version": FORM_VERSION, "rows": rows,
            "metrics": [{"key": k, "label": label, "note": note} for k, label, note in METRICS]}
    path = ws.reports / "form.html"
    path.write_text(_PAGE.format(title=html.escape(ws.root.name),
                                 data=json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")), encoding="utf-8")
    return path


def write_report(ws: Workspace) -> Path | None:
    rows = build_rows(ws)
    if not rows:
        return None
    write_csv(ws, rows)
    return write_page(ws, rows)


def main(argv: list[str] | None = None) -> int:
    tolerate_unprintable()
    p = argparse.ArgumentParser(prog="form-report", description="フォームの数値の一覧を作る")
    p.add_argument("--out", required=True, type=Path, help="analyze-game の作業フォルダ")
    try:
        path = write_report(Workspace(p.parse_args(argv).out))
        if path is None:
            raise TruthError("投球の区間がありません")
        print(path)
        return 0
    except (TruthError, ConfigError) as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
