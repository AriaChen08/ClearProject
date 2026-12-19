# analysis · 项目导航

> 从 project.json 生成；修改配置后执行 map 刷新。

| 入口 | 职责 | 用途 | 生成依据 |
|---|---|---|---|
| [analyze.py](<../analyze.py>) | work | 分析复现入口 |  |
| [data](<../data>) | source | 原始分析数据 |  |
| [results](<../results>) | output | 分析生成结果 | data, analyze.py |

## 使用流程

阅读规则并确认地图。协作流程用 review 确认起点，旧静态流程用 snapshot。执行后更新项目导航、运行 check 及已审核的验证，再按需交付。

旧 snapshot 只记录哈希。需要完整历史时使用版本控制或备份。

## 验证命令（执行前审核）

- `['python3', 'analyze.py']`
