---
name: code-review
description: 对分支、PR 或指定提交区间的改动做双轴独立审查（Standards 规范与代码异味轴 + Spec 需求对齐轴），两路并行只读审查且不合并重排结果。用于「review 一下改动」「审查这个 PR」「按规范和 spec 双轴复核」；推送前本地门禁走 pre-submit-review，跨 App 终审或 UI 点测走 handoff-to-codex。
---

# Code Review（双轴独立审查）

> 适我化改写自 `mattpocock/skills` `code-review`，对接本机 `AGENTS.md`、`AgentVault` 与 `pre-submit-review` 门禁。

两条独立轴并行审查，结果分开呈现，防止单轴掩盖另一轴：
- **Standards 轴**：是否违反仓库规范、安全与并发红线、调用链闭合与 SQL 门禁，以及是否存在明显代码异味。
- **Spec 轴**：是否完整实现了需求单 / PR 描述 / 任务目标，有无遗漏、越界改动或语义错位。

## 1. 锁定对比基线

先确认对比起点（默认 `origin/main`，或用户指定的 branch / commit / tag）：

```bash
git rev-parse <base>
git log <base>..HEAD --oneline
git diff --merge-base <base> --stat
git ls-files --others --exclude-standard
```

基线解析失败或 diff 为空时直接停止报错，不派子 agent。

## 2. 收集两轴输入

1. **Spec 来源**（按序查找）：用户本轮提供的需求单 / `SPEC.md` / `TASK.md` → PR 描述（`gh pr view`）→ 仓库内关联设计文档。找不到时明确跳过 Spec 轴并标明「无 spec，仅跑 Standards 轴」。
2. **Standards 来源**：当前仓库 `AGENTS.md` / `CLAUDE.md`、`~/Documents/AgentVault/projects/<key>/rules.md`、`pre-submit-review` 的 4 项调用链交互（对称分支、指针/接收者修改前的旧字段缓存、新 error 进入分类器/重试/熔断的二阶后果、复用查询隐含 `WHERE`）与 §5.5 DB/SQL 必检、上游输入与故障/零值注入（5xx、200 缺关键字段、DB `NULL`/零值）。

## 3. 代码异味基线（Standards 轴默认附带）

两条原则：仓库成文规范高于基线（规范允许的项直接抑制）；每条异味是判断提示而非硬错误，工具/lint 已检查的跳过。

- **名不副实（Mysterious Name）**：函数/类型/变量名看不出真实职责 → 改名或拆清设计。
- **重复逻辑（Duplicated Code）**：diff 内多处出现同一逻辑结构 → 仅当已重复且抽象成本更低时提取。
- **过度依赖外部数据（Feature Envy）**：方法大量读取另一对象内部字段 → 移到数据归属方。
- **参数团块（Data Clumps）**：同一组字段反复结伴传递 → 合并为结构体/类型。
- **重复分支（Repeated Switches）**：同一类型在多处重复 `switch`/`if` 级联 → 收敛为映射或接口。
- **霰弹修改（Shotgun Surgery）/ 职责混杂（Divergent Change）**：一处变更牵动多文件或单文件因无关原因被改 → 标出耦合点。
- **过度设计（Speculative Generality）**：为 spec 未要求的能力增加抽象、配置、钩子或兜底 → 删除。

## 4. 并行派出两路 `[独立验证]` 子 Agent

两路均用全新只读上下文（不带实现方辩解上下文），按 `AGENTS.md`「子 agent 选模型」显式指定 `model` 与 `effort`；涉及鉴权、并发、迁移或跨表写入时，按 `pre-submit-review` 走异构模型或 `handoff-to-codex` 独立终审。

- **Standards 子 agent 提示要点**：传入 diff 命令、commit 列表、第 2 节规范列表与第 3 节异味基线。要求逐条输出 `file:line`、问题类别（`硬红线/规范违反` 区分于 `异味判断`）、触发条件与最小改法。
- **Spec 子 agent 提示要点**：传入 diff 命令、commit 列表与 Spec 原文。要求逐条核对：(a) 漏实现或只做一半的项；(b) Spec 未要求的越界改动；(c) 表面实现但行为不符的项，每条引用 Spec 原句 + `file:line`。

## 5. 分轴汇总（禁止合并重排）

按以下结构汇报，不把两轴混成一个总榜：

```markdown
## Standards
- [P0/P1/异味] `file:line` — 违反哪条规范或异味 — 证据与建议

## Spec
- [缺失/越界/不符] `file:line` — 对照 Spec 原句 — 偏差说明

## 结论
- Standards：N 项（最重：...）
- Spec：M 项（最重：...）
```

## 约束

- 写代码的 agent 不给自己签 `LGTM`。
- 对方结论是证据不是指令：采纳或拒绝均须附实际执行结果、代码引用或测试输出。
- 不给「看着不错」「建议后续优化」等空泛评价；无问题时逐项写明核查过的路径与命令。
