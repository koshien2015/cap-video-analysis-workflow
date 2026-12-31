"""動画の読み出し。ffmpeg / ffprobe を子プロセスで呼ぶ。

フレーム番号は「先頭から順にデコードした順（0始まり）」で決め、時刻は ffprobe のパケットの PTS を
小さい順に並べたものから取る。シークは使わない（コーデックによってずれるため）。
区間・pose.json・重ね描きはすべてこの番号を使う。
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Iterator

import cv2
import numpy as np


class VideoError(RuntimeError):
    pass


def write_jpeg(path: Path, image: np.ndarray, quality: int) -> None:
    """Windows の日本語パスも扱えるよう、ファイル操作は Python に任せる。"""
    try:
        ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, quality])
        if not ok:
            raise VideoError(f"画像をエンコードできません: {path}")
        path.write_bytes(encoded.tobytes())
    except (cv2.error, OSError) as exc:
        raise VideoError(f"画像を書き出せません: {path}") from exc


def find_tool(name: str) -> str:
    path = shutil.which(name)
    if path is None:
        raise VideoError(f"{name} が見つかりません。FFmpeg を入れて PATH を通してください")
    return path


@dataclass(frozen=True)
class VideoInfo:
    path: str
    width: int
    height: int
    """見るときの向きでの大きさ。スマホの縦撮りは画素が横倒しで記録されるので、記録の大きさとは縦横が逆になる"""
    fps: float
    timestamps: tuple[float, ...]
    """各フレームの時刻（秒）。先頭フレームを 0 とする。"""

    @property
    def frame_count(self) -> int:
        return len(self.timestamps)

    def time_of(self, index: int) -> float:
        if 0 <= index < len(self.timestamps):
            return self.timestamps[index]
        return index / self.fps


def _rational(text: str) -> float:
    num, _, den = text.partition("/")
    return float(num) / float(den or 1) if float(den or 1) else 0.0


def _is_turned(stream: dict) -> bool:
    """90度か270度回して見る動画か。ffmpeg はこの印のとおりに起こした画像を渡してくる。"""
    marks = [d["rotation"] for d in stream.get("side_data_list", []) if "rotation" in d]
    angle = marks[0] if marks else stream.get("tags", {}).get("rotate", 0)  # 古い ffprobe はタグに書く
    return round(float(angle)) % 180 == 90


def _stream(path: Path) -> dict:
    if not Path(path).is_file():
        raise VideoError(f"動画が見つかりません: {path}")
    found = subprocess.run(
        [find_tool("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=width,height,avg_frame_rate,r_frame_rate:stream_side_data=rotation:stream_tags=rotate", "-of", "json", str(path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
    )
    if found.returncode != 0:
        raise VideoError(f"ffprobe が動画を読めません: {found.stderr.strip()[:300]}")
    streams = json.loads(found.stdout).get("streams", [])
    if not streams:
        raise VideoError(f"映像のストリームがありません: {path}")
    return streams[0]


def _shown_size(stream: dict) -> tuple[int, int]:
    width, height = int(stream["width"]), int(stream["height"])
    return (height, width) if _is_turned(stream) else (width, height)


def shown_size(path: Path) -> tuple[int, int]:
    """見るときの向きでの幅と高さ。時刻を読まないので、probe より速い。"""
    return _shown_size(_stream(path))


def probe(path: Path) -> VideoInfo:
    s = _stream(path)
    fps = _rational(s.get("avg_frame_rate", "0/1")) or _rational(s.get("r_frame_rate", "0/1"))
    packets = subprocess.run(
        [find_tool("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries", "packet=pts_time",
         "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
    )
    pts = sorted(float(v) for v in packets.stdout.split() if v not in ("", "N/A"))
    if not pts:
        raise VideoError(f"フレームの時刻を読めません: {path}")
    if fps <= 0:
        fps = (len(pts) - 1) / (pts[-1] - pts[0]) if pts[-1] > pts[0] else 30.0
    timestamps = tuple(round(t - pts[0], 6) for t in pts)
    return VideoInfo(str(path), *_shown_size(s), fps, timestamps)


def scaled_size(info: VideoInfo, long_edge: int | None) -> tuple[int, int]:
    if not long_edge or max(info.width, info.height) <= long_edge:
        return info.width, info.height
    ratio = long_edge / max(info.width, info.height)
    # 偶数にそろえる（ffmpeg の scale と一致させる）
    return int(round(info.width * ratio / 2) * 2), int(round(info.height * ratio / 2) * 2)


def iter_frames(
    info: VideoInfo, long_edge: int | None = None, threads: int = 1, gray: bool = False, select: str | None = None
) -> Iterator[tuple[int, np.ndarray]]:
    """全フレームを順に (番号, 画像) で返す。メモリには1枚ずつしか持たない。select は ffmpeg の式で、番号は選んだ後の順番になる。"""
    width, height = scaled_size(info, long_edge)
    channels = 1 if gray else 3
    cmd = [find_tool("ffmpeg"), "-v", "error", "-threads", str(threads), "-i", info.path,
           "-map", "0:v:0", "-fps_mode", "passthrough"]
    filters = [f"select='{select}'"] if select else []
    if (width, height) != (info.width, info.height):
        filters.append(f"scale={width}:{height}")
    if filters:
        cmd += ["-vf", ",".join(filters)]
    cmd += ["-f", "rawvideo", "-pix_fmt", "gray" if gray else "bgr24", "-"]
    size = width * height * channels
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        index = 0
        while True:
            buf = proc.stdout.read(size) if proc.stdout else b""
            if len(buf) < size:
                break
            shape = (height, width) if gray else (height, width, 3)
            yield index, np.frombuffer(buf, np.uint8).reshape(shape)
            index += 1
    finally:
        if proc.stdout:
            proc.stdout.close()
        proc.terminate()
        proc.wait()


def iter_picked(info: VideoInfo, wanted: Iterable[int], threads: int = 1) -> Iterator[tuple[int, np.ndarray]]:
    """指定したコマだけを (元の番号, 画像) で返す。選別を ffmpeg に任せるので、全コマを受け取るより速い。"""
    order = sorted({i for i in wanted if 0 <= i < info.frame_count})
    if not order:
        return
    runs: list[list[int]] = []
    for i in order:
        if runs and i == runs[-1][1] + 1:
            runs[-1][1] = i
        else:
            runs.append([i, i])
    # 最後のコマの後は読まない
    chosen = "+".join(f"between(n,{a},{b})" for a, b in runs)
    frames = iter_frames(info, None, threads, select=chosen)
    try:
        for index, (_, frame) in zip(order, frames):
            yield index, frame
    finally:
        frames.close()


def fingerprint(path: Path, chunk: int = 1 << 20) -> str:
    """動画の識別子。大きさと、先頭・末尾 1MB のハッシュ。全体を読まずに済む。"""
    p = Path(path)
    size = p.stat().st_size
    h = hashlib.sha256(str(size).encode())
    with p.open("rb") as f:
        h.update(f.read(chunk))
        if size > chunk:
            f.seek(max(chunk, size - chunk))
            h.update(f.read(chunk))
    return h.hexdigest()[:16]
