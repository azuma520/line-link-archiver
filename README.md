# line-link-archiver

把一個專門存社群連結的 LINE 聊天室，變成本地的全文存檔。
丟一個 `[LINE]*.txt` 進來，讓 agent 把裡面每條連結抓成凍結的全文快照。

> 這是從個人 Obsidian 知識庫的 `line-import` skill 抽出來的**下載引擎**。原本綁某個 vault 結構，這個公開版只保留「下載」那一段——路徑全部 config 化，誰都能用。**不是套件，是一套腳本 + 流程**：複製、改 config、照 Quick Start 跑。

## Quick Start

```bash
# 1. 取得 repo
git clone https://github.com/azuma520/line-link-archiver
cd line-link-archiver
# 2. 裝依賴（見 Setup）—— 最少只要 Python 3.12 + yt-dlp
# 3. 把 LINE 聊天室「匯出聊天記錄」成 txt，放手邊
# 4. 解析 → 去重併入 → 逐來源抓取 → 產目錄
PYTHONUTF8=1 py -3.12 scripts/parse.py "[LINE]我的收藏.txt" data.json
PYTHONUTF8=1 py -3.12 scripts/statelib.py merge data.json --batch-date 2026-06-13
PYTHONUTF8=1 py -3.12 scripts/runner.py --batch yt        # yt / web / github / x / fb / threads / ig
PYTHONUTF8=1 py -3.12 scripts/catalog.py                  # 產出可勾選的目錄
```

抓到的全文在 `workspace/staged/`，可瀏覽／勾選的索引在 `workspace/目錄-*.md`。

## What's in the box

| 腳本 | 做什麼 |
|------|--------|
| `parse.py` | LINE 匯出 txt → 解析、格式驗證、同檔去重 |
| `urlnorm.py` | URL 正規化矩陣（去重核心：FB / Threads / YT / GitHub 各種網址形態歸一） |
| `statelib.py` | `state.json` 紀錄 + 增量去重 + 原子寫入 |
| `fetchers.py` | YT / GitHub / 網頁 / X / IG 抓取 |
| `fb.py` | FB 公開貼文抓取 |
| `fetch_threads_post.py` | Threads 抓取（匿名 Playwright，來源 [azuma520/threads-pipeline](https://github.com/azuma520/threads-pipeline)） |
| `runner.py` | 逐條分流抓取 + retry policy + 節奏控制 + 寫 staged / state |
| `catalog.py` | 產出可勾選的目錄 markdown |

## Sources

| 來源 | 用什麼抓 | 穩定度 |
|------|---------|--------|
| YouTube | yt-dlp（metadata） | 穩 |
| 一般網頁 | defuddle → crawl4ai | 穩 |
| GitHub | API + README | 穩 |
| X / Twitter | fxtwitter 公開 API | 穩 |
| Facebook | 匿名 curl + 瀏覽器 headers | 成功率視平台政策而定 |
| Instagram | 盡力而為（多半登入牆） | 多數需登入，成功率較低 |
| Threads | 匿名 Playwright | 成功率視平台政策而定 |

抓不到的一律降級成「裸連結」留在目錄，不會中斷整批。Meta 系（FB / IG / Threads）走匿名抓取，合規與失效風險見 [Notes](#notes)。

## How it works

```
[LINE]*.txt
   │  parse.py            解析 + 格式驗證 + 同檔去重
   ▼
data.json
   │  statelib.py merge   URL 正規化去重 → 併入 state.json（增量，不重抓已有的）
   ▼
state.json
   │  runner.py --batch   逐來源分流抓取
   │    · 節奏鐵律：Meta 系（fb/threads/ig）序列 + 10–20s 抖動 + 退避 + 連敗即停
   │    · retry policy：成功凍結 / 暫時失敗可重試 / 永久失敗 skip / 裸連結不自動重抓
   ▼
   ├──▶ workspace/staged/*.md   凍結全文
   └──▶ workspace/目錄-*.md      可勾選的索引（catalog.py 產出）
```

## Setup

**必裝**
- **Python 3.12**
- **yt-dlp**（放進 PATH，或設 `LLA_YTDLP`）

**可選（對應來源，不裝就那條來源降級裸連結）**
- **defuddle-cli**（npm）+ **Git Bash** — 一般網頁
- **crawl4ai**（pip） — 網頁抓取的 fallback
- **playwright + chromium**（`pip install playwright && playwright install chromium`） — Threads
- **curl** — FB / GitHub / X（Windows 10+ 內建）

**設定**（全部有預設；改 `scripts/config.py` 或設環境變數即可）

| 環境變數 | 預設 | 作用 |
|---------|------|------|
| `LLA_WORKSPACE` | `./workspace` | state / 目錄 / staged 存哪 |
| `LLA_YTDLP` | `yt-dlp` | yt-dlp 路徑 |
| `LLA_GIT_BASH` | `bash` | Git Bash 路徑（跑 defuddle 用） |
| `LLA_THREADS_SCRIPT` | `scripts/fetch_threads_post.py` | Threads 腳本（拿掉就降級裸連結） |

## Notes

- **匿名抓取的灰色地帶**：FB / Threads 走匿名抓取，踩各家 ToS 灰色地帶、且最容易因平台改版失效。自行斟酌、自負責任。不想用就跳過那些來源，抓不到只會降級裸連結，不影響其他來源。
- **節奏鐵律別動**：Meta 系強制序列 + 抖動 + 連敗即停，是為了保護你的 IP 不被限流。不要改成並行。
- **`workspace/` 是你的私人資料**，已被 `.gitignore` 擋掉，不會進 repo。

## Tests

```bash
cd scripts && PYTHONUTF8=1 py -3.12 -m pytest tests/ -q
```

## License

MIT — 見 [LICENSE](LICENSE)。

## 出處

從個人 Obsidian 知識庫的 `line-import` skill 抽出的下載引擎。Threads 抓取單檔來自 [azuma520/threads-pipeline](https://github.com/azuma520/threads-pipeline)。
