---
name: viral-video
description: input_videos の旅行素材からSNS向け縦型バイラル動画を完全自動生成する（意図ヒアリング→生成→評価→自動改善→final出力）
---

# viral-video — バイラル旅行動画の自動生成

`src/main.py` のフルパイプライン（解析→シーン選定→Hook→BGM→字幕→レンダリング→10評価AI採点→自動改善ループ→final出力）を実行するスキル。

## 手順

### 1. 前提チェック

```bash
ls input_videos/*.mp4 input_videos/*.mov 2>/dev/null
```

- 素材が1本もなければ、ユーザーに `input_videos/` へ動画を入れるよう案内して終了する。
- `input_music/` は空でもよい（BGMなしで生成される）。

### 2. ユーザー意図の確認

引数やこれまでの会話から以下が読み取れない場合のみ、AskUserQuestion でまとめて質問する（全項目を聞く必要はない。不明分はデフォルトでよい）:

| 項目 | CLIフラグ | デフォルト |
|------|----------|-----------|
| テーマ（例: 沖縄の家族旅行） | `--theme` | 素材から自動推定 |
| 目的（バズ/保存/紹介/思い出） | `--purpose` | バズらせたい |
| 尺（秒） | `--duration` | 30 |
| 投稿先 | `--platforms tiktok instagram_reels youtube_shorts` | 全部 |
| 雰囲気 | `--style` | cinematic emotional |
| テロップ言語 | `--language` | ja |
| 顔出し | `--face_priority high/medium/low` | low |
| BGM雰囲気 | `--music_mood` | emotional chill |
| 必須/禁止ワード | `--must_include` / `--avoid`（カンマ区切り） | なし |
| 改善ループ上限 / 目標点 | `--max_loops` / `--target_score` | 5 / 95 |

### 3. 実行（必ず非対話モード）

対話プロンプトは Bash ツールでは扱えないため、**必ず `--no_interview` を付けて全項目をフラグで渡す**。

WSL/Linux ではffmpegパスの環境変数指定が必須（`.env` はWindows側パスのため）:

```bash
cd /workspace/viral-travel-video-ai-studio && \
VTV_FFMPEG=/home/dev/.local/lib/python3.11/site-packages/static_ffmpeg/bin/linux/ffmpeg \
VTV_FFPROBE=/home/dev/.local/lib/python3.11/site-packages/static_ffmpeg/bin/linux/ffprobe \
python src/main.py --no_interview \
  --theme "沖縄の家族旅行" --duration 30 \
  --platforms tiktok instagram_reels youtube_shorts \
  --style "cinematic emotional" --language ja \
  --max_loops 5 --target_score 95
```

- 素材本数×ループ数によっては数分かかる。`run_in_background: true` で実行し、完了を待つ。
- `ANTHROPIC_API_KEY` がない場合はローカルヒューリスティックに自動フォールバックする（エラーではない）。

### 4. 結果報告

完了後、以下を読んでユーザーに報告する:

- `output/reports/score_report.md` — 総合点・評価AI別スコア・ループ推移
- `output/final/` — プラットフォーム別の最終動画パス
- `output/reports/post_text.md` / `hashtags.md` — 投稿文とハッシュタグ

報告に含めること: **最終スコア（目標達成したか）**、ループごとのスコア推移、最終動画のファイルパス、投稿文の要約。

### 5. トラブルシューティング

| 症状 | 対処 |
|------|------|
| `FFmpegError` / ffmpeg not found | 手順3の `VTV_FFMPEG`/`VTV_FFPROBE` を確認 |
| スコアがループで下がる | `python tests/test_improvement_loop.py` で回帰確認（→ /viral-review） |
| 出力が壊れている・utimeエラー | WSLマウント問題。export_manager は copyfile 対応済み。再発したら `logs/run_*.log` を確認 |

実行のたびに `agent/agent.skill.md`・`agent/memory.json`・`knowledge/` が自動更新され、次回の生成品質に反映される。
