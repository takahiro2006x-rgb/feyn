# -*- coding: utf-8 -*-
"""LP用の画像を作るスクリプト（開発用。本番では動かない）。

  py scripts/lp_shots.py app          本物のアプリ画面（デモデータ）を撮って static/lp/ に WebP で保存
  py scripts/lp_shots.py lp OUTDIR [prefix] [URL]   LPのページ全体を 375px と 1280px で撮って OUTDIR に保存
                                      （URL に起動中の開発サーバーを指定すると、そこを撮る）
  py scripts/lp_shots.py ogp          OGP画像（1200×630）を static/lp/ogp.png に書き出す
  py scripts/lp_shots.py chat OUTDIR [prefix]   チャット画面をスマホ・PC×ライト・ダーク×3場面で撮る
  py scripts/lp_shots.py pages OUTDIR [prefix]  マイページ・ログイン・先生の画面・特商法などを撮る

安全のために:
- Render 上（RENDER）や DATABASE_URL が設定された環境では、何もせずに止まる
- データは一時フォルダの使い捨て SQLite に作る。feyn.db にも本番DBにも触れない
- AI（Gemini/Groq）は一度も呼ばない。会話・分析・ヒントは下の台本で置き換える
- 名前は「デモ生徒A」などの架空のもの、メールは example.com

必要なもの: pip install playwright pillow（ブラウザはPCに入っている Chrome を使う）
"""
import os
import sys

if os.environ.get('RENDER') or (os.environ.get('DATABASE_URL') or '').strip():
    sys.exit('本番の環境（RENDER または DATABASE_URL が設定済み）では実行できません。')

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import tempfile  # noqa: E402
import threading  # noqa: E402
from types import SimpleNamespace  # noqa: E402

import db as db_module  # noqa: E402

if db_module.USE_POSTGRES:
    sys.exit('Postgres に接続する設定になっています。デモは SQLite でしか動かしません。')

_tmpdir = tempfile.mkdtemp(prefix='feyn-demo-')
db_module.DB_PATH = os.path.join(_tmpdir, 'demo.db')

import app as app_module  # noqa: E402
import core  # noqa: E402
import gap_analyzer  # noqa: E402
import llm  # noqa: E402

assert not db_module.USE_POSTGRES and db_module.DB_PATH.startswith(_tmpdir)

PORT = 5077
BASE = f'http://127.0.0.1:{PORT}'
OUT_STATIC = os.path.join(ROOT, 'static', 'lp')
PASSWORD = 'demo-pass-1234'   # 使い捨てDBの中だけで使う

# ========================================
# 台本（AIの代わりに返す文章）
# ========================================
SCRIPTS = {
    '物理': [
        'ボールが壁にぶつかって、同じ速さ 5 m/s ではね返ったとする。速さが変わってないなら、ボールの運動量も保存されてるってこと？',
        'じゃあ聞くけど、運動量が変わったのは何のせい？ 壁はボールに何をしてるの？',
        'なるほど…！ ボールだけを見るか、壁までまとめて1つと見るかで答えが変わるんだね。やっとわかった、ありがとう！【会話終了】',
    ],
    '数学': [
        '放物線 y = x² と直線 y = x + 2 で囲まれた面積、公式で一発って聞いたけど、なんでその公式が使えるの？',
        'その公式、交点が2つあるときだけって言ったよね。じゃあ、なんで交点の x 座標が積分の範囲になるの？',
        'そっか、上の線から下の線を引いて積分してるんだ。やっとつながった！【会話終了】',
    ],
    '英語': [
        'If I were you の were って、主語が I なのになんで was じゃないの？',
        '「事実と違うから過去にずらす」って、今の話なのに過去形を使う理由になる？',
        '現実から距離がある気持ちを時制で表してるのか。なるほど、わかった！【会話終了】',
    ],
    '化学': [
        'pH が 1 小さくなると、水素イオンの濃度は何倍になるの？ 1 増えるだけじゃないの？',
        'じゃあ、なんで log を使うと「10倍」が「1」になるの？',
        'そういうことか！ 桁を数えてるだけなんだね。ありがとう！【会話終了】',
    ],
}

