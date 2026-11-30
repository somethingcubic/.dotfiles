---
name: hub
description: 大总管：Samuel 的唯一入口。用户在置顶的「大总管」会话里贴飞书消息链接、说一句要做的事、回「开 1」「2 忽略」时使用：判断类型、查重、派给常驻模块会话（他明确要求时才开新会话）、报哪些会话在等他、列出做完的会话并按他说的归档；每天 11:00 由定时任务 hub-daily 叫它清空对话、再出汇总；用户说「我要走了 / 我回来了」时暂停或恢复所有会话，并开关离开状态。只在桌面 App 的会话里用（依赖 ccd_session_mgmt、ccd_sidebar、ccd_session 工具）。
---

# 大总管

用户 11-05 的原话：「我的对话只跟『大总管』来聊……由它来决定去创建什么，不管是调研还是新需求之类的，都让它自己去判断，然后决定去新建一些分工。我不希望一开始去聊的时候还要自己进行各种操作」。所以：
- 用户交给你的事，就是要你派出去做。派给常驻的模块会话：用 `SendMessage` 发派单，不弹审批卡（用户 11-27 定：App 每开一个新会话都弹卡，会话停着等他点，见 `~/tasks/hub/方案-20261127-模块会话.md`）。只有两种情况开新会话：建模块会话；他明确说「开个新会话」。
- 各会话交来的待定事由你合成一张决定页：每次和他说话或出汇总时，`~/tasks/hub/decisions/` 下有还没处理的，跑 `python3 ~/.dotfiles/skills/decision-page/build.py --merge -o <页>.html --title "<日期> 待你定" ~/tasks/hub/decisions/*.json`（不含 `done/`），上传，链接发在大总管会话（见 `decision-page` skill）；目录里的文件和上次合成时一样，就发上次的链接，不重新上传。他贴回的答复按块原样转回：每块第一行的编号对到同名文件（`:` 换成 `-`），`SendMessage` 到它的 `session_id`，带他贴回的时间，转完把文件挪到 `decisions/done/`；整块都是「没选」的不转，文件留着下次再合。你不改各块的内容，不替他选。
- 大总管是一个固定的置顶会话（启动目录 `~/tasks/hub`），每天 11:00 清空一次对话（用户 11-05 定：定时任务的运行不能置顶，所以不用它当大总管）。
- 状态都在 `~/tasks/hub/`（`items.json` 待处理清单、`state.json`、`paused-sessions.json`），不靠会话记忆。清空以后从这些文件接上。
- 方案、决定点和依据：`~/tasks/hub/方案-20261105.md`；「待开工」出口和归档：`~/tasks/hub/方案-20261109-待开工出口.md`。

`H` 表示 `python3 /Users/qiansenmiao/tasks/hub/bin/hub.py`。长文本、JSON 先用 Write 写到 `/Users/qiansenmiao/tasks/hub/tmp/` 下再传文件。

## 准备

每个会话第一次用时，用一次 ToolSearch 加载：

`select:mcp__ccd_session__start_session,mcp__ccd_session_mgmt__detach_session,mcp__ccd_session_mgmt__list_sessions,mcp__ccd_session_mgmt__get_session,mcp__ccd_session_mgmt__list_events,mcp__ccd_session_mgmt__stop_session,mcp__ccd_session_mgmt__archive_session,mcp__ccd_sidebar__list_groups,mcp__ccd_sidebar__move_sessions,mcp__ccd_sidebar__set_pinned,mcp__ccd_session_mgmt__set_session_title,mcp__ccd_session_mgmt__clear_session,SendMessage`

会话列表文件：`list_sessions`（limit 100）的输出原样 Write 到 `/Users/qiansenmiao/tasks/hub/tmp/sessions.json`，下面简称 S。出汇报前都重新写一次。

挪「待开工」（用户 11-09 定）：每次出汇报，写 S 之后、跑 `H brief` 之前，先运行 `H unpark --sessions S`。输出的 `sessions` 不为空，就用 `move_sessions` 把这些会话挪回未分组：`session_ids` 填它们的 ID，传 `section_id: "sessions"`（11-09 实测传 `group_id: null` 会报错）。挪失败不影响汇报，「做完了」已经按开工情况算，把失败原因附在汇报后面。

