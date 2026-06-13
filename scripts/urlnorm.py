#!/usr/bin/env python3
"""urlnorm.py — URL 正規化矩陣 + 平台身份抽取(line-import 去重承重牆)

canonical key 規則:平台有原生 ID → "platform:id";否則正規化後的 URL 字串。
正規化矩陣涵蓋 FB share/{p,v,r}(抽 id 而非型別段)、l.php 解包、
m./mbasic. 等變體,確保同一貼文的不同形態歸一到同一身份。
"""
import hashlib
import re
from urllib.parse import parse_qsl, unquote, urlencode, urlparse, urlunparse

# 通用追蹤參數(任何平台都剝掉);utm_* 用 prefix 比對
# 註:不收 's'/'t' — 一般網站常作搜尋詞/分頁/時間戳等語意參數,全域剝除會把
#    ?s=foo 與 ?s=bar 誤判同身份(碰撞)。明確 tracking(fbclid/gclid/igshid…)才列入。
TRACKING = {
    'fbclid', 'gclid', 'igshid', 'igsh', 'si', 'feature', 'mibextid',
    'ref', 'ref_src', 'ref_url', 'spm', 'from', 'share_id', 'xmt',
    'rdid', 'share_url', 'sfnsn', 'wtsid', 'mc_cid', 'mc_eid',
}


def _strip_tracking(query):
    kept = [(k, v) for k, v in parse_qsl(query)
            if k not in TRACKING and not k.startswith('utm_')]
    return urlencode(sorted(kept))


def _host_path(url):
    u = urlparse(url if '://' in url else 'https://' + url)
    host = u.netloc.lower()
    host = host[4:] if host.startswith('www.') else host
    return u, host, u.path.strip('/')


def unwrap(url):
    """解包轉址殼:l.facebook.com/l.php?u=X 等,回傳內層 URL(可能遞迴一次)。"""
    u, host, path = _host_path(url)
    if host in ('l.facebook.com', 'lm.facebook.com') and path == 'l.php':
        inner = dict(parse_qsl(u.query)).get('u')
        if inner:
            return unquote(inner)
    return url


def identify(url):
    """回傳 (platform, platform_id or None)。platform ∈ fb/threads/yt/github/ig/x/web"""
    url = unwrap(url)
    u, host, path = _host_path(url)
    segs = [s for s in path.split('/') if s]
    q = dict(parse_qsl(u.query))

    if 'facebook.com' in host or host in ('fb.com', 'fb.watch', 'fb.me'):
        if host == 'fb.watch':
            return 'fb', f'watch:{segs[0]}' if segs else None
        if segs and segs[0] == 'share':
            # share/{id} 或 share/{p,v,r}/{id} — id 是最後一段非型別字母的段
            tail = [s for s in segs[1:] if s not in ('p', 'v', 'r')]
            return 'fb', f'share:{tail[0]}' if tail else None
        if path in ('story.php', 'permalink.php') or (segs and segs[-1] in ('story.php', 'permalink.php')):
            fbid = q.get('story_fbid')
            return 'fb', f'story:{fbid}' if fbid else None
        if 'posts' in segs:
            i = segs.index('posts')
            return 'fb', f'post:{segs[i+1]}' if i + 1 < len(segs) else None
        if 'videos' in segs:
            i = segs.index('videos')
            return 'fb', f'video:{segs[i+1]}' if i + 1 < len(segs) else None
        if 'reel' in segs:
            i = segs.index('reel')
            return 'fb', f'reel:{segs[i+1]}' if i + 1 < len(segs) else None
        if segs and segs[0] == 'watch':
            vid = q.get('v')
            return 'fb', f'video:{vid}' if vid else None
        if 'groups' in segs and 'permalink' in segs:
            i = segs.index('permalink')
            return 'fb', f'post:{segs[i+1]}' if i + 1 < len(segs) else None
        return 'fb', None

    if 'threads.com' in host or 'threads.net' in host:
        if 'post' in segs:
            i = segs.index('post')
            return 'threads', segs[i + 1] if i + 1 < len(segs) else None
        return 'threads', None

    if host == 'youtu.be':
        return 'yt', segs[0] if segs else None
    if host.endswith('youtube.com'):
        if segs and segs[0] in ('shorts', 'embed', 'live', 'v'):
            return 'yt', segs[1] if len(segs) > 1 else None
        if segs and segs[0] == 'watch':
            return 'yt', q.get('v')
        return 'yt', None  # 頻道頁等,無單片身份

    if host == 'github.com':
        # 同 repo 不同檔案視為不同素材 → id 用完整 path,但做分支不變正規化:
        # 解碼 %2F、去 .git、剝 blob/tree/{branch} 段、repo 根的 README.* 視同 repo
        p = unquote(path)
        p = p[:-4] if p.endswith('.git') else p
        gsegs = [s for s in p.split('/') if s]
        if len(gsegs) >= 3 and gsegs[2] in ('blob', 'tree', 'raw'):
            gsegs = gsegs[:2] + gsegs[4:]
        if len(gsegs) == 3 and re.match(r'readme(\..+)?$', gsegs[2], re.I):
            gsegs = gsegs[:2]
        return 'github', '/'.join(gsegs) or None

    if 'instagram.com' in host:
        if segs and segs[0] in ('p', 'reel', 'reels', 'tv'):
            return 'ig', segs[1] if len(segs) > 1 else None
        return 'ig', None

    if host in ('x.com', 'twitter.com', 'mobile.twitter.com', 'mobile.x.com'):
        if 'status' in segs:
            i = segs.index('status')
            return 'x', segs[i + 1] if i + 1 < len(segs) else None
        return 'x', None

    return 'web', None


def canonical(url):
    """canonical key:有平台 id → 'platform:id';否則正規化 URL 字串。"""
    if not url:
        return None
    url = unwrap(url)
    plat, pid = identify(url)
    if pid:
        return f'{plat}:{pid}'
    u, host, path = _host_path(url)
    # m./mbasic./web. FB 變體歸一(無 id 可抽時至少 host 歸一)
    for prefix in ('m.', 'mbasic.', 'web.', 'mobile.'):
        if host.startswith(prefix):
            host = host[len(prefix):]
            break
    return urlunparse(('https', host, '/' + path if path else '', '',
                       _strip_tracking(u.query), ''))


def short_id(canon):
    """canonical key → 10 位穩定短雜湊(目錄條目 ID、state key)。"""
    return hashlib.sha1(canon.encode('utf-8')).hexdigest()[:10]


if __name__ == '__main__':
    import sys
    for a in sys.argv[1:]:
        c = canonical(a)
        print(f'{a}\n  → {c}  (id={short_id(c)}, platform={identify(a)[0]})')
