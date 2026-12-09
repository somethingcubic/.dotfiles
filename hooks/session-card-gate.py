#!/usr/bin/env python3
"""session-card-gate.py — Stop：桌面会话这一轮停下来等 Samuel 定事时，让会话自己给会话面板写一张卡片。

会话面板（~/tasks/session-board，本机 127.0.0.1:8723）原先由后台用 `claude -p` 读记录再写卡片，
一周约 1,500 次调用，占订阅周额度；命令行登录的账号也和桌面 App 不一定一致（2026-12-04 额度用完、卡片全停）。
会话自己手里有完整上下文，由它写卡片更准，也不用另起进程。

每轮结束都把「这一轮是否在等他、问了什么、小结」写到 state/selfstatus/<桌面会话 id>.json，
看板据此定会话状态，不再调用模型判断（2026-12-04 起）。

判断「在等他」：这一轮（最后一个用户输入之后）调用过 wrap_up 且带 ask，或调用过 AskUserQuestion。
卡片写到 ~/tasks/session-board/state/selfcards/<桌面会话 id>.json；文件比这一轮开始时间新就放行。
只在桌面 App 的会话里生效（CLAUDE_CODE_ENTRYPOINT=claude-desktop，且有 CLAUDE_CODE_HOST_SESSION_ID）。
stop_hook_active 为真时放行，避免反复拦截。

自判（2026-12-04 起，替代原先的 Haiku 判断）：这一轮在问他，或者没问他但小结、最后一段话里提到等待、
时间点、问号时，拦一次，让会话把「在等谁、等什么、截止时间、要不要去别的会话、几颗星」写到
state/selfjudge/<桌面会话 id>.json。字段和原 Haiku 判断一致，看板按它定「等你 / 已过期 / 等别人 / 已完成」。
自判为在等他、而卡片比这一轮旧时，同时重写卡片（只在正文里问他的轮次也有最新卡片）。
"""
import datetime as dt
import json
import os
import re
import sys

BOARD = os.path.expanduser("~/tasks/session-board")
OUT = os.path.join(BOARD, "state", "selfcards")
STATUS = os.path.join(BOARD, "state", "selfstatus")
JUDGE = os.path.join(BOARD, "state", "selfjudge")
PROMPT = os.path.join(BOARD, "bin", "card_prompt.txt")
HOST_ID = re.compile(r"^local_[0-9a-f-]{36}$")
# 没问他时，出现这些词才让会话自判；其余按 App 的分类定「待看 / 已完成」。
HINT = re.compile(r"等(?![等于])|回复|答复|确认|批准|点头|拍板|发送|上线|明[早天晚]|今晚|稍后|到点|定时|之后再|下周|周[一二三四五六日]|截止|\d{1,2}[:：]\d{2}|[？?]")
JUDGE_SPEC = (
    '{"waiting_on":"me_now|me_later|colleague_or_external|nobody_done_review|nobody_done",'
    '"what_for":"要 Samuel 做什么或在等谁做什么，40 字内，日期写绝对日期如 12-05 09:30；没在等就空",'
    '"who":"在等的同事、客户或外部方的名字；不是等别人就空",'
    '"doing":"这个会话在做什么、做到哪一步，25 字内",'
    '"due":"要他做的事或在等的回复有明确时间点就写 MM-DD HH:MM（北京时间），否则空",'
    '"elsewhere":"要他做的事是不是要去另一个会话里做，true/false",'
    '"stars":"0-3 整数","stars_why":"10 字内"}。'
    "waiting_on：me_now＝要他现在回答、批准、拍板、点头发送或去别处操作，他不动你就停着；"
    "me_later＝要他做事但约在以后某个时间；colleague_or_external＝在等同事、客户或外部回复；"
    "nobody_done_review＝做完了、交了结果给他看，没有问题要他答；nobody_done＝做完了没东西要他看，或只剩你自己定时回看。"
    "最后只是可选提议、任务已完成的，算 done 类。转述别的会话在等他的事、而你自己不等他回答的，也算 done 类。"
    "stars（不在等他填 0）：3＝同事或客户在等这个结果，或合并、发布、上线停在他这一步，或 24 小时内有截止；"
    "2＝要他拍板或回答但不卡别人；1＝可选小问题，或约在以后、现在不用动。"
)


def is_turn_start(entry):
    # 只认真正的用户输入；工具结果和 hook 反馈（isMeta）不算新一轮。
    if entry.get("type") != "user" or entry.get("isSidechain") or entry.get("isMeta"):
        return False
    content = entry.get("message", {}).get("content")
    if isinstance(content, str):
        return True
    if isinstance(content, list):
        return not any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content)
    return False


