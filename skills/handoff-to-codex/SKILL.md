---
name: handoff-to-codex
description: >
  跨 App 文件信封接力：代码或方案完成后，通过 ~/tasks/<task-id>/（SPEC.md / HANDOFF.md / VERDICT.md）
  与 ~/tasks/hub/bin/codex_app.py 派给桌面端 Codex App（未锁屏默认拉起有头窗口执行，锁屏才降级无头）
  做独立红队审查或 UI 点测验收，最多自动循环 2 轮。推送前本地门禁走 pre-submit-review；
  <20 行极小改动或纯本地单测即可验证的算法修改不用。
---

# 跨 App 接力：Handoff to Codex

共享文件作真相源，`codex_app.py` 作会话通道；未锁屏一律拉起桌面端有头窗口执行（用户实时可见过程、可中途干预、可用桌面端可见浏览器且不受 `start` 600 秒硬上限截断），仅在机器锁屏时降级无头。

## 1. 标准文件信封（真相源）

每个跨工具任务在 `~/tasks/<task-id>/` 下维护 3 个文件：

1. **`SPEC.md`**（可选，已有需求单或 PR 描述时可引用路径）：目标、验收标准、Out of Scope。
2. **`HANDOFF.md`**（上游实现方写，不超过 80 行）：
   - **目标与改动**：一句话说明改了什么、PR 链接与分支名（含 base 分支）、改了哪些文件。
   - **验证环境**：测试环境 URL / 账号 / 测试数据 ID（纯代码复核写工作树与全分支 diff 路径 `origin/<base>..HEAD`）。
   - **待验清单**：3–8 条具体可观察的检查项；代码审查须要求核查 4 项调用链闭合（对称分支、指针/接收者修改前的旧字段缓存、新 error 进入分类器/重试/熔断的二阶后果、复用查询的隐含 SQL `WHERE` 过滤）及上游输入边界与故障/零值注入（外部 5xx、200 缺关键字段、DB `NULL`/零值相等）。
   - **回传要求**：要求 Codex 把最终结论写入 `~/tasks/<task-id>/VERDICT.md`，第 1 行必须是 `LGTM`、`BLOCK` 或 `NEED_HUMAN` 之一，附实测命令输出或截图路径。
3. **`VERDICT.md`**（Codex 写）：
   - 第 1 行：`LGTM` | `BLOCK` | `NEED_HUMAN`。
   - 正文：逐项核对结果（区分实际执行与静态核查）、阻塞项（仅正常主流程可达的 P0/P1 正确性问题）及证据路径。

## 2. 执行步骤

### 第 1 步：落盘 `HANDOFF.md`
写入 `~/tasks/<task-id>/HANDOFF.md`，核对总行数 ≤ 80 行且包含待验清单与 `VERDICT.md` 绝对路径。

### 第 2 步：查锁屏并派单给 Codex App（未锁屏默认有头窗口）

先查本机是否锁屏：

```bash
ioreg -n Root -d1 -a | python3 -c 'import plistlib,sys;print(any(u.get("CGSSessionScreenIsLocked") for u in plistlib.loads(sys.stdin.buffer.read()).get("IOConsoleUsers",[])))'
```

#### 分支 A：输出 `False`（未锁屏，默认有头两步法）

1. **建空壳会话并等后台释放锁**（不把整份 `HANDOFF.md` 传给 `start`，否则整轮落入后台 `daemon` 无头跑且受 600 秒建连上限截断）：

   ```bash
   printf '%s\n' '先只回一句「等窗口接管」，不要执行任何检查；收到下一条消息再开始。' > "$HOME/tasks/<task-id>/OPEN_STUB.txt"
   python3 ~/tasks/hub/bin/codex_app.py start \
     --cwd "<目标仓库或任务目录>" \
     --name "验收：<任务简短标题>" \
     --file "$HOME/tasks/<task-id>/OPEN_STUB.txt"
   ```

   **完成判据**：返回 JSON 中 `"ok": true` 且 `"lock_released": true`，记录 `<thread_id>` 与 `codex://threads/<thread_id>`。

