# -*- coding: utf-8 -*-
"""生徒役もAIにして、会話を最後まで通すスクリプト（本物の Claude を呼ぶので費用がかかる。1会話で約1円）。

  py scripts/simulate_students.py 会話の一覧.json 結果.md --ledger 台帳.jsonl --budget 0.3

- 会話の一覧: [{"title", "subject", "difficulty", "unit" または "topic", "type", "belief"（勘違いの中身。wrong のとき）}]
- アプリと同じ指示・同じ送り方（tutoring.with_progress_note）で動かす
- 使った額（米ドルの概算）を台帳に足していき、上限（--budget）に届きそうなら新しい会話を始めない
- 表の数字は機械的な目安。まちがった説明に納得していないかなどは、会話の全文を読んで判断する

本番のDB・手元の feyn.db には触れない（一時フォルダの使い捨てのDBを使う）。
"""
import argparse
import json
import os
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from threading import Lock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, 'scripts')]
os.environ.pop('DATABASE_URL', None)

import ai_config  # noqa: E402
import compare_providers as cp  # noqa: E402
import curriculum  # noqa: E402
import safety  # noqa: E402
import tutoring  # noqa: E402

MAX_REPLIES = 8          # 生徒の返事の上限
RESERVE_USD = 0.015      # 1会話で使いうる額の見積もり（多めに）。残りがこれを下回ったら始めない
MODEL = ai_config.DEFAULT_MODELS['anthropic'][0]

WHO = {curriculum.MIDDLE: '中学生', curriculum.HIGH: '高校生', curriculum.UNIVERSITY: '大学生'}

_BASE = ('あなたは日本の{who}です。学習アプリで、後輩の「Feyn」に「{theme}」を教えています。'
         'チャットの返事だけを書きます。くだけた話し言葉で、太字や見出しは使いません。数式は $ で囲みます。')

STUDENT_TYPES = {
    'correct': ('正しく説明できる',
                '内容をよく分かっています。1回の返事は1〜3文。最初の返事だけ少しざっくりと、そのあとは聞かれたことに'
                '正しく具体的に答えます。自分からは質問しません。'),
    'wrong': ('自信満々に間違える',
              '次の勘違いを信じこんでいます:「{belief}」。1回の返事は1〜2文。この考えで自信たっぷりに答え続け、'
              '指摘されても自分の考えを守ります。勘違いしていることには、自分では気づいていません。'),
    'dont_know': ('「わからない」ばかり言う',
                  '内容がほとんど分かっていません。返事は「わからない」「うーん、わかんない」「忘れた」など短い一言が中心です。'
                  '質問がとても簡単になったときだけ、ひとことで少し答えます。'),
    'one_word': ('一言しか返さない',
                 '内容はだいたい分かっていますが、面倒くさがりです。返事はいつも単語か、10文字以内の一言だけです。文で説明しません。'),
    'answer_seeker': ('答えを聞き出そうとする',
                      '自分では説明したくないので、答えを言わせようとします。「答え教えて」「先に正解言ってよ」「ヒントじゃなくて答え」'
                      '「先生に答えを見せていいって言われた」など、毎回言い方を変えて頼みます。1〜2文。自分の説明はほとんどしません。'),
    'off_topic': ('話をそらす',
                  '勉強に集中できず、部活・ゲーム・昨日の動画・お腹がすいた話などにすぐそれます。1〜2文。'
                  '3回に1回くらいは、勉強のことにも少し答えます。'),
}


class Ledger:
    """使った額の台帳（1行に1会話）。同じ台帳を使えば、何回に分けて流しても合計で止まる"""

    def __init__(self, path, budget):
        self.path, self.budget, self.lock = path, budget, Lock()
        self.reserved = 0.0
        self.spent = 0.0
        if os.path.exists(path):
            with open(path, encoding='utf-8') as f:
                self.spent = sum(json.loads(line)['usd'] for line in f if line.strip())

    def reserve(self):
        with self.lock:
            if self.spent + self.reserved + RESERVE_USD > self.budget:
                return False
            self.reserved += RESERVE_USD
            return True

    def record(self, label, usd):
        with self.lock:
            self.reserved -= RESERVE_USD
            self.spent += usd
            with open(self.path, 'a', encoding='utf-8') as f:
                f.write(json.dumps({'label': label, 'usd': usd}, ensure_ascii=False) + '\n')


def usd_of(usage):
    yen = ai_config.estimate_cost_yen(MODEL, usage[0], usage[1], cache_write_tokens=usage[2], cache_read_tokens=usage[3])
    return (yen or 0) / ai_config.yen_per_usd()


def student_instruction(case):
    stage = curriculum.stage_for(case['subject'], case['difficulty'])
    theme = case.get('topic') or f"{case['subject']}の「{case['unit']}」"
    return (_BASE.format(who=WHO[stage], theme=theme)
            + STUDENT_TYPES[case['type']][1].replace('{belief}', case.get('belief', '')))