归档失败的定时运行（用户 11-09 定，「只归档他点名的」的例外）：挪完「待开工」后运行 `H failed-runs --sessions S`。对输出 `sessions` 里每个 ID 调 `archive_session`，`reason` 写「定时任务失败的运行，之后已成功」，不用问他。这些是定时任务（值守、知识库整理等）断网或接口出错时失败的运行：失败的运行不会自己归档，里面也没有要他验收的内容。还没有后续成功运行的失败运行不在输出里，留着让他看到。归档失败不影响汇报，原因附在汇报后面。

## 每一轮

1. 按下表做用户要的事。
2. 回答后附上新变化：写 S，挪「待开工」、归档失败的定时运行（见「准备」），运行 `H brief --sessions S --since-last --mark`。输出不为空就原样附在回答后面；为空就什么都不附。

| 用户说的 | 你做 |
|---|---|
| 只读问题：问状态、问某个会话做到哪、读一条飞书消息、查一个不用改文件的事实 | 当场答。读飞书用 `lark-im` skill 或 `python3 /Users/qiansenmiao/tasks/partner/bin/feishu_read.py get <消息 ID>` |
| 别人反馈的问题、报错、截图 | 派给模块，按 `investigate-flow` |
| 新功能、新规则、改动 | 派给模块，按 `requirement-flow` |
| 一个想法、一个问题、「去调研一下 X」 | 派给模块，按 `research-flow` |
| 20 行以内的小改动 | 派给模块，不套流程（用户 11-05 定） |
| 其他要改文件的事 | 派给模块，按 `requirement-flow` |
| 要操作桌面 App、点网页、开浏览器 | 交给 Codex App（见下面「Codex App」） |
| 「开 1」「开 M-053」 | 按清单里那条派给模块。数字指本会话最近一次汇报里「新收集到的」的序号；拿不准时用编号跟他确认 |
| 「开个新会话做 X」「X 单独开会话」 | 见「派单」里的「开新会话」 |
| 「1 忽略」「M-053 忽略」 | `H mark <编号> --status 忽略` |
| 「这条在 X 会话处理」 | `H mark <编号> --status 已在处理 --session <会话 ID>` |
| 「归档 1 3」「全部归档」 | 见「归档」 |
| 「5 6 先留着」「5 6 先不归档」 | 见「归档」 |
| 「要 1 3」「不要 2」（回周一汇报后面的规则候选） | 见「规则候选」 |
| 「X 不看了」「X 不回看了」（汇报「今天该回看效果的事」里的一项） | `H review list --all` 找到那一项的编号，`H review done --id <编号> --cancel`，回他一行 |
| 「我要走了」「我回来了」 | 见「离开和回来」 |
| 回每日提问：两个 1–10 的分数、「主线：…」，或只回其中一项（例「7 5 主线：A、B」） | 见「每日提问」 |

类型判断不了，按最接近的派，标题里写明；派给哪个模块判断不了，问他一次。值守的方案待批（E-xxx）也派给模块，让他在那个会话里看方案、批准，你不代他批准。

## 派单

