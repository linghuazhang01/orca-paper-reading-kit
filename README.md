# Orca 论文阅读套件（orca-paper-reading-kit）

在一台新的 Mac 上，按本文走完三步：**装好 Orca（含 `orca` 命令行）→ 装好读文献的三个 skills → 启动本地论文阅读器**。另附学术专家机器人的设定模板、可选的 MCP 配置模板（网页检索、Zotero、Obsidian）和一个 arXiv 检索脚本。三个 skills 和阅读器都不依赖 Zotero 或 Obsidian，不装也能完整使用。

仓库里只有代码、模板和说明，**不含任何密钥、个人笔记、论文 PDF 或精读成果**。

## 能做什么

| 功能 | 入口 | 说明 |
| --- | --- | --- |
| 检查 / 安装 Orca | `scripts/install-orca.sh` | 找到 `Orca.app`，校验签名与公证，把 App 自带的 `orca` CLI 链接到 `~/.local/bin`，检查前置依赖。加 `--download` 时从 Orca 官方 GitHub Releases 下载 DMG 并安装。 |
| 安装三个论文 skills | `scripts/install-skills.sh` | 装到 Codex（`~/.codex/skills`）、Claude Code（`~/.claude/skills`）或某个 Orca 机器人的 `skills/` 目录；先备份旧版，保留你在技能目录里加的文件，装完逐字节校验。 |
| `research-wiki` | skill | 管理按领域分类的文献库：查重（arXiv ID / DOI / 标题作者）、精读后入库、版本更新、跨论文查询比较、审计。自带 `scripts/wiki.py`，入库前强制校验元数据、六个章节、逐页译文、图片路径和 PDF 页数，并自动生成 `catalog.md`。 |
| `daily-domain-papers` | skill | 按 `domains.json` 订阅的主题联网检索新论文，核实首发日期与原文，去重后写中文日报 `reports/YYYY-MM-DD.md` 和台账 `search/daily/papers.tsv`；支持补查、临时查询、“精读第 N 篇”转交。候选论文不会自动入库。 |
| `paper-deep-reader` | skill | 单篇精读：研究定位、动机、方法（含公式与例子）、实验逐图表解读、延伸方向、逐页全文翻译；交付 `report.md`、`report.pdf`、`assets/` 图片和 ZIP。 |
| 论文阅读器 | `scripts/start-reader.sh` | 本机网页阅读器：PDF 渲染（自带 PDF.js）、选中文字定位、中文界面、Markdown 笔记自动保存与冲突处理、多目录书库、接 Codex / Claude CLI 的问答。只监听 127.0.0.1，后端只用 Python 标准库。详见 [paper-reader/README.md](paper-reader/README.md)。 |
| 在手机 / 平板上用阅读器 | Orca Mobile | 阅读器仍只在 Mac 上监听 127.0.0.1；在 Mac 的 Orca 内置浏览器里打开它，手机通过 Orca Mobile 远程查看和操作这个标签。阅读器有窄屏单栏布局，触屏下按钮更大。见[在手机 / 平板上使用](#在手机--平板上使用)。 |
| 学术专家机器人模板 | `bot/SOUL.template.md` | Orca 机器人的身份与工作规则模板（已去掉个人路径）。 |
| MCP 配置模板（可选） | `mcp/` | 网页检索（`mcp/web-tools`，SearXNG 搜索 + Jina Reader 读网页），给没有自带联网搜索的代理用；Zotero（`zotero-mcp`）和 Obsidian 笔记库（`@bitbonsai/mcpvault`），只在你要求把文献同步到 Zotero / Obsidian 时用到。全部是 Claude Code / Codex 配置示例，用占位符。 |
| arXiv 检索脚本 | `tools/search_arxiv.py` | arXiv 网页高级检索，按查询文件批量检索、逐页缓存、中断后续跑，汇总成 JSON。可给日报做补充检索。 |
| 密钥扫描 | `scripts/secret-scan.sh` | 提交前扫描密钥、个人路径和邮箱、不该提交的文件；装了 gitleaks 时一并运行。 |

## 组成与目录结构

```text
orca-paper-reading-kit/
├── README.md
├── scripts/
│   ├── install-orca.sh            # Orca 检查 / 下载安装 / CLI 链接 / 依赖检查
│   ├── install-skills.sh          # 安装三个 skills（调用 install_skills.py）
│   ├── install_skills.py
│   ├── start-reader.sh            # 启动阅读器
│   ├── 打开论文阅读器.command      # Finder 双击启动阅读器
│   └── secret-scan.sh             # 密钥 / 个人信息扫描
├── skills/
│   ├── research-wiki/             # SKILL.md、agents/openai.yaml、scripts/wiki.py
│   ├── daily-domain-papers/       # SKILL.md、agents/openai.yaml
│   └── paper-deep-reader/         # SKILL.md、agents/openai.yaml
├── paper-reader/                  # 阅读器：server.py 等 6 个 Python 模块、web/（含 vendor/pdfjs）、tests/
├── bot/SOUL.template.md           # 学术专家机器人设定模板
├── mcp/                           # 可选的 MCP 配置模板
│   ├── claude.mcp.example.json    # Claude Code 的 mcpServers 示例
│   ├── codex-config.example.toml  # Codex 的 [mcp_servers.*] 示例
│   ├── zotero.env.example         # Zotero MCP 环境变量说明
│   ├── web-tools/                 # 网页检索 MCP 服务（index.mjs + package.json + lock）
│   └── searxng/                   # 本地 SearXNG 的 docker-compose 与 settings.yml.example
├── config/
│   ├── kit.env.example            # 阅读器配置（复制为 config/kit.env）
│   ├── domains.example.json       # 日报订阅示例
│   └── research-settings.example.json
├── tools/
│   ├── search_arxiv.py
│   └── arxiv_queries.example.json
└── tests/test_skills.py           # skills 安装器与 wiki.py 的端到端测试（只用临时目录）
```

## 环境要求

- macOS（在 macOS 14.4、Apple 芯片上验证）。阅读器的文件夹选择和问答沙箱依赖 macOS 自带的 `osascript`、`sandbox-exec`。
- Python 3.9+（阅读器、skills 脚本、arXiv 脚本都只用标准库；实测 3.10 与 3.14）、git。
- Orca 桌面 App（本套件在 Orca 1.4.324 上验证）。
- 至少一个代理 CLI：Codex（`npm install -g @openai/codex`，然后 `codex login`）或 Claude Code（`curl -fsSL https://claude.ai/install.sh | bash`，然后 `claude auth login`）。skills 由它们执行，阅读器问答也用它们。
- 联网：`daily-domain-papers` 要求代理能联网搜索论文，精读和入库也要能下载原文。Codex 和 Claude Code 自带联网搜索工具（是否开启取决于版本和设置）；代理能搜网页时，不需要再装网页检索 MCP。
- skills 用到的工具：
  - `poppler`（`pdftotext`、`pdfinfo`）：精读取文、入库核对页数、阅读器问答检索相关页
  - `pandoc` + XeLaTeX（如 `brew install --cask mactex-no-gui`）：精读报告转中文 PDF
- 可选，只给可选的 MCP 用：
  - Node.js + Docker：网页检索 MCP（`mcp/web-tools` 和它的搜索后端 SearXNG）；Node.js 也用于可选的 Obsidian MCP（npx）
  - `uv`：只给可选的 Zotero MCP 用

`scripts/install-orca.sh` 会逐项检查这些依赖并给出安装命令，但不会替你安装；可选项缺失时只提示，不会让脚本报错退出。

## 快速开始

### 0. 获取本仓库

```sh
git clone https://github.com/linghuazhang01/orca-paper-reading-kit.git
cd orca-paper-reading-kit
```

### 1. 装 Orca

```sh
scripts/install-orca.sh            # 已装 Orca：校验 + 链接 CLI + 检查依赖
scripts/install-orca.sh --download # 还没装：自动下载官方 DMG 并装到 /Applications
```

`--download` 会从 `https://github.com/stablyai/orca/releases/latest/download/orca-macos-arm64.dmg`（Intel 为 `orca-macos-x64.dmg`）下载，挂载后先校验代码签名、开发者 Team ID（`6CX3WHS9HZ`）和 Gatekeeper 公证，通过才复制到 `/Applications`；目标位置已有 `Orca.app` 时不覆盖。

也可以手动安装：打开 <https://github.com/stablyai/orca/releases/latest>，下载对应架构的 DMG，把 Orca 拖进“应用程序”。

**以下步骤只能手动完成：**

1. 第一次从“应用程序”打开 Orca，完成首次设置。
2. 在终端登录代理 CLI：`codex login`、`claude auth login`（会打开浏览器）。
3. 如果 `~/.local/bin` 不在 PATH 中，按脚本提示在 `~/.zshrc` 里加 `export PATH="$HOME/.local/bin:$PATH"`。在 Orca 自己打开的终端里 `orca` 已经可用，不需要这一步。

验证：`orca --version`；Orca 运行时可用 `orca status` 查看 App 与运行时状态。

### 2. 装 skills

```sh
scripts/install-skills.sh --check --target all   # 先看哪些需要安装 / 更新（不写文件）
scripts/install-skills.sh                        # 装到 Codex：~/.codex/skills（或 $CODEX_HOME/skills）
scripts/install-skills.sh --target claude        # 装到 Claude Code：~/.claude/skills
scripts/install-skills.sh --target all           # 两处都装
scripts/install-skills.sh --target orca-bot --bot-dir ~/.orca/bots/<机器人文件夹>
```

- 已有同名技能时，旧版先移到 `~/.local/state/orca-paper-reading-kit/backups/<时间>/` 再安装；你在技能目录里另加的文件会保留。
- 装好后新开一个 Codex / Claude Code / Orca 对话即可使用。Orca 会自动发现 Codex 和 Claude Code 技能目录里的技能（可用 `orca skills installed | grep -E 'research-wiki|daily-domain|paper-deep'` 确认）。
- 用法示例（Codex 里用 `$技能名` 点名，Claude Code / Orca 对话里直接说也会触发）：
  - “使用 `$daily-domain-papers` 读取我的订阅并生成今天的中文论文简报。”
  - “精读第 2 篇” / “使用 `$paper-deep-reader` 精读 2605.24220”
  - “把这篇精读后收入 Agentic RL 领域”（交给 `research-wiki` 查重、精读、校验后入库）

**给 skills 准备项目目录（一次性）：** 在你的研究项目根目录放：

- `domains.json`：日报订阅，参照 `config/domains.example.json`（每个主题 `groups` 组内 OR、组间 AND，`scope` 写纳入/排除标准）。
- `research-settings.json`（可选）：参照 `config/research-settings.example.json`，可指定 `wiki_root`（文献库位置）、`daily_root`（日报目录）、`default_domain`。

日报目录的确定顺序：用户明确指定 > 定时任务或 `research-settings.json` 的 `daily_root` > 当前项目已有的 `domains.json` > 环境变量 `RESEARCH_DAILY_ROOT`。想让任何目录下都能找到同一个日报目录，可在 `~/.zshrc` 加 `export RESEARCH_DAILY_ROOT="$HOME/Research/EveryDayPaper"`（代理是否能读到取决于它的启动环境，最稳妥的是用 `research-settings.json`）。

skills 不负责定时。需要每天自动出日报时，用 Orca 的定时任务（`orca automations create --help`）或 Codex 的自动化功能，提示词示例见 `skills/daily-domain-papers/SKILL.md` 的“订阅和定时”一节。

### 3. 网页检索（按需）

`daily-domain-papers` 需要代理能联网搜索新论文。先在 Codex / Claude Code 里试一句“搜一下今天 arXiv 上关于 LLM agent 的新论文”：能搜到，就跳过这一步，网页检索 MCP 是可选的；搜不了，再配下面这个本地网页检索 MCP（`web_search_free` 走本地 SearXNG，`web_reader_free` 用 Jina Reader 把网页转 Markdown）。

```sh
cd mcp/searxng && cp settings.yml.example settings.yml
# 把 settings.yml 里的 secret_key 换成 `openssl rand -hex 32` 的输出
docker compose up -d                 # SearXNG 监听 http://127.0.0.1:8080
cd ../web-tools && npm ci            # 安装 MCP 服务依赖
cd ../..                             # 回到仓库根目录
claude mcp add -s user web -e SEARXNG_URL=http://localhost:8080 -- node "$PWD/mcp/web-tools/index.mjs"   # 写入 Claude Code
claude mcp list
```

Codex 用户把 `mcp/codex-config.example.toml` 里的 `[mcp_servers.web]` 和 `[mcp_servers.web.env]` 两段追加到 `~/.codex/config.toml`，替换尖括号占位符。

### 4. 可选：Zotero 和 Obsidian MCP

**不装不影响三个 skills 和阅读器。** 三个 skills 都不依赖 Zotero 或 Obsidian；`research-wiki` 只在你明确要求同步到 Zotero 或 Obsidian 时才会用到它们（`skills/research-wiki/SKILL.md` 第 8 行）。需要时再配，真实的 key 只写进你本机的配置文件，不要写回仓库。

**Zotero**

```sh
uv tool install zotero-mcp-server   # PyPI 包，上游 github.com/54yyyu/zotero-mcp
# 本机原先装的是带更多写入工具的分支: uv tool install "git+https://github.com/Galaxy-Dawn/zotero-mcp.git"
zotero-mcp version
```

不设 `ZOTERO_LOCAL` 时先连本机 Zotero 桌面版，连不上再用 Web API；导入、改条目、加标签等写操作需要 `ZOTERO_API_KEY` 和 `ZOTERO_LIBRARY_ID`（在 <https://www.zotero.org/settings/keys> 创建）。所有变量见 `mcp/zotero.env.example`。

**Obsidian 笔记库**：`npx @bitbonsai/mcpvault@latest <笔记库绝对路径>`，无需 key（需要 Node.js）。

**写入 Claude Code**（用户级，所有项目可用）：

```sh
claude mcp add -s user zotero -- zotero-mcp serve
# 需要写入功能时改用下面这行（先 claude mcp remove -s user zotero）:
# claude mcp add -s user zotero -e ZOTERO_API_KEY=<你的key> -e ZOTERO_LIBRARY_ID=<你的ID> -e ZOTERO_LIBRARY_TYPE=user -- zotero-mcp serve
claude mcp add -s user obsidian-vault -- npx @bitbonsai/mcpvault@latest "<笔记库绝对路径>"
claude mcp list
```

**写入 Codex**：把 `mcp/codex-config.example.toml` 里 `zotero`、`obsidian-vault` 对应的段落追加到 `~/.codex/config.toml`，替换尖括号占位符。

示例文件 `mcp/claude.mcp.example.json`（可填好后放进项目根目录的 `.mcp.json`，已在 `.gitignore` 中）和 `mcp/codex-config.example.toml` 里三个 MCP 都有，只保留你要用的。Orca 机器人会继承你 Claude Code / Codex 里配置的 MCP；只想给某个机器人单独加工具时用 `orca bot tools add "<启动命令>" --bot <机器人名>`。

### 5. 建学术专家机器人（可选）

1. 在 Orca 里新建一个机器人（名字如“学术专家”，代理选 Codex 或 Claude）。Orca 会创建 `~/.orca/bots/<文件夹>/`，其中 `AGENTS.md`、`CLAUDE.md`、`bot.json` 由 Orca 维护，不要手改。
2. 把 `bot/SOUL.template.md` 的内容填好尖括号部分后写进该目录的 `SOUL.md`，或者直接在机器人对话里把模板发给它，让它按模板更新自己的 SOUL.md。
3. 把 skills 装进机器人：`scripts/install-skills.sh --target orca-bot --bot-dir ~/.orca/bots/<文件夹>`。

### 6. 启动阅读器

```sh
scripts/start-reader.sh --open        # http://127.0.0.1:18764/
```

或在 Finder 里双击 `scripts/打开论文阅读器.command`。默认读取本仓库的 `reports/deep-reads/`（已被 git 忽略）；把精读成果所在目录写进 `config/kit.env` 的 `PAPER_READER_ROOTS`，或在网页左侧「管理来源」里添加文件夹。问答需要先 `codex login` 或 `claude auth login`。

## 在手机 / 平板上使用

推荐用 **Orca Mobile**：阅读器照常只在 Mac 上监听 `127.0.0.1`，你在 Mac 的 Orca 内置浏览器里打开它，手机通过 Orca Mobile 看到这个浏览器标签并远程操作。页面实际运行在 Mac 上，访问的仍是 `127.0.0.1`，所以阅读器不需要任何额外配置，也不需要把端口开放到局域网。

下文标注了哪些是本机实测过的，哪些只来自 Orca 的命令行说明或 App 内代码、没有在真机上试过。

### 前提

- Mac 上 Orca 正在运行，阅读器已启动（`scripts/start-reader.sh`，默认 `http://127.0.0.1:18764/`）。
- 手机上装好 Orca Mobile 并与这台 Mac 配对。安装渠道请以 Orca 官方说明为准，本文没有核实。
- 网络：配对默认只在同一局域网或同一 tailnet 内可用；不在同一网络时用 Orca 中继（`--relay`），需要先在 Mac 上 `orca auth login`。

### 配对（只做一次）

以下命令和说明来自 `orca pair --help`（Orca 1.4.324）。本次验证**没有实际配对**，手机端界面未实测。

```sh
orca pair --mobile                      # 打印二维码和链接，用 Orca Mobile 扫码
orca pair mobile                        # 或者：在 Orca 桌面端打开 设置 → Mobile，在屏幕上显示二维码
orca pair --mobile --address <Mac 的 Tailscale IP>   # 手机通过 tailnet 连接时，指定要连的地址
orca pair --mobile --relay              # 不在同一网络：走 Orca 中继（需先 orca auth login）
orca pair devices                       # 查看已配对设备
orca pair revoke <设备ID>               # 撤销某台设备
```

### 在手机上打开阅读器

1. 在 Mac 上用 Orca 内置浏览器打开阅读器：`orca browser tab create --url http://127.0.0.1:18764/`，或者在 Orca 桌面端新建浏览器标签并输入这个地址。如果不知道端口，`orca ports --all` 能列出阅读器的监听端口（实测能列出 18764）。
2. 在 Orca Mobile 里打开这个浏览器标签。手机上看到的是 Mac 上页面的实时画面，点按、滚动和文字输入会转发回 Mac 执行。依据：`orca browser tab create --help` 写明 headless 标签“no desktop or phone shows”，即普通浏览器标签会显示在配对的手机上；App 内代码对手机开放了新建标签、跳转、实时画面、鼠标/滚轮、文字输入、改视口等浏览器操作。**手机端实际操作未实测。**
3. 让页面按手机尺寸排版：手机端会不会自动调整页面视口，未确认。可以在 Mac 上（或让 Orca 里的代理）执行 `orca browser viewport --width 390 --height 844 --mobile`，用完后 `orca browser viewport --reset` 恢复。这两条命令已实测：设为 mobile 视口后，页面切换为单栏布局，并按触屏样式显示。

也可以全程在手机上通过 Orca 对话完成：打开学术专家机器人或任一代理会话，让它“在 orca-paper-reading-kit 里运行 `scripts/start-reader.sh`，再用 `orca browser tab create --url http://127.0.0.1:18764/` 打开”，然后在手机上打开这个标签。读论文、精读、出日报同样可以在对话里交给代理，skills 在 Mac 上执行。App 内代码对手机开放了打开机器人对话、给代理会话发消息、回应审批等操作，但这条流程**没有在手机上实测**。

### 实测结果（手机 / 平板视口）

在 Chrome 的设备模拟（iPhone 13、iPhone SE、Galaxy S8、iPad Mini 竖屏和横屏，开启触屏）和 Orca 内置浏览器的 390×844 mobile 视口中测试：

- 窄屏（≤1030px）为单栏：书库、笔记/问答以覆盖层打开（左上、右上按钮），选中论文后自动回到 PDF；所有设备上都没有横向溢出。
- PDF 渲染、翻页、缩放、适宽正常。
- 在 PDF 里选中文字后，问答区显示“选区「…」”，并随问题一起发出。
- 笔记可以编辑并保存，写入 Mac 上的 `note.md`；经 Orca 内置浏览器保存时，同源校验正常放行。
- 问答可以发送并显示回答（测试用模拟回答；真实问答在 Mac 上调用 Codex / Claude CLI）。
- 触屏（`pointer: coarse`）下，PDF 工具栏按钮放大到 40px 高，切换按钮和列表里的 ↗ 也加大；鼠标和触控板下的布局不变。Orca 的 mobile 视口同样按触屏处理。

自动化测试：`cd paper-reader && python3 -B -m unittest discover -s tests -p mobile_smoke.py -v`（需要 Playwright 和 Chrome）。

### 限制

- 320px 宽的屏幕（如 iPhone SE 一代）上，PDF 工具栏会折成两行。
- 手机上“适宽”的缩放约 37%–46%，正文偏小，需要用 + 放大。
- 用手指长按选字无法自动化测试（测试里用脚本选中文字）。经 Orca Mobile 远程操作时，选区取决于手机端怎样转发拖动操作，未实测。
- 「管理来源 → 添加文件夹」会在 Mac 屏幕上弹出 macOS 文件夹选择框，不在浏览器标签里，需要在 Mac 上操作。
- 保存笔记请点“保存”按钮或等自动保存（⌘S 需要键盘）。
- 问答会消耗 Mac 上 Codex / Claude 账户的额度。

### 安全注意

- 阅读器始终只监听 `127.0.0.1`，没有登录鉴权；手机经 Orca 的配对连接使用 Mac 上的浏览器标签，**不要**为了手机访问把阅读器端口开放到局域网。
- 配对二维码和链接等同于访问凭据，不要截图外传。按 `orca pair --help` 的说明：没用过的邀请会一直有效，直到 `orca pair --mobile --rotate`；手机丢失时用 `orca pair revoke <设备ID>`。
- 第一次网络配对会让原本只监听本机的 Orca 改为监听所有网卡（同样出自 `orca pair --help`）。只在可信网络里配对，或用 `--relay`。
- 已配对的手机能给 Mac 上的代理发消息、操作 Orca 浏览器标签，而代理能在 Mac 上执行命令。只配对你自己的设备。

### Orca Mobile 不可用时

阅读器默认只接受 `Host` 为 `127.0.0.1:<端口>` 的请求（实测：换成其他 Host 返回 403）。所以经反向代理（例如 `tailscale serve`）用手机浏览器直接打开目前不可用。本仓库也不提供局域网直连模式：问答会调用 Mac 上的 CLI，而阅读器没有登录鉴权。如果确实需要，得另外增加“显式开启 + 访问口令 + 受信任来源”的配置，目前没有实现。

## 配置项

| 名称 | 在哪里设置 | 作用 | 默认值 |
| --- | --- | --- | --- |
| `PAPER_READER_ROOTS` | `config/kit.env` 或环境变量 | 阅读器默认书库，冒号分隔，每项可写 `显示名=路径` | 仓库内 `reports/deep-reads/` |
| `PAPER_READER_STATE` | `config/kit.env` 或环境变量 | 保存来源列表 `sources.json` 的目录 | `~/Library/Application Support/HarnessPaperReader` |
| `PYTHON` | `config/kit.env` 或环境变量 | 启动脚本使用的 Python | `python3` |
| `RESEARCH_DAILY_ROOT` | `~/.zshrc` | 日报目录的最后兜底位置（需含 `domains.json`） | 无 |
| `domains.json` | 研究项目根目录 | 日报订阅主题、时区、回溯天数 | 无（见 `config/domains.example.json`） |
| `research-settings.json` | 研究项目根目录 | `wiki_root`、`daily_root`、`default_domain` | 无 |
| `CODEX_HOME` | 环境变量 | Codex 主目录，决定 skills 安装位置 | `~/.codex` |
| `ORCA_DMG_URL` / `ORCA_TEAM_ID` | 环境变量 | 覆盖 Orca 下载地址 / 期望的签名 Team ID | 官方最新版 / `6CX3WHS9HZ` |
| `SEARXNG_URL` | MCP 配置 | （可选）网页检索 MCP 使用的 SearXNG 地址 | `http://localhost:8080` |
| `ZOTERO_*`、`UNSAFE_OPERATIONS` | MCP 配置 | （可选）Zotero MCP，见 `mcp/zotero.env.example` | — |

arXiv 脚本用法：

```sh
python3 tools/search_arxiv.py --queries tools/arxiv_queries.example.json --out ./arxiv-search --from 2026-12-20 --to 2026-12-27
```

查询文件中每条查询的 `terms` 之间为 OR，可选的 `and` 作为限定词；结果写到 `<out>/raw/web.json`，每页 HTML 缓存在 `<out>/raw/web/`，同样参数重跑时直接读缓存。

## 自检

```sh
python3 -B -m unittest discover -s tests -v                              # skills 安装器 + wiki.py 入库流程（临时目录）
(cd paper-reader && python3 -B -m unittest discover -s tests -p 'test_*.py')  # 阅读器后端与问答模块
(cd paper-reader && python3 -B -m unittest discover -s tests -p mobile_smoke.py)  # 可选：手机/平板视口（需 Playwright + Chrome）
scripts/install-skills.sh --check --target all
scripts/secret-scan.sh
```

## 已知限制

- 只支持 macOS。阅读器的“添加文件夹”依赖 `osascript`，问答沙箱依赖 `/usr/bin/sandbox-exec`；没有沙箱时问答会失败，阅读和笔记不受影响。
- 阅读器没有用户鉴权，只适合在个人电脑上本机访问。问答模型是代码里的白名单（Codex 的 GPT-6.x Astra/Sol 系列、Claude 5.x 系列），实际能否使用取决于你的账户；Gemini 选项目前固定为不可用，Claude 的 Fast 模式被关闭。
- 一旦在阅读器网页里增删过来源，`sources.json` 优先，`PAPER_READER_ROOTS` 不再生效（删掉该文件可恢复）。
- skills 是写给能联网、能执行命令的代理（Codex / Claude Code）的操作规程，效果取决于模型；`agents/openai.yaml` 只是 Codex 界面的显示信息。skills 本身不定时、不自动入库。
- 精读转 PDF 需要 pandoc 和 XeLaTeX，中文字体随系统而定。
- `tools/search_arxiv.py` 解析 arXiv 网页 HTML，arXiv 改版后可能失效；每次请求间隔 3 秒，单条查询最多取 1000 条。
- 可选的网页检索 MCP 需要自己运行 SearXNG（Docker）；`web_reader_free` 会把网址发给公共服务 `r.jina.ai`。
- `install-orca.sh --download` 只在目标位置没有 `Orca.app` 时安装，不负责升级（Orca 自带更新器）。机器人只能在 Orca 界面里创建。

## 来源说明

- `skills/`：原样复制自作者本机的 ResearchSkills，仅把写死的本机路径改为 `RESEARCH_DAILY_ROOT` / `research-settings.json`。
- `paper-reader/`：复制自作者本机的论文阅读器，只把默认书库和来源列表目录改为可配置（`PAPER_READER_ROOTS`、`PAPER_READER_STATE`），首页不再固定打开某一篇论文。`web/vendor/pdfjs/` 为 Mozilla PDF.js，许可证见该目录下的 `LICENSE`。
- `mcp/web-tools/`：作者本机使用的网页检索 MCP 服务，原样复制（不含 `node_modules`）。
- `tools/search_arxiv.py`：由作者本机的 arXiv 检索脚本改写，查询和输出目录改为参数。