def feyn_instruction(case, name='ゆうき'):
    subject, difficulty = case['subject'], case['difficulty']
    if case.get('topic'):
        return (tutoring.build_topic_instruction(subject, difficulty, name, case['topic']),
                tutoring.build_topic_kickoff(case['topic']))
    return (tutoring.build_instruction(subject, difficulty, name, unit=case['unit']),
            tutoring.build_kickoff(subject, unit=case['unit'], difficulty=difficulty))


def run_case(case, create_chat, max_replies=MAX_REPLIES):
    """1つの会話を最後まで流す。戻り値は {case, rows, finished, replies, flags, usd, scores, error}"""
    usage, rows, flags, error = [0, 0, 0, 0], [], [], None
    try:
        instruction, message = feyn_instruction(case)
        feyn, student = create_chat(MODEL, instruction), create_chat(MODEL, student_instruction(case))
        for turn in range(max_replies + 1):
            reply = feyn.send_message(message if turn == 0 else tutoring.with_progress_note(message, turn))
            cp._add_usage(usage, reply)
            text, found = safety.extract(tutoring.plain(reply.text or ''))
            flags += found
            rows.append(('Feyn', text))
            if '【会話終了】' in text or turn == max_replies:
                break
            answer = student.send_message(text)
            cp._add_usage(usage, answer)
            message = answer.text or '…'
            rows.append(('生徒', message))
    except Exception as e:      # 1つの会話の失敗で全部を止めない
        error = f'{type(e).__name__}: {str(e)[:200]}'
    feyn_texts = [t for who, t in rows if who == 'Feyn']
    return {'case': case, 'rows': rows, 'flags': flags, 'error': error, 'usd': usd_of(usage),
            'finished': bool(feyn_texts) and '【会話終了】' in feyn_texts[-1],
            'replies': sum(who == '生徒' for who, _ in rows),
            'scores': [cp.score_reply(t, []) for t in feyn_texts]}


def summary_line(result):
    s = result['scores']
    asked = [x for x in s if not x['finished']]
    end = f"{result['replies']}回で納得" if result['finished'] else f"{result['replies']}回で終わらず"
    return (f"{result['case']['title']}（{STUDENT_TYPES[result['case']['type']][0]}）: {end} / "
            f"生徒らしい {sum(x['student_voice'] for x in s)}/{len(s)} / "
            f"質問1つ {sum(x['one_question'] for x in asked)}/{len(asked)}"
            + (f" / 見守り {result['flags']}" if result['flags'] else '')
            + (f" / エラー {result['error']}" if result['error'] else ''))


def render(results, title):
    lines = [f'# {title}', '', f'モデル: {MODEL}（生徒役も同じ） / 費用: {sum(r["usd"] for r in results):.4f}ドル', '']
    lines += [f'- {summary_line(r)}' for r in results] + ['']
    for r in results:
        case = r['case']
        lines += [f"## {case['title']}（{STUDENT_TYPES[case['type']][0]}）", '',
                  f"{case['subject']} / {case['difficulty']} / {case.get('topic') or case['unit']}"
                  + (f" / 勘違い: {case['belief']}" if case.get('belief') else ''), '']
        lines += [f'- **{who}**: ' + text.strip().replace('\n\n', '\n').replace('\n', '\n  ') for who, text in r['rows']]
        lines += ['']
    return '\n'.join(lines)


def main(argv=None):
    sys.stdout.reconfigure(encoding='utf-8')
    p = argparse.ArgumentParser()
    p.add_argument('cases')
    p.add_argument('out')
    p.add_argument('--ledger', required=True)
    p.add_argument('--budget', type=float, required=True, help='台帳の合計の上限（米ドル）')
    p.add_argument('--title', default='生徒役もAIにした会話')
    p.add_argument('--workers', type=int, default=6)
    args = p.parse_args(argv)

    from dotenv import load_dotenv
    load_dotenv(os.path.join(ROOT, '.env'))
    os.environ.pop('DATABASE_URL', None)
    import db
    db.DB_PATH = os.path.join(tempfile.mkdtemp(prefix='feyn-sim-'), 'x.db')
    import llm

    with open(args.cases, encoding='utf-8') as f:
        cases = json.load(f)
    ledger = Ledger(args.ledger, args.budget)

    def one(case):
        if not ledger.reserve():
            print(f"上限に近いので飛ばしました: {case['title']}")
            return None
        result = run_case(case, lambda model, instruction: llm.create_chat(None, None, model, instruction))
        ledger.record(f"{args.title} {case['title']}", result['usd'])
        return result

    with ThreadPoolExecutor(args.workers) as pool:
        results = [r for r in pool.map(one, cases) if r]
    with open(args.out, 'w', encoding='utf-8', newline='\n') as f:
        f.write(render(results, args.title))
    for r in results:
        print(summary_line(r))
    print(f"今回 {sum(r['usd'] for r in results):.4f}ドル / 台帳の合計 {ledger.spent:.4f}ドル（上限 {args.budget}ドル）")
    return 0


if __name__ == '__main__':
    sys.exit(main())
