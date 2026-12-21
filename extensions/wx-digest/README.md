# wx-digest：微信群聊日报 / 周报（带来源 ID）

本地配置可在技能根目录的 wxlocal/source.local.txt 写一行本机 wxbase.db 的绝对路径。仅日报 CLI 使用，显式 --db 或 --messages 优先。此文件不打包。没有匹配记录时退出码为 3，不生成文件。区间超出消息首末日期时会提示，消息时间范围不能代替同步成功凭证。其他分析命令仍需指定数据库或使用独立工作副本。


`wx-digest` 是 `wechat-corpus-toolkit` 的一个扩展：读取本机 `wxbase.db`（或 chatlog-keeper / 标准消息 JSON），按北京时间日期生成**多群**日报与周报，输出 Markdown；单日日报加 `--poster` 还能调同仓库的 `extensions/group-digest` 出单群长图 PNG。每条要点都带消息来源 ID，可回到原文核对。

它吸收了 `wxsummary` 的用法（today / yesterday / date / week、多群并发总结 + 跨群总览、`--no-ai`），并补上三件事：直接读 `wxbase.db` 不再依赖 chatlog-keeper 私有接口、分段摘要替代 12,000 字符截断、来源 ID 与引语校验。

## 特点

- **只用标准库**：无需安装任何依赖；模型调用走 OpenAI 兼容接口（urllib）。
- **只读数据库**：`mode=ro` + `PRAGMA query_only=ON`，不会写库。
- **默认不调模型**：默认或加 `--no-ai` 时输出「摘录草稿」，明确标注不是 AI 归纳。
- **不丢消息**：长会话按字符预算分段 map-reduce；单条超长消息带“已截断”标记。
- **可追溯**：要点必须带 `source_ids`，引语必须逐字存在于原消息，否则丢弃并记入“生成提示”。
- **来源 ID 稳定**：`wxbase.db` 优先用 `sid`（server_id）生成 `db:sid:<sid>`，缺失或重复时退回 `db:<rowid>`。
- **默认只统计群聊**：`--include-direct` 才包含私聊。
- **可选海报**：`--poster` 把单日结果交给 `extensions/group-digest` 出主题长图；不修改 group-digest 的校验流程，校验与渲染失败都会非零退出。4 套主题：`01 深海领航`、`02 碧海启航`、`03 紫霞烟岚`、`04 禅意暖陶`（`--theme` 选，默认 `auto`）。
- **页尾署名**：海报最底部可显示一句勉励语/名言（可带出处）、整理人、数据来源。整理人用 `--compiled-by` 或环境变量 `WX_DIGEST_COMPILED_BY` 设置，名言用 `--motto` / `--motto-by` 自定义，不传时按日期+群从内置名句里稳定选一句。

## 快速开始

在仓库根目录执行（Windows 控制台建议 `set PYTHONUTF8=1`）：

```powershell
# 看有哪些群
python extensions\wx-digest\engine\cli.py list-groups --db wxlocal\wxbase.db

# 今天的日报（默认摘录草稿）
python extensions\wx-digest\engine\cli.py today --db wxlocal\wxbase.db

# 指定日期 + 只出摘录草稿
python extensions\wx-digest\engine\cli.py date 2026-12-19 --db wxlocal\wxbase.db --no-ai

# 本周周报（默认本周一到今天）
python extensions\wx-digest\engine\cli.py week --db wxlocal\wxbase.db

# 只处理两个群、包含私聊、输出到指定目录
python extensions\wx-digest\engine\cli.py date 2026-12-19 --db wxlocal\wxbase.db --groups "示例交流群A,示例交流群B" --include-direct --out D:\reports\digest

# 日报 + 单群海报长图（需要本机 Edge/Chrome 与中文字体；主题 auto/01-04/中文名）
python extensions\wx-digest\engine\cli.py date 2026-12-19 --db wxlocal\wxbase.db --out D:\reports\digest --poster --theme auto

# 指定整理人、名言、出处与主题（页尾署名）
python extensions\wx-digest\engine\cli.py date 2026-12-19 --db wxlocal\wxbase.db --out D:\reports\digest --poster --theme 03 --compiled-by "时光AI2050" --motto "道虽迩，不行不至；事虽小，不为不成。" --motto-by "荀子《修身》"

# 看海报可用的 4 套主题
python extensions\wx-digest\engine\cli.py themes
```

