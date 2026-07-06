# Viral Travel Video AI Studio

旅行の撮影素材から、TikTok / Instagram Reels / YouTube Shorts 向けの
9:16縦型バイラル動画を全自動で生成するツール。

生成 → 10専門評価AIによる採点 → 自動改善ループ → 最高スコア版のエクスポート、
までを1コマンドで実行する。実行のたびに学習結果を `agent/` と `knowledge/` に蓄積し、
次回以降の生成品質を自己改善する。

## 必要環境

- Python 3.12
- FFmpeg / ffprobe (PATHに無い場合は `.env` の `VTV_FFMPEG` / `VTV_FFPROBE` でフルパス指定)
- Anthropic APIキー (任意)。未設定でもローカルヒューリスティックで完全動作する

```bash
pip install -r requirements.txt
cp .env.example .env   # 必要に応じてAPIキー・FFmpegパスを設定
```

## 使い方

1. `input_videos/` に旅行動画 (.mp4/.mov 等) を入れる
2. `input_music/` にBGM候補を入れる (任意。無ければ無音トラック)
3. 実行する

```bash
# 対話モード (10個の質問に答える)
python src/main.py

# 非対話モード
python src/main.py --theme "沖縄の家族旅行" --duration 30 \
    --platforms tiktok instagram_reels --style "cinematic emotional" \
    --language ja --max_loops 5 --target_score 95
```

出力:

- `output/final/final_video.mp4` — 最高スコア版 (プラットフォーム別バリアントも生成)
- `output/reports/` — スコアレポート・編集判断レポート・投稿文・ハッシュタグ
- `output/thumbnails/` — サムネイル

## パイプライン構成

```
意図ヒアリング (intent_interviewer)
→ シーン検出・品質解析 (scene_detector / video_analyzer)
→ シーン分類・選定 (scene_classifier / scene_selector)
→ ストーリー構成・Hook・BGM・字幕・色 (story_builder / hook_generator /
   music_selector / caption_generator / color_engine / beat_sync)
→ レンダリング (auto_editor / crop_engine / subtitle_renderer / ffmpeg_utils)
→ 10評価AI採点 (evaluator_agents) → 合議 (consensus_engine)
→ 改善適用 (improvement_engine) → ループ
→ エクスポート・投稿文・レポート (export_manager / post_text_generator / report_generator)
→ 自己成長 (skill_updater → agent/ と knowledge/ を更新)
```

## 設定

- `config.yaml` — 解像度・fps・シーン検出閾値・デフォルト値
- `.env` — APIキー・モデル・FFmpegパスの上書き
- `agent/` — 自己成長データ (実行のたびに自動更新される)
- `knowledge/` — 編集ノウハウの知識ベース (有効だった改善が自動追記される)

## Claude Code スキル

このリポジトリを Claude Code で開くと、以下のスラッシュコマンドが使える:

- `/viral-video` — 意図ヒアリングから final 出力まで、生成パイプラインを一括実行する
- `/viral-review` — 直近の評価ログを分析して弱点を報告し、意図を調整した再改善を実行する

定義は `.claude/skills/` 配下。WSL/Linux での FFmpeg パス指定などの実行ノウハウもスキル内に記載している。

## テスト

FFmpeg・素材なしで改善ループの回帰テストを実行できる:

```bash
python tests/test_improvement_loop.py
```

## 既知の制約

- OpenCV 5.x では顔検出 (CascadeClassifier) が使えないため自動的に無効化される
  (face_ratio=0 として動作継続。顔優先度の指定は効かなくなる)
- ビート同期は `input_music/` にBGMがある場合のみ動作する
- 素材が少なく目標尺に届かない場合、同一シーンを別区間で最大3回まで再利用して尺を埋める
