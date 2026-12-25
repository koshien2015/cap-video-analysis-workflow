# cap-game-analysis

キャップ野球の試合動画から投球を切り出し、映像と骨格をリリースの瞬間で揃えて、フォームのばらつきを見比べる。

## 1試合を解析する（Windows・NVIDIA GPU）

初回は[環境を準備](docs/setup.md)する。動画名と試合 ID を手元のものに置き換え、作業フォルダに [config.json の例](docs/game.md#設定の例)を保存する。

```powershell
$video = '.\C1517.MP4'
$game = 'c1517'
$work = ".\analysis-workspace\games\$game"
$options = @('--video', $video, '--game-id', $game, '--out', $work, '--config', "$work\config.json", '--device', 'cuda:0')

.\.venv\Scripts\analyze-game.exe @options --preview
Invoke-Item "$work\reports\roi-preview.jpg"
```

投手と打者の足元がそれぞれの枠に入っているか確認し、必要なら[範囲を調整](docs/game.md#範囲roiの決め方)する。同じ PowerShell で次を実行する。

```powershell
.\.venv\Scripts\analyze-game.exe @options
Invoke-Item "$work\reports\index.html"
```

## 結果を見る

- **投球の確認** — 開いたページで各候補の3コマと動画を確認する。判定を修正したら、書き出した `truth.csv` を `reports/` に置く。
- **全試合の分析** — `.\.venv\Scripts\dashboard.exe` を実行し、`analysis-workspace/dashboard/index.html` を開く。[見方](docs/analysis.md#分析画面dashboard)
- **フォームの比較** — [球種や結果を入力](docs/analysis.md#1球ごとの結果の入力とスイングの判定の評価)してから `.\.venv\Scripts\form-view.exe --out $work` を実行し、`reports/form-view.html` を開く。

[解析オプションと出力](docs/game.md) · [フォーム分析・投手別集計・軌道追跡](docs/analysis.md) · [キャップ検出モデルの学習](docs/cap-detector.md) · [開発方針・精度と限界・テスト](docs/development.md)
