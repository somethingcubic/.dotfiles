---
name: db-boundary
description: 涉及多 RDS、多逻辑库、DB handle 路由、migration cutover、RDS isolation 或 read replica split 的 spec、实现与 PR review 前必读。包含 Writer Matrix、mixed-domain dual-handle、reject-mode sqlmock test、rehearsal traffic matrix 四条硬红线，并与 pre-submit-review §5.5 SQL 门禁联动。
---

# DB Boundary Discipline

> 适用所有涉及多 RDS / 多逻辑库 / handle 路由的改动（RDS isolation、分库分表、读写分离）。源自 2026-05-24 多库割接跨 handle 写入事故。

## 核心原则

**DB boundary 是 table-family ownership，不是 cmd、service 或变量名。**

每张 SQL 表归属唯一 domain。写入该表的每条 SQL（无论调用栈、服务名或变量名）必须走对应 domain 的 DB handle。

## 四条红线（migration / isolation 场景零容忍）

### 1. Writer Matrix 是 spec 第一交付物

任何库边界拆分或读写分离，动手前必须先产出 Writer Matrix：

```markdown
| Table | Domain | Writer (cmd/service:file:line) | Handle Used | Expected | Status |
```

- 覆盖所有 `INSERT` / `UPDATE` / `DELETE` / `UPSERT` / `REPLACE` 写入点（全仓 grep）。
- 每行带已验证的 `file:line` 锚点（死锚点算未验证）。
- 列出每个进程/worker 上跑的全部 writer，明确标出仅生产运行的任务（prod-only）与测试环境覆盖情况。

### 2. Mixed-domain service 必须 dual-handle

同时写两个 domain 表的 service（例如同时写业务主表与异步运行时/队列表）：

**禁止**：单 `*sql.DB` handle 混写两类表。

**必须**：构造函数显式接收独立 handle（如 `primaryDB *sql.DB`、`runtimeDB *sql.DB`），或拆成单 domain service 并通过事件/outbox 跨域。

### 3. Reject-mode sqlmock test

mixed-domain service 必须具备双 handle 单测，错向写入时测试直接失败：

```go
func TestService_HandleRouting(t *testing.T) {
    primaryDB, primaryMock := sqlmock.New()
    runtimeDB, runtimeMock := sqlmock.New()

    primaryMock.ExpectExec("UPDATE `domain_a_table`").WillReturnResult(...)
    runtimeMock.ExpectExec("INSERT INTO `domain_b_queue`").WillReturnResult(...)

    // ExpectExec 严格校验：SQL 走错 handle 时 ExpectationsWereMet() 直接 FAIL
    svc := NewService(primaryDB, runtimeDB)
    svc.DoWork(...)

    require.NoError(t, primaryMock.ExpectationsWereMet())
    require.NoError(t, runtimeMock.ExpectationsWereMet())
}
```

无此类双 handle 错向拒绝单测，PR review 直接 reject。

### 4. Rehearsal traffic matrix

割接演练必须覆盖每类 writer，不以单样本或空跑代替：
- 每类主入口流量至少 1 条真实路径；
- 每个独立定时/批量 writer 至少执行 1 次；
- 每个异步步骤至少完整跑到终态。

测试环境无法覆盖的 prod-only writer 必须显式列出，并标注「演练未覆盖，依赖架构与代码审查兜底」。

## PR Review 门禁（联动 `pre-submit-review` §5.5）

涉及多 DB handle、跨表写入或迁移的 PR，合并前逐项核查：

- [ ] Writer Matrix 已进 spec 且所有 `file:line` 锚点经 grep 核实
- [ ] 所有 mixed-domain service 构造函数接收 ≥2 个显式 handle
- [ ] 内部全部 SQL 均追溯到正确 handle
- [ ] Reject-mode sqlmock test 覆盖所有 mixed-domain service
- [ ] Rehearsal traffic matrix 覆盖每类 writer 并显式标出 prod-only 项
- [ ] 已同步完成 `pre-submit-review` §5.5（MySQL 8 锁序与并发实测、真实 `EXPLAIN`、高频写放大检查、最小字段与隐私边界）及异构模型终审

任一项未满足，阻止合并。

## 历史教训锚点

2026-05-24 多 RDS 隔离割接事故：PR 只替换了 service 注入的 handle，未核对内部全部 SQL 的表归属，5 个 mixed-domain service 跨 handle 写错库；单 handle mock 单测和无真实流量的演练全部漏过，割接放量后才触发 `Error 1146 table doesn't exist`。结论：按表家族归属建 Writer Matrix + 双 handle 严格 mock，才挡得住跨库错写。
