#!/usr/bin/env python3
"""runner.py — 模式 A 批次凍結:讀 state.json(v2),逐條抓取,寫 staged/ + state
用法: PYTHONUTF8=1 py -3.12 runner.py --batch fb [--limit 5] [--no-retry-transient]
      PYTHONUTF8=1 py -3.12 runner.py --force <URL>   # bare_link 指名升級重抓

節奏鐵律(寫死,不靠 prompt):
- Meta 系(fb/threads/ig)序列、每條 10–20s 隨機抖動、失敗指數退避、絕不並行
- 其他來源 3–6s 抖動
- 連續失敗 5 次自動停(IP 保護)
state.json 每條更新(中斷安全)。retry policy 見 statelib.should_fetch。
"""
import argparse
import random
import re
import subprocess
import sys
import time
from pathlib import Path

import fb
import fetchers
import statelib
import urlnorm
from config import THREADS_SCRIPT
from statelib import PROJ, now_ts

STAGED = PROJ / 'staged'
MAX_CONSECUTIVE_FAIL = 5
META_PLATFORMS = {'fb', 'threads', 'ig'}


def slug(url):
    return re.sub(r'\W+', '_', url.split('://', 1)[-1])[:60].strip('_')


def stage_write(name, platform, entry, result):
    author = (result.get('author') or '?').replace('"', "'")
    title = (result.get('title') or '').replace('"', "'")
    lines = ['---', 'type: rescued-source', f'source: {platform}',
             f"saved_date: {entry.get('saved_date')}", f'author: "{author}"']
    if title:
        lines.append(f'title: "{title}"')
    lines += [f"url: {entry['raw_url']}", f"permalink: {result.get('permalink', entry['raw_url'])}"]
    for k, v in (result.get('meta') or {}).items():
        if v is not None:
            lines.append(f'{k}: {v}')
    lines += [f'fetched: {now_ts()}', '---', '', result.get('text') or '', '']
    statelib.atomic_write(STAGED / name, '\n'.join(lines))
    return f'staged/{name}'


def run_fb(entry):
    r = fb.fetch_fb(entry['raw_url'])
    if not r['ok']:
        kind = 'terminal' if 'no-message-text' in r['error'] else (
            'terminal' if re.search(r'HTTP 4(0[0134]|10)', r['error']) else 'transient')
        return {'ok': False, 'kind': kind, 'error': r['error'], 'permalink': r.get('permalink')}
    if r.get('author'):
        r['author'] = r['author'].split(' | ')[0]  # 社團 og:title 帶「| 分類 | Facebook」尾巴
    return {'ok': True, 'author': r.get('author'), 'text': r['text'],
            'permalink': r['permalink'], 'title': None, 'meta': {}}


def run_threads(entry):
    import os
    if not Path(THREADS_SCRIPT).exists():
        return {'ok': False, 'kind': 'bare', 'error': 'Threads 抓取未配置（設環境變數 LLA_THREADS_SCRIPT，或放 fetch_threads_post.py 進 scripts/）'}
    url = entry['raw_url']
    m = re.search(r'/post/([A-Za-z0-9_-]+)', url)
    code = m.group(1) if m else slug(url)
    outdir = STAGED / 'threads_raw'
    try:
        r = subprocess.run(
            [sys.executable, THREADS_SCRIPT, url, '--no-screenshot', '--out', str(outdir)],
            capture_output=True, text=True, encoding='utf-8', errors='replace',
            env={**os.environ, 'PYTHONUTF8': '1'}, timeout=240)
    except subprocess.TimeoutExpired:
        return {'ok': False, 'kind': 'transient', 'error': 'timeout 240s'}
    if r.returncode != 0:
        err = (r.stderr or r.stdout)[-300:]
        if re.search(r'ModuleNotFoundError|No module named', err):
            return {'ok': False, 'kind': 'bare',
                    'error': 'Threads 需 playwright（pip install playwright && playwright install chromium）— 未裝,降級裸連結'}
        kind = 'terminal' if re.search(r'not found|404|deleted|私密', err, re.I) else 'transient'
        return {'ok': False, 'kind': kind, 'error': err}
    hits = sorted(outdir.glob(f'*_{code}/post.md'), key=lambda p: p.stat().st_mtime)
    if not hits:
        return {'ok': False, 'kind': 'transient', 'error': 'post.md not found in output'}
    body = hits[-1].read_text(encoding='utf-8')
    author_m = re.search(r'threads\.(?:com|net)/@([^/]+)', url)
    text = body.split('---', 2)[-1] if body.startswith('---') else body
    return {'ok': True, 'author': author_m.group(1) if author_m else None,
            'text': body, 'permalink': url, 'title': None, 'meta': {},
            '_preview_src': text}


