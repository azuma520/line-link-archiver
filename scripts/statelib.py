#!/usr/bin/env python3
"""statelib.py — state.json v2 schema 與去重核心(line-import)

schema(spec 正式契約):
{
  "version": 2,
  "entries": {
    "<id 10hex>": {
      "raw_url": str,            # 匯出檔中第一次看到的原始形態
      "canonical_url": str,      # 正規化(+301 解析後)的唯一身份 = 比對 key
      "aliases": [str],          # 看過的所有同身份形態(share 短連結、permalink…)
      "platform": "fb|threads|yt|github|web|ig|x",
      "platform_id": str|None,
      "saved_date": str,         # LINE 訊息日期(目錄排序用)
      "first_seen": str,         # 首次出現的匯入批次日期
      "last_seen": str,          # 最近出現的匯入批次日期
      "fetch_status": "frozen|bare_link|failed_transient|failed_terminal|excluded"|None,
                                 # None/缺欄位 = pending(尚未嘗試抓取)
      "catalog_status": "listed|not_listed",
      "ingest_status": "none|ingested|duplicate",
      "staged_path": str|None, "material_path": str|None,
      "author": str|None, "preview": str|None,
      "error": str|None, "exclude_reason": str|None, "fetched_ts": str|None
    }
  }
}
三種 status 各自獨立(fetch/目錄/入池是三件事)。
"""
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import urlnorm
from config import WORKSPACE

PROJ = WORKSPACE
STATE_F = WORKSPACE / 'state.json'

# retry policy:fetch_status → 重跑時的行為
PERMANENT_SKIP = {'frozen', 'excluded', 'failed_terminal'}
RETRYABLE = {'failed_transient'}          # 預設重試(與 terminal 的本質區別)
NAMED_ONLY = {'bare_link'}                # 不自動重抓,使用者指名才升級


def now_ts():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%MZ')


def atomic_write(path, text, encoding='utf-8'):
    """寫到同目錄暫存檔再 os.replace — 中斷不留截斷檔(state 是去重真相源,尤須原子)。
    newline 行為與 Path.write_text 一致(\\n→os.linesep),不改變既有檔 byte。"""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix='.tmp-', suffix=p.suffix or '.tmp')
    try:
        with os.fdopen(fd, 'w', encoding=encoding) as f:
            f.write(text)
        os.replace(tmp, str(p))
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def load_state(path=None):
    p = Path(path) if path else STATE_F
    if not p.exists():
        return {'version': 2, 'entries': {}}
    data = json.loads(p.read_text(encoding='utf-8'))
    if data.get('version') != 2:
        raise SystemExit(f'{p} 不是 v2 schema — 先跑 migrate.py')
    return data


def save_state(state, path=None):
    p = Path(path) if path else STATE_F
    atomic_write(p, json.dumps(state, ensure_ascii=False, indent=1))


def build_lookup(state):
    """canonical key / 各 alias 的 canonical → entry id"""
    idx = {}
    for eid, e in state['entries'].items():
        idx[e['canonical_url']] = eid
        for a in e.get('aliases', []):
            idx.setdefault(urlnorm.canonical(a), eid)
    return idx


def new_entry(raw_url, saved_date, batch_date, category=None, exclude_reason=None):
    canon = urlnorm.canonical(raw_url)
    plat, pid = urlnorm.identify(raw_url)
    return urlnorm.short_id(canon), {
        'raw_url': raw_url, 'canonical_url': canon,
        'aliases': [raw_url] if raw_url != canon else [],
        'platform': plat, 'platform_id': pid,
        'saved_date': saved_date, 'first_seen': batch_date, 'last_seen': batch_date,
        'fetch_status': 'excluded' if category == 'excluded' else None,
        'catalog_status': 'not_listed', 'ingest_status': 'none',
        'staged_path': None, 'material_path': None,
        'author': None, 'preview': None,
        'error': None, 'exclude_reason': exclude_reason, 'fetched_ts': None,
    }


def upsert_parsed(state, parsed_entries, batch_date):
    """parse.py 產出 → 併入 state。回傳 (new_ids, seen_again_ids)。"""
    idx = build_lookup(state)
    new_ids, seen_ids = [], []
    for pe in parsed_entries:
        canon = urlnorm.canonical(pe['url'])
        eid = idx.get(canon)
        if eid:
            e = state['entries'][eid]
            e['last_seen'] = batch_date
            if pe['url'] not in e['aliases'] and pe['url'] != e['canonical_url']:
                e['aliases'].append(pe['url'])
            seen_ids.append(eid)
            continue
        eid, e = new_entry(pe['url'], pe.get('date'), batch_date,
                           pe.get('category'), pe.get('exclude_reason'))
        state['entries'][eid] = e
        idx[canon] = eid
        for a in e['aliases']:
            idx.setdefault(urlnorm.canonical(a), eid)
        new_ids.append(eid)
    return new_ids, seen_ids


def add_alias(state, eid, url):
    """抓取後拿到 permalink/最終 URL → 記入 aliases(canonical 變動時身份仍由 id 錨定)。"""
    e = state['entries'][eid]
    if url and url != e['canonical_url'] and url not in e['aliases']:
        e['aliases'].append(url)


def should_fetch(entry, retry_transient=True):
    """retry policy 分流。bare_link 一律 False(指名升級走 --force)。"""
    fs = entry.get('fetch_status')
    if fs is None:
        return True
    if fs in PERMANENT_SKIP or fs in NAMED_ONLY:
        return False
    if fs in RETRYABLE:
        return retry_transient
    return False


def main():
    """CLI:把 parse.py 產出併入 state(模式 A 的去重關卡)。
    用法: PYTHONUTF8=1 py -3.12 statelib.py merge <data.json> --batch-date YYYY-MM-DD
    """
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['merge'])
    ap.add_argument('data_json')
    ap.add_argument('--batch-date', required=True)
    args = ap.parse_args()
    parsed = json.loads(Path(args.data_json).read_text(encoding='utf-8'))
    state = load_state()
    new_ids, seen_ids = upsert_parsed(state, parsed, args.batch_date)
    save_state(state)
    from collections import Counter
    plat = Counter(state['entries'][i]['platform'] for i in new_ids)
    print(f'新增 {len(new_ids)} 條 {dict(plat)};舊識 {len(seen_ids)} 條(0 請求,僅 alias/last_seen 更新)')


if __name__ == '__main__':
    main()
