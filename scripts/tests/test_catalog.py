# tests/test_catalog.py — 目錄層:ID 對齊、checkbox/註記保護、升級不長新行
import sys, pathlib, tempfile
sys.path.insert(0, str(pathlib.Path(__file__).parents[1]))
import catalog
import statelib


def make_entry(**kw):
    base = {'raw_url': 'https://www.facebook.com/share/p/T1/', 'canonical_url': 'fb:share:T1',
            'aliases': [], 'platform': 'fb', 'platform_id': 'share:T1',
            'saved_date': '2026-06-01', 'first_seen': '2026-06-11', 'last_seen': '2026-06-11',
            'fetch_status': 'frozen', 'catalog_status': 'not_listed', 'ingest_status': 'none',
            'staged_path': 'staged/x.md', 'material_path': None,
            'author': '作者A', 'preview': '預覽文', 'error': None,
            'exclude_reason': None, 'fetched_ts': None}
    base.update(kw)
    return base


def run_update(proj, state):
    old_proj = catalog.PROJ
    try:
        catalog.PROJ = proj  # 不能動 statelib.PROJ 真值,只換 catalog 的寫出目標
        items = [(eid, e) for eid, e in state['entries'].items()]
        items.sort(key=lambda x: x[1].get('saved_date') or '', reverse=True)
        catalog.update_catalog('FB', items, state)
    finally:
        catalog.PROJ = old_proj


def test():
    state = {'version': 2, 'entries': {
        'aaaaaaaaaa': make_entry(),
        'bbbbbbbbbb': make_entry(raw_url='https://www.facebook.com/share/p/T2/',
                                 fetch_status='failed_transient', staged_path=None,
                                 author=None, preview=None, error='HTTP 500'),
    }}
    with tempfile.TemporaryDirectory() as td:
        proj = pathlib.Path(td)
        run_update(proj, state)
        f = proj / '目錄-FB.md'
        text1 = f.read_text(encoding='utf-8')
        assert '<!-- li:aaaaaaaaaa -->' in text1 and '<!-- li:bbbbbbbbbb -->' in text1
        assert catalog.FAIL_HEADER in text1, '失敗條目進失敗區'

        # 使用者勾選 + 行尾手寫註記
        text2 = text1.replace('- [ ] 2026-06-01 作者A', '- [x] 2026-06-01 作者A')
        text2 = text2.replace(') <!-- li:aaaaaaaaaa -->', ') ★這篇必讀 <!-- li:aaaaaaaaaa -->')
        f.write_text(text2, encoding='utf-8')

        # 重跑(state 無變化)→ 整檔原樣
        run_update(proj, state)
        assert f.read_text(encoding='utf-8') == text2, 'state 沒變不得動任何行'

        # 機器欄位更新(preview 改善)→ 重寫該行但 checkbox + 註記保留
        state['entries']['aaaaaaaaaa']['preview'] = '更好的預覽'
        run_update(proj, state)
        text3 = f.read_text(encoding='utf-8')
        line_a = next(l for l in text3.splitlines() if 'li:aaaaaaaaaa' in l)
        assert line_a.startswith('- [x] '), 'checkbox 不可覆蓋'
        assert '★這篇必讀' in line_a, '使用者註記不可覆蓋'
        assert '更好的預覽' in line_a, '機器欄位要更新'

        # 失敗→凍結升級:對齊舊條目,不長新行,checkbox 保留
        state['entries']['bbbbbbbbbb'].update(
            fetch_status='frozen', staged_path='staged/t2.md',
            author='作者B', preview='救回來了', error=None)
        run_update(proj, state)
        text4 = f.read_text(encoding='utf-8')
        assert text4.count('li:bbbbbbbbbb') == 1, '升級不得長出第二行'
        line_b = next(l for l in text4.splitlines() if 'li:bbbbbbbbbb' in l)
        assert '[全文](staged/t2.md)' in line_b and 'HTTP 500' not in line_b

        # 入庫標記
        state['entries']['aaaaaaaaaa'].update(
            ingest_status='ingested', material_path='10、素材池/2026-06-12_X.md')
        run_update(proj, state)
        line_a2 = next(l for l in f.read_text(encoding='utf-8').splitlines()
                       if 'li:aaaaaaaaaa' in l)
        assert '✅ 已入庫 [[2026-06-12_X]]' in line_a2
        assert line_a2.startswith('- [x] ') and '★這篇必讀' in line_a2
    print('test_catalog OK')


def test_bare_link_user_note():
    """#3 回歸:bare_link / failed 行的 ID 後手寫註記,機器欄位變動重寫時不可清掉
    (舊版 extract 只認 frozen 行 [原連結],bare 行回 '' → 註記遺失)。"""
    state = {'version': 2, 'entries': {
        'cccccccccc': make_entry(
            raw_url='https://example.com/a', canonical_url='https://example.com/a',
            platform='web', platform_id=None, fetch_status='bare_link',
            staged_path=None, author=None, preview=None, error='登入牆'),
    }}
    with tempfile.TemporaryDirectory() as td:
        proj = pathlib.Path(td)
        run_update(proj, state)
        f = proj / '目錄-FB.md'
        text = f.read_text(encoding='utf-8')
        assert '裸連結' in text and '<!-- li:cccccccccc -->' in text
        # 使用者在 ID 註解之後手寫註記
        f.write_text(text.replace('<!-- li:cccccccccc -->',
                                  '<!-- li:cccccccccc --> ✍️手動存過了'),
                     encoding='utf-8')
        # 機器欄位變動(error 改)→ hash 變 → 重寫該 bare 行
        state['entries']['cccccccccc']['error'] = '404 已刪'
        run_update(proj, state)
        line = next(l for l in f.read_text(encoding='utf-8').splitlines()
                    if 'li:cccccccccc' in l)
        assert '✍️手動存過了' in line, 'bare_link 行 ID 後手寫註記不可被機器覆蓋'
        assert '404 已刪' in line, '機器欄位(error)要更新'
    print('test_bare_link_user_note OK')


if __name__ == '__main__':
    test()
    test_bare_link_user_note()
