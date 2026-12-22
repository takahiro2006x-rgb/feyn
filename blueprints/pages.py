# -*- coding: utf-8 -*-
"""HTML/静的ファイルの配信ルート"""
import io
import os
import zlib

from flask import (Blueprint, Response, abort, jsonify, redirect, request, send_file, send_from_directory,
                   session)

import core
import landing_render
import ratelimit
from blueprints.school import can_open_dashboard, load_viewer

pages_bp = Blueprint('pages', __name__)

# DBや.envを外部に配信しないよう、公開ファイルはホワイトリスト方式にする
ALLOWED_STATIC = {'theme.css', 'style.css'}

# チャット画面のスクリプト。js/ の中に役割ごとに分けて置き、番号の順につないで /script.js として返す
# （1つの大きなファイルだったときと、ブラウザに届く中身も URL も同じ）
JS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'js')


def script_parts():
    return [os.path.join(JS_DIR, name) for name in sorted(os.listdir(JS_DIR)) if name.endswith('.js')]


@pages_bp.route('/')
def index():
    if not session.get('user_id'):
        return redirect('/landing')
    return send_from_directory('.', 'index.html')


@pages_bp.route('/landing')
def landing_page():
    # ログイン中でもLPを見られるようにする（LP側でログイン状態に応じてCTAを出し分ける）
    # 相談ボタンの欄だけ、CONTACT_EMAIL に合わせて差し替える（landing_render.py）
    return Response(landing_render.render_landing(billing_enabled=core.BILLING_ENABLED, ai_provider=core.AI_PROVIDER,
                                                  allow_minors=core.ALLOW_MINORS), mimetype='text/html')


@pages_bp.route('/tokushoho')
def tokushoho_page():
    # 特定商取引法に基づく表記。ログイン有無に関わらず誰でも見られる
    return send_from_directory('.', 'tokushoho.html')


@pages_bp.route('/privacy')
def privacy_page():
    # プライバシーポリシー。docs/drafts/privacy_policy.md から scripts/build_legal_pages.py で作り、
    # 「18歳以上の方のみ」の文を ALLOW_MINORS に合わせて出し分ける（landing_render.render_legal）
    return Response(landing_render.render_legal('privacy.html', allow_minors=core.ALLOW_MINORS), mimetype='text/html')


@pages_bp.route('/terms')
def terms_page():
    # 利用規約。作り方・出し分けはプライバシーポリシーと同じ
    return Response(landing_render.render_legal('terms.html', allow_minors=core.ALLOW_MINORS), mimetype='text/html')


@pages_bp.route('/login')
def login_page():
    if session.get('user_id'):
        return redirect('/')
    return send_from_directory('.', 'login.html')


# ===== LPの効果測定 =====
# 記録するのは「LPが表示された」「どのボタンが押された」だけ。user_id・IPアドレスなど、人を特定する情報は保存しない。
# ログインなしで呼べるので、1つのIPからの記録は一定回数までにする（数はメモリ上で数えるだけで、保存しない）
LP_EVENT_LIMIT = 30
LP_EVENT_WINDOW_SECONDS = 600


@pages_bp.route('/api/lp-event', methods=['POST'])
def lp_event():
    data = request.get_json(force=True, silent=True) or {}
    kind, place = data.get('type'), data.get('place')
    if kind == 'view':
        event_type, place = 'lp_view', None
    elif kind == 'cta' and place in core.LP_CTA_PLACES:
        event_type = 'lp_cta_click'
    elif kind == 'contact':
        event_type, place = 'lp_contact_click', None
    else:
        return '', 204   # 決まった形以外は記録しない（エラーも返さない）

    key = f'lp-event:{ratelimit.client_ip()}'
    if ratelimit.limiter.retry_after(key, LP_EVENT_LIMIT, LP_EVENT_WINDOW_SECONDS) > 0:
        return '', 204
    ratelimit.limiter.record_failure(key)   # 「失敗の回数」の仕組みを、記録の回数を数えるのに使う
    core.log_event(event_type, user_id=None, mode=place)
    return '', 204


# 学習のきろく・苦手ノートはマイページのタブに統合したため、旧URLはそちらへ誘導する
@pages_bp.route('/history')
def history_page():
    if not session.get('user_id'):
        return redirect('/login')
    return redirect('/mypage?tab=history')


@pages_bp.route('/gaps')
def gaps_page():
    if not session.get('user_id'):
        return redirect('/login')
    return redirect('/mypage?tab=gaps')


@pages_bp.route('/mypage')
def mypage_page():
    if not session.get('user_id'):
        return redirect('/login')
    return send_from_directory('.', 'mypage.html')


@pages_bp.route('/dashboard')
def dashboard_page():
    if not session.get('user_id'):
        return redirect('/login')
    # 先生と運営アカウントだけ（権限はクッキーではなくDBで確かめる）
    if not can_open_dashboard(load_viewer()):
        return redirect('/')
    return send_from_directory('.', 'dashboard.html')


@pages_bp.route('/dashboard/student/<int:student_id>')
def dashboard_student_page(student_id):
    if not session.get('user_id'):
        return redirect('/login')
    if not can_open_dashboard(load_viewer()):
        return redirect('/')
    return send_from_directory('.', 'student_detail.html')


@pages_bp.route('/api/public-config')
def public_config():
    """画面の出し分けに使う公開の設定（ログイン不要。秘密の値は含めない）"""
    return jsonify({'allow_minors': core.ALLOW_MINORS, 'billing_enabled': core.BILLING_ENABLED})


# ===== PWA用ファイル =====
# sw.jsはルート直下（/sw.js）で配信することで、スコープをアプリ全体にする
@pages_bp.route('/manifest.json')
def manifest():
    return send_from_directory('.', 'manifest.json')


@pages_bp.route('/sw.js')
def service_worker():
    return send_from_directory('.', 'sw.js')


@pages_bp.route('/icons/<path:filename>')
def icons(filename):
    return send_from_directory('icons', filename)


@pages_bp.route('/script.js')
def chat_script():
    chunks = []
    for path in script_parts():
        with open(path, 'rb') as f:
            chunks.append(f.read())
    body = b''.join(chunks)
    # ファイルをそのまま返していたときと同じく、変わっていなければ 304 を返せるようにする
    return send_file(io.BytesIO(body), mimetype='text/javascript', etag=f'{len(body)}-{zlib.crc32(body)}',
                     last_modified=max(os.path.getmtime(path) for path in script_parts()))


@pages_bp.route('/<path:path>')
def static_files(path):
    if path not in ALLOWED_STATIC:
        abort(404)
    return send_from_directory('.', path)
