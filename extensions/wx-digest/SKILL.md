---
name: wx-digest
description: 从本人授权的 wxbase.db（wechat-corpus-toolkit 分析库）或标准消息 JSON / chatlog-keeper 导出 JSON 生成多群聊日报与周报（Markdown，带来源 ID 可追溯）。当用户要“群聊日报”“群聊周报”“今天群里聊了什么”“把几个群每天总结一下”时使用。默认只出摘录草稿；配置 OpenAI 兼容接口后可做 AI 归纳并校验来源。
---

# 群聊日报 / 周报（wx-digest）

以本文件所在目录为 `SKILL_DIR`，不要假定盘符、用户名或安装目录。Python 3.10+，只用标准库，无需安装依赖。

## 输入与隐私

- 数据源三选一：`wxbase.db`（默认 `<仓库>/wxlocal/wxbase.db`，只读打开）、chatlog-keeper 导出的 JSON、标准消息 JSON（格式见 `data/messages_sample.json`）。
- 只读本人授权的数据；不读取密钥、不重新提取密钥、不修改微信库。不要把加密微信库直接传给本工具。
- 未配置模型时不会发起任何网络请求。配置模型后，发给模型的是所选日期范围内群消息的文本（含发言人昵称），不含密钥与媒体解密字段；敏感语料请改用本地模型或 `--no-ai`。
- 工作群语料（含真实同事姓名与内部事务）外发前必须先脱敏。

## 执行

1. 确认数据源与日期：`python "$SKILL_DIR/engine/cli.py" list-groups --db "分析库"`（或 `--messages "导出.json"`），确认群名与可用时间范围。群名不唯一时让用户指定完整名称或 slug，不能猜。
2. 生成日报：`python "$SKILL_DIR/engine/cli.py" date YYYY-MM-DD --db "分析库" --out "私有目录"`。
   也支持 `today` / `yesterday` / `week [--start --end]`。
3. 只出摘录草稿（不调用模型）：加 `--no-ai`。没有配置 Key 时也会自动降级为摘录草稿并给出提示。
4. 只要部分群：`--groups "群A,群B"`；需要包含私聊：`--include-direct`。
5. 交付前检查报告：每条要点必须带 `[来源: 消息ID]`，且“来源原文”能逐条对上；生成方式必须标明“AI 归纳”或“摘录草稿”。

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
- 失败即报错退出（非零退出码）：日期格式错误、库不存在、群名不唯一、未知参数。不要关闭校验来宣布通过。
- 输出默认写到 `<仓库>/wxlocal/reports/digest/`；报告基于本地数据源快照，不代表微信实时全量。
