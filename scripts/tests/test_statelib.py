# tests/test_statelib.py — state v2:upsert/alias 同一性 + retry policy 五態
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parents[1]))
import statelib


def test_upsert_alias():
    state = {'version': 2, 'entries': {}}
    p1 = [{'url': 'https://www.facebook.com/share/p/XYZ9/?mibextid=a',
           'date': '2026-01-01', 'category': 'fb', 'exclude_reason': None}]
    new1, seen1 = statelib.upsert_parsed(state, p1, '2026-06-01')
    assert len(new1) == 1 and not seen1
    eid = new1[0]
    # 疊加式重匯:同貼文的另一形態 → 0 新條目、記入 aliases、last_seen 更新
    p2 = [{'url': 'https://m.facebook.com/share/XYZ9/',
           'date': '2026-01-01', 'category': 'fb', 'exclude_reason': None}]
    new2, seen2 = statelib.upsert_parsed(state, p2, '2026-06-12')
    assert not new2 and seen2 == [eid], 'alias 形態不得長出第二條目'
    e = state['entries'][eid]
    assert 'https://m.facebook.com/share/XYZ9/' in e['aliases']
    assert e['first_seen'] == '2026-06-01' and e['last_seen'] == '2026-06-12'
    # 抓到 permalink 後 alias 也可反查
    statelib.add_alias(state, eid, 'https://www.facebook.com/user/posts/pfbid123')
    idx = statelib.build_lookup(state)
    import urlnorm
    assert idx[urlnorm.canonical('https://www.facebook.com/user/posts/pfbid123')] == eid
    print('test_upsert_alias OK')


def test_retry_policy():
    cases = {  # fetch_status → (預設重跑, 關 retry-transient 後)
        None: (True, True),                  # pending → 抓
        'frozen': (False, False),            # 永久 skip
        'excluded': (False, False),          # 永久 skip
        'failed_terminal': (False, False),   # 永久 skip
        'failed_transient': (True, False),   # 預設重試,可關
        'bare_link': (False, False),         # 不自動重抓(指名 --force 才升級)
    }
    for fs, (default, no_retry) in cases.items():
        e = {'fetch_status': fs}
        assert statelib.should_fetch(e) is default, f'{fs} 預設行為錯'
        assert statelib.should_fetch(e, retry_transient=False) is no_retry, f'{fs} no-retry 行為錯'
    print('test_retry_policy OK')


if __name__ == '__main__':
    test_upsert_alias()
    test_retry_policy()
