# -*- coding: utf-8 -*-
"""Anthropic（Claude）の会話を、llm.py の共通の形（.send_message / .get_history）で扱う。

- ライブラリ（anthropic）は、実際に使うときに初めて読み込む（AI_PROVIDER が gemini のときは読み込まない）
- APIキーは環境変数 ANTHROPIC_API_KEY（anthropic.Anthropic() がそこから読む）
- 書き方は Claude API の公式の資料（Python SDK・Messages API）に合わせている:
    client.messages.create(model=..., max_tokens=..., system=..., messages=[...], output_config={...})
  * 思考（thinking）は既定のまま（Haiku 5.5 は adaptive）。速さと費用のため effort を low にする
  * JSON がほしいとき（会話後の分析）は output_config.format に JSON Schema を渡す
  * temperature などは送らない（今のAPIの版では使えない）
  * 安全のために断られたとき（stop_reason が refusal）は、Feynの言葉で勉強に戻す返事にする
"""
import base64
import json
from types import SimpleNamespace

MAX_TOKENS = 16000   # 返事は短いが、思考のトークンも含むので小さくしすぎない（公式の資料の推奨）
EFFORT = 'low'       # 会話は速さ優先。質の比較は scripts/compare_providers.py で確かめる

# 安全のための判断で返事が作られなかったときに、Feynが返す言葉
# 【見守り:断り】は、運営の「要確認の会話」に記録するための目印（safety.py が取り除いてから生徒に見せる）
REFUSAL_REPLY = 'ごめん、その話にはぼくは答えられないんだ。勉強の話に戻ろう！さっきの説明の続きを聞かせて？【見守り:断り】'

# Claude の画像入力が受け付ける形式（それ以外は、写真モードの入口で断る）
IMAGE_TYPES = {'image/jpeg', 'image/png', 'image/gif', 'image/webp'}

_client = None


def get_client():
    """Anthropic のクライアント（プロセスに1つ）。ライブラリはここで初めて読み込む"""
    global _client
    if _client is None:
        import anthropic
        _client = anthropic.Anthropic()
    return _client


def _text_of(response):
    """返事の本文（text のブロックだけをつなぐ。thinking などは含めない）"""
    if getattr(response, 'stop_reason', None) == 'refusal':
        return REFUSAL_REPLY
    return ''.join(
        getattr(block, 'text', '') or ''
        for block in (getattr(response, 'content', None) or [])
        if getattr(block, 'type', None) == 'text'
    )


def usage_of(response):
    """(入力トークン数, 出力トークン数)。分からなければ (None, None)"""
    usage = getattr(response, 'usage', None)
    if usage is None:
        return None, None
    return getattr(usage, 'input_tokens', None), getattr(usage, 'output_tokens', None)


class AnthropicChatSession:
    """Messages API は会話を覚えないので、毎回それまでの会話を全部送る（Groq と同じ考え方）"""

    def __init__(self, client, model, instruction, history=None):
        self._client = client
        self._model = model
        self._instruction = instruction
        # API に送る形の会話（写真を含む）。get_history() では文字だけを返す
        self._messages = []
        self._history = []
        for h in history or []:
            role = 'user' if h['role'] == 'user' else 'assistant'
            self._messages.append({'role': role, 'content': h['message']})
            self._history.append({'role': 'user' if role == 'user' else 'model', 'message': h['message']})

    def send_message(self, text, image=None):
        if image:
            data, mime_type = image
            content = [
                {'type': 'image', 'source': {
                    'type': 'base64', 'media_type': mime_type,
                    'data': base64.standard_b64encode(data).decode('ascii'),
                }},
                {'type': 'text', 'text': text or ''},
            ]
        else:
            content = text
        messages = self._messages + [{'role': 'user', 'content': content}]
        response = self._client.messages.create(
            model=self._model,
            max_tokens=MAX_TOKENS,
            system=self._instruction,
            messages=messages,
            output_config={'effort': EFFORT},
        )
        reply = _text_of(response)
        self._messages = messages + [{'role': 'assistant', 'content': reply}]
        self._history.append({'role': 'user', 'message': text})
        self._history.append({'role': 'model', 'message': reply})
        return SimpleNamespace(text=reply, usage=usage_of(response))

    def get_history(self):
        return list(self._history)


def generate_json(client, model, prompt, schema):
    """JSON Schema に沿った JSON を1回で作ってもらう（会話後の分析用）。戻り値は (辞書, (入力, 出力))"""
    response = client.messages.create(
        model=model,
        max_tokens=MAX_TOKENS,
        messages=[{'role': 'user', 'content': prompt}],
        output_config={'effort': EFFORT, 'format': {'type': 'json_schema', 'schema': schema}},
    )
    if getattr(response, 'stop_reason', None) == 'refusal':
        raise ValueError('analysis was refused')
    return json.loads(_text_of(response)), usage_of(response)
