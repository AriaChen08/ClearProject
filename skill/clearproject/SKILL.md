---
name: clearproject
description: 当用户要求用 ClearProject 开发、修改或接续本地项目时使用。后台完成项目接入、文件维护和进度记录，对话围绕用户需求与结果。
---

# 使用 ClearProject

首次开发（即使只新增一个脚本）先读材料，给出方案并以询问是否按此执行结束本轮。提出需求本身不代表确认。收到下一条明确确认前，不登记已同意的协议、不建任务、不写业务文件。只有用户明确要求跳过确认直接做，或原方案已获批准时才直接执行。

用用户关心的实际任务和结果沟通。日常进度无需宣布 Skill 名称、引用本文件，或解释项目登记流程。

用户只需给出项目和需求，例如「用 ClearProject 给 Soulsync 加旅行搭子匹配」。接入、开发前对齐、记录、文件维护和核验遵循项目生成的 `.clearproject/AGENT.md`。业务需求、影响范围和用户已经作出的决定以实际对话和当前项目为准。

## 找到工具并接入项目

每轮读取项目时，用 `context --root <项目目录> --language zh`（中文）或 `--language en`（English）同步本轮用户的交流语言。只传语言代码，不传聊天原文。以用户明确指定的沟通语言为先，其次看用户本人当前的提问，忽略代码、引文和要求生成的文件语言。无法判断时省略该选项，沿用上次选择。
On every turn, run context with --language en for English or --language zh for Chinese, based on the user's conversation, not quoted text or the requested output file. Omit the flag if unclear. Reply in the user's language, including the workbench link label.


1. 确定目标项目的根目录。已有项目使用用户指定或当前明确打开的目录；新项目没有明确位置时，先提出建议的完整路径并请用户确认，再接入。优先用已安装的 `clearproject` 命令；解压版可用已确认可信的 `python3 /工具包路径/run.py`（Windows 使用 `py -3`）。随工具包安装的本 Skill 可读取本 Skill 目录下 `local-install.json` 的 `argv`，已有项目也可用项目 `.clearproject/assistant.json` 中可信的本机启动参数。参数逐项传入，始终显式指定 `--root`。找不到可信安装时，说明缺少哪一项。
2. 运行 `status --root <项目目录>`。如果返回 `configured: false`，在用户调用本 Skill 的目标目录执行 `act --root <项目目录> --action init --payload '{}'`。然后检查 `assistants`，该客户端尚未就绪时运行 `link-agent --root <项目目录> --assistant codex`。Claude Code、Gemini CLI 或通用项目入口分别使用 `claude`、`gemini` 或 `agents`。已接入的项目保留现有地图、任务和用户指令。
3. 在当前会话立即读取生成的 `.clearproject/AGENT.md`，按其中定义的流程继续。本轮就能开始读源码、提方案。用上述带语言标记的 context 命令读取已有目标与实际变更，无需先打开工作台。

接入、核对项目起点和登记进度在后台完成。新建项目、首次功能开发或跨模块改造，先读源码并给出完整的实施路线（交付形式、修改范围、主要文件、验收与关键取舍），请用户确认后再开发或安装成果。对单个澄清问题的回答不能当作整套方案的批准。已经确认的路线和范围明确的小修直接接续；用户明确授权自行决定并直接完成时简述路线后执行。日常回复关注需求与结果；用户询问或有实际阻碍时再解释协作流程。工作台在要找文件差异、查看验证或交接时按需打开。运行、部署、使用真实数据和外部服务按实际授权处理。

已约定但留到下次的功能，当场写入项目协议的 plan，标明待实现并保留参数、顺序和条件。只写功能名会导致下一次对话丢失细节。完成后更新该条约定。

正常对话即可，用户不用选模式或额外审批。按共享指南用 context 判断 act / communicate / wait。范围明确的小修直接做，未确认的新路线、破坏性或外部操作带相应 --intent，按已有授权判断；用户明确正在编辑某路径时由助手登记 hold，告知完成后 release，其他路径照常推进。修改现有适用文本用 diff 读取原文、token 和 hash，再用本地 act --action edit 做唯一片段替换；冲突时重读并保留人的改动。只沿用 context.decisions 内的生效决定，更新约定时传 supersedes 指向被替代的 id。旧项目由助手通过 link-agent 刷新标准共享指南，保留本地定制，避免让用户手动迁移。

接续交付前由助手核对生效协议及约定的下次任务，确认细节齐全后在 ready 传 agreement_checked=true，无需用户操作。每次完整交付都登记 progress ready，工具会自动保存本轮文件内容、目标和验证说明。历史入口可按轮查看相邻变化；人的直接修改可以用 checkpoint 留存。保存历史不会改变共同确认基准。

项目协议只描述当前开发的目标项目。首次确认路线后，用 task 的 agreement 同步保存已确认的协议（goal 为字符串，plan、boundary、acceptance 为字符串数组）。接续时先读 context.agreement，缺失的长期约定用 act --action decision 补充，字段为 expected、text、actor="ai" 和 kind。goal 写项目为谁解决什么问题（一个总目标），plan 写方案与主要交付物，boundary 写必须保留的内容或范围，acceptance 写整个项目的验收标准。沿用已有条目，不重复登记。更新用 supersedes 指向旧 id，旧决定明确属于项目协议时可用同样方式归类。证据不足的条目留空，不要求另填表。task 和 progress 只写本轮工作，不能用本轮小改、ClearProject 的通用规则、其他项目的目标填充协议。返回链接前核对 workbench.project 是目标项目的真实根目录。

工作台是可选的查看入口。对齐目标、确认方案、处理冲突和交付都在助手对话里完成，不要求用户另开网页操作。记录时用一句话写目标，一条决定只写一项仍生效的约定，避免复述讨论或粘贴整段对话。progress.summary 用一句话说明结果，核验放 checks。

命令行登记 ready 后，核对 workbench.project 并在最终答复附上 reply_link。旧版用 workbench.url 生成「查看项目协议与目录」链接。用户要看改动时用 workbench.changes_url，要交接时用 workbench.handoff_url。无需反复解释或催用户打开。缺少链接时运行 workbench --root <项目目录> 取得本机地址，核对项目后使用；有 workbench.error 时如实说明。
