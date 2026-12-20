# wx-digest：微信群聊日报 / 周报（带来源 ID）

`wx-digest` 是 `wechat-corpus-toolkit` 的一个扩展：读取本机 `wxbase.db`（或 chatlog-keeper / 标准消息 JSON），按北京时间日期生成**多群**日报与周报，输出 Markdown。每条要点都带消息来源 ID，可回到原文核对。

它吸收了 `wxsummary` 的用法（today / yesterday / date / week、多群并发总结 + 跨群总览、`--no-ai`），并补上三件事：直接读 `wxbase.db` 不再依赖 chatlog-keeper 私有接口、分段摘要替代 12,000 字符截断、来源 ID 与引语校验。

## 特点

- **只用标准库**：无需安装任何依赖；模型调用走 OpenAI 兼容接口（urllib）。
- **只读数据库**：`mode=ro` + `PRAGMA query_only=ON`，不会写库。
- **默认不调模型**：没配 Key 或加 `--no-ai` 时输出「摘录草稿」，明确标注不是 AI 归纳。
- **不丢消息**：长会话按字符预算分段 map-reduce；单条超长消息带“已截断”标记。
- **可追溯**：要点必须带 `source_ids`，引语必须逐字存在于原消息，否则丢弃并记入“生成提示”。
- **默认只统计群聊**：`--include-direct` 才包含私聊。

## 快速开始

在仓库根目录执行（Windows 控制台建议 `set PYTHONUTF8=1`）：

```powershell
# 看有哪些群
python extensions\wx-digest\engine\cli.py list-groups --db wxlocal\wxbase.db

# 今天的日报（未配置 Key 自动降级为摘录草稿）
python extensions\wx-digest\engine\cli.py today --db wxlocal\wxbase.db

# 指定日期 + 只出摘录草稿
python extensions\wx-digest\engine\cli.py date 2026-12-19 --db wxlocal\wxbase.db --no-ai

# 本周周报（默认本周一到今天）
python extensions\wx-digest\engine\cli.py week --db wxlocal\wxbase.db

# 只处理两个群、包含私聊、输出到指定目录
python extensions\wx-digest\engine\cli.py date 2026-12-19 --db wxlocal\wxbase.db --groups "示例交流群A,示例交流群B" --include-direct --out D:\reports\digest
```

不接 `wxbase.db` 也能跑，用样例或导出文件：

```powershell
python extensions\wx-digest\engine\cli.py date 2026-12-19 --messages extensions\wx-digest\data\messages_sample.json --no-ai
```

## 配置模型（可选）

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

通用参数：`--db PATH` 或 `--messages PATH`、`--groups A,B`、`--no-ai`、`--include-direct`、`--out PATH`（无扩展名视为目录）、`--max-chars N`（默认 6000）、`--workers N`（默认 4）、`--max-points N`（默认 5）。

退出码：`0` 成功；`2` 参数/数据错误（日期格式、库不存在、群名不唯一等）。输出默认写到 `wxlocal/reports/digest/<日期>_report.md`。

## 报告长什么样

- 标题：`# 2026-12-19 群聊日报` 或 `# 2026-12-14 ~ 2026-12-20 群聊周报`
- 顶部总览（仅模型模式），标注“跨群编辑归纳，不构成事实断言”
- 每群：摘要 + 要点列表（`[来源: db:3、db:4]`）+ 可折叠的“来源原文”
- 末尾：生成方式说明、来源 ID 口径、隐私提示；有降级/丢弃时列出“生成提示”

## 数据源

1. **wxbase.db**（推荐）：`wechat-corpus-toolkit` 建库产物。消息 ID 为 `db:<rowid>`；群显示名取自 `wx_membership.display`（私聊显示为 `私聊·<对方>`）。
2. **chatlog-keeper JSON**：扁平记录数组（`ts/sender/chat_room/conversation_id/content/is_group_chat`）。消息 ID 为 `ck:<索引>`。
3. **标准消息 JSON**：`[{"id","group","sender","time","text"}]` 或 `{"messages":[...]}`，见 `data/messages_sample.json`。消息 ID 为 `js:<id>`。

## 测试

```powershell
python -m unittest discover -s extensions\wx-digest\tests -v
```

27 个用例覆盖：日期边界（北京时间）、周区间、私聊过滤与显示名、三种数据源、只读库不被修改、分段不丢消息、未知来源 ID 与伪造引语被拒、模型返回垃圾时降级、CLI 退出码、无 Key 自动降级、`--out` 目录/文件等。全部用假数据和假模型，不联网、不碰真实聊天记录。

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
│   ├── corpus.py       # 三种数据源只读适配 + 脱敏
│   ├── llm.py          # OpenAI 兼容接口（标准库 urllib）
│   ├── summarize.py    # 分段 map-reduce + 来源校验 + 摘录降级
│   ├── report.py       # Markdown 渲染
│   └── cli.py          # 命令行
└── tests/test_wx_digest.py
```

## 许可

MIT。版权与署名见 `LICENSE`。思路参考了 `wxsummary`（MIT, Ice-Whale）与同仓库的 `extensions/group-digest`（MIT）。
