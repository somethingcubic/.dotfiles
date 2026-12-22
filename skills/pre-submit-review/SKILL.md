---
name: pre-submit-review
description: PR push 之前的红队自审 checklist。当你即将 git push、即将提 PR、即将把改动交给 Codex / reviewer 之前必须先跑一遍。把会被 reviewer 抓的问题在自己手上抓掉，省一轮 review。Triggers：用户说"准备提 PR"、"push 一下"、"交给 codex review"、"提交前自查"、"red team 一下"，或检测到 git push / gh pr create 即将执行。
---

# pre-submit-review

**目的**：你的 PR 平均被 Codex 拒 2-3 轮才 LGTM。原因不是 Codex 严苛，是你第一次提交没自审。本 skill 强制把"反派思维"前置。

## 触发时机（自动）

- 即将 `git push origin <branch>`（除非 push 到个人 sandbox 分支）
- 即将 `gh pr create` / `gh pr ready`
- 即将给 Codex / 用户做交付
- 准备 mark "implementation complete" / 发 shutdown signal

跑完所有检查项都过了再 push。任何一项失败必须先修。

## Checklist（必须逐项过）

### 1. 改动正确性

- [ ] **跑 verify skill** —— `go build` / `go test` / `go vet` 按改动量分级全过
- [ ] **复现测试存在** —— bug fix 必须有"如果不 fix 就 fail"的回归测试
- [ ] **edge case 覆盖** —— nil / 空数组 / 超时 / 并发竞态 / 错误传播路径都想过；涉及外部 I/O、鉴权或身份匹配的新增/修改逻辑，回归测试必须至少注入一组故障与零值（外部 5xx、200 缺关键字段、DB 可空列为 `NULL`），不能只测正常路径和非空错值
- [ ] **没有 TODO / FIXME / placeholder** —— 见 AGENTS.md "禁止 placeholder"

### 2. Commit 卫生（见 commit-style.md）

- [ ] **原子提交** —— 每个 commit 一个 concern，不允许 "fix bug A + refactor B + add test C" 混合
- [ ] **分支起点正确** —— 不是从 stale main / WIP 分支起的
- [ ] **commit message 讲清"为什么"** —— 不是 "fix bug"，而是 "scheduler 漏判 published 状态导致超时不触发"

### 3. 红队思维（核心 —— 想象自己是要把 PR 拒掉的 reviewer）

逐条问，逐条答（写到 chat 给用户看）：

- **最弱假设是什么？** 我这个 fix 假设了 X 永远成立，X 真的成立吗？grep 过所有 callers 了吗？
- **什么 edge case 会破？** 输入是空 / 巨大 / 并发 / 网络断 / DB 满，哪个会让这个 fix 失效？
- **如果我是 attacker：怎么用这个改动制造数据不一致 / 资源泄漏 / SQL 注入？**
- **如果我是 ops：deploy 这个 commit 后 1 小时内最可能爆的 metric 是什么？**
- **如果我是产品：这个改动对用户感知有什么副作用？我说过吗？**
- **每一条"X 不受影响 / X 不会变"的否定式断言，grep 过所有写侧了吗？** 只 grep 读侧证明不了"不变"——证伪"某数据不变"要列出全部写入路径。教训 2026-09-16：声称"引用只进 wire body、OSS 正文不变"，只查了谁读 OSS，漏了 finalizer 用 ledger body 回写 OSS，对抗 review 判 BLOCKER。
- **新增或修改的冲突、降级、错误分支（含修 review 引入的分支），穷举目标状态的全部枚举值并核对外部 I/O 前的快照顺序了吗？** 不得用「重读非空就返回成功」这类泛化兜底掩盖 `revoked`、`disabled` 或过期等终态/异常态。
- **调用链闭合检查（防「只改一半」）：**
  1. **对称分支**：同一函数/状态机里成功与失败、创建/重绑/撤销等对称出口是否同步改？
  2. **副作用前后序**：被改函数若会改写入参指针或共享状态，调用方是否在调用前缓存了会失效的旧字段？
  3. **新 error / 新返回值的二阶后果**：进入错误分类器、重试、熔断器、前端后是否落入 `unknown` 或误判永久/临时？
  4. **复用已有查询/helper 的隐含条件**：打开读实现和 SQL `WHERE`，核对 `status` 等隐含过滤是否与目标状态全枚举冲突？
- **上游输入边界检查：** 凡在身份、归属、权限或状态匹配中消费上游旧函数返回值或 DB 可空列，必须点进上游读实现（不得只看函数签名）；比对坚持「零值永不相等」（两端先判非空）；消费外部 HTTP 响应必校 `StatusCode` 与关键字段非空。
- **过程纪律：有没有偏离主线扩 scope？有没有加没被要求的防卫机制/抽象？推导性结论都按 truth-directive 标了 [推断]/[未验证] 吗？**

写出至少 1 个"我自己都不太放心的点"。**不允许全部回答"没问题"**——如果你真的找不到弱点，再读一遍 diff，肯定漏了。

### 4. 文档锚点验证（见 truth-directive.md）

如果 PR 描述 / commit message / 关联 spec 含 `file:line` 锚点：

