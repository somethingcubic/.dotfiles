# Skill / Command 路由

> 只写 AGENTS.md「Skill 路由」一节以外的细分路由。红线和硬性触发（think-unstuck、verify、pre-submit-review、pipeline-debug-protocol）以 AGENTS.md 为准。

- 实现前技术选型、方案可行性 → `/think-research`；我给的开放调研目标（一个想法、一个问题）先走 `research-flow`，其中技术选型类的查法再用 `/think-research`；连续失败 2 次、卡住、跑偏 → `/think-unstuck`
- 想法模糊或只说得出「不要什么」，想先理清正向「要什么」（需求、文案/提示词风格、规则通用） → `define-want`（给具象正向样板拍板，只出正向定义块即停；意图已清直出派单走 `polish-prompt`，拔高目标走 `raise-target`）
- 新需求或大改动的顺序：主会话实现 → `/simplify` → `verify` → `pre-submit-review` → push；需要 Codex 独立复核或测试环境 UI 点测时走 `handoff-to-codex`（写 `HANDOFF.md` → `codex_app.py` → 读 `VERDICT.md`）
- 合并/部署他人或 AI（如 Otto）提交的 PR 前检查 → `pr-deploy-gate`（按 5 条正向标准分流审查，实际执行部署走仓库 `deploy` skill）
- 踩坑复盘、沉淀全局记忆 → `/postmortem`

## 跨 agent 兼容

- 子任务派发用通用描述，不绑定特定 subagent 名；工具用通用名（Read、Grep、Glob、WebSearch、Edit）
- 路径默认相对仓库根；不支持并行的平台把并行子任务降级为顺序执行
