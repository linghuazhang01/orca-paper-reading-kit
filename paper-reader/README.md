# 论文书房（本地论文阅读器）

一个只在本机运行的网页阅读器：左边是书库列表，中间是 PDF，右边是 Markdown 笔记和问答。后端只用 Python 3.9+ 标准库，PDF 渲染用仓库自带的 PDF.js（`web/vendor/pdfjs/`），不需要 `pip install`，也不需要联网（问答除外）。

## 启动

在仓库根目录运行：

```sh
scripts/start-reader.sh            # 默认端口 18764
scripts/start-reader.sh --open     # 启动后自动打开浏览器
scripts/start-reader.sh --port 18780
```

也可以在 Finder 里双击 `scripts/打开论文阅读器.command`。启动后保留终端窗口，按 Ctrl+C 停止。

- 服务只监听 `127.0.0.1`。不写 `--port` 时用 18764；如果该端口已经有一个同版本的阅读器在跑，会直接复用它并退出；被其他程序占用时自动改用临时端口。
- 写了 `--port N` 而端口被其他程序占用时会报错退出；`--port 0` 表示让系统分配临时端口。
- 草稿和阅读位置存在浏览器里，按地址和端口区分；笔记文件写在磁盘上，各端口共用。

## 书库从哪里来

1. **默认书库**：环境变量 `PAPER_READER_ROOTS`（冒号分隔，每项可写 `显示名=路径`）。不设置时使用本仓库的 `reports/deep-reads/`。可以写在 `config/kit.env` 里（见 `config/kit.env.example`），`start-reader.sh` 会自动读取。
2. **网页里添加**：左侧「管理来源」→ 添加文件夹，会弹出 macOS 的文件夹选择窗口。来源列表保存在 `~/Library/Application Support/HarnessPaperReader/sources.json`（可用 `PAPER_READER_STATE` 换目录）。**一旦在网页里增删过来源，保存的列表优先，`PAPER_READER_ROOTS` 不再生效。**

扫描规则：

- 按来源顺序递归扫描，重叠部分归最先添加的来源。隐藏目录、缓存类目录（`_work`、`_search`、`cache`、`tmp`、`node_modules` 等）、符号链接和非 PDF 文件会跳过；离线的目录显示为不可用，重新挂载后点刷新。
- 一个目录里同时有 `report.pdf`（精读报告）和/或 `source.pdf`（原文）时，算作一篇论文，标题优先取同目录 `metadata.json` 的 `title`，两份 PDF 共用 `note.md`。这正是 `paper-deep-reader` / `research-wiki` 产出的目录结构。
- 其他 PDF 各算一篇，笔记写在同目录的 `文件名主体.文件名摘要.note.md`。
- 默认书库第一个目录下的直接子目录用目录名当论文编号（如 `?paper=2605.24220`），其他论文的编号由完整路径算出，移动目录后链接会变。

## 阅读和记录

- PDF 翻页、缩放、适宽、当前页查找；选中文字后可直接拿去提问。
- 打开论文不会创建笔记；编辑后自动保存，也可以按 ⌘S。笔记为 UTF-8，最大 2 MiB。
- 多个窗口改同一篇笔记时，过期版本的保存会被拒绝，界面让你在编辑区版本和磁盘版本之间选择。写入时对目录加锁并原子替换文件（外部编辑器不遵守这个锁，避免同时写）。
- 窄屏（≤1030px）为单栏：书库和笔记/问答以覆盖层打开；触屏（`pointer: coarse`）下工具栏按钮放大到 40px 高。手机 / 平板通过 Orca Mobile 使用的方法见仓库根目录 README 的“在手机 / 平板上使用”。
- 安全：只接受本机同源请求，检查 Host / Origin / Sec-Fetch-Site，写请求需要专用请求头，拒绝符号链接，不提供目录浏览。没有用户鉴权，只在可信的个人电脑上运行。

## 问答（可选）

在右侧切到「问答」，针对选区或当前页提问。可选模型来自本机已登录的 CLI：

- Codex：`codex login`；Claude Code：`claude auth login`。打开阅读器时只检查 CLI 登录状态和模型列表，不发送论文内容。
- macOS 上问答通过 `/usr/bin/sandbox-exec` 启动 CLI，禁止它直接读写书库，并关闭工具调用。
- 装了 `pdftotext`（`brew install poppler`）时会在本地检索相关页附上；没装时只发当前页和选区。
- 发送问题会把问题、文件名与页码、选区、当前页文字、相关页片段和近期对话交给所选模型服务，可能消耗账户额度。笔记不会自动附上。模型只看到片段，结论请对照原文核实。

## 测试

```sh
cd paper-reader
python3 -B -m unittest discover -s tests -p 'test_*.py' -v
```

后端和问答模块的测试只用临时样本和模拟 CLI，覆盖模型列表、参数转发、长问答期间保存、版本冲突、跨站请求、路径隔离、缺失文件和 Range 读取。3 个联网/登录相关的测试默认跳过。

可选浏览器测试（需要 `pip install -r requirements-dev.txt` 和 Google Chrome）：

```sh
python3 -B -m unittest discover -s tests -p sources_smoke.py -v   # 来源管理、新标签、阅读位置、同名笔记隔离（模拟选择器）
python3 -B -m unittest discover -s tests -p ui_smoke.py -v        # 模型选择、历史隔离、设置持久化（模拟接口）
python3 -B tests/viewer_smoke.py                                  # PDF 渲染、翻页、选区（生成的样例 PDF）
python3 -B -m unittest discover -s tests -p mobile_smoke.py -v    # iPhone / iPad 视口与触屏：布局、选区、笔记、问答（模拟回答）
```

## 问答 API

- `GET /api/models`：返回 `models`（每项含 `id`、`label`、`provider`、`available`、`reason`、`efforts`、`fast`）和 `defaults`。
- `POST /api/papers/<论文编号>/ask`：需要 `Content-Type: application/json` 和 `X-Reader: 1`。

```json
{
  "filename": "report.pdf", "page": 1, "question": "本页的主要结论是什么？",
  "selection": "", "pageText": "本页文字示例", "history": [],
  "model": "gpt-6.3-astra", "effort": "medium", "fast": false
}
```
