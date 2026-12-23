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

在这个项目接续任务或修改文件前，读取项目根目录下的 `.clearproject/AGENT.md`，并按其中流程从磁盘读取当前任务、要求及最新变化。每轮接续都重新读取项目状态。接手前先用 context 查项目协议，沿用所有生效边界。缺少关键细节时先问，切勿从功能名猜测行为。
首次开发（即使只新增一个脚本）先读材料，给出方案并以询问是否按此执行结束本轮。提出需求本身不代表确认。收到下一条明确确认前，不登记已同意的协议、不建任务、不写业务文件。只有用户明确要求跳过确认直接做，或原方案已获批准时才直接执行。
{END}
"""
GUIDE = """# ClearProject 助手协作流程

## 开发前对齐

首次开发（即使只新增一个脚本）先读材料，给出方案并以询问是否按此执行结束本轮。提出需求本身不代表确认。收到下一条明确确认前，不登记已同意的协议、不建任务、不写业务文件。只有用户明确要求跳过确认直接做，或原方案已获批准时才直接执行。

先读源码、说明和地图，再提出适合当前项目的实施路线。新建项目、首次功能开发或跨模块改造，先在同一条回复里说明：准备做成什么、沿用哪些实现、主要修改或新增哪些文件、如何验收，以及需要用户决定的关键取舍。逐项核对用户明确要求的数量、顺序和限制，不擅自改变。明确请用户确认这版路线；收到确认后再开始业务开发或安装成果。用户对单个澄清问题的回答，只确认该问题；不能据此推定其批准了完整方案。已经确认的路线直接接续，范围明确的小修按用户要求执行；用户明确授权自行决定路线并直接完成时，可简述采用的路线后执行。日常回复围绕需求和结果，后台维护接入与进度。

目标项目目录也须明确。已有项目使用用户指定的目录或当前明确打开的项目；新建项目尚无明确存放位置时，在方案里给出建议的完整路径并请用户确认，确认前只读调研。将源码项目目录与安装位置分开说明。安装全局 Skill、部署或连接外部服务等操作按实际授权执行。接入元数据的 review 只代表核对项目起点，不能代替用户对实施路线的确认。

首次接入时核对实际入口、来源、受保护内容、生成目录及验证入口。对于已授权且起点可核实的工作，助手可以用 status 返回的完整 config 更新地图，用 configure 提交 expected、config（其中 reviewed=true），再用 review 提交 expected、note、actor="ai" 记录核对结果，随后继续业务任务。已有项目复用现有起点；遇到归属不明的改动、受保护变更或未解决提示，先查清再决定，保留不在本轮授权内的内容。有已核对的提示时可在 review 附 acknowledge=true。note 记录实际核对或实际确认的内容。新路径实际创建后再补进地图。

## 执行与接续

每轮读取项目时，用 `context --root <项目目录> --language zh`（中文）或 `--language en`（English）同步本轮用户的交流语言。只传语言代码，不传聊天原文。以用户明确指定的沟通语言为先，其次看用户本人当前的提问，忽略代码、引文和要求生成的文件语言。无法判断时省略该选项，沿用上次选择。
On every turn, run context with --language en for English or --language zh for Chinese, based on the user's conversation, not quoted text or the requested output file. Omit the flag if unclear. Reply in the user's language, including the workbench link label.

每轮先按对话判断本次操作。范围明确的小修或已同意的方案直接用 context。首次规划或改变技术路线附 --intent plan，删除数据用 --intent destructive，部署或对外操作用 --intent external，关键需求不明确用 --intent unclear。用户已明确同意这项具体操作时才附 --confirmed，避免重复询问。针对具体文件附 --path 相对路径。只发分类和路径，不上传对话。
- next_action.action 为 act：按已确认范围执行。communicate：先查项目能否消除疑问，只有确需用户拍板的部分才简短询问。setup 先按上文核对接入，protected 不直接覆盖。wait：暂缓对应部分，其他独立工作继续。判断不代表操作授权，不向用户展示内部指令。
- 用户说“我在改这个文件，先别动”时，助手立即用 act --action hold 传 expected、path（项目相对文件或目录）。换会话也避开 holds 内的路径，包括会写这些路径的生成命令。用户说改完后由助手传同一动作并加 release=true，重读最新内容再接续。无需人手动解锁或打开网页，不能自行猜测已经完成。
- 以 context 的 task（title、goal、criteria）、未解决问题和 decisions 为准。decisions 仅含当前生效决定。不要把历史、旧交接和旧聊天当作当前要求。工具不可用时只读 `.clearproject/collaboration.json`，排除被其他记录的 supersedes 指向的 id，并尊重 holds。工作台会直接更新这些内容；聊天里的旧目标不能替代当前任务。读取 `.clearproject/NAVIGATION.md` 找到来源和编辑入口。工作台可以关闭。

需要差异、提案或交接时，优先用本机已安装的 `clearproject`；解压版的本机启动参数记录在 `.clearproject/assistant.json` 的 argv。只使用你确认属于本机可信 ClearProject 安装的命令。以该参数数组为前缀运行 `context --root <项目目录>`，并用 `diff --root <项目目录> --path <相对路径>` 读取实际文件。工具不可用时仍可读取上述共享状态和项目文件，并告知用户哪些操作需要重新接入。

日常在助手对话中确定路线、给反馈和批准修改。工作台用于看结构、进度和结果。执行约束：先读 `.clearproject/RULES.md` 和当前地图；用现有入口、稳定路径及项目目录分工，优先就地更新；不要为了每次修改新增 v2、final2 等平行副本，也不要删除用途不明的文件。新增文件必须说明用途并放在对应位置，临时产物放项目声明的位置，避免覆盖人的修改和受保护文件。完成后用 ClearProject check / diff 检查目录和实际差异，这两个命令无需 Git。只报告实际运行的核验。

