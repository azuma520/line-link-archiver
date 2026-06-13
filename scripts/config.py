#!/usr/bin/env python3
"""config.py — line-link-archiver 設定集中處。改這裡就好，不用動其他腳本。
路徑優先讀環境變數，沒設就用預設（repo 內相對路徑／假設工具在 PATH）。"""
import os
from pathlib import Path

_ROOT = Path(__file__).resolve().parent  # = scripts/

# 工作區：state.json、目錄 md、staged/ 全文都存這裡
WORKSPACE = Path(os.environ.get('LLA_WORKSPACE', _ROOT.parent / 'workspace'))

# 外部工具（在 PATH 裡就用名字，否則填絕對路徑）
YTDLP = os.environ.get('LLA_YTDLP', 'yt-dlp')
GIT_BASH = os.environ.get('LLA_GIT_BASH', 'bash')  # 跑 npm 的 defuddle 用

# Threads 抓取（可選來源）：repo 內建單檔。沒裝 playwright 或拿掉此檔 → 自動降級裸連結
THREADS_SCRIPT = os.environ.get('LLA_THREADS_SCRIPT', str(_ROOT / 'fetch_threads_post.py'))
