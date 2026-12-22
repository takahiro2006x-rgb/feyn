"""典型問題集の書き忘れを調べて、一覧（単元 → 名前と出やすさ）を出す。 使い方: py docs/knowledge/check.py [--list]"""
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).parent
FIELDS = ['設定', '出やすさ', 'レベル', '筋道', '結果', '落としやすい所', 'Feynの質問', '分かったと言える条件', '参考']
bad = []


def entries(name):
    unit = ''
    for part in re.split(r'^(?=#{1,3} )', (HERE / f'{name}.md').read_text(encoding='utf-8'), flags=re.M):
        if part.startswith('# '):
            unit = part.split('\n')[0][2:]
        found = re.match(r'### ([PMC]\d\d) (.+)', part)
        if found:
            yield unit, found[1], found[2], dict(re.findall(r'^- \*\*(.+?)\*\*: (.+)$', part, flags=re.M)), part


for name in ('physics', 'math', 'chemistry'):
    if not (HERE / f'{name}.md').exists():
        continue
    text = (HERE / f'{name}.md').read_text(encoding='utf-8')
    links = dict(re.findall(r'^\[(\w+)\]: (\S+)$', text, flags=re.M))
    verify = HERE / f'verify_{name}.py'
    checked = set(re.findall(r"@check\('(\w+)'\)", verify.read_text(encoding='utf-8'))) if verify.exists() else set()
    rows, seen = list(entries(name)), set()
    for unit, key, title, f, part in rows:
        say = lambda what: bad.append(f'{key} {title}: {what}')
        [say(f'{x} がない') for x in FIELDS if x not in f]
        if key in seen:
            say('番号が重なっている')
        seen.add(key)
        if f.get('出やすさ', '')[:2].strip(' —') not in ('高', '中', '低', '不明'):
            say('出やすさが 高・中・低・不明 で始まっていない')
        if not re.match('共通テスト|標準|難関', f.get('レベル', '')):
            say('レベルの書き方')
        if f.get('Feynの質問', '').count('「') < 2:
            say('質問が2つない')
        [say(f'参考 {tag} のURLがない') for tag in re.findall(r'\[(\w+)\]', part) if tag not in links]
        if ('検算済み' in f.get('結果', '')) != (key in checked):
            say('「検算済み」と検算のコードが合っていない')
        if '検算済み' not in f.get('結果', '') and '出典で確認' not in f.get('結果', '') and '【要確認】' not in part:
            say('確かめ方が書かれていない')
        if part.count('$') % 2:
            say('$ の数が奇数')
    freq = [f['出やすさ'].split(' ')[0] for _, _, _, f, _ in rows if '出やすさ' in f]
    print(name, f'{len(rows)}題', {x: freq.count(x) for x in ('高', '中', '低', '不明')}, '要確認', sum(p.count('【要確認】') for *_, p in rows))
    if '--list' in sys.argv:
        last = None
        for unit, key, title, f, _ in rows:
            print(('\n**' + unit + '**\n' if unit != last else '') + f'- {title}（{f["出やすさ"].split(" ")[0]}）')
            last = unit
print('\n'.join(bad) or '書き忘れはありません')
sys.exit(bool(bad))
