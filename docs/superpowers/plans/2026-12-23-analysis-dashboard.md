# 分析画面（dashboard） Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 全試合の投球を1つのHTMLにまとめ、投手の比較、コース、軌道、フォームとボールの関係を見られるようにする。

**Architecture:** 骨格・CSV から SQLite を作り、そこから `dashboard.json` を作る。HTML は JSON と集計用の JavaScript を埋め込んだだけのもの。絞り込みの集計は画面、確率の計算は Python で行う。

**Tech Stack:** Python 3.11、numpy、sqlite3、素の HTML/SVG/JavaScript（ライブラリ無し）、pytest（集計の JavaScript は node があれば確かめる）

**Spec:** `docs/superpowers/specs/2026-12-23-analysis-dashboard-design.md`

## Global Constraints

- 外部ライブラリとネットからの読み込みを足さない。
- 投球練習（打者なし）はすべての欄から除く。
- 割合は分母を添え、分母10未満は「まだ判断できない」。
- コース・軌道・フォームは「推定」と書く。
- 判定は、ボールかどうか分かる球が20以上、ボールとそれ以外が5以上ずつ、確率5%未満、リリースの誤差がばらつきより小さい、のすべてで「関係がありそう」。
- コミットは依頼者の許可を得てから行う。

## Review Focus

- 正解も結果も無い試合（DSC_1600）: 止まらず、「データの状況」に足りないものが出る → Task 4
- 同じ人が複数の試合で違う名前や `team`: 最初に見つけた `team` を使い、食い違えば知らせて止める → Task 1
- 選手名やメモに `</script>` や `<`: 画面が壊れず、文字として出る → Task 4
- 絞り込みの結果が0球: 空の図と「0球」を出し、エラーにしない → Task 5
- 60fps の動画: 軌道と骨格の時刻が秒でそろう → Task 2、4

## Tasks

### Task 1: `team` の設定
`config.py`。`PitcherSpan.team: str = ""`。own / opponent / 空 以外は `ConfigError`。
テスト: 正しい値、誤った値、`load_config` の上書きを通しても残ること。

### Task 2: 軌道の推定
`trajectory.py`。`estimate(points, release, fps, camera, marks, bounce) -> list[Spot]`（`Spot(at_sec, px, py, x, z, bounced)`）と
`fit(spots) -> list[tuple[t, x, z]] | None`（床に着く前の7点以上で2次式、1/30秒きざみ）。
奥行きは `(1 - t / arrival_sec) * -(distance_m - 1)`。`arrival_sec + 0.07` 秒より後は捨てる。
テスト: 既知の放物線の復元、30fps と 60fps の一致、弾んだ後の点の除外、6点なら None。

### Task 3: 計測の切り離しと SQLite
`course_rows.py` に `Setup`、`load_setup(ws)`、`measure_row(setup, pitch, points, bounce)`、`build_rows(ws)` を移す。
キャップの位置が無い球でもフォームの6数値、ゾーン、打者の左右を出せるようにする。画面の大きさは cap-sheets の index、無ければ manifest。
`store.py` に `courses`、`trajectory`、`pitchers.team` を足し、6数値は `metrics` に `delivery_<名前>` として入れる。
テスト: `course-report` の既存テストがそのまま通る、位置が無い試合でも `delivery_*` が入る、marks が無い試合でも作れる。

### Task 4: 関係の判定とデータの書き出し
`relations.py`: `relate_ball(metrics, ball, strata, games, errors) -> list[dict]`（`course.relate` を使う）、`thirds(values, ball, strata) -> [[ボール, 球数]]*3`、`spreads(...)`。
`dashboard.py`: `build_data(database, games) -> dict`、`write_dashboard(workspace) -> Path`、`main(argv)`。`pyproject.toml` に `dashboard` を足す。
テスト: 判定の3条件、3分割、欠けたデータの各組み合わせ、投球練習の除外、`</script>` の無害化。

### Task 5: 画面
`dashboard_stats.js`: `filterPitches(pitches, f)`、`summarize(pitches)`、`wilson(a, n)`、`medianCurve(curves)`。`dashboard.html`: 6つの欄。
テスト: node で `summarize` を Python の数え方と比べる。0球でも動く。実データを描画して、幅と明暗を変えて見る。

### Task 6: 確認と文書
実データで +0.43、6/28・16/27・16/24 を照合。`docs/analysis.md` と `README.md` に使い方。全テストを3組に分けて並列に実行。
