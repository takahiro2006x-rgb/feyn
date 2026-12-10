# =====================================================
# LLMプロバイダの抽象化層
#
# Gemini（google-genai）・Groq（OpenAI互換）・Anthropic（Claude）・OpenAI を、同じ
# .send_message(text) -> オブジェクト(.text と .usage を持つ) / .get_history() のインターフェースで
# 扱えるようにする。会話履歴はプレーンな {'role': 'user'|'model', 'message': str}
# の辞書リストに統一し、フォールバックでモデルが切り替わっても会話の文脈を引き継げるようにする。
#
# どの提供元を使うかは ai_config.py（環境変数 AI_PROVIDER）で決める。
# Anthropic・OpenAI の部分は llm_anthropic.py・llm_openai.py に分けてあり、使うときだけライブラリを読み込む。
# .usage は (入力トークン数, 出力トークン数)。分からなければ (None, None)
# =====================================================
from types import SimpleNamespace

from google.genai import types as genai_types

import ai_config

# Groqは無料枠がGeminiとは別カウントのため、Gemini全モデル枯渇時の
# 最終フォールバックとして使う（GROQ_API_KEY未設定なら自動的に使われない）
GROQ_MODELS = [
    'llama-3.3-70b-versatile',
    'llama-3.1-8b-instant',
]


# 呼び出しに失敗したときのエラーの種類。予備のモデルに切り替えるかどうかの判断に使う
ERROR_QUOTA      = 'quota'       # 無料枠の上限（429）。枠はモデルごとに別なので、次のモデルで試せる
ERROR_OVERLOADED = 'overloaded'  # 一時的な過負荷（503）。少し待つか、次のモデルで試せる
ERROR_NOT_FOUND  = 'not_found'   # モデルが見つからない（404）。提供終了など。次のモデルで試せる
ERROR_CREDIT     = 'credit'      # 提供元のクレジット（前払いの残高）切れ。同じ提供元のどのモデルも失敗するので打ち切る
ERROR_OTHER      = 'other'       # それ以外（入力の誤りなど）。次のモデルでも同じ結果になりやすいので打ち切る

# 次のモデルで試す価値があるエラー
RETRYABLE_ON_NEXT_MODEL = {ERROR_QUOTA, ERROR_OVERLOADED, ERROR_NOT_FOUND}


def classify_error(exc):
    """Gemini（google-genai）・Groq の例外を、上の4種類に分ける。
    どちらのライブラリも、HTTPの状態コードを属性（code / status_code）か、メッセージの中に持っている"""
    code = getattr(exc, 'code', None)
    if not isinstance(code, int):
        code = getattr(exc, 'status_code', None)
    text = str(exc)
    # Anthropic はクレジット（前払いの残高）が切れると 400 で
    # 「Your credit balance is too low to access the Anthropic API」を返す。ほかの 400 と分けて、運営が気づけるようにする
    lowered_text = text.lower()
    if 'credit balance' in lowered_text and ('too low' in lowered_text or 'insufficient' in lowered_text):
        return ERROR_CREDIT
    if code == 429 or '429' in text or 'RESOURCE_EXHAUSTED' in text:
        return ERROR_QUOTA
    # Anthropic は過負荷を 529（overloaded_error）で返す
    if code in (503, 529) or '503' in text or 'UNAVAILABLE' in text or 'overloaded_error' in text:
        return ERROR_OVERLOADED
    # 提供が終わったモデルは「見つからない（404 NOT_FOUND）」になる。
    # 予備の並びに古いモデルが残っていても、そこで止まらずに次の予備へ進めるようにする
    if (code in (404, 410) or '404' in text or 'NOT_FOUND' in text
            or 'is not found' in text or 'no longer available' in text):
        return ERROR_NOT_FOUND
    # 提供元によっては、提供終了を 404 ではなく 400 で返す
    # （Groq は 400 で code が model_decommissioned、「has been decommissioned and is no longer supported」）。
    # 「モデル」についての提供終了・存在しないの文言があるときだけ、次の予備へ進む（入力の誤りの400は打ち切る）
    lowered = text.lower()
    if 'model' in lowered and any(word in lowered for word in _RETIRED_MODEL_WORDS):
        return ERROR_NOT_FOUND
    return ERROR_OTHER


# 提供が終わった・存在しないモデルのエラーに出てくる言葉（小文字で比べる）
_RETIRED_MODEL_WORDS = (
    'model_decommissioned', 'decommissioned', 'model_not_found', 'does not exist',
    'no longer supported', 'has been deprecated', 'is deprecated', 'was deprecated', 'been retired', 'is retired',
)


def gemini_usage(response):
    """Gemini の返事の (入力トークン数, 出力トークン数)。思考のトークンも出力に数える"""
    meta = getattr(response, 'usage_metadata', None)
    if meta is None:
        return None, None
    output = (getattr(meta, 'candidates_token_count', None) or 0) + (getattr(meta, 'thoughts_token_count', None) or 0)
    return getattr(meta, 'prompt_token_count', None), (output or None)


