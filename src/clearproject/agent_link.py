"""Project-scoped entry points for a shared assistant workflow."""
import json
import sys
from pathlib import Path

START = '<!-- clearproject:begin -->'
END = '<!-- clearproject:end -->'
ASSISTANTS = {
    'agents': 'AGENTS.md',
    'codex': 'AGENTS.md',
    'claude': 'CLAUDE.md',
    'gemini': 'GEMINI.md',
}
ENTRY = f"""{START}
## ClearProject 协作入口

在这个项目接续任务或修改文件前，读取项目根目录下的 `.clearproject/AGENT.md`，并按其中流程从磁盘读取当前任务、要求及最新变化。每轮接续都重新读取项目状态。
{END}
"""
GUIDE = """# ClearProject 助手协作流程

## 开发前对齐

先读源码、说明和地图，再提出适合当前项目的实施路线。新建项目、首次功能开发或跨模块改造，先在同一条回复里说明：准备做成什么、沿用哪些实现、主要修改或新增哪些文件、如何验收，以及需要用户决定的关键取舍。明确请用户确认这版路线；收到确认后再开始业务开发或安装成果。用户对单个澄清问题的回答，只确认该问题；不能据此推定其批准了完整方案。已经确认的路线直接接续，范围明确的小修按用户要求执行；用户明确授权自行决定路线并直接完成时，可简述采用的路线后执行。日常回复围绕需求和结果，后台维护接入与进度。

目标项目目录也须明确。已有项目使用用户指定的目录或当前明确打开的项目；新建项目尚无明确存放位置时，在方案里给出建议的完整路径并请用户确认，确认前只读调研。将源码项目目录与安装位置分开说明。安装全局 Skill、部署或连接外部服务等操作按实际授权执行。接入元数据的 review 只代表核对项目起点，不能代替用户对实施路线的确认。

首次接入时核对实际入口、来源、受保护内容、生成目录及验证入口。对于已授权且起点可核实的工作，助手可以用 status 返回的完整 config 更新地图，用 configure 提交 expected、config（其中 reviewed=true），再用 review 提交 expected、note、actor="ai" 记录核对结果，随后继续业务任务。已有项目复用现有起点；遇到归属不明的改动、受保护变更或未解决提示，先查清再决定，保留不在本轮授权内的内容。有已核对的提示时可在 review 附 acknowledge=true。note 记录实际核对或实际确认的内容。新路径实际创建后再补进地图。

## 执行与接续

每轮读取项目时，用 `context --root <项目目录> --language zh`（中文）或 `--language en`（English）同步本轮用户的交流语言。只传语言代码，不传聊天原文。以用户明确指定的沟通语言为先，其次看用户本人当前的提问，忽略代码、引文和要求生成的文件语言。无法判断时省略该选项，沿用上次选择。
On every turn, run context with --language en for English or --language zh for Chinese, based on the user's conversation, not quoted text or the requested output file. Omit the flag if unclear. Reply in the user's language, including the workbench link label.

在本项目的每个接续回合，写文件或提出修改前，从磁盘重新读取 `.clearproject/collaboration.json` 的当前 task（title、goal、criteria）、未解决问题及决定。工作台会直接更新这些内容；聊天里的旧目标不能替代当前任务。读取 `.clearproject/NAVIGATION.md` 找到来源和编辑入口。工作台可以关闭。

需要差异、提案或交接时，优先用本机已安装的 `clearproject`；解压版的本机启动参数记录在 `.clearproject/assistant.json` 的 argv。只使用你确认属于本机可信 ClearProject 安装的命令。以该参数数组为前缀运行 `context --root <项目目录>`，并用 `diff --root <项目目录> --path <相对路径>` 读取实际文件。工具不可用时仍可读取上述共享状态和项目文件，并告知用户哪些操作需要重新接入。

日常在助手对话中确定路线、给反馈和批准修改。工作台用于看结构、进度和结果。执行约束：先读 `.clearproject/RULES.md` 和当前地图；用现有入口、稳定路径及项目目录分工，优先就地更新；不要为了每次修改新增 v2、final2 等平行副本，也不要删除用途不明的文件。新增文件必须说明用途并放在对应位置，临时产物放项目声明的位置，避免覆盖人的修改和受保护文件。完成后用 ClearProject check / diff 检查目录和实际差异，这两个命令无需 Git。只报告实际运行的核验。

把用户已经同意的路线留在项目里：用 `act --action task` 或 `update-task` 保存目标与可核对的标准，JSON 字段为 expected、title、goal、criteria（字符串数组），可附 actor。关键取舍用 `decision`，字段为 expected、text、actor。首次执行必须先用 `begin` 建立任务起点，再编辑项目文件；如果已有进行中的任务，直接接续。协作流程用 review 记录已确认起点，用 begin 启动任务；旧静态流程的 snapshot 无需重复执行。用户给了反馈时，只更新受影响的目标、验收标准或决定。保留其他已确认的上下文，并用原来的验收样例复核受影响的行为。方案讨论本身不构成批准。

写操作通过 act 提交 UTF-8 JSON，`--payload -` 可从标准输入读取。expected 使用最近一次 status/context 或上一动作返回的 token。冲突时重读当前目标、实际文件和差异，再判断如何保留人的修改。不要直接修改协作 JSON、自动确认别人的修改或为清除提示重置基线。

每轮开始实做前，用 `act --action progress` 登记 working，完成后重新读取 context，核对目标、磁盘差异并运行适用的项目检查，再记录 ready 或 blocked。progress 字段为 expected、phase、summary，可附 checks、next_step 和 actor。checks 只记实际执行的验证；自动验证入口先审核再运行。ready 会自动保存本轮文件内容历史、目标和验证说明，返回 progress.reference；它表示本轮结果已保存。相同结果的重复提交会复用记录。人的手动修改可以用 checkpoint 保存节点（expected、note、actor），保存不会更新共同确认基准。每次完整交付都登记 ready，中间每次写文件无需留档。日常反馈直接在原助手会话继续。有人要查看跨文件差异、核对验证或接手时，再按需使用工作台。

用命令行登记 ready 时，工具会自动检查或启动本机工作台，返回 workbench.changes_url。保留并读取这个字段（例如将 ready 的 JSON 输出交给 jq 取 .workbench），把实际 URL 作为「打开《项目名》的项目工作台」的 Markdown 链接写入最终回复，项目名使用实际名称。链接旁用一句话说明「可查看文件目录、当前进度和本轮改动；需要调整时回到这个对话告诉我」。首次交付还应说明该链接是本机项目查看页。用户无需额外要求链接。若没有取得该字段，或用户要求打开工作台，先实际运行 `workbench --root <项目目录>` 取链接；收到实际错误后再报告限制。不另行手写端口，不要求用户在工作台批准。

只有用户明确要把候选留给另一位组员时，才用 `act --action propose`；expected 为当前 token，path 为目标路径，content 为完整候选，reason 为理由。基于最新磁盘内容时传 based_on_current=true 和从 diff 得到的 source_hash。
"""


