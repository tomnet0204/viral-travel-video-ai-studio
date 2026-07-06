---
name: viral-review
description: 直近生成した動画の評価結果をレビューし、弱点を特定して再改善（追加ループ・意図調整）を実行する
---

# viral-review — 評価レビューと再改善

直近の `/viral-video` 実行結果を10評価AIの採点ログから分析し、スコアが低い観点への対処を提案・実行するスキル。

## 手順

### 1. 直近の実行結果を読む

以下を読む（存在しないものはスキップ）:

- `output/reports/score_report.md` — 総合点とループ推移
- `logs/evaluation_log.json` — 評価AI別の素点・指摘
- `logs/improvement_log.md` — 各ループで適用された改善アクションと効果
- `output/reports/edit_decision_report.md` — 採用されたカット構成
- `logs/user_intent.json` — 生成時のユーザー意図

ログが1つもない場合は「まず /viral-video で生成してください」と案内して終了する。

### 2. 弱点分析の報告

以下の形式でユーザーに報告する:

- **総合点と評価ランク**（90+ Excellent / 95+ Viral Candidate / 98+ Masterpiece Candidate）
- **評価AI別スコア一覧**（重み順: Hook 25% / Retention 20% / Visual 15% / Travel 10% / Story 10% / Platform 8% / Subtitle 5% / Sound 4% / Marketing 2% / Human 1%）
- **80点未満の観点**とその指摘内容
- **改善ループで効かなかったアクション**（`improvement_log.md` の changed=false のもの）

### 3. 再改善の実行（ユーザーが希望した場合）

弱点に応じて意図を調整して再実行する。実行方法は viral-video スキルと同じ（`--no_interview` + WSLでは `VTV_FFMPEG`/`VTV_FFPROBE` 指定必須）:

| 弱点 | 調整例 |
|------|--------|
| Hook が低い | `--must_include` に地名・驚きワードを追加、`--style` を強める |
| Retention が低い | `--duration` を短縮（30→20など） |
| Visual が低い | 暗い/ブレ素材を `input_videos/` から除外して再実行 |
| Sound が低い | `input_music/` にBGMを追加、`--music_mood` を変更 |
| 全体が伸び悩み | `--max_loops` を増やす（5→8） |

### 4. 改善ループ自体の健全性チェック

スコアがループで**下がっている**場合はシステム側のバグを疑い、回帰テストを実行する:

```bash
cd /workspace/viral-travel-video-ai-studio && python tests/test_improvement_loop.py
```

（ffmpeg・素材不要。fit_to_duration の rescale や tried_actions の回帰を検出する）

テストが失敗したら該当モジュール（`improvement_engine.py` / `consensus_engine.py`）を調査・修正する。

### 5. 学習内容の確認

`agent/agent.skill.md` と `logs/skill_update_log.md` の末尾を読み、今回の実行から学習されたルール（Learned Rule）と `agent/evaluator_profiles.json` の重み変動を報告に含める。