STUDENT_LINES = {
    '物理': [
        '向きが逆になるから、運動量は保存されないと思う。なんとなく、壁が力を加えるから。',
        '壁がボールに力積を加えるから、ボールだけを見ると運動量は変わる。ボールと壁をまとめて1つと見れば、外から力ははたらかないから保存される。',
    ],
    '数学': [
        'なんとなく公式に当てはめた。1/6 公式は交点が2つあるときに使える。',
        '交点で2つのグラフが入れかわるから、そこが範囲の端になる。',
    ],
    '英語': [
        '事実と違うことを言う仮定法だから、形を過去にずらしてる。',
        '現実から距離がある、っていう気持ちを時制で表してるから。',
    ],
    '化学': [
        '10倍になる。pH は水素イオン濃度の log だから。',
        'log は桁の数を表すから、10倍になるたびに1ずつ変わる。',
    ],
}

ANALYSES = {
    '物理': {
        'topic': '運動量保存則', 'understanding_score': 64,
        'summary': '「保存されない」ことには気づけたが、どこまでを1つの物体系と見るかがあいまい。',
        'gaps': [
            {'gap_type': 'vague', 'description': '「外から力がはたらかない」の範囲（どこまでを1つの物体系と見るか）',
             'evidence': 'なんとなく、壁が力を加えるから。', 'suggested_question': 'ボールと壁をまとめて見たらどうなる？'},
            {'gap_type': 'missing_prerequisite', 'description': '運動量は向きを持つ量（ベクトル）であること',
             'evidence': '向きが逆になるから、運動量は保存されないと思う。', 'suggested_question': '向きが変わると運動量はどう変わる？'},
        ],
    },
    '数学': {
        'topic': '放物線と直線で囲まれた面積', 'understanding_score': 58,
        'summary': '公式は使えるが、なぜ使えるのかの説明が抜けている。',
        'gaps': [
            {'gap_type': 'vague', 'description': '1/6公式が「交点が2つあるとき」だけ使える理由',
             'evidence': 'なんとなく公式に当てはめた。', 'suggested_question': 'なぜ交点が2つ必要？'},
            {'gap_type': 'missing_prerequisite', 'description': '定積分と面積の関係',
             'evidence': '交点で2つのグラフが入れかわるから。', 'suggested_question': '面積を積分で表すと？'},
        ],
    },
    '英語': {
        'topic': '仮定法過去', 'understanding_score': 78,
        'summary': '形の説明はできている。were になる理由をもう一歩深めたい。',
        'gaps': [
            {'gap_type': 'misconception', 'description': '仮定法の were を「過去の出来事」と混同している',
             'evidence': '形を過去にずらしてる。', 'suggested_question': '今の話なのに過去形なのはなぜ？'},
        ],
    },
    '化学': {
        'topic': 'pHと水素イオン濃度', 'understanding_score': 70,
        'summary': '10倍の関係は言えたが、log の意味の説明が弱い。',
        'gaps': [
            {'gap_type': 'vague', 'description': '常用対数（log）が「桁」を表すこと',
             'evidence': 'pH は水素イオン濃度の log だから。', 'suggested_question': 'log10(100) はいくつ？'},
        ],
    },
}


