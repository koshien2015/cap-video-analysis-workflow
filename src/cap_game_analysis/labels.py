"""1球ごとの結果と球種の決まり。"""

from __future__ import annotations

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
# 番号は scoresheet の lib/constants/breakingBall.ts と同じ
PITCH_TYPES = ("ストレート", "カーブ", "スライダー", "シンカー", "シュート", "フォーク", "チェンジアップ", "不明", "ライズ",
               "カットボール", "縦スライダー", "ナックル", "ツーシーム")

OUTCOME_LABELS = {key: label for key, label, _ in OUTCOMES}
UNCAUGHT = frozenset(("foul", "in_play_out", "in_play_hit", "hit_by_pitch"))
"""捕手まで、投げたままでは届かない結果"""
SPEED_KMH = (20, 200)
"""手で入れる球速の範囲。外れた値は打ち間違いとみなす"""
GROUPS = {"ball": "ball", "hit_by_pitch": "ball", "no_batter": "other", "unknown": "other", "": "other"}
"""図の色分け。ここに無い結果（見送り・空振り・ファウル・打球）はストライク"""