RUNNERS = {'fb': run_fb, 'threads': run_threads, 'yt': lambda e: fetchers.fetch_yt(e['raw_url']),
           'github': lambda e: fetchers.fetch_github(e['raw_url']),
           'web': lambda e: fetchers.fetch_web(e['raw_url']),
           'ig': lambda e: fetchers.fetch_ig(e['raw_url']),
           'x': lambda e: fetchers.fetch_x(e['raw_url'])}


def preview_of(result):
    src = result.get('_preview_src') or result.get('text') or ''
    src = next((l for l in src.splitlines() if l.strip() and not l.startswith('#')), '')
    return src[:80].replace('\n', ' ')


def process(state, eid, entry):
    """抓一條,更新 entry。回傳 True=成功。"""
    plat = entry['platform']
    result = RUNNERS[plat](entry)
    entry['fetched_ts'] = now_ts()
    if not result['ok']:
        entry['fetch_status'] = {'transient': 'failed_transient',
                                 'terminal': 'failed_terminal',
                                 'bare': 'bare_link'}[result['kind']]
        entry['error'] = result['error']
        return False
    # 檔名嵌 eid:slug 前 60 字可能碰撞 → 覆蓋同一 staged 全文(凍結錯亂)
    name = f"{plat}_{eid}_{slug(entry['raw_url'])}.md"
    entry['staged_path'] = stage_write(name, plat, entry, result)
    entry['fetch_status'] = 'frozen'
    entry['author'] = result.get('author')
    entry['preview'] = (result.get('title') or '') or preview_of(result)
    entry['error'] = None
    if result.get('permalink'):
        statelib.add_alias(state, eid, result['permalink'])
    return True


def pace(platform, fail_streak):
    base = random.uniform(10, 20) if platform in META_PLATFORMS else random.uniform(3, 6)
    backoff = min(base * (2 ** fail_streak), 120)  # 失敗指數退避,上限 120s
    time.sleep(backoff if fail_streak else base)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--batch', choices=list(RUNNERS))
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--no-retry-transient', action='store_true')
    ap.add_argument('--force', help='指名升級:bare_link/failed 的 URL 強制重抓')
    args = ap.parse_args()
    if not args.batch and not args.force:
        ap.error('--batch 或 --force 至少一個')

    STAGED.mkdir(exist_ok=True)
    state = statelib.load_state()

    if args.force:
        idx = statelib.build_lookup(state)
        eid = idx.get(urlnorm.canonical(args.force))
        if not eid:
            sys.exit(f'state 中找不到:{args.force}')
        entry = state['entries'][eid]
        ok = process(state, eid, entry)
        statelib.save_state(state)
        print(f"{'OK' if ok else 'FAIL'} {entry['canonical_url']}"
              + ('' if ok else f" | {entry['error'][:100]}"))
        return

    pending = [(eid, e) for eid, e in state['entries'].items()
               if e['platform'] == args.batch
               and statelib.should_fetch(e, retry_transient=not args.no_retry_transient)]
    pending.sort(key=lambda x: x[1].get('saved_date') or '')
    if args.limit:
        pending = pending[:args.limit]
    print(f'[{args.batch}] 待處理 {len(pending)} 條', flush=True)

    fail_streak = 0
    for i, (eid, entry) in enumerate(pending, 1):
        ok = process(state, eid, entry)
        statelib.save_state(state)
        mark = 'OK ' if ok else f"{entry['fetch_status']:<17}"
        print(f"{i}/{len(pending)} {mark} {entry['raw_url'][:70]}"
              + ('' if ok else f" | {(entry['error'] or '')[:60]}"), flush=True)
        # 連敗停機只防限流(transient);terminal/bare 是確定性結論不是被擋訊號,
        # 否則 IG 這種「每條都裸連結」的來源永遠跑不完(實際事故 2026-06-12)
        fail_streak = fail_streak + 1 if entry['fetch_status'] == 'failed_transient' else 0
        if fail_streak >= MAX_CONSECUTIVE_FAIL:
            print(f'連續失敗 {MAX_CONSECUTIVE_FAIL} 次,停止(IP 保護)', flush=True)
            sys.exit(2)
        if i < len(pending):
            pace(args.batch, fail_streak)

    frozen = sum(1 for e in state['entries'].values() if e['fetch_status'] == 'frozen')
    print(f'完成。state 內 frozen={frozen}', flush=True)


if __name__ == '__main__':
    main()