def usage_of(response):
    """どの提供元の返事でも (入力, 出力) を取り出す（.usage を持つ共通の返事・Gemini の返事）"""
    usage = getattr(response, 'usage', None)
    # Claude は (入力, 出力, キャッシュの書き込み, キャッシュの読み込み) の4つ
    if isinstance(usage, tuple) and len(usage) in (2, 4):
        return usage
    return gemini_usage(response)


def to_json_schema(schema):
    """Gemini の形のスキーマ（'OBJECT' など大文字の型）を、Anthropic・OpenAI の JSON Schema にする。
    OpenAI の strict に合わせて、オブジェクトの項目はすべて required、追加の項目は認めない"""
    out = {}
    kind = (schema.get('type') or '').lower()
    if kind:
        out['type'] = kind
    if 'description' in schema:
        out['description'] = schema['description']
    if 'enum' in schema:
        out['enum'] = list(schema['enum'])
    if kind == 'object':
        props = schema.get('properties') or {}
        out['properties'] = {k: to_json_schema(v) for k, v in props.items()}
        out['required'] = list(props.keys())
        out['additionalProperties'] = False
    if kind == 'array' and 'items' in schema:
        out['items'] = to_json_schema(schema['items'])
    return out


class GeminiChatSession:
    """google-genaiのネイティブなチャットオブジェクトを共通インターフェースに合わせる"""

    def __init__(self, native_chat):
        self._chat = native_chat

    def send_message(self, text, image=None):
        # image: (bytes, mime_type) のタプル。写真モード（自分の問題をアップロード）用。
        if image:
            data, mime_type = image
            parts = [genai_types.Part.from_bytes(data=data, mime_type=mime_type)]
            if text:
                parts.append(genai_types.Part.from_text(text=text))
            response = self._chat.send_message(parts)
        else:
            response = self._chat.send_message(text)
        return SimpleNamespace(text=response.text or '', usage=gemini_usage(response))

    def get_history(self):
        plain = []
        for content in self._chat.get_history():
            role = 'user' if content.role == 'user' else 'model'
            text = ''.join(p.text for p in content.parts if getattr(p, 'text', None))
            plain.append({'role': role, 'message': text})
        return plain


class GroqChatSession:
    """Groq（OpenAI互換API）はステートレスなので、毎回メッセージ全履歴を組み立てて送る"""

    def __init__(self, groq_client, model, instruction, history=None):
        self._client      = groq_client
        self._model       = model
        self._instruction = instruction
        self._history      = list(history) if history else []

    def send_message(self, text, image=None):
        # Groqのモデルは画像非対応（写真モードは常にGeminiだけを使うため呼ばれない想定）
        messages = [{'role': 'system', 'content': self._instruction}]
        for h in self._history:
            role = 'user' if h['role'] == 'user' else 'assistant'
            messages.append({'role': role, 'content': h['message']})
        messages.append({'role': 'user', 'content': text})

        resp  = self._client.chat.completions.create(model=self._model, messages=messages)
        reply = resp.choices[0].message.content or ''

        self._history.append({'role': 'user', 'message': text})
        self._history.append({'role': 'model', 'message': reply})
        usage = getattr(resp, 'usage', None)
        return SimpleNamespace(text=reply, usage=(getattr(usage, 'prompt_tokens', None),
                                                  getattr(usage, 'completion_tokens', None)))

    def get_history(self):
        return list(self._history)


def create_chat(gemini_client, groq_client, model, instruction, history=None):
    """model名に応じてGemini/Groqいずれかのチャットセッションを作る。
    history はプロバイダ非依存のプレーン辞書リスト（{'role','message'}）。
    """
    if model in GROQ_MODELS:
        return GroqChatSession(groq_client, model, instruction, history=history)
    provider = ai_config.provider_of_model(model)
    if provider == 'anthropic':
        import llm_anthropic
        return llm_anthropic.AnthropicChatSession(llm_anthropic.get_client(), model, instruction, history=history)
    if provider == 'openai':
        import llm_openai
        return llm_openai.OpenAIChatSession(llm_openai.get_client(), model, instruction, history=history)

    config_kwargs = {'system_instruction': instruction}
    if model.startswith('gemini-2.5'):
        # 2.5系は思考モードが既定でONになり応答が遅くなるためOFFにする
        config_kwargs['thinking_config'] = genai_types.ThinkingConfig(thinking_budget=0)

    gemini_history = None
    if history:
        gemini_history = [
            genai_types.Content(
                role=('user' if h['role'] == 'user' else 'model'),
                parts=[genai_types.Part(text=h['message'])],
            )
            for h in history
        ]

    native = gemini_client.chats.create(
        model=model,
        config=genai_types.GenerateContentConfig(**config_kwargs),
        history=gemini_history,
    )
    return GeminiChatSession(native)
