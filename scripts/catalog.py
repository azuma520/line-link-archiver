#!/usr/bin/env python3
"""catalog.py — state.json(v2) → 勾選目錄 md(增量更新,非全量重生)
用法: PYTHONUTF8=1 py -3.12 catalog.py

欄位級保護契約:
- 每條目尾嵌穩定 ID:<!-- li:{10hex} -->;更新一律靠 ID 對齊,不靠文字比對
- 不可覆蓋:checkbox 狀態、使用者手寫註記(行尾後綴與縮排子彈)
- 可按 ID 更新:機器欄位(標題/摘要/staged 連結/狀態升級/入庫標記)
- 機制:state 記 catalog_hash(上次渲染的機器欄位雜湊)。hash 沒變 → 整行
  原封不動(byte-identical);變了才重寫。第一批 GitHub 目錄的客製格式因此
  天然受保護(其 hash 在 migration 時定格,state 不變就永不重寫)。
- 例外:失敗→凍結升級會整行重建(舊失敗行上的行內註記不保;縮排子彈仍保留)
- 目錄-已排除.md 無 checkbox、純機械附錄 → 全量重生
"""
import hashlib
import json
import re

import statelib
from statelib import PROJ

CAT_FILE = {'fb': 'FB', 'threads': 'Threads', 'yt': 'YT',
            'github': 'GitHub', 'web': '網頁', 'ig': '網頁', 'x': '網頁'}
# group4 = ID 註解之後的使用者手寫註記(機器永不重寫 id 後內容 → 紅線保護)
ENTRY_RE = re.compile(r'^- \[([ xX])\] (.*?)(?:\s*<!-- li:([0-9a-f]{10}) -->(.*))?$')
COUNT_RE = re.compile(r'共 \d+ 條[::]已凍結 \d+、失效 \d+、未處理 \d+')
FAIL_HEADER = '## ⚠️ 未抓到(已刪/私密/被擋)'


def render_hash(e):
    sig = json.dumps([e.get('fetch_status'), e.get('staged_path'), e.get('author'),
                      e.get('preview'), e.get('error'), e.get('ingest_status'),
                      e.get('material_path')], ensure_ascii=False)
    return hashlib.sha1(sig.encode('utf-8')).hexdigest()[:12]


def ingest_suffix(e):
    if e.get('ingest_status') == 'ingested' and e.get('material_path'):
        note = e['material_path'].replace('\\', '/').rsplit('/', 1)[-1].removesuffix('.md')
        return f' → ✅ 已入庫 [[{note}]]'
    if e.get('ingest_status') == 'duplicate' and e.get('material_path'):
        note = e['material_path'].replace('\\', '/').rsplit('/', 1)[-1].removesuffix('.md')
        return f' → ♻️ 已存在素材池 [[{note}]]'
    return ''


def render_line(eid, e, checkbox=' ', user_suffix=''):
    """渲染機器欄位行。frozen 與 bare/failed 兩種格式。
    user_suffix(含前導空格或空)接在 ID 註解之後 → 機器重寫只動到 id 為止,
    id 之後的使用者手寫註記永不被覆蓋(對所有狀態行成立,非僅 frozen)。"""
    d = e.get('saved_date') or '?'
    if e['fetch_status'] == 'frozen':
        author = e.get('author') or '?'
        preview = (e.get('preview') or '').strip()
        body = (f"{d} {author} — 「{preview}」 [全文]({e['staged_path']})"
                f" · [原連結]({e['raw_url']})")
    elif e['fetch_status'] == 'bare_link':
        body = f"{d} [{e['raw_url']}]({e['raw_url']}) — 裸連結:{e.get('error') or ''}"
    else:  # failed_transient / failed_terminal
        body = f"{d} [{e['raw_url']}]({e['raw_url']}) — ⚠️ {e.get('error') or ''}"
    return f'- [{checkbox}] {body}{ingest_suffix(e)} <!-- li:{eid} -->{user_suffix}'


def extract_user_suffix(line, eid):
    """從舊行取使用者手寫註記(含前導空格,供原樣接回 id 後);無則 ''。
    新格式:<!-- li:id --> 之後的內容。
    舊格式相容:frozen 行 [原連結](…) 之後、id 之前、排除機器入庫標記(一次性遷移)。"""
    mark = f'<!-- li:{eid} -->'
    if mark in line:
        after = line.split(mark, 1)[1].rstrip()
        if after.strip():
            return after  # 保留前導空格,原樣接回
    m = re.search(r'\[原連結\]\([^)]*\)', line)
    if m:
        tail = line[m.end():].split('<!-- li:', 1)[0]
        tail = re.sub(r'\s*→ (✅ 已入庫|♻️ 已存在素材池) \[\[[^\]]*\]\]', '', tail)
        if tail.strip():
            return ' ' + tail.strip()
    return ''


