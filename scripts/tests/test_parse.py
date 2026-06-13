# tests/test_parse.py — 解析 + 格式驗證 + canonical 級同檔去重
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parents[1]))
import parse

FIXTURE = """2024.06.19 星期三
00:31 Don j https://www.facebook.com/share/p/AAA/?mibextid=xfxF2i
07:49 Don j https://www.google.com/imgres?imgurl=http%3A%2F%2Fx.jpg
11:18 Don j 圖片
2026.03.04 星期三
21:24 Don j https://www.threads.com/@abc/post/DVbMNRGkQyD?xmt=QQ
21:25 Don j https://www.threads.net/@abc/post/DVbMNRGkQyD
12:32 Don j 看飯店 booking.com/hotel/x https://share.google/EEGf123
23:31 Don j https://youtu.be/I1NdVZ6l5CQ?si=x https://github.com/a/b
23:32 Don j https://www.youtube.com/watch?v=I1NdVZ6l5CQ
"""


def test_parse():
    entries = parse.parse_text(FIXTURE)
    by_cat = {}
    for e in entries:
        by_cat.setdefault(e['category'], []).append(e)
    assert len(by_cat['fb']) == 1
    assert by_cat['fb'][0]['date'] == '2024-06-19'
    assert by_cat['excluded'][0]['exclude_reason'] == 'google-images'
    assert len(by_cat['threads']) == 1, '雙域同 post 要在 parse 階段去重'
    assert len(by_cat['yt']) == 1, 'youtu.be 與 watch?v= 同片要去重'
    assert len(by_cat['github']) == 1
    assert len(by_cat['web']) == 1  # share.google 是文章轉址,保留
    print('test_parse OK')


def test_cjk_punctuation():
    """#6 回歸:URL 後緊接全形括號/標點不可被吃進 URL(壞 canonical)。"""
    txt = ("2024.06.19 星期三\n"
           "00:31 Don j 看這篇（https://example.com/post）很讚！\n"
           "00:32 Don j https://example.com/b，然後呢\n")
    urls = sorted(e['url'] for e in parse.parse_text(txt))
    assert urls == ['https://example.com/b', 'https://example.com/post'], \
        f'全形標點不可吃進 URL: {urls}'
    print('test_cjk_punctuation OK')


def test_validation():
    for bad, label in [
        ('https://a.com/x\nhttps://b.com/y\n', '裸連結清單'),
        ('# 筆記\n隨便的內容\n', '一般 md'),
        ('', '空檔案'),
    ]:
        try:
            parse.parse_text(bad)
            assert False, f'{label} 應被拒絕'
        except parse.NotLineExport:
            pass
    # 有檔頭變體也要接受
    parse.parse_text('[LINE] 與某人的聊天記錄\n2024.06.19 星期三\n00:31 Don j hi\n')
    # tab 分隔變體也要接受
    parse.parse_text('2024.06.19 星期三\n00:31\tDon j\thttps://a.com/x\n')
    print('test_validation OK')


if __name__ == '__main__':
    test_parse()
    test_cjk_punctuation()
    test_validation()