# チャット画面の撮影用（py scripts/lp_shots.py chat）。4往復して、最後にFeynが納得する長めの会話。
# LP用の撮影（app）の会話は変えないよう、chat のときだけ物理の台本をこちらに差し替える
CHAT_SCRIPT = [
    'ボールが壁にぶつかって、同じ速さ 5 m/s ではね返ったとする。速さが変わってないなら、ボールの運動量も保存されてるってこと？',
    'じゃあ聞くけど、運動量が変わったのは何のせい？ 壁はボールに何をしてるの？',
    '力積ってことは $F\\Delta t = \\Delta p$ だよね。ボールの質量が 0.2 kg なら、運動量の変化は具体的にいくつになる？',
    'なるほど、向きをマイナスで表すんだね。でも最初「保存されない」って言ってたよね。じゃあ、運動量が保存されるのはどんなとき？',
    'なるほど…！ ボールだけを見るか、壁までまとめて1つと見るかで答えが変わるんだね。やっとわかった、ありがとう！【会話終了】',
]
CHAT_LINES = [
    '向きが逆になるから、運動量は保存されないと思う。なんとなく、壁が力を加えるから。',
    '壁がボールに力積を加えるから、その分だけボールの運動量が変わる。',
    '右向きを正にすると $\\Delta p = 0.2 \\times (-5) - 0.2 \\times 5 = -2$ で、大きさは 2 kg·m/s。',
    'ボールと壁をまとめて1つと見れば、外から力ははたらかないから保存される。',
]
CHAT_WAIT = ['5 m/s', '壁はボールに何をしてるの', '運動量の変化は具体的に', '保存されるのはどんなとき', 'やっとわかった']
PHOTO_REPLY = ('写真の問題だね！ 質量 0.2 kg のボールが 5 m/s で壁に当たって、同じ速さではね返る…'
               'ってことは、はね返る前と後で、ボールの運動量はどれだけ変わったの？')
_chat_mode = False


def _subject_of(instruction):
    for subject in SCRIPTS:
        if subject in instruction:
            return subject
    return '物理'


class ScriptedChat:
    """llm.create_chat の代わり。何回目の返事かは会話履歴の長さで決める"""

    def __init__(self, instruction, history=None):
        self.subject = _subject_of(instruction)
        self.history = list(history) if history else []

    def send_message(self, text, image=None):
        lines = CHAT_SCRIPT if (_chat_mode and self.subject == '物理') else SCRIPTS[self.subject]
        if image is not None:      # 写真モードの最初の質問
            self.history += [{'role': 'user', 'message': text}, {'role': 'model', 'message': PHOTO_REPLY}]
            return SimpleNamespace(text=PHOTO_REPLY)
        n = sum(1 for h in self.history if h['role'] == 'user')
        reply = lines[min(n, len(lines) - 1)]
        self.history.append({'role': 'user', 'message': text})
        self.history.append({'role': 'model', 'message': reply})
        return SimpleNamespace(text=reply)

    def get_history(self):
        return list(self.history)


def install_mocks():
    llm.create_chat = lambda gemini_client, groq_client, model, instruction, history=None: \
        ScriptedChat(instruction, history)
    gap_analyzer.analyze_session = lambda client, models, subject, *a, **k: ANALYSES.get(subject)
    core.generate_once = lambda instruction, text, kind, conv_id=None: (
        '力積、物体系' if kind == 'hint' else
        'ボールだけを見ると、壁から力積を受けるので運動量は変わります。ボールと壁をまとめて1つの物体系と見れば、外から力がはたらかないので保存されます。')


