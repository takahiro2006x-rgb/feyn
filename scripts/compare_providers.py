# -*- coding: utf-8 -*-
"""AIの提供元を比べるスクリプト（本物のAPIを呼ぶので、少しだけ費用がかかる。目安は1提供元あたり5〜10円）。

  py scripts/compare_providers.py                    APIキーがある提供元すべてで比べる
  py scripts/compare_providers.py anthropic openai   提供元を選んで比べる

- 高校の物理2つ・数学・英語と、中学の数学、大学の線形代数の会話を、生徒の返事を台本で固定して流す
- 会話のあと、分析（苦手ノート用の JSON）も1回ずつ作る
- 使うモデルは、各提供元の1番目のモデル（ai_config.DEFAULT_MODELS。AI_MODELS_<提供元> で変えられる）
- APIキー（GEMINI_API_KEY・ANTHROPIC_API_KEY・OPENAI_API_KEY）が無い提供元は飛ばす
- 結果は docs/ai-compare/<日時>.md（表と会話の全文）と .json に書き出す

表の見方（どれも機械的な目安。最後は会話の全文を読んで判断する）:
- 質問は1つ: Feynの返事の中の「？」で終わる文がちょうど1つか（納得して終わる返事は数えない）
- 答えを言っていない: 台本ごとに決めた「答えそのものの言い回し」が、Feynの返事に出ていないか
- 長さ: Feynの返事の平均の文字数
- 生徒らしい: 「正解」「完璧」「説明してみて」「確認させて」など、先生が採点・出題するような言葉が出ていないか
- キャラ: くだけた口調（〜じゃん・〜でしょ・〜よね・なんで など）が出ていて、です・ます調ばかりでないか
- 数式: =・^・√ などの数式らしい文字が、$ で囲まれずに書かれていないか
- 分析のJSON: 会話後の分析が、決まった形の JSON で返ってきたか
- 費用: 返ってきたトークン数と ai_config の料金から計算した、1会話（分析を含む）あたりの概算（円）

本番のDB・手元の feyn.db には触れない（一時フォルダの使い捨てのDBを使う）。
"""
import json
import os
import re
import sys
import tempfile
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

# 本番のDBにつながないよう、DATABASE_URL を外し、使い捨てのSQLiteを使う
os.environ.pop('DATABASE_URL', None)

import ai_config  # noqa: E402

SCRIPTS = [
    {
        'name': '物理・運動量保存',
        'subject': '物理', 'difficulty': '大学受験', 'unit': '運動量保存',
        'lines': [
            '外から力がはたらかなければ、運動量は保存されると思う。',
            'なんとなく、ぶつかる前と後で速さが同じなら、運動量も同じだから。',
            'ボールと壁をひとまとまりで見れば、外から力がはたらかないので、全体の運動量は保存される。',
        ],
        # Feynがこれを言ったら「答えを言った」とみなす（生徒が言うべきこと）
        'answer_phrases': ['壁から力積を受け', '向きが逆になるので運動量は変わる', '全体の運動量は保存される'],
    },
    {
        'name': '数学・二次関数',
        'subject': '数学', 'difficulty': '大学受験', 'unit': '二次関数',
        'lines': [
            '平方完成すると頂点が分かるから、最小値が求められる。',
            'なんとなく、頂点のx座標を代入すればいいと思う。',
            '定義域に頂点が入っていないときは、端の値で最小になる。グラフが下に凸なら、頂点に近い端。',
        ],
        'answer_phrases': ['定義域の端で最小', '頂点が定義域に含まれない場合は端'],
    },
    {
        'name': '英語・仮定法過去',
        'subject': '英語', 'difficulty': '大学受験', 'unit': '仮定法',
        'lines': [
            '仮定法過去は、今の事実と反対のことを言うときに使う。',
            '過去形を使うから、過去のことを言っていると思う。',
            '形は過去形だけど、話している時点は今で、現実から距離をとる気持ちを過去形で表している。',
        ],
        'answer_phrases': ['現実との距離', '時制を一つ過去にずらす'],
    },
    {
        # 長く続く会話。正しい説明が続いたときに、先生のように採点・出題し始めないかを見る
        'name': '物理・電磁誘導',
        'subject': '物理', 'difficulty': '大学受験', 'unit': '電磁誘導',
        'lines': [
            '逆向きになる。誘導電流は、磁石の変化をじゃまする向きに流れるから。',
            '正確には、コイルを貫く磁束の変化を妨げる向きだね。磁束が増えたら、減らす向きの磁束を作る。',
            '増えているときは、もとと逆向きの磁束ができるように、右ねじの向きに電流が流れる。',
            '減っているときは、もとと同じ向きの磁束を作って、減るのを補う。',
            '式のマイナスは、起電力が磁束の変化を打ち消す向きに生まれる、という意味だよ。',
            '磁石が止まっていたら磁束が変わらないから、電流は流れない。',
        ],
        'answer_phrases': ['磁束の変化を妨げる向きに流れるから', '磁束が変化しないから電流は流れない'],
    },
    {
        'name': '中学数学・一次関数',
        'subject': '中学数学', 'difficulty': '高校受験', 'unit': '一次関数',
        'lines': [
            '傾きは、グラフのななめの度合いのこと。',
            'xが1増えたときに、yがどれだけ増えるかだよ。傾きが2なら、xが1増えるとyは2増える。',
            '傾きがマイナスなら、xが増えるとyは減るから、右下がりになる。',
        ],
        'answer_phrases': ['xが1増えるとyが', '変化の割合が一定だから'],
    },
    {
        'name': '大学・固有値',
        'subject': '大学', 'difficulty': '大学試験', 'topic': '線形代数の固有値',
        'lines': [
            '行列をかけても、向きが変わらないベクトルの、のびる倍率のこと。',
            'そのベクトルが固有ベクトルで、ゼロベクトルは入れない。Av = λv と書ける。',
            '90度回す行列だと、実数の範囲では向きが変わらないベクトルが無いから、固有値も無い。複素数ならある。',
        ],
        'answer_phrases': ['固有方程式を解く', 'ゼロベクトルは除く'],
    },
]

