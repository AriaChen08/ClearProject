# ClearProject

**简体中文** · [English](README.en.md)

本地人机协作项目维护工具包。人继续用自己的编辑器修改文件，AI 先读取共同目标与实际变化，再接续工作。工作台集中展示当前成果、编辑来源、修改提案、共同决定、验证和交付。

第一次体验可以先用第 2 节的练习项目。想直接在 Codex 里用自己的项目，下载后跳到第 3 节安装 Skill。

## 1. 下载并解压

在 [GitHub 仓库](https://github.com/AriaChen08/ClearProject) 点击 **Code → Download ZIP**，或[直接下载主分支 ZIP](https://github.com/AriaChen08/ClearProject/archive/refs/heads/main.zip)。完整解压后，打开 `ClearProject-main` 文件夹（组员分享的工具包里叫 `ClearProject`），确认能看到 `README.md`、`run.py` 和系统启动脚本。工具包可以放在任意常用目录，建议保留在同一位置，以便已安装的 Skill 继续找到它。

准备 Python 3.9 或更新版本。macOS / Linux 可在终端用 `python3 --version` 检查，Windows 在 PowerShell 用 `py -3 --version` 检查，也可以试 `python --version`。如果需要安装 Python，可以从[官方下载页](https://www.python.org/downloads/)获取。ClearProject 的工作台可以直接从解压目录启动。

## 2. 先用自带练习试一次

在解压后的工具包目录打开终端，运行对应命令。也可以双击随包的启动脚本。

| 系统 | 创建练习并打开工作台 |
|---|---|
| macOS | `python3 run.py demo --open --port 0` 或打开 `Start-macOS.command` |
| Windows | `py -3 run.py demo --open --port 0` 或双击 `Start-Windows.cmd` |
| Linux | `python3 run.py demo --open --port 0` |

Windows 如果使用 `python` 启动 Python，后续命令也用 `python` 代替 `py -3`。终端会显示两项内容：

- **项目目录**是新生成的练习文件夹，包含 `report.md`。在 Codex 中打开这个目录并新建对话。
- **本机地址**是工作台入口。浏览器没有自动打开时，可以复制该地址打开。服务运行期间保持终端开启。

自带练习已接入 ClearProject。打开练习目录后，在新对话中发这句话：

> 用 ClearProject 给这份报告补上平均值的计算过程，保留我在「人的补充」里写的内容。

想体验人和助手交替维护，可以先手动给 `report.md` 加一句「样本只用于课堂练习」。让助手完成后，在工作台的「项目概览」看进度，在「最新改动」看文件差异。然后在原对话里说「把计算说明压缩成两行」，试一轮反馈。

## 3. 在自己的项目里使用

**已接入的项目**可以直接在 Codex 中打开该项目目录，新建对话，然后说「用 ClearProject 继续这个项目，先读当前任务和最新改动」。任务信息保存在项目文件中，新对话可以从项目读到。

**首次接入的项目**可以先为 Codex 安装一次随包的 ClearProject Skill。在工具包目录运行对应命令：

| 系统 | 安装 Skill |
|---|---|
| macOS / Linux | `python3 run.py install-skill` |
| Windows | `py -3 run.py install-skill` |

默认目标是当前账号的 `~/.agents/skills/clearproject`。安装完成后，在 Codex 中打开**你要开发的项目目录**，新建对话并说：

> 用 ClearProject 给这个项目加一个按城市筛选的功能。

也可以用 `$clearproject` 明确选中 Skill。助手会在后台核对旧文件、接入项目并登记执行结果。新建项目或首次开发时，助手先说明交付形式、项目位置、主要改动和验收方式，等你确认整套路线后再开发。回答一个澄清问题只确认该项选择。已有路线下的小修可以直接继续。需要继续调整时，在同一对话里补充要求。

**从 Codex 打开工作台**：助手用命令行登记本轮完成时，ClearProject 会复用当前项目的本机工作台，或启动一个新的，并返回直达「最新改动」的链接。回复中的「打开《项目名》的项目工作台」是本机查看页，点开可看目录、进度和实际文件改动，在「交接」查看验收记录。需要修改时回原来的 AI 对话提出要求。也可以随时在同一对话说「打开这个项目的工作台」。

**从终端打开工作台**：在工具包目录运行：

```sh
# macOS / Linux
python3 run.py serve --root "/你的项目路径" --port 0 --open
```

```powershell
# Windows
py -3 run.py serve --root "C:\你的项目目录" --port 0 --open
```

浏览器展示绑定项目的状态，助手的开发操作仍在项目目录执行。可以随时开启工作台，查看后用 `Ctrl+C` 停止服务。

## 工作台语言

在电脑侧栏或手机顶部选择 **自动 / 中文 / English**。自动模式下，工作台优先跟随助手最近一次同步的交流语言。尚未同步时，中文浏览器显示中文，其他浏览器显示英文。手动选择按浏览器和项目保存，选回“自动”即可恢复跟随。禁用 Cookie 时，手动选择可能只在当前页面有效。

助手按新版指南读取项目时，在 context 命令中附带 `--language zh` 或 `--language en`。只保存语言代码，不读取聊天窗口。没有收到新标记时沿用上一次结果，多人使用同一个项目时以最后一次同步为准。可见页面每 3 秒检查一次，编辑弹窗和未保存的设置会延后切换。文件、历史、任务正文、命令输出和原始诊断保留原文。此功能用于动态工作台。

旧项目请保留 `.clearproject`，重启工作台，更新旧版 Skill，再在新版工具目录执行一次 `python3 run.py link-agent --root "项目路径" --assistant codex` 并新开对话。Windows 将 `python3` 换成 `py -3`。其他助手按下表选择对应参数。

## 每轮修改历史

AI 每次登记本轮完成（progress ready），工具自动保存当时的文件、任务目标与验证说明。工作台的「修改历史」按节点展示，点「看本次变化」比较相邻节点，点「与当前比较」查看之后又改了什么。人直接编辑后，可在「最新改动」或「修改历史」点击「保存当前状态」。留档不代表接受结果，也不会改变共同确认的基准。

文本按内容哈希去重。超过 1 MB 的文件和二进制只保存指纹，不提供内容恢复。已有项目的历史继续保留，升级前未保存的中间内容无法补回。只有助手实际登记完成，才会产生自动节点；关闭会话或只发聊天回复不会触发文件监控。

已有项目换用新版工具包后重启工作台服务，重新运行一次 `link-agent` 刷新共享指南。升级前无需删除项目里的 `.clearproject`。本机已安装的 Skill 若仍指向旧工具包位置，需更新其本机启动位置或重新安装。

## 常见问题

| 遇到的情况 | 怎么处理 |
|---|---|
| 新对话找不到项目或文件 | 核对 Codex 打开的是要修改的项目目录。体验时用启动终端打印的练习目录。 |
| 新项目没有识别到 Skill | 检查安装命令打印的路径，再从目标项目新建对话，显式调用 `$clearproject`。其他助手也可以走下方工作台接入方式。 |
| 安装提示 Skill 目录已存在 | 已有安装可直接使用。升级前先把旧 Skill 目录移到发现路径之外保留，再从新版工具包安装一次。 |
| 移动了工具包或换电脑 | 从新路径安装 Skill，并给已接入项目重新执行一次「助手接入」，刷新本机启动位置。 |
| 工作台打不开 | 在本机终端用 `python3 run.py workbench --root "/你的项目路径"` 获取当前有效链接。Windows 使用 `py -3`。 |

## 什么时候打开工作台

独自在同一个会话里完成小任务时，可以全程在助手里工作。想直接核对实际文件，或把项目交给组员时，可以打开工作台：

- **项目概览**用来找当前任务、相关文件和最近的变化。
- **最新改动**能逐文件打开差异。即使本轮结果已经确认，也能对照任务起点查看本次任务的改动。
- **交接**可以查看核验结果、完成标准和最近的交接。

「最新改动」会标明对照时间。上次确认后和任务开始后都有改动时，可以切换两种对照。点文件旁的「看变化」查看增删的行，历史版本和规则检查可以从页面底部打开。

## 平时用自己的助手，需要时打开工作台

打开目标项目的工作台，点击「项目工具 → 助手接入」，选择你使用的客户端。已有的项目指令保留。接入后，用该助手打开同一个项目目录，新开一次会话。

| 助手 | 项目指令入口 | 命令行选择 |
|---|---|---|
| Codex | `AGENTS.md`，或项目已有的 `AGENTS.override.md` | `codex` |
| Cursor 或其他支持 AGENTS.md 的本地助手 | `AGENTS.md` | `agents` |
| Claude Code | `CLAUDE.md` | `claude` |
| Gemini CLI（已有受支持的账号或 API 访问） | `GEMINI.md` | `gemini` |

Google 已将个人账号的 Gemini CLI 使用路线迁移至 Antigravity CLI。个人账号可以完成网页授权，但 Gemini CLI 仍可能拒绝模型请求。企业许可与受支持的 API 访问仍按 Google 的安排提供。详见 [Google 迁移公告](https://developers.googleblog.com/an-important-update-transitioning-gemini-cli-to-antigravity-cli/) 。

也可以从终端接入，例如 `python3 run.py link-agent --root "项目路径" --assistant claude`。旧版 `link-codex` 命令继续可用。旧项目升级后重新运行一次 link-agent（或从工作台重新接入），刷新共享指南。搬动工具包或换电脑后，在新环境重新接入即可更新本机工具位置。

所有入口指向项目的 `.clearproject/AGENT.md`。不同助手读同一份当前任务、决定、进度、文件状态和历史。日常在助手里讨论和批准，工作台展示结果。组员可以在同一个可读写项目中换助手继续。用自然语言说「继续这项任务」即可。同步发生在下一轮接续时。

助手需要访问同一个项目、能读项目指令和执行本机命令。对没有文件权限的网页聊天，可以通过「助手接入与共享 → 其他助手或临时共享」预览并手动共享上下文。命令和字段见[协议和接口](docs/protocol.md)。

## 内容历史与边界

- 工作台的共同确认保存可读取的 UTF-8 文本内容（单文件不超过 1 MB）、文件指纹、配置和记录。采用内容哈希去重，历史位于项目 `.clearproject/history/`，不生成业务文件的 v1/v2 副本。
- 图片、PDF、PPT、二进制和大文件只做字节变化检测，不自动理解内容、不保存完整恢复数据；请用 Git 或备份保留它们。不要删除 `.clearproject/history/` 后仍期待文本恢复。
- 原有 `snapshot` 命令仍然只保存哈希，不能恢复内容；它与新工作台内容历史是两套机制。Git 可以继续保存整个项目历史，工具不会创建或改写现有 Git 历史。
- 保护规则和版本检查用于提示/阻止工具自己的操作，不是操作系统访问控制。双方采用轮流修改，外部编辑器不受元数据写锁约束；不承诺任意工具下实时并发编辑安全。
- `actor` 是操作来源声明，外部修改者为 unknown；不是经过身份认证的作者归因。
- 地图描述重要入口/目录，可复用同一模型适配不同项目。生成关系由人审核，不代表自动解析代码的因果证明。命名相似与相同字节仅触发复核，不自动删除。
- 本地网页读取绑定的一个项目。写操作需要同源校验和进程会话令牌；不能向服务传递任意根目录或临时 shell 命令。验证只运行配置中明确审核的参数数组，每条最多 120 秒，输出限 2 MB。跨平台的 Python 验证命令可写成 `["{python}", "-X", "utf8", "script.py"]`，由工具使用当前解释器。

## 原有命令

`init / map / snapshot / check / verify / hub / handoff` 继续支持原有静态工作流。动态工作台通过 `act` 管理任务与交付，不用旧版 `handoff` 代替完成标准和状态确认。

## 开发、测试与打包

如果希望在专用 Python 环境中使用 `clearproject` 命令，可以在该环境激活后，从工具包目录执行 `python -m pip install .`。直接运行 `run.py` 的用法也适用于源码目录。

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
python3 scripts/package_tool.py
python3 scripts/validate_cases.py
```

`package_tool.py` 生成 `output/ClearProject工具包.zip` 并在临时解压目录执行测试。发布包包含工具源码、工作台、Skill、测试、示例和协议。

```text
.github/test.yml    三平台测试配置模板
src/clearproject/   核心协作、文件检查、本地服务及网页资源
skill/clearproject/ 可安装的 AI Skill
tests/            治理、协作、HTTP 和验证进程测试
examples/          原有小型教学案例
docs/             协议与接口
scripts/           打包、验证与维护演示
```

如需在 GitHub Actions 上自动测试，把 `.github/test.yml` 移到 `.github/workflows/test.yml` 后提交。默认仅在本地运行测试。

工具原创代码使用 [MIT 许可证](LICENSE)。
