# -*- coding: utf-8 -*-
"""ホーム画面・タブのアイコン（icons/*.png）を、画面のロゴと同じ形から作る（開発用）。

  py scripts/build_icons.py

- icon-192 / icon-512: タブと一般用。角を丸め、外側は透明
- icon-maskable-192 / icon-maskable-512: Android用。端末が好きな形に切り抜くので、端まで緑で塗る
- icon-180: iPhone用（apple-touch-icon）。iPhoneは自分で角を丸め、透明な所を黒にするので、端まで緑で塗る

必要なもの: pip install playwright pillow（ブラウザはPCに入っている Chrome を使う）
"""
import io
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GREEN = '#58CC02'   # theme.css の --brand
# index.html のロゴと同じ角帽（viewBox 0 0 24 24）
# つなぎ目に細い緑の線が見えないよう、同じ白で細く縁取る
CAP = ('<path d="M2 9.5 12 5l10 4.5L12 14z"/>'
       '<path d="M6.5 11.6V16c0 1.2 2.5 2.5 5.5 2.5s5.5-1.3 5.5-2.5v-4.4L12 14z"/>')
ICONS = [('icon-192.png', 192, True), ('icon-512.png', 512, True), ('icon-180.png', 180, False),
         ('icon-maskable-192.png', 192, False), ('icon-maskable-512.png', 512, False)]


def svg(size, rounded):
    # ロゴは 32px の四角に 20px の角帽、角の丸み 6px。同じ比率にする（角帽は切り抜かれない中央80%に収まる）
    radius = 6 if rounded else 0
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 32 32" style="display:block">'
            f'<rect width="32" height="32" rx="{radius}" fill="{GREEN}"/>'
            f'<g transform="translate(6 6.2) scale({20 / 24})" fill="#FFFFFF" stroke="#FFFFFF" stroke-width="0.25">{CAP}</g></svg>')


def main():
    from PIL import Image
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(channel='chrome', headless=True)
        for name, size, rounded in ICONS:
            page = browser.new_page(viewport={'width': size, 'height': size})
            page.set_content(f'<body style="margin:0;background:transparent">{svg(size, rounded)}</body>')
            png = page.screenshot(omit_background=True)
            page.close()
            img = Image.open(io.BytesIO(png)).convert('RGBA' if rounded else 'RGB')
            img.save(os.path.join(ROOT, 'icons', name), optimize=True)
            print('saved', name, img.size, img.mode)
        browser.close()


if __name__ == '__main__':
    main()
