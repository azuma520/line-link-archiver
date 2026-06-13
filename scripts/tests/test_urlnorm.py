# tests/test_urlnorm.py — 正規化矩陣:同目標多形態 → 單一 canonical
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parents[1]))
import urlnorm


def assert_same(urls, label):
    canons = {urlnorm.canonical(u) for u in urls}
    assert len(canons) == 1, f'{label} 應收斂為 1,得到 {canons}'


def test():
    # FB share 形態(p/v/r 與裸 share、追蹤參數、行動版)
    assert_same([
        'https://www.facebook.com/share/p/1HE7M4QPA3/',
        'https://www.facebook.com/share/p/1HE7M4QPA3/?mibextid=xfxF2i',
        'https://m.facebook.com/share/p/1HE7M4QPA3/',
        'https://www.facebook.com/share/1HE7M4QPA3/?fbclid=abc',
        'https://l.facebook.com/l.php?u=https%3A%2F%2Fwww.facebook.com%2Fshare%2Fp%2F1HE7M4QPA3%2F',
    ], 'FB share')
    # FB story.php
    assert_same([
        'https://www.facebook.com/story.php?story_fbid=123&id=456',
        'https://m.facebook.com/story.php?story_fbid=123&id=789&mibextid=z',
    ], 'FB story')
    # share/p 與 share/v 同 id 仍同身份(型別段不是身份)
    assert_same([
        'https://www.facebook.com/share/v/18eBJWmhc6/',
        'https://www.facebook.com/share/18eBJWmhc6/',
    ], 'FB share v/裸')
    # Threads 雙域 + 追蹤 query
    assert_same([
        'https://www.threads.com/@abc/post/DVbMNRGkQyD?xmt=QQ',
        'https://www.threads.net/@abc/post/DVbMNRGkQyD',
        'https://threads.com/@abc/post/DVbMNRGkQyD?utm_source=line',
    ], 'Threads')
    # YT 五形態 → video id
    assert_same([
        'https://youtu.be/I1NdVZ6l5CQ?si=xyz',
        'https://www.youtube.com/watch?v=I1NdVZ6l5CQ',
        'https://www.youtube.com/watch?v=I1NdVZ6l5CQ&t=123',
        'https://m.youtube.com/watch?v=I1NdVZ6l5CQ&feature=share',
        'https://www.youtube.com/shorts/I1NdVZ6l5CQ',
    ], 'YT')
    # GitHub 尾斜線/.git;blob 路徑是不同素材
    assert_same([
        'https://github.com/a/b', 'https://github.com/a/b/',
        'https://github.com/a/b.git', 'https://www.github.com/a/b?tab=readme',
    ], 'GitHub repo')
    assert (urlnorm.canonical('https://github.com/a/b/blob/main/x.md')
            != urlnorm.canonical('https://github.com/a/b')), 'blob ≠ repo'
    # GitHub 分支不變正規化:%2F 解碼、tree/main 殘段、根 README 視同 repo
    assert_same([
        'https://github.com/p/q/blob/main/tools%2Fcc%2FSKILL.md',
        'https://github.com/p/q/blob/main/tools/cc/SKILL.md',
        'https://github.com/p/q/tree/main/tools/cc/SKILL.md',
    ], 'GitHub %2F/blob/tree')
    assert_same([
        'https://github.com/c/agents/tree/main?fbclid=xyz',
        'https://github.com/c/agents',
    ], 'GitHub tree 根')
    assert_same([
        'https://github.com/a/sd0x/blob/main/README.zh-TW.md',
        'https://github.com/a/sd0x',
    ], 'GitHub 根 README')
    # X
    assert_same([
        'https://x.com/precisox/status/2063286718480949499',
        'https://twitter.com/precisox/status/2063286718480949499?s=20&t=q',
    ], 'X status')
    # 通用 web:utm/fragment/尾斜線/host 大小寫
    assert_same([
        'https://Example.com/Article/?utm_source=fb&utm_medium=social',
        'https://example.com/Article#section2',
        'https://www.example.com/Article',
    ], 'web 通用')
    # 不同身份不可誤併
    assert (urlnorm.canonical('https://www.facebook.com/share/p/AAA/')
            != urlnorm.canonical('https://www.facebook.com/share/p/BBB/'))
    # 區分 query 的 web URL 不可誤併
    assert (urlnorm.canonical('https://ex.com/a?id=1')
            != urlnorm.canonical('https://ex.com/a?id=2'))
    print('test_urlnorm OK')


if __name__ == '__main__':
    test()
