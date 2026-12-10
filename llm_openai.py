# -*- coding: utf-8 -*-
"""OpenAI の会話を、llm.py の共通の形（.send_message / .get_history）で扱う。

- ライブラリ（openai）は、実際に使うときに初めて読み込む（AI_PROVIDER が gemini のときは読み込まない）
- APIキーは環境変数 OPENAI_API_KEY（openai.OpenAI() がそこから読む）
- Chat Completions を使う（gpt-6-luna が対応していることを公式のモデルのページで確認した）:
    client.chat.completions.create(model=..., messages=[...], reasoning_effort=..., max_completion_tokens=...)
  * 画像は content の image_url（data URL）で渡す
  * JSON がほしいとき（会話後の分析）は response_format の json_schema（strict）を使う
"""
import base64
import json
from types import SimpleNamespace

MAX_COMPLETION_TOKENS = 16000   # 推論のトークンも含むので小さくしすぎない
REASONING_EFFORT = 'low'        # 会話は速さ優先

# 【見守り:断り】は、運営の「要確認の会話」に記録するための目印（safety.py が取り除いてから生徒に見せる）
REFUSAL_REPLY = 'ごめん、その話にはぼくは答えられないんだ。勉強の話に戻ろう！さっきの説明の続きを聞かせて？【見守り:断り】'

IMAGE_TYPES = {'image/jpeg', 'image/png', 'image/gif', 'image/webp'}

_client = None


def get_client():
    """OpenAI のクライアント（プロセスに1つ）。ライブラリはここで初めて読み込む"""
    global _client
    if _client is None:
        import openai
        _client = openai.OpenAI()
    return _client


def _text_of(response):
    choices = getattr(response, 'choices', None) or []
    if not choices:
        return ''
    message = choices[0].message
    if getattr(message, 'refusal', None):
        return REFUSAL_REPLY
    return message.content or ''


def usage_of(response):
    usage = getattr(response, 'usage', None)
    if usage is None:
        return None, None
    return getattr(usage, 'prompt_tokens', None), getattr(usage, 'completion_tokens', None)


class OpenAIChatSession:
    """Chat Completions は会話を覚えないので、毎回それまでの会話を全部送る"""

    def __init__(self, client, model, instruction, history=None):
        self._client = client
        self._model = model
        self._instruction = instruction
        self._messages = []
        self._history = []
        for h in history or []:
            role = 'user' if h['role'] == 'user' else 'assistant'
            self._messages.append({'role': role, 'content': h['message']})
            self._history.append({'role': 'user' if role == 'user' else 'model', 'message': h['message']})

    def send_message(self, text, image=None):
        if image:
            data, mime_type = image
            url = f"data:{mime_type};base64,{base64.standard_b64encode(data).decode('ascii')}"
            content = [
                {'type': 'text', 'text': text or ''},
                {'type': 'image_url', 'image_url': {'url': url}},
            ]
        else:
            content = text
        messages = self._messages + [{'role': 'user', 'content': content}]
        response = self._client.chat.completions.create(
            model=self._model,
            messages=[{'role': 'system', 'content': self._instruction}] + messages,
            reasoning_effort=REASONING_EFFORT,
            max_completion_tokens=MAX_COMPLETION_TOKENS,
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
    response = client.chat.completions.create(
        model=model,
        messages=[{'role': 'user', 'content': prompt}],
        response_format={'type': 'json_schema',
                         'json_schema': {'name': 'feyn_analysis', 'schema': schema, 'strict': True}},
        reasoning_effort=REASONING_EFFORT,
        max_completion_tokens=MAX_COMPLETION_TOKENS,
    )
    message = response.choices[0].message
    if getattr(message, 'refusal', None):
        raise ValueError('analysis was refused')
    return json.loads(message.content), usage_of(response)
