"""Claude（Anthropic API）呼び出し。JSONで結果を受け取る。"""
from __future__ import annotations

import json
import logging
from typing import Any, Dict

log = logging.getLogger(__name__)

# 安全分類で断られたとき、サーバー側で別モデルに引き継げるモデル
_FALLBACK_MODELS = ("claude-sonnet-5-5", "claude-opus-5-5", "claude-opus-5", "claude-fable-5")


class LLMError(Exception):
    pass


class LLM:
    def __init__(self, api_key: str):
        import anthropic

        self._anthropic = anthropic
        self.client = anthropic.Anthropic(api_key=api_key, max_retries=3)

    def json(self, *, model: str, system: str, user: str, schema: Dict[str, Any],
             max_tokens: int = 4000, effort: str = "low") -> Dict[str, Any]:
        kwargs: Dict[str, Any] = dict(
            model=model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
            output_config={"effort": effort,
                           "format": {"type": "json_schema", "schema": schema}},
        )
        use_fallback = model.startswith(_FALLBACK_MODELS)
        try:
            msg = self._call(kwargs, use_fallback)
        except self._anthropic.BadRequestError:
            if not use_fallback:
                raise
            log.warning("fallbacks付きの呼び出しが拒否されたため、通常の呼び出しで再試行します")
            msg = self._call(kwargs, False)

        if msg.stop_reason == "refusal":
            raise LLMError("AIが安全上の理由で応答を断りました")
        if msg.stop_reason == "max_tokens":
            raise LLMError("AIの応答が長すぎて途中で切れました（max_tokens）")
        text = next((b.text for b in msg.content if getattr(b, "type", "") == "text"), "")
        try:
            return json.loads(text)
        except json.JSONDecodeError as e:
            raise LLMError(f"AIの応答がJSONではありません: {text[:200]}") from e

    def _call(self, kwargs: Dict[str, Any], use_fallback: bool):
        # 長い出力でもタイムアウトしないようストリーミングで受け取る
        if use_fallback:
            with self.client.beta.messages.stream(
                betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs
            ) as s:
                return s.get_final_message()
        with self.client.messages.stream(**kwargs) as s:
            return s.get_final_message()
