---
name: wx-digest
description: 从本人授权的 wxbase.db（wechat-corpus-toolkit 分析库）或标准消息 JSON / chatlog-keeper 导出 JSON 生成多群聊日报与周报（Markdown，带来源 ID 可追溯）。当用户要“群聊日报”“群聊周报”“今天群里聊了什么”“把几个群每天总结一下”时使用。默认只出摘录草稿；配置 OpenAI 兼容接口后可做 AI 归纳并校验来源。
---

# 群聊日报 / 周报（wx-digest）

以本文件所在目录为 `SKILL_DIR`，不要假定盘符、用户名或安装目录。Python 3.10+，只用标准库，无需安装依赖。

## 输入与隐私

- 数据源三选一：`wxbase.db`（默认 `<仓库>/wxlocal/wxbase.db`，只读打开）、chatlog-keeper 导出的 JSON、标准消息 JSON（格式见 `data/messages_sample.json`）。
- 只读本人授权的数据；不读取密钥、不重新提取密钥、不修改微信库。不要把加密微信库直接传给本工具。
- 未配置模型时不会发起任何网络请求。经用户明确授权后传入 --ai 才调用配置的模型，发给模型的是所选日期范围内群消息的文本（含发言人昵称），不含密钥与媒体解密字段；敏感语料请改用本地模型或 `--no-ai`。
- 工作群语料（含真实同事姓名与内部事务）外发前必须先脱敏。

## 执行

1. 确认数据源与日期：`python "$SKILL_DIR/engine/cli.py" list-groups --db "分析库"`（或 `--messages "导出.json"`），确认群名与可用时间范围。群名不唯一时让用户指定完整名称或 slug，不能猜。
2. 生成日报：`python "$SKILL_DIR/engine/cli.py" date YYYY-MM-DD --db "分析库" --out "私有目录"`。
   也支持 `today` / `yesterday` / `week [--start --end]`。
3. 默认只出摘录草稿，兼容 --no-ai。显式使用 --ai 但未配置模型时会降级并提示。
4. 只要部分群：`--groups "群A,群B"`；需要包含私聊：`--include-direct`。
5. 要单群海报长图：仅单日日报可加 `--poster`（可选 `--poster-dir`、`--theme auto|01-04|中文名`），由同仓库 `extensions/group-digest` 子进程校验并渲染，默认输出到报告同级的 `posters/<群 slug>/`。4 套主题可用 `themes` 子命令查看：01 深海领航 / 02 碧海启航 / 03 紫霞烟岚 / 04 禅意暖陶。`week` 不能加 `--poster`；chatlog-keeper JSON 不支持 `--poster`。海报失败会以退出码 2 结束，不要当作成功。
   页尾署名可用 `--compiled-by "整理人"`（或 `.env` 的 `WX_DIGEST_COMPILED_BY`）、`--source-label`、`--motto "名言"`、`--motto-by "出处"` 设置；不传时自动生成来源行，并按日期+群从内置名句里选一句。用户没要求署名时保留默认即可，不要编造整理人。
6. 交付前检查报告：每条要点必须带 `[来源: 消息ID]`，且“来源原文”能逐条对上；生成方式必须标明“AI 归纳”或“摘录草稿”。wxbase.db 的消息 ID 优先为 `db:sid:<server_id>`，`sid` 缺失或重复时退回 `db:<rowid>`。

## 模型配置（可选）

环境变量或仓库根目录 `.env`（不覆盖已有环境变量）：

- `WX_DIGEST_API_KEY`（或 `OPENAI_API_KEY`）
- `WX_DIGEST_API_BASE`（或 `OPENAI_BASE_URL`，默认 `https://api.openai.com/v1`）
- `WX_DIGEST_MODEL`（或 `OPENAI_MODEL`，默认 `gpt-4o-mini`）
- `WX_DIGEST_TIMEOUT`（默认 120 秒）、`WX_DIGEST_RETRIES`（默认 2）

## 归纳规则与边界

- 长消息按 `--max-chars`（默认 6000）分段摘要再合并，不再像旧工具那样截断丢弃前文；单条超长消息会带“已截断”标记。
- 每条模型要点都必须带 `source_ids`，且只能引用本次证据里存在的消息 ID；未知 ID、伪造引语（不是原文逐字片段）会被丢弃并记入“生成提示”。
- 模型返回无法解析或调用失败时，该群自动降级为摘录草稿，不会编造内容。
- 总览是跨群编辑归纳，报告里明确标注，不构成事实断言。
- 海报链路：AI 归纳模式走 group-digest 的 `--review` 校验（来源 ID、逐字引语、署名、统计一致），标“归纳稿”；摘录草稿模式不传 review，由 group-digest 出它自带的摘录草稿，标“摘录草稿”，不冒充归纳。需要本机 Edge/Chrome/Chromium 与中文字体（`extensions/group-digest/requirements.txt`：numpy、Pillow）。不修改 group-digest 目录。
- 失败即报错退出（非零退出码）：日期格式错误、库不存在、群名不唯一、未知参数。不要关闭校验来宣布通过。
- 输出默认写到 `<仓库>/wxlocal/reports/digest/`；报告基于本地数据源快照，不代表微信实时全量。