def start_server():
    from werkzeug.serving import make_server
    core.init_db()
    server = make_server('127.0.0.1', PORT, app_module.app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


# ========================================
# デモデータ（アプリのAPIを通して作るので、本物と同じ形になる）
# ========================================
# 先生は同じ塾・学校の生徒しか見られないので、デモの先生と生徒は「デモ塾」に入れる
DEMO_SCHOOL = {}


def _demo_school():
    if not DEMO_SCHOOL:
        import schools
        DEMO_SCHOOL.update(schools.create_school('デモ塾'))
    return DEMO_SCHOOL


def _signup(client, email, name, teacher=False, join=True):
    body = {'email': email, 'name': name, 'password': PASSWORD,
            'security_question': core.SECURITY_QUESTIONS[0], 'security_answer': 'demo',
            'birth_year': 2000, 'birth_month': 1,   # デモの生徒は18歳以上にしておく
            'agree_terms': True}
    if teacher:
        body['teacher_code'] = _demo_school()['teacher_code']
    elif join:
        body['join_code'] = _demo_school()['join_code']
    res = client.post('/api/signup', json=body)
    assert res.status_code == 200, res.get_json()
    with core.get_db() as conn:   # 初回の説明（オンボーディング）は撮影の邪魔なので済みにする
        # 「今、どこで勉強してる？」も答えたことにして、すぐ科目が出るようにする
        conn.execute("UPDATE users SET onboarded = 1, school_stage = 'high', study_purpose = 'exam' WHERE email = ?", (email,))
        conn.commit()


def _run_conversation(client, subject):
    res = client.post('/api/start', json={'subject': subject, 'difficulty': '大学受験', 'teacher_name': 'デモ'})
    key = res.get_json()['session_key']
    for line in STUDENT_LINES[subject]:
        client.post('/api/chat', json={'message': line, 'session_key': key})
    client.post('/api/complete', json={'session_key': key})


def seed():
    teacher = app_module.app.test_client()
    _signup(teacher, 'demo-teacher@example.com', 'デモ先生', teacher=True)
    for letter, subjects in [('B', ['数学', '英語']), ('C', ['英語']), ('D', ['化学', '数学'])]:
        c = app_module.app.test_client()
        _signup(c, f'demo-{letter.lower()}@example.com', f'デモ生徒{letter}')
        for subject in subjects:
            _run_conversation(c, subject)
    # 撮影用の生徒（会話はブラウザで実際に操作する）
    _signup(app_module.app.test_client(), 'demo-a@example.com', 'デモ生徒A')
    with core.get_db() as conn:
        student_b = conn.execute("SELECT id FROM users WHERE email = 'demo-b@example.com'").fetchone()['id']
    teacher.post('/api/dashboard/assignments', json={'student_id': student_b, 'subject': '物理', 'unit': '運動量'})
    # どこにも入っていない生徒と、運営アカウント（運営の画面の確認用）
    _signup(app_module.app.test_client(), 'demo-e@example.com', 'デモ生徒E', join=False)
    _signup(app_module.app.test_client(), 'demo-operator@example.com', 'デモ運営', join=False)
    import schools
    schools.set_operator('demo-operator@example.com', True)


# ========================================
# 撮影
# ========================================
def _browser(p):
    return p.chromium.launch(channel='chrome', headless=True)


def _login(context, email):
    res = context.request.post(BASE + '/api/login', data={'email': email, 'password': PASSWORD})
    assert res.ok, res.text()


def _save_webp(png_path, name, width=520):
    """表示サイズの2倍までに縮めて、WebPで保存する（スマホ画面は枠の中で約260px → 520px）"""
    from PIL import Image
    img = Image.open(png_path).convert('RGB')
    if img.width > width:
        img = img.resize((width, round(img.height * width / img.width)), Image.LANCZOS)
    out = os.path.join(OUT_STATIC, name)
    img.save(out, 'WEBP', quality=80, method=6)
    print('saved', os.path.relpath(out, ROOT), img.size, f'{os.path.getsize(out) // 1024}KB')


def shoot_app():
    from playwright.sync_api import sync_playwright
    install_mocks()
    start_server()
    seed()
    os.makedirs(OUT_STATIC, exist_ok=True)
    tmp_png = os.path.join(_tmpdir, 'shot.png')
    phone = dict(viewport={'width': 375, 'height': 760}, device_scale_factor=2, is_mobile=True,
                 has_touch=True, reduced_motion='reduce', locale='ja-JP')

    with sync_playwright() as p:
        browser = _browser(p)

        # --- 生徒: 会話（しくみの01〜03）→ 結果 → 苦手ノート ---
        # しくみの3枚は、同じ物理・運動量の会話の流れで撮る。LPで縦に場所を取りすぎないよう、少し低い画面で撮る
        ctx = browser.new_context(**{**phone, 'viewport': {'width': 375, 'height': 640}})
        _login(ctx, 'demo-a@example.com')
        page = ctx.new_page()
        page.goto(BASE + '/')
        page.wait_for_load_state('networkidle')
        page.evaluate('window.launchConfetti = () => {}')   # 紙吹雪が画面にかぶらないように
        page.locator('.subject[data-subject="物理"]').click()
        page.get_by_text('Feynにおまかせ').click()
        page.wait_for_selector('#messages .message.feyn .bubble >> text=5 m/s')
        page.wait_for_timeout(500)

        def shot_messages(name, index, block='start'):
            """会話の index 番目の発言が画面の上（block='end' なら下）に来るようにして撮る"""
            page.evaluate("([i, b]) => { const m = document.querySelectorAll('#messages .message')[i];"
                          " if (m) m.scrollIntoView({block: b}); }", [index, block])
            page.wait_for_timeout(400)
            page.screenshot(path=tmp_png)
            _save_webp(tmp_png, name)

        # 01: Feynが最初の質問をしてくる
        shot_messages('app-step1.webp', 0)
        # 02: ヒントでキーワードをもらい、自分の言葉で説明する（次の説明を入力しているところ）
        first, second = STUDENT_LINES['物理']
        page.locator('#hintBtn').click()
        page.wait_for_selector('#messages .bubble >> text=力積', timeout=15000)
        page.fill('.input-area textarea', first)
        page.locator('.input-area .send-btn').click()
        page.wait_for_selector('#messages .bubble >> text=壁はボールに何をしてるの', timeout=15000)
        page.fill('.input-area textarea', second)
        page.evaluate("document.querySelector('.input-area textarea').scrollTop = 0")   # 入力中の文の頭を見せる
        shot_messages('app-step2.webp', 1)
        # 03: Feynの質問に答え直し、Feynが納得する（結果画面を閉じた後の会話を撮る）
        page.locator('.input-area .send-btn').click()
        page.wait_for_selector('#resultOverlay', state='visible', timeout=15000)
        page.wait_for_timeout(600)
        # 結果のカードは画面より縦に長いので、見出し（〇〇 クリア！）が見える一番上を撮る
        page.evaluate("""() => { for (const el of [document.getElementById('resultOverlay'), document.getElementById('resultCard')])
                                 if (el) el.scrollTop = 0; }""")
        page.wait_for_timeout(300)
        page.screenshot(path=tmp_png)
        _save_webp(tmp_png, 'app-result.webp')
        page.evaluate('closeResult()')
        shot_messages('app-step3.webp', 5, block='end')   # Feynが納得した最後の発言まで入れる

        page.goto(BASE + '/mypage?tab=gaps')
        page.wait_for_timeout(1200)
        page.get_by_text('テーマ別の理解度').first.evaluate("el => window.scrollTo(0, el.getBoundingClientRect().top + scrollY - 130)")
        page.wait_for_timeout(300)
        page.screenshot(path=tmp_png)
        _save_webp(tmp_png, 'app-gaps.webp')
        ctx.close()

        # --- 先生: ダッシュボード → 生徒の詳細 ---
        # 先生の画面はPCで使う作りなので、PCの幅で撮る（LPではブラウザの枠に入れて見せる）
        ctx = browser.new_context(viewport={'width': 1180, 'height': 800}, device_scale_factor=1,
                                  reduced_motion='reduce', locale='ja-JP')
        _login(ctx, 'demo-teacher@example.com')
        page = ctx.new_page()
        page.goto(BASE + '/dashboard')
        page.wait_for_selector('#tableWrap table', timeout=15000)
        page.wait_for_timeout(800)
        # LPで見せたい「つまずきマップ」と「生徒一覧」だけを残す（運営向けの使用量や空の欄は隠す）
        page.evaluate("""() => {
          for (const id of ['summary', 'metricsWrap', 'usageWrap', 'submissionsWrap']) {
            const el = document.getElementById(id);
            if (!el) continue;
            const head = el.previousElementSibling;
            if (head && head.classList.contains('section-header')) head.style.display = 'none';
            el.style.display = 'none';
          }
        }""")
        page.wait_for_timeout(300)
        bottom = page.evaluate("document.getElementById('tableWrap').getBoundingClientRect().bottom + scrollY + 24")
        page.screenshot(path=tmp_png, clip={'x': 0, 'y': 0, 'width': 1180, 'height': min(bottom, 900)})
        _save_webp(tmp_png, 'teacher-dashboard.webp', width=1120)
        with core.get_db() as conn:
            sid = conn.execute("SELECT id FROM users WHERE email = 'demo-b@example.com'").fetchone()['id']
        page.goto(f'{BASE}/dashboard/student/{sid}')
        page.wait_for_timeout(1500)
        page.locator('.tab-btn[data-tab="gaps"]').click()
        page.wait_for_timeout(500)
        page.screenshot(path=tmp_png, clip={'x': 0, 'y': 0, 'width': 1180, 'height': 760})
        _save_webp(tmp_png, 'teacher-student.webp', width=1120)
        ctx.close()
        browser.close()


def _make_problem_photo(path):
    """写真モード用の「問題集のページ」の画像（架空の問題）"""
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new('RGB', (900, 560), '#FBFAF5')
    d = ImageDraw.Draw(img)
    for y in range(40, 560, 36):
        d.line([(30, y), (870, y)], fill='#DCE6EE', width=1)
    font_path = next((p for p in ['C:/Windows/Fonts/YuGothM.ttc', 'C:/Windows/Fonts/meiryo.ttc'] if os.path.exists(p)), None)
    big = ImageFont.truetype(font_path, 34) if font_path else ImageFont.load_default()
    small = ImageFont.truetype(font_path, 28) if font_path else ImageFont.load_default()
    d.text((40, 52), '問題 12　運動量と力積', fill='#1B2A33', font=big)
    lines = ['質量 0.2 kg のボールが、なめらかな床の上を', '5 m/s で進んで鉛直な壁に垂直に当たり、',
             '同じ速さではね返った。', '(1) ボールの運動量の変化を求めよ。', '(2) ボールが壁から受けた力積を求めよ。']
    for i, line in enumerate(lines):
        d.text((40, 128 + i * 72), line, fill='#33424D', font=small)
    img.save(path)


def shoot_chat(out_dir, prefix=''):
    """チャット画面を、スマホ・PC × ライト・ダーク × 3つの場面で撮る（デザインの見直し用）。
    場面: chat（4往復目・ヒント表示中）／clear（Feynが納得して結果が出たところ）／photo（写真モードの始まり）
    動きを減らす設定で撮り、演出の途中で写らないようにする"""
    global _chat_mode
    from playwright.sync_api import sync_playwright
    _chat_mode = True
    install_mocks()
    start_server()
    seed()
    with core.get_db() as conn:   # 何度も会話を始めるので、撮影用の生徒はライフ無制限（有料プラン扱い）にする
        conn.execute("UPDATE users SET subscription_status = 'active' WHERE email = 'demo-a@example.com'")
        conn.commit()
    os.makedirs(out_dir, exist_ok=True)
    photo = os.path.join(_tmpdir, 'problem.png')
    _make_problem_photo(photo)

    sizes = [('sp', dict(viewport={'width': 375, 'height': 812}, is_mobile=True, has_touch=True)),
             ('pc', dict(viewport={'width': 1280, 'height': 800}))]
    with sync_playwright() as p:
        browser = _browser(p)
        for size, opts in sizes:
            for theme in ['light', 'dark']:
                ctx = browser.new_context(color_scheme=theme, reduced_motion='reduce', locale='ja-JP',
                                          device_scale_factor=1, **opts)
                _login(ctx, 'demo-a@example.com')
                page = ctx.new_page()

                def shot(state):
                    page.wait_for_timeout(700)
                    path = os.path.join(out_dir, f'{prefix}{size}-{theme}-{state}.png')
                    page.screenshot(path=path)
                    print('saved', os.path.relpath(path, ROOT))

                def send(text, wait_text):
                    page.fill('.input-area textarea', text)
                    page.locator('.input-area .send-btn').click()
                    page.wait_for_selector(f'#messages .bubble >> text={wait_text}', timeout=15000)

                page.goto(BASE + '/')
                page.wait_for_load_state('networkidle')
                page.evaluate('window.launchConfetti = () => {}')   # 紙吹雪の途中で写らないように
                page.get_by_text('Feynにおまかせ').click()
                page.wait_for_selector(f'#messages .bubble >> text={CHAT_WAIT[0]}', timeout=15000)
                for line, wait_text in zip(CHAT_LINES[:3], CHAT_WAIT[1:4]):
                    send(line, wait_text)
                page.locator('#hintBtn').click()
                page.wait_for_selector('#messages .bubble.hint', timeout=15000)
                shot('chat')
                send(CHAT_LINES[3], CHAT_WAIT[4])
                page.wait_for_selector('#resultOverlay', state='visible', timeout=15000)
                page.evaluate("document.getElementById('resultCard').scrollTop = 0")
                shot('clear')

                page.goto(BASE + '/')
                page.wait_for_load_state('networkidle')
                page.get_by_text('Feynにおまかせ').wait_for(timeout=15000)
                page.set_input_files('#photoUploadInput', photo)
                page.wait_for_selector('#photoSendBtn', timeout=15000)
                page.locator('#photoSendBtn').click()
                page.wait_for_selector('#messages .bubble >> text=写真の問題だね', timeout=15000)
                shot('photo')
                ctx.close()
        browser.close()


def shoot_pages(out_dir, prefix=''):
    """チャット以外の画面を、スマホ・PC × ライト・ダークで撮る（デザインをそろえる作業の確認用）。
    マイページ（偏差値・苦手ノート・学習のきろく）・ログイン・先生のダッシュボード・生徒の詳細・特商法・プライバシーポリシー"""
    from playwright.sync_api import sync_playwright
    install_mocks()
    start_server()
    seed()
    os.makedirs(out_dir, exist_ok=True)
    with core.get_db() as conn:
        sid = conn.execute("SELECT id FROM users WHERE email = 'demo-b@example.com'").fetchone()['id']
    sizes = [('sp', dict(viewport={'width': 375, 'height': 812}, is_mobile=True, has_touch=True)),
             ('pc', dict(viewport={'width': 1280, 'height': 800}))]

    with sync_playwright() as p:
        browser = _browser(p)
        for size, opts in sizes:
            for theme in ['light', 'dark']:
                def shot(page, name):
                    page.wait_for_timeout(600)
                    path = os.path.join(out_dir, f'{prefix}{name}-{size}-{theme}.png')
                    page.screenshot(path=path)
                    print('saved', os.path.relpath(path, ROOT))

                base = dict(color_scheme=theme, reduced_motion='reduce', locale='ja-JP', device_scale_factor=1, **opts)
                # 生徒: マイページ
                ctx = browser.new_context(**base)
                _login(ctx, 'demo-b@example.com')
                page = ctx.new_page()
                for tab in ['hensachi', 'gaps', 'history']:
                    page.goto(f'{BASE}/mypage?tab={tab}')
                    page.wait_for_load_state('networkidle')
                    if tab == 'history':
                        head = page.locator('.session-head').first
                        if head.count():
                            head.click()
                            page.wait_for_load_state('networkidle')
                    shot(page, f'mypage-{tab}')
                ctx.close()
                # ログイン（未ログイン）・特商法・プライバシーポリシー
                ctx = browser.new_context(**base)
                page = ctx.new_page()
                for path, name in [('/login', 'login'), ('/tokushoho', 'tokushoho'), ('/privacy', 'privacy')]:
                    page.goto(BASE + path)
                    page.wait_for_load_state('networkidle')
                    shot(page, name)
                ctx.close()
                # 先生: ダッシュボード・生徒の詳細
                ctx = browser.new_context(**base)
                _login(ctx, 'demo-teacher@example.com')
                page = ctx.new_page()
                page.goto(BASE + '/dashboard')
                page.wait_for_load_state('networkidle')
                shot(page, 'dashboard')
                page.goto(f'{BASE}/dashboard/student/{sid}')
                page.wait_for_load_state('networkidle')
                tab = page.locator('.tab-btn[data-tab="gaps"]')
                if tab.count():
                    tab.click()
                shot(page, 'student')
                ctx.close()
                # 運営アカウント: 全組織のダッシュボード（生徒の詳細を1つ開いてから、閲覧の記録が出るように）
                ctx = browser.new_context(**base)
                _login(ctx, 'demo-operator@example.com')
                page = ctx.new_page()
                page.goto(f'{BASE}/dashboard/student/{sid}')
                page.wait_for_load_state('networkidle')
                page.goto(BASE + '/dashboard')
                page.wait_for_load_state('networkidle')
                shot(page, 'dashboard-operator')
                page.locator('#accessLogSection').scroll_into_view_if_needed()
                shot(page, 'dashboard-operator-log')
                ctx.close()
        browser.close()


def shoot_lp(out_dir, prefix='', base=None):
    """LPのページ全体。動きを減らす設定で開き、演出の途中で写らないようにする"""
    from playwright.sync_api import sync_playwright
    if base is None:      # 起動中の開発サーバー（例: http://localhost:5000）を指定しなければ、使い捨てのサーバーを立てる
        start_server()
    base = base or BASE
    os.makedirs(out_dir, exist_ok=True)
    with sync_playwright() as p:
        browser = _browser(p)
        for name, opts in [('mobile-375', dict(viewport={'width': 375, 'height': 812}, device_scale_factor=1,
                                                is_mobile=True, has_touch=True)),
                           ('pc-1280', dict(viewport={'width': 1280, 'height': 800}, device_scale_factor=1))]:
            ctx = browser.new_context(reduced_motion='reduce', locale='ja-JP', color_scheme='light', **opts)
            page = ctx.new_page()
            page.goto(base + '/landing')
            # 遅延読み込みの画像も写るように、先に全部読み込ませる
            page.evaluate("() => { for (const img of document.images) { img.loading = 'eager'; img.decoding = 'sync'; } }")
            page.wait_for_function('[...document.images].every(i => i.complete && i.naturalWidth > 0)', timeout=15000)
            # 画面下に固定するボタンは、ページ全体の画像では途中に貼りついて見えるので、撮るときだけ隠す
            page.add_style_tag(content='#stickyCta { display: none !important; }')
            page.wait_for_timeout(800)
            path = os.path.join(out_dir, f'{prefix}{name}-full.png')
            page.screenshot(path=path, full_page=True)
            height = page.evaluate('document.documentElement.scrollHeight')
            print('saved', os.path.relpath(path, ROOT), f'height={height}px')
            ctx.close()
        browser.close()


def shoot_ogp():
    from playwright.sync_api import sync_playwright
    start_server()
    os.makedirs(OUT_STATIC, exist_ok=True)
    with sync_playwright() as p:
        browser = _browser(p)
        ctx = browser.new_context(viewport={'width': 1200, 'height': 630}, device_scale_factor=1,
                                  reduced_motion='reduce', color_scheme='light')
        page = ctx.new_page()
        page.goto('file:///' + os.path.join(ROOT, 'scripts', 'ogp.html').replace('\\', '/'))
        page.wait_for_timeout(1500)   # Webフォントの読み込みを待つ
        out = os.path.join(OUT_STATIC, 'ogp.png')
        page.screenshot(path=out)
        print('saved', os.path.relpath(out, ROOT))
        browser.close()


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else ''
    if cmd == 'app':
        shoot_app()
    elif cmd == 'lp' and len(sys.argv) > 2:
        shoot_lp(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else '', sys.argv[4] if len(sys.argv) > 4 else None)
    elif cmd == 'pages' and len(sys.argv) > 2:
        shoot_pages(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else '')
    elif cmd == 'chat' and len(sys.argv) > 2:
        shoot_chat(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else '')
    elif cmd == 'ogp':
        shoot_ogp()
    else:
        sys.exit(__doc__)