def parse_catalog(lines):
    """回傳 {eid: line_idx};只認帶 ID 的條目行。"""
    found = {}
    for i, line in enumerate(lines):
        m = ENTRY_RE.match(line)
        if m and m.group(3):
            found[m.group(3)] = i
    return found


def is_fail_line(line):
    return ' ⚠️ ' in line and '[全文]' not in line


def first_entry_idx(lines):
    for i, line in enumerate(lines):
        if ENTRY_RE.match(line):
            return i
    return len(lines)


def update_counts(lines, entries):
    n = len(entries)
    frozen = sum(1 for e in entries if e['fetch_status'] == 'frozen')
    failed = sum(1 for e in entries if e['fetch_status'] in
                 ('failed_transient', 'failed_terminal', 'bare_link'))
    pending = sum(1 for e in entries if e['fetch_status'] is None)
    for i, line in enumerate(lines):
        if COUNT_RE.search(line):
            lines[i] = COUNT_RE.sub(
                f'共 {n} 條:已凍結 {frozen}、失效 {failed}、未處理 {pending}', line)
            break


def update_catalog(name, items, state):
    """items: [(eid, entry)],皆屬於 目錄-{name}.md"""
    path = PROJ / f'目錄-{name}.md'
    if path.exists():
        lines = path.read_text(encoding='utf-8').splitlines()
    else:
        lines = [f'# 目錄 — {name}', '',
                 '> 掃過 → 勾選「還想要的」。共 0 條:已凍結 0、失效 0、未處理 0', '']
    existing = parse_catalog(lines)
    new_main, new_fail, changed = [], [], 0

    for eid, e in items:
        h = render_hash(e)
        if eid in existing:
            if e.get('catalog_hash') == h:
                continue  # 機器欄位沒變 → 整行不動(含使用者所有手寫)
            i = existing[eid]
            m = ENTRY_RE.match(lines[i])
            checkbox = m.group(1)
            suffix = extract_user_suffix(lines[i], eid)  # id 後手寫註記,升級也保留
            if is_fail_line(lines[i]) and e['fetch_status'] == 'frozen':
                lines[i] = None  # 失敗→凍結升級:移出失敗區,重建於主區
                new_main.append(render_line(eid, e, checkbox, suffix))
            else:
                lines[i] = render_line(eid, e, checkbox, suffix)
            e['catalog_hash'] = h
            changed += 1
        else:
            target = new_fail if e['fetch_status'] in (
                'failed_transient', 'failed_terminal') else new_main
            target.append(render_line(eid, e))
            e['catalog_status'] = 'listed'
            e['catalog_hash'] = h
            changed += 1

    lines = [l for l in lines if l is not None]
    if new_main:
        lines[first_entry_idx(lines):first_entry_idx(lines)] = new_main
    if new_fail:
        if FAIL_HEADER not in lines:
            lines += ['', FAIL_HEADER, '']
        idx = lines.index(FAIL_HEADER) + 1
        while idx < len(lines) and not lines[idx].strip():
            idx += 1
        lines[idx:idx] = new_fail
    update_counts(lines, [e for _, e in items])
    statelib.atomic_write(path, '\n'.join(lines) + '\n')
    return changed


def render_excluded(state):
    items = [(eid, e) for eid, e in state['entries'].items()
             if e['fetch_status'] == 'excluded']
    by_reason = {}
    for eid, e in items:
        by_reason.setdefault(e.get('exclude_reason') or '?', []).append(e)
    parts = ['# 目錄 — 已排除(機械規則隔離,誤殺請自行撈回)', '']
    for reason, es in sorted(by_reason.items()):
        parts.append(f'## {reason}({len(es)})')
        parts += [f"- {e.get('saved_date')} {e['raw_url']}" for e in es]
        parts.append('')
    statelib.atomic_write(PROJ / '目錄-已排除.md', '\n'.join(parts) + '\n')
    for _, e in items:
        e['catalog_status'] = 'listed'


def main():
    state = statelib.load_state()
    by_file = {}
    for eid, e in state['entries'].items():
        if e['fetch_status'] in (None, 'excluded'):
            continue  # pending 不上目錄;excluded 走附錄
        by_file.setdefault(CAT_FILE[e['platform']], []).append((eid, e))
    for name, items in sorted(by_file.items()):
        items.sort(key=lambda x: x[1].get('saved_date') or '', reverse=True)
        n = update_catalog(name, items, state)
        print(f'目錄-{name}.md:{n} 行更新/新增(共 {len(items)} 條)')
    render_excluded(state)
    statelib.save_state(state)
    print('目錄-已排除.md:全量重生')


if __name__ == '__main__':
    main()
