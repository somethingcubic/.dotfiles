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
"""
import datetime as dt
import json
import os
import re
import sys

BOARD = os.path.expanduser("~/tasks/session-board")
OUT = os.path.join(BOARD, "state", "selfcards")
STATUS = os.path.join(BOARD, "state", "selfstatus")
PROMPT = os.path.join(BOARD, "bin", "card_prompt.txt")
HOST_ID = re.compile(r"^local_[0-9a-f-]{36}$")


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
    """返回（这一轮开始的时间戳秒，这一轮是否在等他，问他的话，wrap_up 的小结）。"""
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
    asks, ask, recap = False, "", ""
    for e in entries[start:]:
        if e.get("type") != "assistant" or e.get("isSidechain"):
            continue
        for b in e.get("message", {}).get("content") or []:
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
    return started, asks, ask, recap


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
        started, asks, ask, recap = turn(data["transcript_path"])
    except OSError:
        return 0
    write_status(host, asks, ask, recap)
    if data.get("stop_hook_active") or not asks or not os.path.isfile(PROMPT):
        return 0
    card = os.path.join(OUT, host + ".json")
    if os.path.exists(card) and os.path.getmtime(card) >= started:
        return 0
    os.makedirs(OUT, exist_ok=True)
    print(json.dumps({
        "decision": "block",
        "reason": "session-card-gate：这一轮你在等 Samuel 定事，给会话面板写一张卡片。"
                  f"先 Read {PROMPT}，按里面的 JSON 格式和规则写；那里说的「材料」「会话」就是你这段对话，"
                  "你比事后读记录的人更清楚哪些已经办完、哪些归别的会话。输入开头的「现在时间」按当前时间算。"
                  f"用 Write 把 JSON 写到 {card}（只写 JSON，不加代码块）。写完直接结束，不再输出文字，不再调用 wrap_up。",
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
