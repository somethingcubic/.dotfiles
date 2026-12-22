---
name: think-map
description: 接手陌生仓库、分析代码库结构、技术栈、约定、构建测试命令或依赖关系时使用；只读产出带文件路径锚点的仓库地图。已知项目的常规上下文先读 Obsidian AgentVault。
argument-hint: <目录路径|留空=项目根目录>
---

# Think Map（陌生仓库快速建图）

定位：建立对陌生仓库的方向感，回答「入口在哪、约定是什么、验证怎么跑、风险集中在哪」，不穷尽读全仓文件。

## 1. 扫描顺序（严格只读）

对 `$ARGUMENTS` 指定目录（留空为项目根目录）：
1. 先读根目录 `AGENTS.md` / `CLAUDE.md`、`README`、主构建配置（`go.mod` / `package.json` / `Makefile` / `pyproject.toml`）。
2. 扫描顶层目录与入口文件（忽略 `.git`、`node_modules`、`vendor`、`dist`）。
3. 识别核心模块边界、外部依赖（DB / MQ / RPC / 第三方 API）与测试/构建命令。
4. 大型多模块仓库按 `[并行只读]` 派轻档子 agent 分模块扫描后汇总。

当入口、约定、验证命令和风险区已明确时立即停止搜索；未确认项显式标 `[未验证]`，不编造完整度。

## 2. 输出结构

30 行以内直接输出对话；更长内容写文件作底档，对话只报核心结论：

```markdown
## 技术栈与入口
- 语言/框架/核心依赖；主入口 `path:line`

## 模块与数据流
- 核心目录职责与调用方向（复杂时附 1 张 Mermaid 简图）

## 约定与构建验证
- 命名/分层约束；build / test / lint 精确命令

## 风险与关注点
- 技术债、隐式耦合、高危边界（带具体 `file:line`）
```

## 关联技能

- 建图后进入需求设计与规划 → `requirement-flow`
- 评估模块是否易于安全修改 → `think-quality`
- 梳理多层系统架构说明 → `think-architecture`
- 定位故障与根因 → `debugging-discipline`