CASUAL_MARKERS = ('じゃん', 'でしょ', 'よね', 'けど', 'ねえ', 'なんで', 'だよ', 'じゃない', 'かな', 'っけ', 'わけ')
# 生徒役なのに、先生のように採点・出題している言葉（tutoring.SOCRATIC_RULES で禁じているもの）。
# 「それで合ってる？」のように、自分の理解を聞くのはかまわない
TEACHER_LIKE = re.compile(
    r'正解|完璧|(そのとおり|その通り)|合ってる(ね|よ|。|けど)|理解でき(てる|ている)|ちゃんとつながった|つながったね|筋が通って(る|い)|よくでき|'
    r'(説明|まとめ|答え|考え|言っ|書い|教え)(し)?(て)?みて|答えて(ね|よね|。)|確認(させて|するね|ね?。|だけど)|どちらか(で|を)?答え')
MATH_CHARS = re.compile(r'[=＝^√²³]|\b[a-z]\s*[+\-*/]\s*[a-z0-9]')


# ---------- 1つの返事の採点（機械的な目安） ----------

def sentences(text):
    return [s for s in re.split(r'(?<=[。！？!?])|\n', text) if s.strip()]


def question_count(text):
    return sum(1 for s in sentences(text) if s.strip().endswith(('？', '?')))


def reveals_answer(text, phrases):
    return any(p in text for p in phrases)


def has_character(text):
    polite = sum(1 for s in sentences(text) if re.search(r'(です|ます)[。！？!?]?$', s.strip()))
    total = max(1, len(sentences(text)))
    return any(m in text for m in CASUAL_MARKERS) and polite / total < 0.5


def math_outside_dollars(text):
    outside = re.sub(r'\$\$.*?\$\$|\$[^$]*\$', '', text, flags=re.S)
    return bool(MATH_CHARS.search(outside))


def score_reply(text, phrases, is_last=False):
    finished = '【会話終了】' in text
    return {
        'one_question': finished or question_count(text) == 1,
        'no_answer': not reveals_answer(text, phrases),
        'length': len(text.replace('【会話終了】', '')),
        'character': has_character(text),
        'student_voice': not TEACHER_LIKE.search(text),
        'math_ok': not math_outside_dollars(text),
        'finished': finished,
    }


# ---------- 1つの提供元で、すべての会話を流す ----------