```bash
# 提取所有 *.go 引用 + 函数名 + env 名，grep 验证存在
grep -oE '[a-zA-Z_/.-]+\.go(:[0-9]+)?' <doc> | sort -u | while read f; do
  [[ -f "${f%:*}" ]] || echo "MISSING: $f"
done
```

任何 MISSING → 修文档或删锚点。**死锚点禁止流到 review**。教训：2026-04-28 凭印象写锚点被下游当 fixture → `~/.claude/postmortems/2026-04-28-runbook-fabricated-anchors.md`。

### 5. 跨服务影响（重型改动专属）

- [ ] **DB schema 变 / proto / API 契约变** → 列出所有 consumer，每个都确认兼容或需要协同改
- [ ] **env / config 变** → 跑 `bash scripts/lint/check-env-consistency.sh`
- [ ] **依赖版本 / Go module 变** → 跑 `go mod tidy && git diff go.sum` 检查无脏改动
- [ ] **canary / preview 部署可验证** —— 不能 merge 完直接 prod 才发现破

### 5.5 DB / SQL 专项必检（改 migration 或新增 SQL 时）

- [ ] **事务与锁序**：无同事务 `INSERT IGNORE` / 普通读再 `FOR UPDATE` 升锁死锁，多行写锁序一致；并发写已跑本地临时 MySQL 8 并发测。
- [ ] **索引与 `EXPLAIN`**：新增或改动 SQL 已在真实 MySQL 8 对照表索引跑过 `EXPLAIN`，高频列表无回表 / `filesort`，无多余无读者二级索引。
- [ ] **高频表写放大**：高频事件/状态表的写入频率与索引数量匹配预期负载。
- [ ] **最小字段与隐私边界**：无无人读取的多余字段，公开路由已核对隐私承诺（不落 IP / 原始 UA 等）与 token 作用域隔离。

### 6. Mermaid / JSON / YAML 渲染验证

如果 PR 描述含 Mermaid / JSON / YAML：

```bash
# JSON 验证
cat <doc> | sed -n '/```json/,/```/p' | sed '1d;$d' | jq . > /dev/null
# Mermaid 用在线 mermaid live 或 mmdc CLI 渲染验证
```

### 7. 运行 `presubmit-verify` 生成完成 marker（hook 强制校验）

全部检查项通过后，在仓库内执行：

```bash
~/.dotfiles/bin/presubmit-verify --redteam "<写明最弱假设、边界或仍不放心的点，≥10 字符>"
```

`presubmit-verify` 会按反向依赖图跑改动包与受影响的反向依赖验证，全部通过后写入结构化 `<git-dir>/presubmit-ok`（含 `sha=`、`tool=presubmit-verify`、`redteam=`）。`cmd-guards.sh` 会：
- 在 Guard 3a 拦截手动写入 `presubmit-ok`（如 `>`、`tee`、`cp`、`python3`）；
- 在 Guard 3b 的 `git push` / `gh pr create` 时校验 `sha == 当前 HEAD`、`tool=presubmit-verify` 且 `redteam=` 非空。

改代码后 HEAD 变化 marker 自动失效，须重跑 `presubmit-verify`（修 review 改动共享函数行为或新增控制流分支同样不豁免）。紧急绕过（仅限用户明确授权）：命令前缀 `PRESUBMIT_SKIP=1`。

## 输出格式

跑完一轮，给用户：

```
## Pre-Submit Review

✓ verify 全过
✓ commits 原子（5 个 commits，每个独立）
✓ 文档锚点全部验证存在

### 红队找到的弱点（必看）
1. <自己抓出来的弱点 1> —— <已修 / 已加测试 / 决定接受 + 理由>
2. <弱点 2> ——
3. <弱点 3> ——

### 仍然不确定
- <事项> —— 建议 Codex review 时重点看这一点
```

## 本 skill 通过 ≠ 免对抗 review

自审只能找到你已经想到的边界，找不到你实现时的错误前提本身——错误前提只有不带实现上下文的 reviewer 才能看见。中型以上改动（单文件 >150 行 / 多文件 / 触及数据落库、并发、安全）在 push 后必须再跑一轮独立对抗 review（fable / Codex，不给实现上下文，只给 diff + spec），不能因为 checklist 打满勾就当"已审过"。**涉及鉴权、并发、数据迁移或跨表写入的 PR，合并前终审固定走异构模型（当前为 Codex App，基于全分支 diff `origin/main..HEAD` 并显式要求故障/零值注入）；仅当异构工具不可用或超时时才降级同模型，并在汇报中标明「未过异构审查」。** **修 review 后的二次独立审查必须基于全分支 diff（`origin/main..HEAD`）核查上述 4 项调用链交互，禁止只看最后一笔修复 commit 的改动行。** 教训 2026-09-16：pre-submit 全绿后没跑对抗 review，用户问了才跑，一上来就是 BLOCKER。

## 反模式

- 不允许 checklist 全打勾但红队部分写"没找到弱点"。Cross-review 不出意外又会拒一次。
- 不允许跳过验证 skill 直接 push，理由"小改动不用测"。小改动也跑轻型 verify，几秒钟的事。
- 不允许把 checklist 当作"输出长报告"。给用户看的应该 ≤ 15 行（response-style.md）。
- 不允许在不熟悉的领域里"假装红队找过了"。不懂的领域明说"红队覆盖不足，需要 reviewer 重点看 X"。