2. **拉起桌面端有头窗口接管锁，再 `queue` 正式任务**：

   ```bash
   open "codex://threads/<thread_id>"
   python3 -c 'import time,sys; sys.path.insert(0,"/Users/qiansenmiao/tasks/hub/bin"); import codex_app
   for _ in range(10):
       if codex_app.owner(sys.argv[1]) == "app": break
       time.sleep(1.5)' "<thread_id>"
   python3 ~/tasks/hub/bin/codex_app.py queue "<thread_id>" --file "$HOME/tasks/<task-id>/HANDOFF.md"
   ```

   **完成判据**：`queue` 退出码 `0`（`"ok": true`，表示桌面 App 已持有 `<thread_id>.lock` 并在窗口内开始执行）。若 `queue` 仍退码 `2`（桌面窗口未接管锁），提醒用户在 Codex App 点开该会话、确认底部无 `open in another app` 提示后再执行 `queue`，不静默退回无头。

#### 分支 B：输出 `True`（已锁屏，降级无头）

桌面窗口在锁屏下无法接管锁或操作可见浏览器，直接传 `HANDOFF.md` 并放宽超时；涉及页面检查时按 `hub` 规范在 `HANDOFF.md` 指定 `agent-browser` + Playwright `chrome-headless-shell`，并在汇报里注明「因锁屏走无头模式」：

```bash
python3 ~/tasks/hub/bin/codex_app.py start \
  --cwd "<目标仓库或任务目录>" \
  --name "验收：<任务简短标题>" \
  --timeout 900 \
  --file "$HOME/tasks/<task-id>/HANDOFF.md"
```

### 第 3 步：等待并读取 `VERDICT.md`

- **有头模式**：在 `queue` 返回 `0` **之后**立即启动后台等待（先于 `queue` 启动会把握手轮回复误判为完成）：

  ```bash
  python3 ~/tasks/hub/bin/codex_app.py wait "<thread_id>" --timeout 1800
  ```

- **无头模式**：`start` 本身等第一轮结束才返回，无需再跑 `wait`。

跑完后读取 `~/tasks/<task-id>/VERDICT.md`；若文件未生成，运行 `python3 ~/tasks/hub/bin/codex_app.py result "<thread_id>"` 读取最后一条回复。

### 第 4 步：按首行状态码决策（最多自动循环 2 轮）

- **`LGTM`**：验收通过，向用户汇报改动清单、验证证据和下一步。已合并 PR 的附带 P2 建议不默认新开 PR 追改，先核对是否影响线上真实路径。
- **`BLOCK`（第 1 轮）**：
  - 将对方结论作为证据逐条核实（拒绝过度防御项并写明理由）；
  - 修复确认的 P0/P1 问题后，更新 `HANDOFF.md`（写明第 2 轮修复点，**并要求基于全分支 diff `origin/<base>..HEAD` 复核 4 项调用链闭合，不单看修复行**）；
  - 有头窗口仍持有会话锁时，直接 `codex_app.py queue "<thread_id>" --file "$HOME/tasks/<task-id>/HANDOFF.md"` + `codex_app.py wait "<thread_id>" --timeout 1800` 在原会话续审；若窗口已关闭或处于锁屏，按第 2 步重新打开接管或走锁屏分支。
- **`BLOCK`（第 2 轮）**、**`NEED_HUMAN`** 或 **高风险动作（对外发消息、动生产、改他人模块）**：
  - 停止自动循环，汇总「分歧点 + 实测证据 + 推荐方案」交用户拍板。

## 3. 红线与收尾

- **禁 `sleep` 循环轮询**：等待结果统一用 `codex_app.py wait`（Antigravity 侧配合后台命令完成通知或 `schedule`，不写 shell 轮询）。
- **实现与验收分离**：实现方不自签 `LGTM`，验收方只用执行结果与截图说话。
- **做完即关**：验收通过并合并后，执行 `python3 ~/tasks/hub/bin/codex_app.py archive "<thread_id>"` 归档会话。
