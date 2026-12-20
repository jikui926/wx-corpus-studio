# 群聊日报：真实消息到可追溯长图

输入群名、日期和本地消息数据，输出消息证据、统计、日报 JSON、HTML、PNG 和文字片段对比度报告。支持 4 套主题，正式长图宽 **1280 px**；选款缩略图为 **1080×1920**。

有两种模式：无 API 的本地摘录草稿，一条命令可跑；或由 AI/人工基于证据归纳后，执行来源、引语和统计校验再出图。代码不会调用模型 API。来源校验不等于语义正确性或外部事实核验。

## 安装

需要 Python **3.10+**、Edge / Chrome / Chromium，以及中文字体（Windows 微软雅黑、macOS 苹方或 Linux Noto Sans CJK）。仅 Windows 实机验证；macOS/Linux 有路径适配，尚未实机验证。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe engine/daily.py generate --messages data/messages_sample.json --group "星图读书实验室" --date 2026-01-01 --theme 01 --out generated/demo
```

macOS/Linux 使用 `.venv/bin/python` 替换上面的解释器路径。不需激活环境。也可只渲染已整理的 JSON：

```powershell
python engine/export.py --data data/daily_sample.json --theme 03 --output-dir generated/poster
python engine/pick.py
```

浏览器自动查找常见位置；找不到时设置 `CHROME_BIN` 为浏览器可执行文件绝对路径。Linux 若没有中文字体会出现缺字，须先安装 Noto Sans CJK。选款拼图工具找不到受支持中文字体会明确报错，不回退成乱码。

## 使用真实群聊

本项目不解密微信，也不包含数据库、密钥或真实聊天。可接已有 wechat-corpus-toolkit 的 `wxlocal/wxbase.db`，需要其中的 `wx_messages` 表。上游尚未完成取数时，先按其说明完成授权、解密和分析库构建。

```powershell
python engine/daily.py list-groups --db "C:/your-private-directory/wxbase.db"
python engine/daily.py generate --db "C:/your-private-directory/wxbase.db" --group "完整群名" --date 2026-01-01 --theme 01 --out "C:/your-private-directory/daily/2026-01-01"
```

日期按北京时间 [00:00, 次日00:00) 取数。未知或有歧义的群名会报错；可用日期范围由 list-groups 返回。消息总数含本地库当日事件；参与人数和排行仅算可识别发言身份，未知来源消息单独记录。同名但不同身份按数据源可用身份区分；标准 JSON 未提供 sender_id 时按姓名区分。

本地库是已有快照，不会自动同步最新微信；零结果表示该数据源当天无可用消息。消息内媒体解密字段在证据导出前剔除；全部证据、真实内容和产物仍应当作私有数据保存。

链接提取排除头像、支付、应用下载元数据与微信“不支持预览”占位地址；签名、令牌、文件密钥等常见敏感查询参数在证据中脱敏，含脱敏参数的 URL 不作为可用资源展示。这不是对所有未知链接格式的安全保证；真实证据始终保持私有。

## AI 归纳与复核

把 `SKILL.md` 交给 AI 助手按步骤执行：

```powershell
python engine/daily.py prepare --db "C:/your-private-directory/wxbase.db" --group "完整群名" --date 2026-01-01 --out "C:/your-private-directory/daily"
# 助手读取 evidence.json，以 daily.json 为底稿，按 SKILL.md 编辑并保存 review.json。
python engine/daily.py generate --db "C:/your-private-directory/wxbase.db" --group "完整群名" --date 2026-01-01 --review "C:/your-private-directory/daily/review.json" --theme 01 --out "C:/your-private-directory/daily/final"
```

该流程校验统计、具体来源 ID、逐字引语和署名；每条消息有发言人、时间和稳定 ID。观点和跟进必须有来源；编辑建议不等于他人承诺。正文为精选时应如实标明，不宣称语义全量核验。

使用联网 AI 助手读取消息时，其处理方式取决于该助手，不得据此宣称整个归纳过程离线。工具自身不上传消息，不保存模型密钥。

## 标准消息 JSON

参见 `data/messages_sample.json`。必须包含 `id/group/sender/time/text`；可提供 `sender_id` 区分同名身份。ISO 时间支持带偏移，未带偏移视为北京时间。消息 ID 不能对应不同内容；相同重复记录会去重。模板数据和所有样例均为重新编写的虚构场景，使用 example.org 演示域名，不含原群聊替换姓名后的内容。

## 页尾署名（可选）

正式长图最底部可加一块署名区：一句勉励语/名言（可带出处）、整理人、数据来源。数据里写 `signoff` 对象，或在 `daily.py` 的 `prepare` / `generate` 上传参：

```powershell
python engine/daily.py generate --db "C:/your-private-directory/wxbase.db" --group "完整群名" --date 2026-01-01 --theme 01 --out "C:/your-private-directory/daily/2026-01-01" --compiled-by "整理人" --source-label "群名（wxbase.db，2026-01-01）" --motto "道虽迩，不行不至；事虽小，不为不成。" --motto-by "荀子《修身》"
```

`signoff` 字段：`compiled_by`（整理人）、`source`（数据来源）、`motto`（勉励语）、`motto_by`（出处），全部为可选字符串，渲染时统一转义；`--review` 模式与摘录草稿模式都生效。不传则页尾保持原来的两行说明。

## 输出与验收

- `evidence.json`：所选群与日期的消息、可用范围和数据口径。
- `sources.json`：完整来源索引（私有）。
- `daily.json`：可复用日报结构与引用关系。
- `validation.json`：统计/来源验证模式。
- `<群名>_<日期>_日报_<主题>.html/.png` 和 `_contrast.json`：正式图与报告。
- `_status.json`：本次是否成功；失败时即使目录内有旧 PNG，也不能当作本次成功。

输出位于显式的 `--out` / `--output-dir`，不会写到上游库。来源 URL 以文字保留；PNG 内无法点击，可在 HTML/JSON 中查看原地址。超长 URL 自动换行。

多个出图命令会通过操作系统文件锁排队启动浏览器，每次使用独立临时配置；浏览器超时会换配置重试一次，仍失败则明确报错。请给不同任务指定不同输出目录，避免同名文件互相覆盖。

校验逐个实际文字片段（包括嵌套着色、标签和刻度），隐藏文字重截背景，在片段矩形内取最小对比度，不丢弃不利像素；越界、裁切、空探针视为失败。此方法对文字矩形作保守校验，不能替代所有设备的人工观感检查。正文阈值 4.5:1，大字 3:1；分组透明度不支持时明确失败。

失败返回非零退出码并保留报告，不能把已有旧 PNG 当作本次成功产物。`--no-check` 只做诊断，文件名带“未校验”。四套主题与编号、中英文选择见 `engine/themes.py`。

```powershell
python -m unittest discover -s tests -v
python tests/visual_smoke.py generated/visual_checks
python engine/build.py
python engine/verify.py
```

`verify.py` 依赖先生成 build.py 的样张；正式导出链路的回归测试在 tests，不能仅靠旧预览测试宣布整个流程通过。

## 发布边界

代码按 MIT 授权，见 LICENSE。项目可接入 wechat-corpus-toolkit；上游有独立许可和使用要求。本包不重分发其密钥、数据或解密组件。新增能力与上游的区别见 CHANGELOG.md。发布只使用 release_manifest.json 列出的文件，不要把整个个人工作区拖进仓库。保留了 .gitignore，但它不能替代发布白名单或脱敏核查。
