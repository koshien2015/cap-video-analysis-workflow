"""正解を付けるためのローカルの HTML（reports/index.html）。

ブラウザで開き、区間ごとに投球かを選ぶ。選んだ内容はブラウザに保存され、
「CSV を書き出す」で truth.csv として保存できる。保存先は reports/truth.csv にする。
"""

from __future__ import annotations

import html
import json
from pathlib import Path

from .workspace import Workspace, read_json

_PAGE = """<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8">
<title>投球の正解付け: {title}</title>
<style>
body {{ font-family: system-ui, sans-serif; margin: 16px; background: #f6f6f6; color: #222; }}
header {{ position: sticky; top: 0; background: #f6f6f6; padding: 8px 0; z-index: 1; }}
.row {{ background: #fff; margin: 8px 0; padding: 8px; border-radius: 6px; }}
.row img {{ width: 100%; max-width: 1280px; display: block; }}
.meta {{ font-size: 14px; margin: 4px 0; }}
.pred-true {{ color: #0a6; }} .pred-false {{ color: #c30; }}
label {{ margin-right: 12px; }}
input[type=number] {{ width: 7em; }}
.done {{ outline: 2px solid #0a6; }}
</style>
</head>
<body>
<header>
<strong>{title}</strong>　候補 {count} 件　付けた数 <span id="progress">0</span>
<button id="export">CSV を書き出す</button>
候補に無かった投球の数 <input id="missed" type="number" min="0" value="0">
<div class="meta">3コマは左から「動き出し」「リリース候補」「区間の終わり近く」。迷ったら動画を開く。書き出した CSV は reports/truth.csv に置く。</div>
</header>
{rows}
<script>
const KEY = "truth:" + {video_id};
const state = JSON.parse(localStorage.getItem(KEY) || "{{}}");
const save = () => {{ localStorage.setItem(KEY, JSON.stringify(state)); paint(); }};
function paint() {{
  let n = 0;
  document.querySelectorAll(".row").forEach(row => {{
    const s = state[row.dataset.id] || {{}};
    row.querySelectorAll("input[type=radio]").forEach(r => r.checked = s.pitch === r.value);
    row.querySelector(".release").value = s.release ?? "";
    row.querySelector(".memo").value = s.memo ?? "";
    row.classList.toggle("done", Boolean(s.pitch));
    if (s.pitch) n++;
  }});
  document.getElementById("progress").textContent = n;
  document.getElementById("missed").value = state.__missed ?? 0;
}}
document.querySelectorAll(".row").forEach(row => {{
  const id = row.dataset.id;
  const entry = () => (state[id] = state[id] || {{}});
  row.querySelectorAll("input[type=radio]").forEach(r => r.addEventListener("change", () => {{ entry().pitch = r.value; save(); }}));
  row.querySelector(".release").addEventListener("change", e => {{ entry().release = e.target.value; save(); }});
  row.querySelector(".memo").addEventListener("change", e => {{ entry().memo = e.target.value; save(); }});
}});
document.getElementById("missed").addEventListener("change", e => {{ state.__missed = Number(e.target.value) || 0; save(); }});
const cell = v => '"' + String(v ?? "").replaceAll('"', '""') + '"';
document.getElementById("export").addEventListener("click", () => {{
  const lines = ["pitch_id,truth_is_pitch,truth_release_frame,memo"];
  document.querySelectorAll(".row").forEach(row => {{
    const s = state[row.dataset.id] || {{}};
    const value = s.pitch === "yes" ? 1 : s.pitch === "no" ? 0 : "";
    lines.push([row.dataset.id, value, s.release ?? "", cell(s.memo)].join(","));
  }});
  lines.push(["missed", state.__missed ?? 0, "", ""].join(","));
  const blob = new Blob(["\\ufeff" + lines.join("\\n") + "\\n"], {{ type: "text/csv" }});
  const a = Object.assign(document.createElement("a"), {{ href: URL.createObjectURL(blob), download: "truth.csv" }});
  a.click();
}});
paint();
</script>
</body>
</html>
"""

_ROW = """<div class="row" data-id="{pid}">
<div class="meta"><strong>{pid}</strong>　{start}〜{end} 秒（フレーム {start_frame}〜{end_frame}）　判定 <span class="pred-{pred}">{pred_text}</span>（手首 {speed} S/秒{review}）　<a href="../pitches/{pid}/overlay.mp4" target="_blank">動画を開く</a></div>
<img src="../pitches/{pid}/sheet.jpg" loading="lazy" alt="{pid} の3コマ">
<div class="meta">
<label><input type="radio" name="{pid}" value="yes">投球</label>
<label><input type="radio" name="{pid}" value="no">投球ではない</label>
<label><input type="radio" name="{pid}" value="unsure">分からない</label>
リリースのフレーム <input class="release" type="number" min="{start_frame}" max="{end_frame}" placeholder="任意">
メモ <input class="memo" type="text" size="30">
</div>
</div>"""


def write_labeling_page(ws: Workspace) -> Path:
    data = read_json(ws.detection / "pitch-events.json")
    rows = []
    for e in data["events"]:
        rows.append(_ROW.format(
            pid=html.escape(e["pitch_id"]),
            start=e["start_sec"], end=e["end_sec"], start_frame=e["start_frame"], end_frame=e["end_frame"] - 1,
            pred="true" if e["is_pitch"] else "false",
            pred_text="投球" if e["is_pitch"] else "投球ではない",
            speed=e["evidence"]["peak_wrist_speed"],
            review="・要確認" if e["needs_review"] else "",
        ))
    path = ws.reports / "index.html"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_PAGE.format(
        title=html.escape(ws.root.name), count=len(rows), rows="\n".join(rows),
        video_id=json.dumps(data["video_id"]),
    ), encoding="utf-8")
    return path
