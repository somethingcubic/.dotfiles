---
name: think-quality
description: 准备动复杂改动、怀疑结构拖慢后续修改、或评估模块/架构/diff 可修改性与重构必要性时使用；输出带 file:line 锚点的结构诊断与明确裁决。单次 PR 规范与需求审查走 code-review，推送前门禁走 pre-submit-review。
argument-hint: <文件/目录|diff|分支名|commit-range>
---

# Think Quality（可修改性体检）

回答一个核心问题：**这段代码/模块是否容易被正确修改？**

## 1. 锁定范围

按 `$ARGUMENTS` 确定审查对象（目录/模块、分支/diff）；陌生仓库先走 `think-map`，选型未定先走 `think-research`。

## 2. PIEV 四维与六项检查

用可观察的结构失败模式替代个人风格偏好：

| 维度 | 核心检查点 | 典型失败模式 |
|---|---|---|
| **Predictable（可预测）** | 同类逻辑写法是否统一、约定是否稳定 | 同一问题出现多套平行实现，后续只能靠猜 |
| **Isolated（可隔离）** | 职责边界清晰、改动局部化（Boundary / Locality） | 小改动触发跨层霰弹修改或隐藏全局副作用 |
| **Explicit（显式化）** | 业务规则、约束、前提是否直接表达 | 关键规则藏在调用顺序、注释或口头习惯里 |
| **Verifiable（可验证）** | 是否有短验证回路、diff 目的单一（Testability / Diff Purity） | 无法写便宜测试，或重构/改行为/格式化混在同一 diff |

### 深模块与依赖替身检查

- **Deletion test**：假设删掉某个封装层，如果复杂度消失，它是多余透传；如果复杂度扩散到多处调用方，它是在有效收口复杂度。
- **依赖测试策略**：纯内存计算直接测；DB/文件优先本地替身；自有远程服务用接口 + 内存适配器；第三方外部服务仅在最外边界 mock。

## 3. 输出格式与硬裁决

每条问题必须带 `file:line`（或具体 diff hunk）与风险说明，不给抽象形容词。

```markdown
## Quality Assessment

### 优势
- `file:line` — ...

### 结构问题（按 P0 / P1 / P2）
- [P0] `file:line` — 违反维度 — 风险 — 最小改法

### PIEV 评级
- Predictable / Isolated / Explicit / Verifiable：High | Med | Low

### 裁决（五选一）
- **可直接实现** / **先拆边界** / **先补测试** / **先拆 diff** / **先重构再改行为**
```

## 约束与关联技能

- 禁止把个人口味包装成结构问题；禁止无 `file:line` 的空泛评价；禁止借体检顺手重构未要求的代码。
- 关联：`think-map`（陌生仓库建图）、`code-review`（PR 双轴审查）、`verify`（分级验证）、`pre-submit-review`（推前自审）。