def tool_argv():
    source = Path(__file__).resolve().parents[2] / 'run.py'
    return [sys.executable, str(source)] if source.is_file() else [sys.executable, '-m', 'clearproject']


def linked_guide(original):
    if START in original or END in original:
        if original.count(START) != 1 or original.count(END) != 1 or original.index(START) >= original.index(END):
            raise ValueError('项目指令文件的 ClearProject 标记不完整，请先核对原文件')
        a, b = original.index(START), original.index(END) + len(END)
        return original[:a] + ENTRY.rstrip('\n') + original[b:]
    separator = '' if not original or original.endswith('\n\n') else '\n' if original.endswith('\n') else '\n\n'
    return original + separator + ENTRY


def guide_name(root, assistant):
    if assistant not in ASSISTANTS:
        raise ValueError('请选择支持的项目指令入口')
    override = root / 'AGENTS.override.md'
    if assistant == 'codex' and (override.exists() or override.is_symlink()):
        return override.name
    return ASSISTANTS[assistant]


def link_ready(root, assistant):
    from .cli import is_redirect
    guide = root / guide_name(root, assistant)
    shared = root / '.clearproject/AGENT.md'
    settings = root / '.clearproject/assistant.json'
    if any(is_redirect(p) or not p.is_file() for p in (guide, shared, settings)):
        return False
    try:
        return (ENTRY.rstrip() in guide.read_text(encoding='utf-8') and
                shared.read_text(encoding='utf-8') == GUIDE and
                json.loads(settings.read_text(encoding='utf-8')).get('argv') == tool_argv())
    except (OSError, ValueError, AttributeError):
        return False
