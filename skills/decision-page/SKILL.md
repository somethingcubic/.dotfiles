---
name: decision-page
description: 把要用户判断的事做成一张可点选的 HTML 决定页，用户一次选完，复制答复贴回会话。有两件以上要用户判断时使用；只有一件、但差异要看图表、逐项对比或改前改后才看得清时也用。只有一个是非题时在对话里问。讲课、科普、只汇报结论不用。
---

# 决定页

```bash
python3 ~/.dotfiles/skills/decision-page/build.py data.json -o page.html
```

数据不合格时不出页，退出码 1，逐条列出第几件、哪个字段。例子见同目录 `example.json`，每种图块都有。

## 数据格式

带 * 的必填，没列出的字段会报错。文本里能用 `` `代码` `` 和 `**加粗**`，别的标记按原文显示。

| 对象 | 字段 |
|---|---|
| 页面 | `id`*（每张页不同，选择按它存在浏览器里）、`code`*（编号，写在答复第一行）、`title`*、`session`*（来自哪个会话）、`generated_at`、`intro`（一段话或短句列表，写为什么有这张页、上下文，显示在标题下）、`decisions`*、`actions`、`notices` |
| decisions 每件 | `no`*（文字或数字，全页不重复）、`title`*、`group`（分组标题，同组的挨着写）、`deadline`、`what`*、`now`*（一句或短句的列表）、`controls`*、`blocks`、`draft`（消息草稿全文）、`reason`*（建议的理由一句）、`if_skip`（不选会怎样）、`excludes`（选了也不包含什么）、`links` |
| controls 每组 | `name`*、`type`*（`radio` 单选 / `check` 多选）、`category`*、`options`*（2 个起）、`recommend`*（单选写选项 id；多选写 id 列表，没有建议写 `[]`）、`preselect`、`blocks` |
| options 每个 | `id`*、`name`*、`do` 做法、`pros` 好处、`cons` 代价、`outcome` 会发生什么、`facts`（自定维度，`{"工期": "半天"}`） |
| actions 每件 | `no`*、`title`*、`do`*、`where`*、`deadline`、`links` |
| notices 每件 | `no`*、`title`*、`text`*、`links` |
| links 每个 | `text`*、`url`*（http、https、claude:// 出链接，其他只显示文字） |

同一组的选项写同样的维度，页面一行对一行排。选项名自己说得清的（合 / 先放着）不写维度；说不清的写全做法、好处、代价、会发生什么。

图块写在 `blocks` 里，都可以带 `title`。一件有几组 controls 时，`compare`、`bars`、`flow` 写在那一组的 `blocks` 里。

| type | 字段 | 用在 |
|---|---|---|
| `compare` | `rows: [{label, values}]`，values 每个选项一格 | 各选项多个维度不同 |
| `bars` | `rows: [{label, unit, values}]` | 各选项差在数字 |
| `flow` | `flows`，每个选项一条步骤列表 | 各选项差在步骤 |
| `diff` | `before`、`after` | 改文字，按字标出删和增 |
| `html` | `html`，自己写的 SVG 或线框；颜色用 `currentColor`、`var(--rec)`、`var(--hot)`、`var(--bar)`，深色也看得清 | 界面示意、关键数字 |
| `image` | `path`（相对数据文件）、`alt` | 截图 |

## 怎么写一件

- 顺序：要做什么 → 现状 → 选项并排差在哪 → 建议和理由。
- 用户没读过之前的输出：编号旁写短标题，代号、PR 号旁写明是什么，不让代号单独出现。
- 短句，完整句子，不用比喻，不自造词，不写禁用词（见 AGENTS.md「沟通与输出」）。
- 选项差在几个维度就放一个图块，差一句话就不放。要他改动的文字放 `diff`，要他发的消息放 `draft`。
- 没证据的话标 [推断] 或 [未验证]。
- 三块怎么分：要他在几种做法里挑的进 `decisions`；只有他能做的（登录、看代码、付款）进 `actions`；不用他答的进 `notices`。

## category 和预选

一组只能一个 category。合并、发布、开开关写成三组，不写成一个选项。

| 值 | 用在 | 能预选 |
|---|---|---|
| `merge` `release` `switch` | 合并、发布、开关 | 否 |
| `outbound` `prod_data` `money` | 对外发消息、动生产数据、花钱 | 否 |
| `others_module` `rule` | 改别人模块、改规则 | 否 |
| `reversible` | 能撤回，而且在他自己模块里 | 是，`preselect: true`，预选建议项 |

不能预选的写了 `preselect: true` 会报错。不为了预选把别的类写成 `reversible`。

## 出页和上传

1. 生成后自己打开看一遍：桌面和 375 宽各截一张图，看差异能不能一眼看出来、有没有横向溢出。
2. 公事用 `htmldrop` skill：`npx -y htmldrop-cli "page.html"`。私事用 `private-htmldrop` skill 的 `create`，文件写绝对路径。
3. 每一轮新上传，不更新旧页；新的一页换新的 `id`。
4. 页面里不放口令、完整邮箱和带 `?p=` 的链接（build.py 会拦）。上传得到的链接带口令，只发在本会话。
5. 发链接时写：编号、标题、要选几件、要动手几件、最早的期限。

## 收到答复

答复第一行是「[编号 标题] 决定页答复」，之后每件一行，例：`决7 告警上不上｜合进 main=合；发布=没选；附言：先测`。

- 按编号对上每件，编号或标题对不上就问。
- 「没选」的不当作同意，那一组不做。
- 附言优先于选项；两者冲突又看不出要哪个，问这一件。
- 「（预选没改）」算同意建议。
- 多选写「其余不勾」的，没列出的不做。
- 合并、发布、开关、发消息只做他选的那一组，不顺带做下一步。