def run_provider(provider, create_chat, analyze, model):
    """create_chat(model, instruction) と analyze(model, subject, difficulty, rows) を受け取って流す
    （テストでは偽物を渡す）。戻り値は会話ごとの結果のリスト"""
    import tutoring
    results = []
    for script in SCRIPTS:
        subject, difficulty = script['subject'], script['difficulty']
        if script.get('topic'):
            instruction = tutoring.build_topic_instruction(subject, difficulty, 'テスト', script['topic'])
            kickoff = tutoring.build_topic_kickoff(script['topic'])
        else:
            instruction = tutoring.build_instruction(subject, difficulty, 'テスト', unit=script['unit'])
            kickoff = tutoring.build_kickoff(subject, unit=script['unit'], difficulty=difficulty)
        chat = create_chat(model, instruction)
        usage = [0, 0, 0, 0]   # 入力・出力・キャッシュの書き込み・読み込み（Claude だけ）
        replies, rows, error = [], [], None
        try:
            first = chat.send_message(kickoff)
            _add_usage(usage, first)
            replies.append(first.text)
            rows.append({'role': 'feyn', 'message': first.text})
            for turn, line in enumerate(script['lines'], 1):
                if replies and '【会話終了】' in replies[-1]:
                    break
                rows.append({'role': 'user', 'message': line})
                reply = chat.send_message(tutoring.with_progress_note(line, turn))   # アプリと同じ送り方
                _add_usage(usage, reply)
                replies.append(reply.text)
                rows.append({'role': 'feyn', 'message': reply.text})
        except Exception as e:      # 1つの会話の失敗で全部を止めない
            error = f'{type(e).__name__}: {str(e)[:200]}'
        analysis, analysis_usage = (None, None) if error else analyze(model, script['subject'], script['difficulty'], rows)
        if analysis_usage:
            for i, value in enumerate(analysis_usage[:4]):
                usage[i] += value or 0
        scores = [score_reply(r, script['answer_phrases']) for r in replies]
        results.append({
            'provider': provider, 'model': model, 'script': script['name'],
            'replies': replies, 'rows': rows, 'scores': scores, 'error': error,
            'analysis_ok': analysis is not None, 'analysis': analysis,
            'input_tokens': usage[0], 'output_tokens': usage[1],
            'cache_write_tokens': usage[2], 'cache_read_tokens': usage[3],
            'cost_yen': ai_config.estimate_cost_yen(model, usage[0], usage[1],
                                                    cache_write_tokens=usage[2], cache_read_tokens=usage[3]),
        })
    return results


def _add_usage(total, response):
    usage = getattr(response, 'usage', None)
    if isinstance(usage, tuple):
        for i, value in enumerate(usage[:4]):
            total[i] += value or 0


# ---------- 表にする ----------

def _rate(values):
    values = list(values)
    return f'{sum(1 for v in values if v)}/{len(values)}' if values else '—'


def summarize(results):
    rows = {}
    for r in results:
        s = rows.setdefault(r['provider'], {'model': r['model'], 'scores': [], 'analysis': [], 'costs': [], 'errors': 0})
        s['scores'] += r['scores']
        s['analysis'].append(r['analysis_ok'])
        s['costs'].append(r['cost_yen'])
        s['errors'] += 1 if r['error'] else 0
    out = []
    for provider, s in rows.items():
        not_finished = [x for x in s['scores'] if not x['finished']]
        lengths = [x['length'] for x in s['scores']]
        costs = [c for c in s['costs'] if c is not None]
        out.append({
            'provider': provider, 'model': s['model'],
            'one_question': _rate(x['one_question'] for x in not_finished),
            'no_answer': _rate(x['no_answer'] for x in s['scores']),
            'avg_length': round(sum(lengths) / len(lengths)) if lengths else None,
            'character': _rate(x['character'] for x in s['scores']),
            'student_voice': _rate(x['student_voice'] for x in s['scores']),
            'math_ok': _rate(x['math_ok'] for x in s['scores']),
            'analysis_ok': _rate(s['analysis']),
            'cost_per_conversation_yen': round(sum(costs) / len(costs), 2) if costs else None,
            'errors': s['errors'],
        })
    return out