不接 `wxbase.db` 也能跑，用样例或导出文件：

```powershell
python extensions\wx-digest\engine\cli.py date 2026-12-19 --messages extensions\wx-digest\data\messages_sample.json --no-ai
```

## 配置模型（可选）

配置后仍默认离线。经授权显式传入 --ai 才会将选定消息和昵称提交给模型。

在仓库根目录 `.env` 或环境变量里设置（环境变量优先，`.env` 不覆盖已有变量）：

```ini
WX_DIGEST_API_KEY=你的Key
WX_DIGEST_API_BASE=https://api.openai.com/v1
WX_DIGEST_MODEL=gpt-4o-mini
WX_DIGEST_TIMEOUT=120
WX_DIGEST_RETRIES=2
```

也兼容 `OPENAI_API_KEY` / `OPENAI_BASE_URL` / `OPENAI_MODEL`。没配置时命令会提示并自动降级为摘录草稿。

## 命令与参数

| 命令 | 说明 |
|---|---|
| `list-groups` | 列出数据源里的群（默认不含私聊）与消息数、时间范围 |
| `today` / `yesterday` | 今天 / 昨天的日报 |
| `date YYYY-MM-DD` | 指定日期日报 |
| `week [--start --end]` | 周报，默认本周一到今天 |
| `info` | 数据源统计与模型配置状态 |
| `themes` | 列出海报可用的 4 套主题与适用场景 |

通用参数：`--db PATH` 或 `--messages PATH`、`--groups A,B`、`--no-ai`、`--include-direct`、`--out PATH`（无扩展名视为目录）、`--max-chars N`（默认 6000）、`--workers N`（默认 4）、`--max-points N`（默认 5）、`--poster`、`--poster-dir PATH`、`--theme auto|01-04|中文名`、`--compiled-by NAME`、`--source-label TEXT`、`--motto TEXT`、`--motto-by TEXT`。

环境变量（可写进仓库根目录 `.env`）：`WX_DIGEST_COMPILED_BY` 作为 `--compiled-by` 的默认值；命令行参数优先于环境变量。

退出码：`0` 成功；`2` 参数/数据错误（日期格式、库不存在、群名不唯一、海报失败等）。输出默认写到 `wxlocal/reports/digest/<日期>_report.md`。

## 海报（`--poster`，可选）

- 仅单日日报（`today` / `yesterday` / `date`）可用；`week` 加 `--poster` 会直接报错退出。
- 每个群一张长图，默认输出到报告同级的 `posters/<群 slug>/`，文件名由 group-digest 决定（群名_日期_日报_主题.png），同时保留它的 `daily.json` / `validation.json` / `_contrast.json` / `_status.json` 供核对。
- AI 归纳模式：把要点转成 group-digest 的 `review.json`，经它自己的 `validate_review` 校验（来源 ID、逐字引语、署名、统计一致）后再渲染，海报标“归纳稿 · 来源与统计校验通过 · 外部事实待核”。
- 摘录草稿模式（`--no-ai` 或没配 Key）：不传 review，由 group-digest 生成它自带的摘录草稿，海报标“摘录草稿 · 待人工归纳核验”，不冒充 AI 归纳。
- 只支持 `wxbase.db` 和标准消息 JSON；chatlog-keeper JSON 加 `--poster` 会报错退出。
- 需要本机有 Edge/Chrome/Chromium 和中文字体（group-digest 的依赖：`numpy`、`Pillow`，见 `extensions/group-digest/requirements.txt`）。任一环节失败（校验不过、浏览器缺失、对比度不达标）都会打印原因并以退出码 2 结束，不交付旧图。
- group-digest 只以子进程方式调用；本仓库对它的唯一本地改动是页尾署名区块（`signoff`，release_manifest 2.1.0），校验流程、主题与统计逻辑未动。