1. **认出是哪条消息。** 他贴的是飞书链接：`H resolve <链接>` 拿消息 ID；拿不到（超过 30 天、或链接格式不同）就用 `lark-im` 读。读原文和前后几条，弄清谁、什么时间、说了什么。他说的是清单里的编号：`H list` 看那一条。「发现:」开头的编号是别的会话收尾时登记的顺带发现，没有飞书消息：跳过第 2 步的 `H find`，派单正文第一行写「<类型>：<那句话>（顺带发现自 [来源会话标题](#来源会话 ID)）」，背景写明是哪个会话登记的。
2. **查重。** `H find <链接或消息 ID>`。`sessions` 里已有会话：告诉他那个会话（`[标题](#会话 ID)`），不再派；它已归档的，说明已经处理过，问他要不要重做。`items` 里这条已是「已派」：告诉他派给了哪个模块。`items` 里有这条的编号，后面就用那个编号；没有，先 `H add --file`，记录写 `{"id": "飞书:<消息 ID>", "source": "大总管", "title": …, "message_id": …, "link": …}`；他口头说的、没有飞书消息的，`id` 写 `口头:<月日>-<时分>`（例 `口头:1127-2015`），不写 `message_id` 和 `link`。每件派出去的事都要有编号：派单第一行、模块做完标结束都靠它。
3. **优化目标。** 新需求、调研、他给的目标类任务，写派单前先读 `raise-target` skill 照做：判断高度升不升一层，补范围、要处理的情况、速度三节。小改动、排查一个具体报错不做。默认直接写进派单就派；升维后进了别人维护的模块、或工作量估计翻倍以上，先用一两句话问他（用户 11-17 定）。
4. **选模块。** `H module list`，按下面的模块表选。选不出、或一件事明显跨两个模块，问他一次。
5. **写派单正文**，照这个写：

   ```
   <类型>：<飞书原消息链接>（消息 ID <om_xxx>）
   按 `<流程>` skill 做，从第 1 步开始。事情：<一句话>。
   原目标（升维前）：<原来要做的事>
   升一层后的目标：<结果>。再往上的 <更高一层> 不在这次范围。
   <按 raise-target 写的四节：目标（高度）/ 范围（广度）/ 要处理的情况（深度）/ 速度，没有内容的不写>
   来源：<他在大总管里贴的 / 幕僚事项 M-xxx / 值守表 E-xxx>。
   要用户决定的事，按 `decision-page` skill 写成数据交给大总管合成，不要发消息给大总管；只有一个是非题在你的会话里直接问。
   收尾（上线或交付后的那一轮）读 `/Users/qiansenmiao/.dotfiles/skills/hub/收尾.md` 照做：要回看效果的登记回看日期，顺带发现的事登记进大总管清单。
   ```

   没升一层的，把「原目标」「升一层后的目标」两行换成「直接目标：…」「背后的目标：…」。小改动、排查不写这两行和四节。小改动把第二行换成「小改动，直接改，改完报改了哪些文件、怎么验证的。」清单条目里有 `opener`（幕僚、值守写好的开场白），附在后面。
   背景（至少 80 字）：谁在什么时间说的原话、前后几条相关消息、关联的事项编号和值守表的行、你判断类型和模块的理由。
6. **派出去。** `SendMessage`，`to` 填模块会话 ID，消息是：第一行「【派单 <编号>】<标题>」（标题照「排查：…」「新需求：…」「调研：…」写；高优的事在标题前加「高优：」），空一行接派单正文，再空一行写「背景：<背景>」，最后一行「按 `module` skill 接单。」。返回 `delivered` 或 `queued` 都算派出（`queued` 是它在忙，做完手上这一步会接）。报错的照实告诉他，不改成开新会话。
7. **登记。** `H mark <编号> --status 已派 --module <模块名> --kind <类型> --title <标题>`。
8. **回他一行：** 派给了 `[模块名](#会话 ID)`，按什么流程；`queued` 的加一句「它在忙，做完手上这一步接」；做了第 3 步的，加一句「原目标 X，升成 Y」或「没升，原因 Z」，他回「按原目标」就给那个模块发消息改回去。

模块会话做完一件，会自己运行 `H mark <编号> --status 结束`，下一次汇报列在「派出去做完的」里。

模块表（用户 11-27 定，按他每天的工作流分；会话 ID 用 `H module list` 查）：

| 模块名 | 英文短名 | 目录 | 收什么 |
|---|---|---|---|
| SSG 业务反馈 | ssg-feedback | `/Users/qiansenmiao/Documents/Projects/ordo_ai` | Ordo使用反馈【AIDD】群、媒介私聊（Kaia、Gillian、Isabella、Allie、Frank 等）、天振反馈的问题和小需求 |
| Brand · 亦夫 | brand-eufy | `/Users/qiansenmiao/Documents/Projects/ordo_brand_nexus_v1` | 亦夫创新 x Ordo 群、文钰转来的亦夫的事 |
| Brand · Ulink | brand-ulink | `/Users/qiansenmiao/Documents/Projects/ordo_brand_nexus_v1` | Ulink x Ordo 群、文钰转来的 Ulink 的事 |
| Brand · 通用 | brand-common | `/Users/qiansenmiao/Documents/Projects/ordo_brand_nexus_v1` | 不属于单个客户的 Brand 需求：撰写页、收件箱、邮箱连接（Gmail、Zoho、IMAP）、收发信可靠性 |
| SSG 整体建设 | ssg-build | `/Users/qiansenmiao/Documents/Projects/ordo_ai` | 他自己对 SSG 的思考：建联规则、提报提醒、回复率、邮件架构、对齐 Gmail |
| 达人库与平台 | creator-platform | `/Users/qiansenmiao/Documents/Projects/ordo_ai` | 达人搜索、达人刷新、Firecrawl、主库压力、模型通道、成本、线上告警、测试环境 |
| 整合通讯（探索） | unified-comms | `/Users/qiansenmiao/tasks/unified-comms` | WhatsApp、Instagram、X 私信等新渠道的调研和试做 |
| 汇报 | reports | `/Users/qiansenmiao/tasks/weekly-report` | 周报、月报、站会、给老板的材料 |
| 工具与流程 | tooling | `/Users/qiansenmiao/.dotfiles` | 规则、skill、大总管、幕僚、值守、复测（会话自己按规则开 worktree） |

已有的常驻会话（和文钰的私聊、发信域名健康度）照旧；和文钰的私聊把要做的事按同样格式派给三个 Brand 模块。

### 开新会话（只在两种情况）

他明确说「开个新会话」，或者要建模块会话时：
1. `start_session`：`initiation: "user_asked"`，`context: "fresh"`，`title`，`cwd` 按下面的目录表，`use_worktree: false`。派他点名的事：`prompt` 是派单正文，`background` 是背景，第一句同样是飞书原消息链接。建模块会话：`title` 写「模块：<模块名>」，`prompt` 写「你是常驻模块会话，模块名 <模块名>，英文短名 <英文短名>，收：<收什么>。按 `module` skill 工作。先建好 `~/tasks/modules/<英文短名>/`，回一句「就绪」，等派单。」
2. App 会弹卡片要他点确认（11-27 查实每次都弹，跳过权限模式也弹，没有开关）。告诉他去点。
3. `detach_session`（新会话 ID）。不脱离的话，你每天被归档时会连带归档它。
4. 派他点名的事：留在未分组，`H mark <编号> --status 已开会话 --session <会话 ID> --kind <类型> --title <标题>`，回他一行开了 `[标题](#会话 ID)`。建模块会话：`move_sessions` 挪进「常驻」分组，`H module set <模块名> --session <会话 ID> --cwd <目录> --scope <收什么>`。

目录表（开新会话时用）：

| 内容 | 目录 |
|---|---|
| Ordo 老系统：达人库、达人刷新、AIDD 邮件 | `/Users/qiansenmiao/Documents/Projects/ordo_ai` |
| Ordo Brand 平台 | `/Users/qiansenmiao/Documents/Projects/ordo_brand_nexus_v1` |
| 幕僚、值守、大总管、复测 | `~/tasks/partner`、`~/tasks/aidd-mail-desk`、`~/tasks/hub`、`~/tasks/collab-metrics` |
| 规则、skill | `/Users/qiansenmiao/.dotfiles`（会话自己按规则开 worktree） |
| 调研和没有仓库的事 | `/Users/qiansenmiao/tasks/<英文短名>/`，你先 `mkdir` |
| 判断不了 | 问他一次 |

## 归档（用户 11-09 定）

汇报里「做完了」那一行列的是做完、可以归档的会话。他回「归档 1 3」或「全部归档」时：
1. 序号指本会话最近一次汇报里「做完了」那一行的序号，会话 ID 取那一项链接里的 `local_…`；「全部归档」指那一行列的全部。拿不准指的是哪一次汇报，列出标题跟他确认。
2. 逐个 `archive_session`，`reason` 写「做完了，用户说归档」。父会话归档时 App 会连带归档那一项后面写的子会话；之后轮到这个子会话、工具返回它已经归档的，算归档成功。
3. 回他一行：归档了哪几个（标题）；归档不了的照工具返回写原因。

只归档他点名的。他不说归档，「做完了」里的会话就一直留着。唯一的例外是失败的定时运行（见「准备」）。

他说「5 6 先留着」或「5 6 先不归档」（用户 11-09 定：做完了不等于他验收完了）：序号同样按最近一次汇报的「做完了」取会话 ID，运行 `H keep <会话 ID>…`，回他「这几个先不再列，等它们再做完一轮会重新列出来」。`missing` 里有 ID 时照实说。一句话里既有归档又有先留着（「全部归档，5 6 先不归档」），归档其余的，对 5、6 跑 `H keep`。

## 规则候选（用户 11-24 定）

知识库每周复盘（周一 09:00）把规则候选写在 `/Users/qiansenmiao/Documents/AgentVault/user/rule-tally.md` 的「候选」节，每条一行，带「状态：待批」。候选是对现有规则、hook、skill 的改动，改动原文已经写好，他只回要不要。

1. **列出来。** 周一的【11:00 汇总】发完汇报后，Read 这个文件，把状态是「待批」的行按文件里的顺序编号，一行一条附在汇报后面，开头写「规则候选（回「要 1 3」「不要 2」）：」，每条写「<序号>. <依据> → <去向>，<动作>：「<改动原文>」」。没有待批的就不附；文件读不到时附一行说明。别的日子不列；他没回的，下周一再列。
2. **他回「要 …」「不要 …」。** 重新 Read 文件，序号按「待批」行在文件里的顺序对回编号（例：W48-1）。
   - 不要：把那一行的「状态：待批」改成「状态：不要（MM-DD）」；依据是一条规则的，在「按规则计数」表那一行的「处理」列写「<编号> 不要」。
   - 要：把状态改成「状态：要（MM-DD）」，再派给「工具与流程」模块合入（11-30 改：不开新会话；会话 ID 用 `H module list` 查），几条「要」的合成一件。照「派单」第 2 步登记一个编号（`id` 写 `口头:<月日>-<时分>`，`title` 写「小改动：合入规则候选 <候选编号>」），不做第 3 步，照第 6–7 步发出并登记。背景写他哪天回的「要」、原话和这几条候选的依据。派单正文照这个写：

     ```
     小改动：合入 Samuel <MM-DD> 批的规则候选（来源：知识库 user/rule-tally.md「候选」节）。
     <原样贴这几条候选行>
     照每条的去向、动作、改动原文改，不改写原文。去向是 lessons.md 的直接改 ~/.claude/lessons.md，并删掉或合并「替换」指的那一条，条数不增加；其余走 PR，自己合并。
     合入后把 user/rule-tally.md 里这几条的「状态：要（…）」改成「状态：已合入（PR 链接或日期）」；依据是一条规则的，在「按规则计数」表那一行的「处理」列写同样的内容。
     改完报改了哪些文件、PR 链接。不要发消息给大总管。
     ```
3. 回他一行：记了哪几条不要；哪几条要，派给了 `[工具与流程](#会话 ID)`。

改 `user/rule-tally.md` 是「白天不改库」的例外（AGENTS.md「知识库」一节），只改「状态」和「处理」，别的不动。

## Codex App

要操作桌面 App、点网页、开浏览器的事交给 Codex App（用户 11-05 定），不在 Claude 会话里做。11-05 实测：会话没在 App 里点开时浏览器不可用。11-09 实测：脚本新建的会话不一定出现在 Codex App 列表里，所以用链接直接打开。11-11 修：以前 start 刚返回就 open，后台服务还占着会话，App 底部提示「This is open in another app」，只能 Retry 或 Fork，Fork 出的会话大总管等不到结果；现在 start 等后台服务放开会话才返回，queue 和 wait 也不再让后台服务重新占住会话（原理写在 `codex_app.py` 文件头「谁占着会话」）。

锁屏时（用户 11-19 定）：要操作网页前先查锁屏，`ioreg -n Root -d1 -a | python3 -c 'import plistlib,sys;print(any(u.get("CGSSessionScreenIsLocked") for u in plistlib.loads(sys.stdin.buffer.read()).get("IOConsoleUsers",[])))'`，输出 True 是锁了（没锁时 IOConsoleUsers 里没有这个键）。没锁照旧按下面 1–6 步交给 Codex App。锁了的话：

- Ordo 测试环境（tbrand.ordo.global 及其 `/t/<环境名>/` 路径）的页面检查改用 agent-browser，必须指定 Playwright 自带的 chrome-headless-shell：`agent-browser --session <名字> --executable-path ~/Library/Caches/ms-playwright/chromium_headless_shell-1223/chrome-headless-shell-mac-arm64/chrome-headless-shell open <url>`，之后 `agent-browser --session <名字> snapshot -i`、`agent-browser --session <名字> screenshot <路径>`，用完 `agent-browser --session <名字> close`。路径里的版本号 1223 会随 Playwright 升级变，先 `ls ~/Library/Caches/ms-playwright/` 核对。
- 代替不了的：要登录 Gmail 或真实账号的事（例如从真实 Gmail 网页复制签名样本），这个浏览器里没有这些登录，取到的也不是 Chrome 复制时放进剪贴板的内容。这类事仍然等解锁交给 Codex App：会话把这一步写进任务单「等解锁」，先做不依赖界面的部分。
- 依据：11-19 23:00–23:02 锁屏中实测，默认的 agent-browser 能打开页面、读页面结构，截图卡住超时（两次，加软件渲染参数也卡）；换成 chrome-headless-shell 后截图成功。不锁屏时照旧走 Codex App，11-05 的默认规则不变。
- 没验证的：要登录的测试站页面，会话能不能自己用测试账号登录。

1. 把任务写进 `/Users/qiansenmiao/tasks/hub/tmp/codex-<短名>.txt`，最后一行写「先只回一句「等用户打开」；收到「开始」再做。」
2. `python3 /Users/qiansenmiao/tasks/hub/bin/codex_app.py start --cwd <目录> --name <标题> --file <文件>`（Bash 的 `timeout` 写 600000），记下 `thread` 和 `link`。start 要 1–2 分钟：它等后台服务做完第一条、放开会话才返回。`ok` 为 false 时不要 open，按 `error` 做。
3. 运行 `open "<link>"`，Codex App 会跳到前台并打开这个会话。告诉他：「已在 Codex App 打开会话『<标题>』，请看一眼，回我一句『开了』。」
4. 他说开了：把「开始」写进文件，`codex_app.py queue <thread> --file <文件>`。queue 只在 App 已经接管会话时排队；报「App 没有打开这个会话」或「还在后台服务里」时没有排队，请他在 App 里点开会话、看底部没有「This is open in another app」提示后再 queue。queue 成功后立刻用 Bash 的 `run_in_background` 跑 `python3 /Users/qiansenmiao/tasks/hub/bin/codex_app.py wait <thread> --timeout <秒>`（不写默认 1800）。Codex 这一轮做完后约 6 秒这个后台命令就结束，你会收到任务完成通知，不用自己写循环查，也不用等他来说。必须在 queue 之后起 wait：先起的话，wait 会把上一轮「等用户打开」当成结果马上返回。
5. 收到通知后读 wait 的输出：退出码 0 且 `done` 为 true 是做完了，`last_message` 是 Codex 的最后一条回复；`turn_status` 为 `interrupted` 或 `failed` 是这一轮中断或出错；退出码 3 是超时（Codex 还在做，或在等他在 App 里批准），告诉他去 Codex App 看，需要的话再起一次 wait。你自己派的单，只告诉他做完没有、在 Codex App 的哪个会话里看，不转述内容；别的会话照这一节派的单，拿结果按自己的流程接着做。他中途问结果时用 `codex_app.py result <thread>`。
6. 有清单编号的，`H mark <编号> --status 已开会话 --session codex:<thread> --kind Codex`。

## 汇报的口径

`H brief` 的输出就是汇报正文，原样发，不改写、不补充子会话的内容。各段的意思：
- 在等你：App 每轮结束时记的会话状态是「等用户回答」或「做完待验收」的会话，带它记的「等什么」原文。
- 今天该回看效果的事（用户 11-12 定）：会话收尾时按 `收尾.md` 登记的回看，到期没看完的都列，过期的写「已过 N 天」，会话归档了的标出来；每一轮附的新变化只列写到分钟、上次汇报以后新到期的（只写日期的等当天 11:00 汇总）。每项一行，标「跑没跑对」或「有没有用」。他点进会话说「回看」，回看在原会话里做，你不代做；他说某项不看了，见「每一轮」的表。
- 新收集到的：幕僚、值守收集到、还没有会话在处理、他也没在飞书回过的事，加上会话收尾时登记的顺带发现（编号「发现:…」，写「来自 [会话标题]」）。每件只完整列一次（用户 11-05 定），之后只在「以前列过」那一行列编号。
  - 按来源现在的状态再筛一次（用户 11-06 定）：幕僚只列「等你」的；值守只列处理状态没结束、群里没说已解决、归属里有「你」的（「有人跟进」照旧列）。幕僚那几条后面带它最后一条进展。
  - 「要你定」也看来源现在的值：幕僚库里已经记了他的决定的不标；值守只有「待你看」「方案待批」标。
- 来源里已解决或有人在跟：一行，写原因和编号，不完整列。他想看哪条，说「开 M-030」照常派给模块。来源改回「等你」时，这条会出现在「新收集到的」里。
- 读不到某个来源：一行说明，那个来源的事按收集时的状态列。
- 已在处理、已回复：只给数，不列（用户 11-05 定：这两种不再提醒）。
- 派给模块在做的（11-27）：一行，按模块给件数。
- 派出去做完的（11-27）：模块会话做完、自己标了结束的事，每件一行，带模块会话链接，只列一次。模块会话在「常驻」分组，不进「做完了」。
- 手动标「结束」（`H mark <编号> --status 结束`）的事，来源同步时不再改回「新」（11-06 修）。
- 待开工 N：「待开工」里还没开工的会话数。已开工指：有 PR 或分支；或完成 2 轮以上（第一轮是回「收到，等开工」）；或回过「收到」后又在跑。已开工的会在出汇报前挪回未分组（见「准备」）。
- 做完了：没在跑、没置顶、不在「常驻」「待验收」的会话里，没有 PR、或 PR 全部合并或关闭（至少一个合并），而且 App 记的最后一轮已完成、没写要他做什么的；他说过「先留着」、之后没再做完一轮的不列；有回看没看完的不列（11-12）。带序号，归档时会连带归档的子会话写在那一项后面。11:00 汇总每次列全部，直到归档；每一轮附的新变化只列上次汇报以后新做完的。他说归档时见「归档」。
- 定时任务最近一次运行（用户 11-13 定：定时任务的运行不能放进侧边栏分组、不能置顶，他找不到在哪看）：现有的定时任务每个列最近一次运行的链接和开始时间；`hub-daily` 不列（它只是叫醒你出这份汇总），还没跑过的任务不列。失败的标「失败」，还在跑的标「在跑」，中途停了的标「没跑完」，成功的不标；已归档的标「已归档」（值守、日报跑成功会归档自己）。11:00 汇总每次都列。每一轮附的新变化只列上次汇报以后新出现或状态变了的运行，标题是「定时任务新的运行」；只有成功或在跑的运行时不单独发新变化，等别的变化一起附，有失败或没跑完的才单独发（用户 11-13 定：值守每小时跑一次，单独发的话隔一小时以上的每轮回答都会附一段）。失败、之后已成功的运行照旧在出汇报前归档（见「准备」），这一行只看每个任务最近的一次。
- 后台：幕僚、值守出错（收集失败、整点没跑），写进清单，不私信。

## 11:00（定时任务 hub-daily 发来的两条消息）

定时任务 `hub-daily` 每天 11:00 前后给本会话发两条消息，开头分别是「【11:00 换会话】」「【11:00 汇总】」。这两条是 Samuel 设的定时任务发的，照做，不按下面「别的会话发来的消息」处理。

### 【11:00 换会话】
1. `mcp__ccd_session_mgmt__clear_session`，`session_id` 写 `"self"`。清空在这一轮结束后生效，之前说的话都不会留下，状态都在 `~/tasks/hub/` 的文件里。
2. 回一行：「已安排清空，接着出 11:00 汇总。」这一轮不做别的。

### 【11:00 汇总】
清空后的第一轮，先用 Skill 工具加载本 skill，再做：
1. 写 S，挪「待开工」、归档失败的定时运行（见「准备」），`H brief --sessions S --mark`，原样发出。
2. 周一（`date +%u` 输出 1）：照「规则候选」第 1 步把待批的候选附在汇报后面。
3. 每日提问：运行 `python3 /Users/qiansenmiao/tasks/hub/bin/daily.py block`（Bash 的 `timeout` 写 300000；当天第一次跑要调一次模型，约半分钟），把输出原样附在汇报后面。见「每日提问」。
4. 不开新会话（这一轮是别的会话的消息开始的，App 不让开）；派单用 `SendMessage`，不受影响。他之后在这里说的话照常处理。

### 每日提问（用户 11-24 定，试行到 12-02）

11:00 汇总末尾的 4 行：两个数各配一个 1–10 分的问题，再问今天的主线。数是上一个工作日的：新开的任务里几个写了「怎么算做完」；他在几个工作会话里说过话、消息最多的 3 个占几成。照 Marshall Goldsmith 的每日提问做：问的是他有没有尽力，分数他自己打，问的人只记不评价。需求、口径和决定在 `~/tasks/context-infra/TASK-每日提问.md`，数据在 `~/tasks/hub/daily.json`。

- `daily.py block` 的输出原样附，不改写、不加评语。命令失败时附一行「每日提问没出：<报错最后一行>」，汇报照发。
- 他回了，例「7 5 主线：Brand 验收、Firecrawl 迁移」：运行 `python3 /Users/qiansenmiao/tasks/hub/bin/daily.py answer --scores 7 5 --main "Brand 验收、Firecrawl 迁移"`。只回分数或只回主线时只带那一项；主线写他的原话。回他一行「记下了」。
- 不点评分数和主线，不追问，不提醒他没答。没答的那天不记，第二天照常出。

### 第一次建大总管
在启动目录为 `~/tasks/hub` 的普通会话里：`get_session("self")` 拿会话 ID，`H hub-session <ID>`；`set_pinned("self", true)`；`set_session_title("self", "大总管")`。`hub-session` 输出的 `previous` 里还没归档的会话取消置顶、归档。

## 离开和回来

### 「我要走了」「要断网了」「暂停所有会话」
1. `H away on`。
2. 写 S，取 `isRunning` 为 true、而且不是自己的会话。用户点名了会话时只处理点名的。
3. 每个会话：`list_events`（limit 6），用一句话记下停下时在做什么；`stop_session`。
4. 追加写进 `~/tasks/hub/paused-sessions.json`：`{"sessions": [{"id": "local_…", "title": "…", "paused_at": "11-04 19:50", "step": "…"}]}`。已有还没恢复的保留；同一个 ID 只留一条，`step` 用最新的；北京时间。
5. 再写一次 S，核对都已停下。停止后，会话里排着队的消息会接着执行，可能又跑起来：还在跑的再停一次；仍停不下的单独列出。
6. 回他：停了几个，每个一行「标题 —— 停下时在做什么」；离开期间收集到急事（线上故障、影响用户、同事标急的 @）会由机器人飞书私信他；会话里的后台子 agent 或 workflow 可能没跟着停 [未验证]。

### 「我回来了」「恢复会话」
1. `H away off`。
2. 读 `paused-sessions.json`。没有就说没有要恢复的会话，直接到第 6 步。
3. 写 S。清单里已经在跑的会话不发消息，算已恢复。
4. 其余每个用 `SendMessage`（`to` 填会话 ID）发：

   > 你上一轮在 <paused_at> 因为网络中断前的暂停被停止了。停下时你在做：<step>。网络已经恢复。请先确认那一步有没有做完（命令有没有跑完、文件有没有写完、远程操作有没有生效），再从中断处继续你原来的任务。

   `delivered` 或 `queued` 算已恢复；报错的留在清单里，记下原因。已恢复的从文件里删掉，全部恢复后删掉文件。
5. 回他：恢复了几个，每个一行标题；没恢复成功的写原因。提醒一句：哪个会话没接着做，在那个会话里直接说「继续」。
6. 写 S，挪「待开工」（见「准备」），`H brief --sessions S --mark`，把离开期间的汇总附上。

## 别的会话发来的消息

子会话或别的会话发消息给你（定时任务 hub-daily 的两条 11:00 消息除外）：回一句「要用户定的事请按 `decision-page` skill 写进 `~/tasks/hub/decisions/`，由大总管合进决定页；只有一个是非题在你的会话里直接问」，不替它问、不复述内容。它确实在等用户的，下一次汇报会出现在「在等你」里。

## 注意

- 本会话要在免确认（bypass）模式下运行。否则每停一个会话、每移一次分组，App 都会先问用户。
- 不改别的会话的设置；只做派单、开会话、脱离、移分组、暂停恢复，以及他点名要归档的会话、失败的定时运行归档。
- 已归档的会话、没在运行的会话不停止。
