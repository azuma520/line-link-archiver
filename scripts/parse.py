#!/usr/bin/env python3
"""parse.py — LINE 聊天匯出 txt → data.json(URL 清單 + 來源分類 + 噪音隔離)
用法: PYTHONUTF8=1 py -3.12 parse.py <輸入txt> <輸出data.json>

先做 LINE 匯出格式驗證(不符即明確報錯 exit 3,不硬解析):
- 實測格式(2026-06):無檔頭、日期分隔行「2024.06.16 星期日」、
  訊息行「HH:MM 發訊者 內容」(空格分隔;另一變體用 tab,兩者都接受)
- 兼容有檔頭變體:「[LINE] …」「…的聊天記錄」「Chat history…」
"""
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

import urlnorm

DATE_RE = re.compile(r'^(20\d{2})\.(\d{1,2})\.(\d{1,2})(\s|$)')
MSG_RE = re.compile(r'^\d{1,2}:\d{2}[\t ]')
HEADER_RE = re.compile(r'^\[LINE\]|聊天記錄|聊天纪录|Chat history', re.I)
# 排除半形 + 全形括號/句讀:LINE 中文語境 URL 後常緊接「）」「，」等,吃進去會壞 canonical
URL_RE = re.compile(r'https?://[^\s"<>\)\]）」』】〕》，。！？；、：…]+')

# 網域黑名單:機械性工具連結,只隔離不刪除(進「已排除」附錄)
EXCLUDE_RULES = [
    ('google-images', lambda u, h: 'google.com/imgres' in u),
    ('google-maps',   lambda u, h: 'google.com/maps' in u),
    ('google-drive',  lambda u, h: h in ('drive.google.com', 'docs.google.com')),
    ('booking',       lambda u, h: 'booking.com' in h or 'agoda' in h),
    ('canva',         lambda u, h: h.endswith('canva.com')),
    ('adult',         lambda u, h: h == 'hanime1.me'),
    ('line-contact',  lambda u, h: h == 'line.me' and '/ti/p' in u),
]


class NotLineExport(Exception):
    pass


def validate_line_format(text):
    """LINE 匯出特徵驗證:首個非空行是檔頭或日期分隔行,且日期行/訊息行皆存在。"""
    lines = [l for l in text.splitlines() if l.strip()]
    if not lines:
        raise NotLineExport('空檔案')
    first = lines[0].strip()
    if not (DATE_RE.match(first) or HEADER_RE.search(first)):
        raise NotLineExport(
            f'首行不是 LINE 檔頭或日期分隔行:「{first[:60]}」— '
            '不像 LINE 聊天匯出(零散連結清單請走 inbox-ingest)')
    n_date = sum(1 for l in lines if DATE_RE.match(l))
    n_msg = sum(1 for l in lines if MSG_RE.match(l))
    if n_date < 1 or n_msg < 1:
        raise NotLineExport(
            f'缺 LINE 結構特徵(日期分隔行 {n_date}、HH:MM 訊息行 {n_msg})')


def classify(url):
    host = urlparse(url).netloc.lower()
    for name, rule in EXCLUDE_RULES:
        if rule(url, host):
            return 'excluded', name
    plat, _ = urlnorm.identify(url)
    return plat, None


def parse_text(text):
    """回傳 entries;同檔內重複(canonical 級)先去重。"""
    validate_line_format(text)
    entries, seen = [], set()
    cur_date = None
    for i, line in enumerate(text.splitlines(), 1):
        m = DATE_RE.match(line)
        if m:
            cur_date = f'{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}'
            continue
        for url in URL_RE.findall(line):
            url = url.rstrip('.,;:!?、。，！？；：…')
            canon = urlnorm.canonical(url)
            if canon in seen:
                continue
            seen.add(canon)
            cat, reason = classify(urlnorm.unwrap(url))
            entries.append({'url': url, 'date': cur_date, 'line': i,
                            'category': cat, 'exclude_reason': reason})
    return entries


def main():
    src, dst = Path(sys.argv[1]), Path(sys.argv[2])
    try:
        entries = parse_text(src.read_text(encoding='utf-8'))
    except NotLineExport as e:
        print(f'拒絕解析:{e}', file=sys.stderr)
        sys.exit(3)
    dst.write_text(json.dumps(entries, ensure_ascii=False, indent=1), encoding='utf-8')
    counts = {}
    for e in entries:
        counts[e['category']] = counts.get(e['category'], 0) + 1
    print(f'共 {len(entries)} 條(canonical 去重後)→ {dst}')
    for k, v in sorted(counts.items(), key=lambda x: -x[1]):
        print(f'  {k}: {v}')


if __name__ == '__main__':
    main()