def turn(path):
    """返回（这一轮开始的时间戳秒，这一轮是否在等他，问他的话，wrap_up 的小结，最后一段文字的末尾）。"""
    entries = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            try:
                entries.append(json.loads(line))
            except ValueError:
                continue
    start = 0
    for i, e in enumerate(entries):
        if is_turn_start(e):
            start = i
    started = 0.0
    ts = entries[start].get("timestamp") if entries else None
    if ts:
        try:
            started = dt.datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
        except ValueError:
            pass
    asks, ask, recap, tail = False, "", "", ""
    for e in entries[start:]:
        if e.get("type") != "assistant" or e.get("isSidechain"):
            continue
        for b in e.get("message", {}).get("content") or []:
            if isinstance(b, dict) and b.get("type") == "text" and (b.get("text") or "").strip():
                tail = b["text"].strip()[-400:]
            if not (isinstance(b, dict) and b.get("type") == "tool_use"):
                continue
            name, inp = b.get("name", ""), b.get("input") or {}
            if name.endswith("wrap_up"):
                recap = str(inp.get("recap") or "").strip()
                ask = str(inp.get("ask") or "").strip()
                asks = bool(ask)
            if name == "AskUserQuestion":
                qs = inp.get("questions") or [{}]
                asks, ask = True, str(qs[0].get("question") or "").strip()
    return started, asks, ask, recap, tail


def stale(path, started):
    return not (os.path.exists(path) and os.path.getmtime(path) >= started)


def write_status(host, asks, ask, recap):
    os.makedirs(STATUS, exist_ok=True)
    tmp = os.path.join(STATUS, host + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"at": int(dt.datetime.now().timestamp() * 1000), "asks": asks, "ask": ask, "recap": recap}, f, ensure_ascii=False)
    os.replace(tmp, os.path.join(STATUS, host + ".json"))


def main():
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return 0
    host = os.environ.get("CLAUDE_CODE_HOST_SESSION_ID", "")
    if os.environ.get("CLAUDE_CODE_ENTRYPOINT") != "claude-desktop" or not HOST_ID.match(host) or not data.get("transcript_path"):
        return 0
    try:
        started, asks, ask, recap, tail = turn(data["transcript_path"])
    except OSError:
        return 0
    write_status(host, asks, ask, recap)
    # 2026-12-09：默认不再用 Stop 钩子拦住主会话补写 selfjudge/selfcards JSON，
    # 避免 200K+ 上下文的 Opus 主会话每轮多烧 1–2 轮额度并污染开发上下文。
    # board.py 已有基于 selfstatus + App status_category 的 0-token 降级状态判定。
    # 如需恢复旧拦截行为，设环境变量 SESSION_CARD_GATE_BLOCK=1。
    if os.environ.get("SESSION_CARD_GATE_BLOCK") != "1":
        return 0
    if data.get("stop_hook_active"):
        return 0
    card = os.path.join(OUT, host + ".json")
    judge = os.path.join(JUDGE, host + ".json")
    need_card = asks and os.path.isfile(PROMPT) and stale(card, started)
    need_judge = (asks or bool(HINT.search(recap + "\n" + tail))) and stale(judge, started)
    if not (need_card or need_judge):
        return 0
    parts = ["session-card-gate：给会话面板报这一轮的状态。"]
    if need_card:
        os.makedirs(OUT, exist_ok=True)
        parts.append(
            "这一轮你在等 Samuel 定事，写一张卡片："
            f"先 Read {PROMPT}，按里面的 JSON 格式和规则写；那里说的「材料」「会话」就是你这段对话，"
            "你比事后读记录的人更清楚哪些已经办完、哪些归别的会话。输入开头的「现在时间」按当前时间算。"
            f"用 Write 把 JSON 写到 {card}（只写 JSON，不加代码块）。")
    if need_judge:
        os.makedirs(JUDGE, exist_ok=True)
        parts.append(f"用 Write 写一行 JSON 到 {judge}（只写 JSON）：{JUDGE_SPEC}")
        if not need_card and os.path.isfile(PROMPT) and stale(card, started):
            # 没用 wrap_up 提问、只在正文里等他定的轮次：旧卡片已过时，会误导看板，自判在等他时一并重写
            parts.append(f"如果 waiting_on 是 me_now 或 me_later，再 Read {PROMPT}，按它写一张卡片，Write 到 {card}（只写 JSON）；不是就不用写卡片。")
    parts.append("写完直接结束，不再输出文字，不再调用 wrap_up。")
    print(json.dumps({"decision": "block", "reason": "".join(parts)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