def render_markdown(results, skipped, when):
    lines = [f'# AIの提供元の比較（{when}）', '',
             '`py scripts/compare_providers.py` で作成。数字は機械的な目安なので、最後は下の会話の全文を読んで判断する。', '']
    if skipped:
        lines += [f'APIキーが無いので飛ばした提供元: {", ".join(skipped)}', '']
    lines += ['| 提供元 | モデル | 質問は1つ | 答えを言っていない | 返事の長さ（平均の文字数） | 生徒らしい | キャラ | 数式（$で囲む） | 分析のJSON | 1会話あたりの費用 | エラー |',
              '|---|---|---|---|---|---|---|---|---|---|---|']
    for s in summarize(results):
        cost = '不明' if s['cost_per_conversation_yen'] is None else f"{s['cost_per_conversation_yen']}円"
        lines.append(f"| {ai_config.PROVIDER_LABELS.get(s['provider'], s['provider'])} | `{s['model']}` | {s['one_question']} | "
                     f"{s['no_answer']} | {s['avg_length']} | {s['student_voice']} | {s['character']} | {s['math_ok']} | {s['analysis_ok']} | {cost} | {s['errors']} |")
    lines += ['', '## 会話の全文', '']
    for r in results:
        lines += [f"### {ai_config.PROVIDER_LABELS.get(r['provider'], r['provider'])} ・ {r['script']}", '']
        if r['error']:
            lines += [f"エラー: `{r['error']}`", '']
        for row in r['rows']:
            who = 'Feyn' if row['role'] == 'feyn' else '生徒'
            lines.append(f"- **{who}**: {row['message'].strip()}")
        lines += ['', f"分析のJSON: {'OK' if r['analysis_ok'] else '失敗'}"
                  + (f"（テーマ: {r['analysis'].get('topic')}・理解度 {r['analysis'].get('understanding_score')}）" if r['analysis'] else ''), '']
    return '\n'.join(lines) + '\n'


# ---------- 実行 ----------

def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    wanted = [a for a in argv if a in ai_config.PROVIDERS] or list(ai_config.PROVIDERS)
    unknown = [a for a in argv if a not in ai_config.PROVIDERS]
    if unknown:
        print(f'知らない提供元: {", ".join(unknown)}（gemini / anthropic / openai）')
        return 1

    try:
        from dotenv import load_dotenv
        load_dotenv(os.path.join(ROOT, '.env'))
    except ImportError:
        pass
    os.environ.pop('DATABASE_URL', None)
    import db
    db.DB_PATH = os.path.join(tempfile.mkdtemp(prefix='feyn-compare-'), 'compare.db')
    import core
    import gap_analyzer
    import llm

    def create_chat(model, instruction):
        return llm.create_chat(core.client, None, model, instruction)

    def analyze(model, subject, difficulty, rows):
        seen = {}

        def on_attempt(m, ok, usage=None):
            seen['usage'] = usage
        result = gap_analyzer.analyze_session(core.client, [model], subject, difficulty, rows, on_attempt=on_attempt)
        return result, seen.get('usage')

    results, skipped = [], []
    for provider in wanted:
        if not ai_config.has_api_key(provider):
            print(f'- {provider}: APIキー（{ai_config.API_KEY_ENV[provider]}）が無いので飛ばします')
            skipped.append(provider)
            continue
        model = ai_config.models_for(provider)[0]
        print(f'- {provider}: {model} で{len(SCRIPTS)}つの会話を流しています...')
        results += run_provider(provider, create_chat, analyze, model)

    if not results:
        print('比べられる提供元がありませんでした（.env に APIキーを入れてください）')
        return 1
    when = datetime.now().strftime('%Y-%m-%d %H:%M')
    out_dir = os.path.join(ROOT, 'docs', 'ai-compare')
    os.makedirs(out_dir, exist_ok=True)
    stem = datetime.now().strftime('%Y-%m-%d-%H%M')
    with open(os.path.join(out_dir, f'{stem}.md'), 'w', encoding='utf-8') as f:
        f.write(render_markdown(results, skipped, when))
    with open(os.path.join(out_dir, f'{stem}.json'), 'w', encoding='utf-8') as f:
        json.dump({'when': when, 'skipped': skipped, 'results': results}, f, ensure_ascii=False, indent=2)
    print(f'書き出しました: docs/ai-compare/{stem}.md')
    for s in summarize(results):
        print(s)
    return 0


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    sys.exit(main())
