# ClearProject 协议与设计

## 设计与实现对应

| 要解决的问题 | 实现 | 证据 |
|---|---|---|
| 目标分散，接手不知道从何继续 | task/update-task、共同完成标准、决定与待确认事项 | test_task_goal_edit_preserves_start_reference |
| 文件用途和生成依据不明 | 项目地图、五种角色、derived_from 和 generation | 原有治理测试及工作台接入 |
| 人直接编辑后 AI 沿用旧内容 | context 的实际差异，开始前阻止跳过未审阅变化 | test_begin_requires_acknowledging_external_edits |
| 旧候选覆盖人的修改 | 提案只保存元数据；三方比较；基准偏离时拒绝直接应用 | test_old_candidate_cannot_erase_nonoverlapping_human_edits |
| 旧页面确认漏掉新变化 | revision＋配置＋全部扫描文件指纹生成审阅令牌 | test_stale_review_rejects_external_edit_and_old_metadata |
| 看似完成但验证无效 | 验证绑定内容指纹，逐项标准、待确认事项和交付门槛 | test_failed_and_stale_verification_cannot_complete |
| 稳定入口与历史都需要 | 不变业务路径、内容哈希去重、恢复先生成提案、任务累计变化 | test_restore_is_a_proposal_and_preapply_content_is_saved |

## 目录与状态

核心位于 `src/clearproject/`。`workspace.py` 管理业务操作，`storage.py` 管理原子写入、Windows 字节锁与 POSIX 文件锁和不可变内容历史，`verification.py` 运行受限时的已审核命令，`service.py` 校验所有写参数，`server.py` 提供同源本地 HTTP 边界，`commands.py` 提供共享核心的 CLI，`web/` 是随包分发的页面。

用户项目 `.clearproject/` 内：

- `project.json`：人工审核的入口、角色、用途、来源关系、生成说明、保护路径、忽略规则和验证命令。格式 schema=1。
- `collaboration.json`：递增 revision、共同确认引用、当前任务、提案与处理、问题、决定、验证结果、交付和事件。
- `history/objects/<sha256>`：不超过 1 MB 的 UTF-8 文本内容，按哈希去重。
- `history/revisions/<id>.json`：文件指纹、内容引用、当时配置、记录来源和理由。二进制、大文件没有文本内容引用。
- `LATEST.json`、`INDEX.html`：固定当前交付记录及静态入口，每次覆盖；历史引用与交付事件另外保留。
- `baseline.json`、`RULES.md`、`NAVIGATION.md`：保留旧命令兼容。baseline 只含哈希。

配置保存和状态确认只修改管理目录；文本提案只有明确应用或合并才写业务文件，并先保存应用前内容。查看、比较、复制上下文不会修改业务文件。

## 状态与操作

`planned → active → done / blocked`；blocked 可在处理变化后重新开始，保留本任务原始比较起点。新任务不覆盖进行中的任务。共同目标可修改并留下原目标记录，修改后旧业务验证失效。

各助手通过自己的项目指令入口读取共享指南，任务目标和要求每次接续从项目状态中读取。提案记录其依据的目标，旧目标下的提案无法采用。共同确认状态不等于磁盘当前状态。每次写操作要求 `expected`，其值来自实际读取的 status/context token。指纹与 revision 不匹配会返回 Conflict / HTTP 409，不接受旧窗口确认。文本提案基准与当前内容不同时，必须明确合并或保留当前内容；算法只发现可能重叠，不判断语义取舍。

## CLI 与动作接口

先读取：

```sh
clearproject status --root /项目
clearproject link-agent --root /项目 --assistant claude
clearproject connect --root /项目
clearproject context --root /项目 --language zh
clearproject diff --root /项目 --path report.md
clearproject history --root /项目
clearproject proposal --root /项目 --proposal-id 提案ID
```

`clearproject serve --root /项目 --port 0 --json` 启动本机工作台并在首行输出 project、url、changes_url 和 handoff_url。链接在该服务运行期间使用，分别进入项目概览、文件改动与交接。先核对 project 再向用户提供链接。

