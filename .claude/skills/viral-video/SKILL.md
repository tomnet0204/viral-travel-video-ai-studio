---
name: viral-video
description: 旅行動画素材からSNS向け縦型バイラル動画を完全自動生成する。質問→コマンド実行→結果報告まで全部やる。
---

# viral-video — バイラル旅行動画の自動生成

このスキルが呼ばれたら、以下の手順を**そのまま全部実行する**。途中でユーザーに「やりましょうか？」と確認しない。

## Step 1: 素材チェック

`input_videos/`（動画）と `input_images/`（写真）の両方を確認する。

```bash
ls /workspace/viral-travel-video-ai-studio/input_videos/ /workspace/viral-travel-video-ai-studio/input_images/ 2>/dev/null
```

動画も画像も1ファイルもなければ「`input_videos/` に動画、または `input_images/` に写真（.jpg/.png）を入れてから実行してください」と伝えてスキルを終了する。動画と写真の混在も可能。

## Step 2: ユーザーに質問する

AskUserQuestion で以下を一度にまとめて聞く（全項目必須）:

- **旅行のテーマ**: 例「沖縄の家族旅行」「京都の一人旅」「北海道グルメ旅」
- **動画の尺（秒）**: 15 / 30 / 60 から選択
- **雰囲気**: cinematic / emotional / fun / luxury / family から選択

## Step 3: コマンドを組み立てて実行する

Step 2 の回答をそれぞれ `--theme` / `--duration` / `--style` に当てはめて、以下のコマンドを `run_in_background: true` で実行する。

```bash
cd /workspace/viral-travel-video-ai-studio && \
VTV_FFMPEG=/home/dev/.local/lib/python3.11/site-packages/static_ffmpeg/bin/linux/ffmpeg \
VTV_FFPROBE=/home/dev/.local/lib/python3.11/site-packages/static_ffmpeg/bin/linux/ffprobe \
python3 src/main.py --no_interview \
  --theme "{{THEME}}" \
  --duration {{DURATION}} \
  --style "{{STYLE}}" \
  --platforms tiktok instagram_reels youtube_shorts \
  --language ja \
  --max_loops 5 \
  --target_score 95
```

実行開始したら「生成を開始しました。数分かかります…」とユーザーに伝える。

## Step 4: 完了後に結果を報告する

実行が完了したら以下を読んで結果をまとめて報告する:

```bash
cat /workspace/viral-travel-video-ai-studio/output/reports/score_report.md
```

```bash
ls /workspace/viral-travel-video-ai-studio/output/final/
```

```bash
cat /workspace/viral-travel-video-ai-studio/output/reports/post_text.md
```

報告に含める内容:
- 最終スコア（何点か・目標達成したか）
- 生成された動画ファイルのパス
- 投稿文（post_text.md の内容）

## エラー時

ログを確認して原因をユーザーに伝える:

```bash
ls -t /workspace/viral-travel-video-ai-studio/logs/run_*.log | head -1 | xargs tail -30
```
