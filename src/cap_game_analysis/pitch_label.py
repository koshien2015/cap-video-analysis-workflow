"""label-pitches: 1球ごとの結果と球種を人が入力し、スイングの判定と比べる。

    label-pitches --out analysis-workspace/games/c1516              # reports/pitches.html を作る
    label-pitches --out analysis-workspace/games/c1516 --evaluate   # reports/pitch-results.csv と比べる

答えが引きずられないよう、ページには自動の判定を表示しない。元の試合動画は要らない。
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import sys
from pathlib import Path

import numpy as np

from .config import ConfigError, parse_config
from .console import tolerate_unprintable
from .evaluate import TruthError, read_events, true_pitch_ids
from .keyframes import find_release, home_direction
from .posetrack import PoseTrack, from_pose_json
from .swing import SWING_VERSION, judge_swing
from .workspace import Workspace, read_json, write_json

# (CSV に書く値, 表示, 振ったか)
OUTCOMES = (
    ("called_strike", "見送りストライク", False),
    ("ball", "ボール", False),
    ("swinging_strike", "空振り", True),
    ("foul", "ファウル", True),
    ("in_play_out", "打球（アウト）", True),
    ("in_play_hit", "打球（安打）", True),
    ("hit_by_pitch", "死球", False),
    ("no_batter", "打者なし", None),
    ("unknown", "分からない", None),
)
SWUNG = {key: swung for key, _, swung in OUTCOMES}
# 番号は scoresheet の lib/constants/breakingBall.ts と同じ
PITCH_TYPES = ("ストレート", "カーブ", "スライダー", "シンカー", "シュート", "フォーク", "チェンジアップ", "不明", "ライズ",
               "カットボール", "縦スライダー", "ナックル", "ツーシーム")

_PAGE = """<!DOCTYPE html>
<html lang="ja"><head><meta charset="utf-8"><title>1球ごとの結果: {title}</title>
<style>
body {{ font-family: system-ui, sans-serif; margin: 12px auto; max-width: 1200px; padding: 0 16px; color: #222; background: #f6f6f6; }}
#frame {{ overflow: hidden; background: #000; }}
video {{ display: block; width: 100%; }}
.bar {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin: 10px 0; }}
button, select, input {{ font: inherit; padding: 6px 12px; }}
button[aria-pressed=true] {{ background: #0a6; color: #fff; }}
#list button {{ padding: 2px 8px; font-size: 13px; }}
#list .done {{ background: #cfe9dc; }}
#list [aria-current=true] {{ outline: 2px solid #d00; }}
</style></head><body>
<div class="bar"><strong>{title}</strong><span id="name"></span><span>入力した数 <span id="progress"></span></span>
<button id="export">CSV を書き出す</button></div>
<div id="frame"><video id="video" muted playsinline></video></div>
<div class="bar"><button id="replay">もう一度再生（R）</button>
<button id="back">1コマ戻す（←）</button><button id="step">1コマ進める（→）</button>
<label>速さ <select id="speed"><option value="1">1倍</option><option value="0.5" selected>0.5倍</option><option value="0.25">0.25倍</option></select></label>
<label><input id="zoom" type="checkbox" checked> 打者を拡大（Z）</label></div>
<div class="bar" id="outcomes">{outcomes}</div>
<div class="bar"><label>球種（任意） <select id="type"><option value="">未入力</option>{types}</select></label>
<label>メモ <input id="memo" size="30"></label>
<button id="prev">前の球（P）</button><button id="next">次の球（N）</button></div>
<div class="bar" id="list"></div>
<p>結果は数字キーの1〜9でも選べる。書き出した CSV は reports/pitch-results.csv という名前で置く。</p>
<script>
const PITCHES = {pitches}, OUTCOMES = {outcome_keys}, KEY = "pitches:" + {key}, FPS = {fps};
const $ = id => document.getElementById(id), video = $("video");
let state = {{}}, at = 0;
try {{ state = JSON.parse(localStorage.getItem(KEY) || "{{}}"); }} catch (e) {{}}
const current = () => state[PITCHES[at].id] || {{}};
function set(patch) {{
  state = {{ ...state, [PITCHES[at].id]: {{ ...current(), ...patch }} }};
  try {{ localStorage.setItem(KEY, JSON.stringify(state)); }} catch (e) {{}}
  paint();
}}
function paint() {{
  const s = current();
  $("name").textContent = PITCHES[at].id + "（" + (at + 1) + " / " + PITCHES.length + "）";
  $("progress").textContent = PITCHES.filter(p => (state[p.id] || {{}}).outcome).length;
  document.querySelectorAll("#outcomes button").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.key === s.outcome)));
  $("type").value = s.type ?? "";
  $("memo").value = s.memo ?? "";
  [...$("list").children].forEach((b, i) => {{
    b.classList.toggle("done", Boolean((state[PITCHES[i].id] || {{}}).outcome));
    b.setAttribute("aria-current", String(i === at));
  }});
  video.style.transformOrigin = PITCHES[at].x + "% " + PITCHES[at].y + "%";
  video.style.transform = $("zoom").checked ? "scale(3)" : "none";
}}
function replay() {{ video.currentTime = PITCHES[at].start; video.playbackRate = Number($("speed").value); video.play().catch(() => {{}}); }}
function open(i) {{
  at = Math.min(Math.max(i, 0), PITCHES.length - 1);
  video.src = "../pitches/" + PITCHES[at].id + "/overlay.mp4";
  video.onloadedmetadata = replay;
  paint();
}}
const step = d => {{ video.pause(); video.currentTime = Math.max(0, video.currentTime + d / FPS); }};
const choose = key => set({{ outcome: key }});
PITCHES.forEach((p, i) => {{
  const b = document.createElement("button");
  b.textContent = p.id.replace("pitch-", "");
  b.onclick = () => open(i);
  $("list").append(b);
}});
document.querySelectorAll("#outcomes button").forEach(b => b.onclick = () => choose(b.dataset.key));
$("type").onchange = e => set({{ type: e.target.value }});
$("memo").onchange = e => set({{ memo: e.target.value }});
$("replay").onclick = replay;
$("back").onclick = () => step(-1);
$("step").onclick = () => step(1);
$("speed").onchange = replay;
$("zoom").onchange = paint;
$("prev").onclick = () => open(at - 1);
$("next").onclick = () => open(at + 1);
document.addEventListener("keydown", e => {{
  if (e.target.id === "memo" || e.target.tagName === "SELECT" || e.metaKey || e.ctrlKey || e.altKey) return;
  const keys = {{ r: replay, n: () => open(at + 1), p: () => open(at - 1), ArrowLeft: () => step(-1), ArrowRight: () => step(1),
    z: () => {{ $("zoom").checked = !$("zoom").checked; paint(); }} }};
  const action = keys[e.key] || (OUTCOMES[Number(e.key) - 1] && (() => choose(OUTCOMES[Number(e.key) - 1])));
  if (action) {{ e.preventDefault(); action(); }}
}});
const cell = v => '"' + String(v ?? "").replaceAll('"', '""') + '"';
$("export").onclick = () => {{
  const lines = ["pitch_id,outcome,pitch_type,memo", ...PITCHES.map(p => {{
    const s = state[p.id] || {{}};
    return [p.id, s.outcome ?? "", s.type ?? "", cell(s.memo)].join(",");
  }})];
  const url = URL.createObjectURL(new Blob(["\\ufeff" + lines.join("\\n") + "\\n"], {{ type: "text/csv" }}));
  Object.assign(document.createElement("a"), {{ href: url, download: {filename} }}).click();
}};
open(0);
</script></body></html>
"""


def _track(ws: Workspace, pid: str, role: str) -> PoseTrack:
    return from_pose_json(read_json(ws.pitch_dir(pid) / f"{role}.pose.json"))


def _roles(ws: Workspace):
    used = {k: v for k, v in (read_json(ws.root / "config.used.json") or {}).items() if k != "game_id"}
    return parse_config(used).roles


def _release(ws: Workspace, pid: str, roles) -> int | None:
    return find_release(_track(ws, pid, "pitcher"), home_direction(roles)).frame


def _zoom_center(track: PoseTrack, roles, size: list[int]) -> tuple[float, float]:
    """拡大の中心（画面に対する %）。打者の枠が無ければ、打者の範囲の中央にする。"""
    boxes = [s.person.box for s in track.samples if s.person is not None]
    if boxes and size:
        x1, y1, x2, y2 = np.median(np.array(boxes), axis=0)
        return round(float((x1 + x2) / 2 / size[0] * 100), 1), round(float((y1 + y2) / 2 / size[1] * 100), 1)
    x, y, w, h = roles.batter_roi or (0.0, 0.0, 1.0, 1.0)
    return round((x + w / 2) * 100, 1), round((y + h / 2) * 100, 1)


def write_page(ws: Workspace) -> Path:
    data, roles = read_events(ws), _roles(ws)
    events = {e["pitch_id"]: e for e in data["events"]}
    video = (read_json(ws.reports / "summary.json") or {}).get("video") or {}
    size = [video["width"], video["height"]] if video.get("width") and video.get("height") else []
    fps, pitches = data["fps"], []
    for pid in true_pitch_ids(ws, data["events"]):
        event, release = events[pid], _release(ws, pid, roles)
        start = 0.0 if release is None else max(0.0, (release - event["start_frame"]) / fps - 0.7)
        x, y = _zoom_center(_track(ws, pid, "batter"), roles, size)
        pitches.append({"id": pid, "start": round(start, 3), "x": x, "y": y})
    if not pitches:
        raise TruthError("投球の区間がありません")
    path = ws.reports / "pitches.html"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_PAGE.format(
        title=html.escape(ws.root.name), pitches=json.dumps(pitches), fps=fps, key=json.dumps(data["video_id"]),
        outcome_keys=json.dumps([key for key, _, _ in OUTCOMES]),
        outcomes="".join(f'<button data-key="{key}">{i} {label}</button>' for i, (key, label, _) in enumerate(OUTCOMES, 1)),
        types="".join(f'<option value="{i}">{label}</option>' for i, label in enumerate(PITCH_TYPES)),
        filename=json.dumps(f"pitch-results-{ws.root.name}.csv"),
    ), encoding="utf-8")
    return path


def read_results(path: Path) -> dict[str, str]:
    if not path.is_file():
        raise TruthError(f"1球ごとの結果がありません: {path}")
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = {r["pitch_id"]: (r["outcome"] or "").strip() for r in csv.DictReader(f)}
    bad = {v for v in rows.values() if v and v not in SWUNG}
    if bad:
        raise TruthError(f"知らない結果があります: {', '.join(sorted(bad))}")
    return {pid: v for pid, v in rows.items() if v}


def evaluate_swings(ws: Workspace) -> Path:
    results, roles = read_results(ws.reports / "pitch-results.csv"), _roles(ws)
    unknown = set(results) - {e["pitch_id"] for e in read_events(ws)["events"]}
    if unknown:
        raise TruthError(f"候補に無い区間の結果があります: {', '.join(sorted(unknown)[:5])}")
    judged = {pid: judge_swing(_track(ws, pid, "batter"), _release(ws, pid, roles)) for pid in results}
    swing = {pid: (SWUNG[v], judged[pid].swung) for pid, v in results.items() if SWUNG[v] is not None}
    present = [(v != "no_batter", judged[pid].batter_present) for pid, v in results.items() if v != "unknown"]
    path = ws.reports / "swing-evaluation.json"
    write_json(path, {
        "swing_version": SWING_VERSION,
        "labelled": len(swing),
        "correct": sum(t == p for t, p in swing.values()),
        "missed_swings": sorted(pid for pid, (t, p) in swing.items() if t and p is False),
        "false_swings": sorted(pid for pid, (t, p) in swing.items() if not t and p),
        "not_judged": sorted(pid for pid, (_, p) in swing.items() if p is None),
        "batter_present": {"labelled": len(present), "correct": sum(t == p for t, p in present)},
        "pitches": {pid: {"outcome": v, "swung": judged[pid].swung, "hand_move": judged[pid].hand_move,
                          "needs_review": judged[pid].needs_review, "reason": judged[pid].reason}
                    for pid, v in results.items()},
    })
    return path


def main(argv: list[str] | None = None) -> int:
    tolerate_unprintable()
    p = argparse.ArgumentParser(prog="label-pitches", description="1球ごとの結果の入力と、スイングの判定の評価")
    p.add_argument("--out", required=True, type=Path, help="analyze-game の作業フォルダ")
    p.add_argument("--evaluate", action="store_true", help="reports/pitch-results.csv と比べる")
    args = p.parse_args(argv)
    ws = Workspace(args.out)
    try:
        print(evaluate_swings(ws) if args.evaluate else write_page(ws))
        return 0
    except (TruthError, ConfigError) as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
