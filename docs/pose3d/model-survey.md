# 単眼3D姿勢推定のモデル調査

2026-12-30 に、公式のリポジトリ、モデルの配布ページ、利用条件のページを読んでまとめた。法的な助言ではない。

## 結論

最初のモデルは **MotionBERT-Lite（H36M で微調整した global 版）** にした。**研究・検証だけに使い、製品の機能や外部への提供には使わない。** 重みの配布元の表示は Apache-2.0 だが、学習データに学術・非商用に限るものが含まれ、重みにどこまで及ぶかを確認できていない。

| 候補 | 判断 | 理由 |
|---|---|---|
| RTMPose（既存） | 2D の入力と比較の基準 | 解析済みの骨格をそのまま使う |
| MotionBERT-Lite | **採用** | 243コマまで長さを変えられ、30fps の区間（最長180コマ）を分けずに入れられる。重みの版と SHA-256 を固定できる。画面の大きさによらない、実写向けの公式の手順がある |
| MotionAGFormer | 2番目の候補 | 時間の窓が XS は27コマ、S は81コマ、B と L は243コマ。重みは Google Drive だけにあり、公式の SHA-256 は見当たらない |
| Apple CoMotion | 保留 | 重みは非商用の研究に限る。別に SMPL のモデルが要り、こちらも非商用の研究などに限る。使ってよいかをユーザーが決めるまで取得しない |
| BioPose | 見送り | 論文と紹介ページはあるが、動かせる公式の実装と重みを確認できなかった |
| Apple Movement Evaluations | 設計の参考 | 公開された重みは見当たらない。関節ごとの不確実性を角度の信頼区間まで伝える点と、時系列の補正を別の段に分ける点が参考になる |

Apple Vision Framework は調べていない。

## 固定した版

| | MotionBERT | MotionAGFormer | CoMotion |
|---|---|---|---|
| コードの版 | `705d3a95354db8bdb696b3492e47a3b5537174ff` | `4756fd1eb7cc73f0e991f091ff2280e030ab85f3` | `04b035af79a68267f6bb722b61bf5f13cb2b0068` |
| コードの利用条件 | Apache-2.0 | Apache-2.0 | Apple 独自（LICENSE.md） |
| 重みの利用条件 | 配布ページに Apache-2.0 の LICENSE | 重みについての記載は見当たらない | Apple 独自。非商用の研究だけ（LICENSE_MODEL.md） |
| 入力 | H36M 17点の x, y, 信頼度 | 同じ | RGB の映像 |
| 取得 | する（`fetch`） | していない | していない |

MotionBERT-Lite の重みは Hugging Face `walterzhu/MotionBERT` の版 `370a9196aa3c89198b134c82476143b01c0fb32c`、`FT_MB_lite_MB_ft_h36m_global_lite/best_epoch.bin`（約64MB）。SHA-256 は `experiments/pose3d/motionbert.py` に書いた。

## 学習データの利用条件

- [Human3.6M](http://vision.imar.ro/human3.6m/eula.php): 無料の利用は学術に限る。商用は別に問い合わせる。
- [AMASS](https://amass.is.tue.mpg.de/license.html)（MotionBERT の事前学習）: 非商用の研究、教育、芸術に限る。商用のためのモデルの学習も禁じている。
- [SMPL](https://smpl.is.tue.mpg.de/modellicense.html)（CoMotion に必要）: 非商用の研究、教育、芸術に限る。再配布はできない。

## 参照先

- https://github.com/Walter0807/MotionBERT 、https://huggingface.co/walterzhu/MotionBERT
- https://github.com/TaatiTeam/MotionAGFormer
- https://github.com/apple-aiml-research/ml-comotion
- https://arxiv.org/abs/2501.07800
- https://www.apple.com/jp/health/pdf/Evaluating_Movement_Health_Using_On-Device_Apple_Intelligence_DEC_2026.pdf