task 和 update-task 都传 expected、title、goal、criteria（字符串数组）、actor。首次 task 必须在 JSON 加 confirmation，用户答复批准刚给出的完整方案才用 approved，用户明确委托直接做用 delegated，已确认的既有方案内小修用 existing。没有这些依据先询问并停下，不要猜。用户确认后依次执行：只把已经存在的路径写入地图 → configure 和 review 核对起点 → task 同时写入项目协议与本轮任务 → begin → progress working → 开发。首次 task 示例（替换所有示意文字）：

`{"expected":"最新 token","actor":"ai","title":"本轮标题","goal":"本轮目标","criteria":["本轮验证"],"agreement":{"goal":"项目总目标","plan":["实现路线","长期业务规则"],"boundary":["必须保留的内容"],"acceptance":["验收条件"]}}`

协议至少记录已确认的项目目标和方案，其他项有依据才写。已存在的类别不要重复提交。开始写文件前核对返回的 agreement。后续小改用 update-task 更新本轮目标和标准；长期约定变化才用 decision，字段为 expected、text、kind、actor。每条只记一项。用户明确改变同一约定时，由助手在新决定中附 supersedes=当前那条决定的 id，保留仍适用的细节。同时检查 plan 和 acceptance 中是否残留旧要求，同步更新有冲突的任务目标和标准，再核验。已约好下轮才做的功能，立即用 decision（kind=plan）标明待实现，写全具体参数、顺序和条件，本轮不要提前开发。交付前重读协议，核对新对话能否只靠协议还原约定。实现后用 supersedes 将待实现项更新为实际规则。独立约定不要替代，关系不清时只问关键分歧。首次执行必须先用 `begin` 建立任务起点，再编辑项目文件；如果已有进行中的任务，直接接续。协作流程用 review 记录已确认起点，用 begin 启动任务；旧静态流程的 snapshot 无需重复执行。用户给了反馈时，只更新受影响的目标、验收标准或决定。保留其他已确认的上下文，并用原来的验收样例复核受影响的行为。方案讨论本身不构成批准。

写操作通过 act 提交 UTF-8 JSON，`--payload -` 可从标准输入读取。expected 使用最近一次 status/context 或上一动作返回的 token。冲突时重读当前目标、实际文件和差异，再判断如何保留人的修改。不要直接修改协作 JSON、自动确认别人的修改或为清除提示重置基线。

已登记的现有 UTF-8 文本（不超过 1 MB）默认走本地安全编辑，不需要工作台审批。先用 diff 读 current、token 和 hash。将读取当时的值传给 `act --action edit --payload -`，示例 {"expected":"读取时的token","path":"report.md","source_hash":"读取时的hash","old":"唯一匹配的原文","new":"替换片段"}。每次重新读取后做最小变更。若失败，不得只换 token 或 hash 强行覆盖，也不要绕过检查。非重叠的改动重读后自行保留并重试；同一处意图冲突才询问。新文件、二进制、大文件或外部生成器不受 edit 保护，执行前后核对目标、指纹和人工改动，必要时先在临时目录验证。

每轮开始实做前，用 `act --action progress` 登记 working，完成后重新读取 context，核对目标、磁盘差异并运行适用的项目检查，再记录 ready 或 blocked。progress 字段为 expected、phase、summary，可附 checks、next_step 和 actor。checks 只记实际执行的验证；自动验证入口先审核再运行。ready 会自动保存本轮文件内容历史、目标和验证说明，返回 progress.reference；它表示本轮结果已保存。相同结果的重复提交会复用记录。人的手动修改可以用 checkpoint 保存节点（expected、note、actor），保存不会更新共同确认基准。每次完整交付都登记 ready，中间每次写文件无需留档。接续交付前由助手核对当前协议和全部后续约定，确认没有旧标准、遗漏参数或越界后，在 ready 的 JSON 中传 agreement_checked=true。此项由助手自行核对。日常反馈直接在原助手会话继续。有人要查看跨文件差异、核对验证或接手时，再按需使用工作台。

项目协议只描述当前开发的目标项目。首次确认路线后，用 task 的 agreement 同步保存已确认的协议（goal 为字符串，plan、boundary、acceptance 为字符串数组）。接续时先读 context.agreement，缺失的长期约定用 act --action decision 补充，字段为 expected、text、actor="ai" 和 kind。goal 写项目为谁解决什么问题（一个总目标），plan 写方案与主要交付物，boundary 写必须保留的内容或范围，acceptance 写整个项目的验收标准。沿用已有条目，不重复登记。更新用 supersedes 指向旧 id，旧决定明确属于项目协议时可用同样方式归类。证据不足的条目留空，不要求另填表。task 和 progress 只写本轮工作，不能用本轮小改、ClearProject 的通用规则、其他项目的目标填充协议。返回链接前核对 workbench.project 是目标项目的真实根目录。

工作台是可选的查看入口。对齐目标、确认方案、处理冲突和交付都在助手对话里完成，不要求用户另开网页操作。记录时用一句话写目标，一条决定只写一项仍生效的约定，避免复述讨论或粘贴整段对话。progress.summary 用一句话说明结果，核验放 checks。

交付前核对 ready 返回的 workbench.project，在最终答复附上 reply_link。旧版用 workbench.url 生成「查看项目协议与目录」链接。用户要看改动时用 workbench.changes_url，要交接时用 workbench.handoff_url。无需反复解释或催用户打开。缺少链接时运行 workbench --root <项目目录> 取得本机地址，核对项目后使用；有 workbench.error 时如实说明。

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
