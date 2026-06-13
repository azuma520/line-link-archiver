# tests/test_fb.py
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parents[1]))
import fb

BODY = ('<html><meta property="og:title" content="Miio Teng" />'
        'junk "creation_time":1780812856 junk'
        '"message":{"text":"\\u54c8\\u56c9 line1\\nline2 \\"quoted\\""}'
        '</html>')

def test_extract():
    text, author, ctime = fb.extract(BODY)
    assert text == '哈囉 line1\nline2 "quoted"', repr(text)
    assert author == 'Miio Teng'
    assert ctime == 1780812856
    print('test_fb extract OK')

def test_extract_missing():
    text, author, ctime = fb.extract('<html>login wall</html>')
    assert text is None and author is None and ctime is None
    print('test_fb missing OK')

test_extract()
test_extract_missing()
