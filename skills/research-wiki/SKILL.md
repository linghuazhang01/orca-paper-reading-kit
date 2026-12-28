---
name: research-wiki
description: 管理用户指定领域的研究文献库。用于收录论文、批量入库、查文献、跨论文比较、查重、更新版本、整理领域目录和审计已有资料。对入库请求先联动 paper-deep-reader，日报候选不自动收录。
---

# 文献库

把“找论文”交给 $daily-domain-papers，把“读论文”交给 $paper-deep-reader。自己管理领域、查重、验收和查询。三者共享以下规则。只读论文、写 related work 或出日报不触发其他入库流程。用户明确需要 Zotero 或 Obsidian 时，额外同步并分别报告。

## 选择位置

- 使用用户指定的库根目录。否则使用当前研究项目的 research-wiki，若已在库内则使用该库，不嵌套。日报任务在日报目录（按 $daily-domain-papers 的规则确定，包括 research-settings.json 的 daily_root 和环境变量 RESEARCH_DAILY_ROOT）时使用其 research-wiki，用户明确给过跨项目库路径时优先沿用。全局安装不代表所有项目共用一份数据。
- 正式路径为 research-wiki/<domain>/<paper>/，例如 research-wiki/Harness × RL/2605.24220/。domain 必须来自用户明确指定的名称、已确认的默认领域或用户明确要求沿用的日报分组。订阅关键词、文件夹名或模型预测都不构成授权。没有指定时列出现有选择并询问，可先精读，等待归类。全新名称可直接按用户原话创建，不翻译、不自行细分。名称含路径分隔符时请用户另定名称。
- 只有明确要求设置默认值时才在项目根 research-settings.json 合并 wiki_root、default_domain 或 daily_root 等给定字段，保留无关项。相对路径按配置所在目录解析。不要把一次性分类变成订阅或默认值。
- “入库/收录”表示精读后入库。“精读并放入 X”直接用 X。“只读”不入库。未说明是否收录的精读先交付，可请用户指定归档领域。批量操作只处理明确的清单，遇到单篇受阻继续其他篇。

## 执行

下文 W 为本技能目录下 scripts/wiki.py 的绝对路径，ROOT 是库目录，所有路径用引号。使用 Python 3.9+。脚本只管理本地文件，不能代替阅读判断。

1. 运行 `python3 "$W" list "$ROOT"`，按去版本 arXiv ID、规范化 DOI、标题与作者查重。另查旧库 papers、pdf、deep-reads 和既有索引。不要搬动、删除或自动认定旧资料已完成。无 arXiv 时用 DOI 的稳定短哈希或标题与年份生成安全 paper 名。相同论文跨领域默认引用已有唯一正文，先确认是否需要第二份。新版本先对照变更，有必要时用独立版本目录，保留旧版和批注。
2. 未完成精读时在库外项目的 .research-staging/<paper>/ 调用 $paper-deep-reader，传入目标版本及工作目录。它返回报告后本技能继续，禁止互相递归。已有报告只有在同版本、完整性和证据均核验通过时才可复用。资料不全时保留草稿和待办，不发布占位卡。
3. 交付目录只放 source.pdf（允许保存时）、report.md、report.pdf、assets/、可选的报告 ZIP、metadata.json。不能保存原文时用合法可访问的原文 URL，核实原始页数。metadata.json 格式如下，示例中的 false 要在对应检查真实通过后改成 true。

```json
{"title":"论文标题","id":"2605.24220","version":"v1","authors":["作者"],"url":"https://arxiv.org/abs/2605.24220v1","domain":"Harness × RL","paper":"2605.24220","read_date":"2026-12-25","source_pages":17,"finding":"有条件的核心结论及原文定位","checks":{"full_text":false,"figures":false,"translation":false,"pdf":false,"evidence":false}}
```

4. 逐项核对全文、图表、译文覆盖、PDF 渲染和原文证据。通过后执行 `python3 "$W" publish "$ROOT" "$STAGE" --domain "$DOMAIN"`。脚本比对用户指定领域、结构、图片路径和逐页标题，拒绝已有目录及重复 ID。不能用手工改标记绕过不完整状态。运行 `python3 "$W" audit "$ROOT"` 并回读新目录与 catalog.md。脚本只重建独立的自动目录，不覆盖旧 README、index.md、log.md。失败时核查是否已写入，修复后可用 `reindex` 恢复目录。
5. 报告每篇的领域、版本、路径、精读状态和入库状态。来源为日报时回填对应条目链接，保持编号。不要为查询、测试或示例修改真实库。

## 查询和维护

先按领域或全库查 catalog.md 和旧索引，再打开对应报告与原文。回答时给出论文、版本、页码或图表位置。比较方法时对齐任务、模型、数据和预算，明确区分作者结果与推断。审计时另列旧目录中尚无精读的文章。旧库迁移仅按用户确认的领域映射执行，逐篇通过同一验收流程。保留原有 ideas、claims、experiments 和跨文链接。