写操作：`clearproject act --root /项目 --action 名称 --payload @请求.json`。`--payload -` 可从标准输入读 UTF-8 JSON。读取上下文会提供当前未确认差异的摘要、任务累计变化、最近确认和最近交接。HTTP 使用对应 `POST /api/名称`，只接受 JSON、同源请求和会话令牌。工作台自动携带令牌；不要将进程会话令牌当成持久 API 密钥共享。

除 init 外，动作都携带 expected。下表列出其余参数；可选项有默认值，具体允许字段由 service.py 统一校验。

| 动作 | 参数与作用 |
|---|---|
| init | 生成待审核地图，不改业务文件；已有配置不覆盖 |
| link-agent | assistant 选择 agents/codex/claude/gemini。保留既有指令，写入指向共享指南的入口。旧版 link-codex 仍可用 |
| configure | config：完整项目配置；校验后保存并刷新导航 |
| review | note，actor 默认 human，allow_protected 默认 false，acknowledge 默认 false；保存共同确认内容 |
| checkpoint | note、actor 默认 human；保存独立内容节点，不更新 accepted 或检查基线 |
| task | title、goal、criteria 文本列表、actor；新建待开始任务 |
| update-task | title、goal、criteria；修改当前目标并清除旧验证 |
| begin | actor 默认 ai；开始任务，必须已审阅地图及实际内容 |
| progress | phase 为 working / ready / blocked，summary 为进度说明，可附 checks、next_step、actor。记录本轮磁盘和目标；ready 自动保存 kind=round 的内容历史、parent、task、checks、changes，返回 progress.reference。相同目标、文件、说明和验证的重复 ready 复用记录，不执行交接。 |
| decision | text、actor；保存已确定的理由或备注 |
| issue | text 创建问题；或 issue_id＋resolution 保存处理决定 |
| propose | path、content 完整 UTF-8 文本、reason、actor 默认 ai、可选 base 历史引用，或同时传 based_on_current=true 与 source_hash（新文件为 null）；当前内容指纹须匹配，只生成提案 |
| resolve | proposal_id、choice=keep/apply/merge、note；merge 需要 content；保护内容还需 allow_protected=true |
| restore | path、ref、reason；从已保存文本建立待审核恢复提案，不立即覆盖 |
| verify | allow_exec=true；执行配置中的参数数组，保存实际结果和内容身份 |
| deliver | note、status=done/blocked、todos 文本列表、completed_criteria 索引列表、manual_verification、acknowledge |

例如，读取状态得到 token 后，创建任务请求为：

```json
{
  "expected": "实际读取到的token",
  "title": "共同修改报告",
  "goal": "保留人的补充并调整图表说明",
  "criteria": ["保留已确认的人工说明", "图表和数据对应"],
  "actor": "human"
}
```

验证与结束：存在已审核自动验证命令时，done 必须绑定当前文件和配置的成功验证；没有命令则需要真实人工核验说明。全部完成标准必须逐项确认，未解决事项/提案、未确认变化及规则错误不能完成。blocked 必须说明下一步，不伪装通过。

## 边界

锁保护的是工具元数据操作，不能约束外部编辑器；采用轮流修改，工具在复制/确认前后重新核对文件。历史不替代整机备份；删除历史、损坏磁盘和大文件恢复需要额外备份。

规则检查不理解全部业务语义，actor 也不提供身份认证。程序验证通过表示配置命令返回成功，是否覆盖完成标准由使用者核对。浏览器演示和单元测试属于开发检查，不能转述为真人效率研究。

逐轮比较可以用 `diff --path 文件 --ref 前一节点ID --to 本轮节点ID`，省略 `--to` 时仍比较当前磁盘文件。HTTP 对应 `/api/file?path=文件&ref=前一节点&to=本轮节点`。`checkpoint` 与 `progress ready` 不改变 accepted；历史按状态事件中的提交凭据发布，写入冲突或中断产生的未提交节点不在历史列表展示。

## 工作台语言同步

接续时以用户当前交流语言调用 `context --root <项目目录> --language zh` 或 `--language en`。省略参数时只读，不覆盖之前的语言。成功读取上下文后才更新项目的 `.clearproject/language.json`。该偏好不改变协作令牌、检查基准或历史。经过工作台鉴权的 `GET /api/language` 返回 language 和项目路径指纹 project。手动界面选择保存在本机浏览器，优先于项目语言及浏览器默认值。
