"""Anthropic API クライアント。キーが無い/失敗時は None を返してローカル処理へフォールバック。"""
from __future__ import annotations

import base64
import json
import logging
import re
from pathlib import Path

log = logging.getLogger("vtv")


class AI:
    def __init__(self, cfg) -> None:
        self.enabled = False
        self.model = cfg.model
        self.fallback_model = cfg["ai"].get("fallback_model", "claude-sonnet-5")
        self.max_tokens = cfg["ai"].get("max_tokens", 3000)
        if not cfg.api_key:
            log.info("ANTHROPIC_API_KEY未設定: ローカルヒューリスティックで動作します")
            return
        try:
            import anthropic
            self.client = anthropic.Anthropic(api_key=cfg.api_key)
            self.enabled = True
            log.info("AI有効: model=%s", self.model)
        except Exception as e:  # ライブラリ未導入等
            log.warning("anthropicクライアント初期化失敗 (%s): ローカル処理へ", e)

    def ask_json(self, prompt: str, images: list | None = None,
                 system: str = "") -> dict | list | None:
        """JSONで応答させる。失敗時は None。images はJPEGファイルパスのリスト。"""
        if not self.enabled:
            return None
        content: list = []
        for img in (images or [])[:8]:
            try:
                data = base64.b64encode(Path(img).read_bytes()).decode()
                content.append({"type": "image", "source": {
                    "type": "base64", "media_type": "image/jpeg", "data": data}})
            except OSError:
                continue
        content.append({"type": "text", "text": prompt})
        for model in (self.model, self.fallback_model):
            try:
                msg = self.client.messages.create(
                    model=model, max_tokens=self.max_tokens,
                    system=system or "You are an expert short-form travel video director. Always answer with valid JSON only.",
                    messages=[{"role": "user", "content": content}])
                text = "".join(b.text for b in msg.content if b.type == "text")
                m = re.search(r"[\[{].*[\]}]", text, re.S)
                if m:
                    return json.loads(m.group(0))
            except Exception as e:
                log.warning("AI呼び出し失敗 (model=%s): %s", model, e)
        return None