### 页尾署名（整理人 / 数据来源 / 勉励语）

长图最底部在原来的两行说明之上增加一块署名区：

```
「道虽迩，不行不至；事虽小，不为不成。」 —— 荀子《修身》
整理：时光AI2050 ｜ 数据来源：示例交流群A（wxbase.db，2026-12-19）
```

| 内容 | 默认 | 设置方式 |
|---|---|---|
| 整理人 | `wx-digest 自动整理` | `--compiled-by "名字"` 或 `.env` 里 `WX_DIGEST_COMPILED_BY=名字` |
| 数据来源 | `<群显示名>（<wxbase.db/消息 JSON>，<日期>）` | 自动生成；`--source-label` 可整句覆盖 |
| 勉励语/名言 | 按「日期 + 群」从内置 8 句名句里稳定选一句 | `--motto "句子"` 自定义；`--motto ""` 关闭 |
| 名言出处 | 内置名句自带出处 | `--motto-by "出处"` 配合 `--motto` 使用 |

署名文字统一转义，并和正文一样参与对比度探针校验。

## 报告长什么样

- 标题：`# 2026-12-19 群聊日报` 或 `# 2026-12-14 ~ 2026-12-20 群聊周报`
- 顶部总览（仅模型模式），标注“跨群编辑归纳，不构成事实断言”
- 每群：摘要 + 要点列表（`[来源: db:sid:…]` 或 `[来源: db:<rowid>]`）+ 可折叠的“来源原文”
- 末尾：生成方式说明、来源 ID 口径、隐私提示；有降级/丢弃时列出“生成提示”

## 数据源

1. **wxbase.db**（推荐）：`wechat-corpus-toolkit` 建库产物。消息 ID 优先为 `db:sid:<server_id>`（`wx_messages.sid` 非空且不重复），否则退回 `db:<rowid>`；群显示名取自 `wx_membership.display`（私聊显示为 `私聊·<对方>`）。
2. **chatlog-keeper JSON**：扁平记录数组（`ts/sender/chat_room/conversation_id/content/is_group_chat`）。消息 ID 为 `ck:<索引>`；不支持 `--poster`。
3. **标准消息 JSON**：`[{"id","group","sender","time","text"}]` 或 `{"messages":[...]}`，见 `data/messages_sample.json`。消息 ID 为 `js:<id>`。

## 测试

```powershell
python -m unittest discover -s extensions\wx-digest\tests -v
```

测试覆盖：日期边界（北京时间）、周区间、私聊过滤与显示名、三种数据源、来源 ID 的 sid 优先与 rowid 兜底、只读库不被修改、分段不丢消息、未知来源 ID 与伪造引语被拒、模型返回垃圾时降级、CLI 退出码、无 Key 自动降级、`--out` 目录/文件、海报 review 转换（ID 映射、逐字引语、伪造引语替换、统计/来源不动）、页尾署名（默认/覆盖/环境变量/关闭名言）、`--poster` 的分支与失败退出码、`themes` 列表（不真的开浏览器）。全部用假数据和假模型，不联网、不碰真实聊天记录。真实海报渲染另做过本机实测（见仓库文档）。

## 目录结构

```
extensions/wx-digest/
├── SKILL.md            # 技能入口（给 AI 助手看）
├── README.md           # 本文件
├── CHANGELOG.md
├── LICENSE
├── requirements.txt    # 无必装依赖
├── data/messages_sample.json
├── engine/
│   ├── corpus.py       # 三种数据源只读适配 + 脱敏 + 稳定来源 ID
│   ├── llm.py          # OpenAI 兼容接口（标准库 urllib）
│   ├── summarize.py    # 分段 map-reduce + 来源校验 + 摘录降级
│   ├── report.py       # Markdown 渲染
│   ├── poster.py       # 可选：转 review.json、页尾署名，调 group-digest 出长图
│   └── cli.py          # 命令行
└── tests/test_wx_digest.py
```

## 许可

MIT。版权与署名见 `LICENSE`。思路参考了 `wxsummary`（MIT, Ice-Whale）与同仓库的 `extensions/group-digest`（MIT）。
