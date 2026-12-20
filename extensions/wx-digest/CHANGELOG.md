# 变更记录

## 0.3.0（2026-12-20）

第三批：海报页尾署名 + 四主题入口。

- 海报页尾新增署名区：整理人（`--compiled-by` / 环境变量 `WX_DIGEST_COMPILED_BY`）、数据来源（默认 `<群显示名>（<数据源>，<日期>）`，可用 `--source-label` 覆盖）、勉励语/名言（`--motto` / `--motto-by`，不传按日期+群从内置 8 句名句里稳定选一句，`--motto ""` 关闭）。
- 新增 `themes` 子命令，列出 group-digest 的 4 套主题（01 深海领航 / 02 碧海启航 / 03 紫霞烟岚 / 04 禅意暖陶）。
- group-digest 本地改动（manifest 2.1.0）：`render_full.py` 页尾 `.signoff` 区块、`validation.py` 校验 `signoff`、`daily.py` 新增 `--compiled-by/--source-label/--motto/--motto-by`。
- 测试从 37 个增加到 40 个（group-digest 从 20 个增加到 22 个）。

## 0.2.0（2026-12-20）

第二批合并：海报桥接、稳定来源 ID、CI 补齐。

- 新增 `--poster`（仅单日日报）：把每群结果交给 `extensions/group-digest` 校验并渲染主题长图；新增 `--poster-dir`、`--theme`（默认 auto）。AI 归纳走 `review.json` 校验（标“归纳稿”），摘录草稿走 group-digest 自带草稿（标“摘录草稿”）；失败返回退出码 2。
- 新增 `engine/poster.py`：wx-digest 消息 ID 到 group-digest ID 的映射（`db:sid:<sid>` / `db:<rowid>` → `db:<rowid>`，`js:<id>` → `<id>`）、逐字引语校验与降级摘录。
- 来源 ID 调整：`wxbase.db` 优先 `db:sid:<server_id>`（`sid` 非空且不重复），否则 `db:<rowid>`；消息附带 `rowid` 供海报映射。
- CI 新增 `group-digest` job（ubuntu/windows × 3.10/3.13），跑 group-digest 自带 20 个测试。
- 测试从 27 个增加到 37 个。

## 0.1.0（2026-12-20）

首个版本，作为 `wechat-corpus-toolkit` 的新扩展加入。

- 多群日报 / 周报：`today` / `yesterday` / `date` / `week`，输出 Markdown。
- 三种数据源：`wxbase.db`（只读）、chatlog-keeper JSON、标准消息 JSON。
- 默认只统计群聊，`--include-direct` 才包含私聊；群显示名取自 `wx_membership`。
- 未配置模型或 `--no-ai` 时输出摘录草稿；配置 OpenAI 兼容接口后做 AI 归纳。
- 分段 map-reduce 替代 12,000 字符截断，单条超长消息带“已截断”标记。
- 要点来源 ID 校验、引语逐字校验，失败丢弃并记入“生成提示”；模型异常自动降级。
- 只用标准库；新增 27 个 unittest 用例。
