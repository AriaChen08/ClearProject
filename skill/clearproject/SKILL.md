---
name: clearproject
description: 当用户要求用 ClearProject 开发、修改或接续本地项目时使用。后台完成项目接入、文件维护和进度记录，对话围绕用户需求与结果。
---

# 使用 ClearProject

用用户关心的实际任务和结果沟通。日常进度无需宣布 Skill 名称、引用本文件，或解释项目登记流程。

用户只需给出项目和需求，例如「用 ClearProject 给 Soulsync 加旅行搭子匹配」。接入、开发前对齐、记录、文件维护和核验遵循项目生成的 `.clearproject/AGENT.md`。业务需求、影响范围和用户已经作出的决定以实际对话和当前项目为准。

## 找到工具并接入项目

每轮读取项目时，用 `context --root <项目目录> --language zh`（中文）或 `--language en`（English）同步本轮用户的交流语言。只传语言代码，不传聊天原文。以用户明确指定的沟通语言为先，其次看用户本人当前的提问，忽略代码、引文和要求生成的文件语言。无法判断时省略该选项，沿用上次选择。
On every turn, run context with --language en for English or --language zh for Chinese, based on the user's conversation, not quoted text or the requested output file. Omit the flag if unclear. Reply in the user's language, including the workbench link label.


1. 确定目标项目的根目录。已有项目使用用户指定或当前明确打开的目录；新项目没有明确位置时，先提出建议的完整路径并请用户确认，再接入。优先用已安装的 `clearproject` 命令；解压版可用已确认可信的 `python3 /工具包路径/run.py`（Windows 使用 `py -3`）。随工具包安装的本 Skill 可读取本 Skill 目录下 `local-install.json` 的 `argv`，已有项目也可用项目 `.clearproject/assistant.json` 中可信的本机启动参数。参数逐项传入，始终显式指定 `--root`。找不到可信安装时，说明缺少哪一项。
2. 运行 `status --root <项目目录>`。如果返回 `configured: false`，在用户调用本 Skill 的目标目录执行 `act --root <项目目录> --action init --payload '{}'`。然后检查 `assistants`，该客户端尚未就绪时运行 `link-agent --root <项目目录> --assistant codex`。Claude Code、Gemini CLI 或通用项目入口分别使用 `claude`、`gemini` 或 `agents`。已接入的项目保留现有地图、任务和用户指令。
3. 在当前会话立即读取生成的 `.clearproject/AGENT.md`，按其中定义的流程继续。本轮就能开始读源码、提方案。用上述带语言标记的 context 命令读取已有目标与实际变更，无需先打开工作台。

接入、核对项目起点和登记进度在后台完成。新建项目、首次功能开发或跨模块改造，先读源码并给出完整的实施路线（交付形式、修改范围、主要文件、验收与关键取舍），请用户确认后再开发或安装成果。对单个澄清问题的回答不能当作整套方案的批准。已经确认的路线和范围明确的小修直接接续；用户明确授权自行决定并直接完成时简述路线后执行。日常回复关注需求与结果；用户询问或有实际阻碍时再解释协作流程。工作台在要找文件差异、查看验证或交接时按需打开。运行、部署、使用真实数据和外部服务按实际授权处理。

每次完整交付都登记 progress ready，工具会自动保存本轮文件内容、目标和验证说明。历史入口可按轮查看相邻变化；人的直接修改可以用 checkpoint 留存。保存历史不会改变共同确认基准。

用命令行登记 ready 时，工具会自动返回经过核对的 workbench.changes_url。将它作为「打开《项目名》的项目工作台」的 Markdown 链接附在最终回复里，使用实际项目名，并说明「可查看文件目录、当前进度和本轮改动；需要调整时回到这个对话告诉我」。首次说明它是本机项目查看页。缺少该字段时先运行 `workbench --root <项目目录>` 获取。`workbench.error` 表示实际启动或连接失败。
