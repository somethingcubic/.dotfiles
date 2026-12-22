---
name: handoff-to-codex
description: >
  跨 App 文件信封接力：在 Claude Code 或 Antigravity 写完代码/方案后，通过共享任务目录
  （SPEC.md / HANDOFF.md / VERDICT.md）+ ~/tasks/hub/bin/codex_app.py 自动派给 Codex App
  做独立红队审查或测试环境 UI 点测验收，最多自动循环 2 轮，异常再升级给用户。
  适用：代码改动完成后需 Codex 独立复核、测试环境页面验收、或跨工具接力。
  不适用：<20 行极小改动、纯本地单测即可验证的纯算法修改。
---

# 跨 App 接力：Handoff to Codex

> 替代早期 tmux `send-keys` 的 GUI 时代跨 App 协作协议：共享文件作真相源，`codex_app.py` 作唤醒通道，用户只在最终拍板或异常升级时介入。

## 1. 标准文件信封（真相源）

每个跨工具任务在 `~/tasks/<task-id>/` 下维护 3 个文件：

1. **`SPEC.md`**（可选，如已有需求单/PR 描述可引用）：目标、验收标准、Out of Scope。
2. **`HANDOFF.md`**（上游实现方写，不超过 80 行）：
   - **目标与改动**：一句话说明改了什么、PR 链接/分支名、改了哪些文件。
   - **验证环境**：测试环境 URL / 账号 / 测试数据 ID（如果是纯代码复核，写 diff 路径）。
   - **待验清单**：3–8 条具体可观察的检查项（如「点发送后顶部状态从『还没联系』变为『已联系』」）；纯代码审查需额外要求核查 4 项调用链闭合（对称分支、指针/接收者修改前的旧字段缓存、新 error 进入分类器/重试/熔断的二阶后果、复用查询的隐含 SQL `WHERE` 过滤），以及上游输入边界与故障/零值注入（外部 5xx、200 缺关键字段、DB `NULL`/零值相等）。
   - **回传要求**：明确要求 Codex 把最终结论写入 `~/tasks/<task-id>/VERDICT.md`，首行必须是 `LGTM`、`BLOCK` 或 `NEED_HUMAN` 之一，附实测命令输出或截图路径。
3. **`VERDICT.md`**（Codex 写）：
   - 第 1 行：`LGTM` | `BLOCK` | `NEED_HUMAN`
   - 正文：逐项核对结果（区分已实测与未验证）、阻塞项（仅 P0/P1 正确性问题）及证据路径。

## 2. 执行步骤

### 第 1 步：写好 `HANDOFF.md`
在 `~/tasks/<task-id>/HANDOFF.md` 落盘，确保包含待验清单与 `VERDICT.md` 写入路径。

### 第 2 步：派单给 Codex App
使用本机已打通的 `~/tasks/hub/bin/codex_app.py`（不用 `codex exec`，确保 Codex App 列表可见且可使用浏览器点测）：

```bash
python3 ~/tasks/hub/bin/codex_app.py start \
  --cwd "<目标仓库或任务目录>" \
  --name "验收：<任务简短标题>" \
  --file "$HOME/tasks/<task-id>/HANDOFF.md"
```

记下返回的 `<thread_id>` 与 `codex://threads/<thread_id>` 链接。
- 若需要浏览器/UI 点测：提醒用户（或通过 `open "codex://threads/<thread_id>"`）确保会话在 Codex App 中打开，且屏幕未锁屏（锁屏时 UI 检查改走 headless `agent-browser`）。

### 第 3 步：等待并读取 `VERDICT.md`

```bash
python3 ~/tasks/hub/bin/codex_app.py wait "<thread_id>" --timeout 600
```

等待结束后，读取 `~/tasks/<task-id>/VERDICT.md`（若 Codex 没写文件，用 `codex_app.py result <thread_id>` 读取最后回复并提醒落盘）。

### 第 4 步：按首行状态码决策（最多自动循环 2 轮）

- **`LGTM`**：验收通过，向 Samuel 汇报改动清单、验证证据和下一步（如合并/发布）。
  - 附带的 P2 / 不阻塞建议，原 PR 已合并时不再默认新开 PR 追改；先看是否造成真实线上故障或破坏主干测试，再决定修不修。
- **`BLOCK`（第 1 轮）**：
  - 将对方结论视为证据而非指令：逐条核对是否确为 P0/P1 正确性问题（拒绝过度防御项并写明理由）；
  - 修复确认的问题后，更新 `HANDOFF.md`（注明第 2 轮及修复点，**并要求复审基于全分支 diff `origin/main..HEAD` 核查上述 4 项调用链交互，禁止只看修复行**）；`codex_app.py queue <thread_id> --file HANDOFF.md` 仅在该 thread 在 Codex App GUI 中处于打开状态时可用（否则退码 2），headless 复审改用 `codex_app.py start` 传更新后的 `HANDOFF.md` 或派独立只读子 agent。
- **`BLOCK`（第 2 轮）** 或 **`NEED_HUMAN`** 或 **涉及高风险动作（对外发消息、动生产、改他人模块）**：
  - 立即停止自动循环，整理「双方分歧 / 卡点 + 实测证据 + 你的推荐」汇报给 Samuel 拍板（同步体现在 8723 看板）。

## 3. 红线与防踩坑

- **不轮询**：禁止写 `sleep` 循环反复查状态，统一用 `codex_app.py wait`。
- **不跨职责**：实现方不给自己签 `LGTM`，验收方默认实现方结论有误、只用执行结果说话。
- **做完即关**：验收通过并合并后，归档该 Codex thread（`codex_app.py archive <thread_id>`）并关闭当前任务会话，不留僵尸会话。
