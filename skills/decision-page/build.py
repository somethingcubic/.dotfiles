#!/usr/bin/env python3
"""决定页：数据 JSON → 单文件 HTML。用法：python3 build.py data.json -o page.html"""
import argparse
import base64
import datetime
import difflib
import hashlib
import html
import json
import math
import os
import re
import sys
from collections import Counter
from html.parser import HTMLParser

CATEGORIES = {
    "merge": "合并", "release": "发布", "switch": "开关", "outbound": "对外发消息",
    "prod_data": "动生产数据", "money": "花钱", "others_module": "改别人模块",
    "reversible": "可撤回", "rule": "规则",
}
# 只有这一类能预选；其他类别的数据写了 preselect: true 直接报错。
PRESELECT_OK = {"reversible"}
IMAGE_TYPES = {".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg", ".gif": "gif", ".webp": "webp", ".svg": "svg+xml"}

# 字段名 → 是否必填
PAGE_FIELDS = {"id": 1, "code": 1, "title": 1, "session": 1, "session_id": 0, "sent_alone": 0, "generated_at": 0,
               "intro": 0, "decisions": 0, "actions": 0, "notices": 0}
DECISION_FIELDS = {"no": 1, "title": 1, "group": 0, "deadline": 0, "what": 1, "now": 1, "controls": 1, "blocks": 0,
                   "draft": 0, "reason": 1, "if_skip": 0, "excludes": 0, "links": 0}
CONTROL_FIELDS = {"name": 1, "type": 1, "category": 1, "options": 1, "recommend": 1, "preselect": 0, "blocks": 0}
OPTION_ROWS = {"do": "做法", "pros": "好处", "cons": "代价", "outcome": "会发生什么"}
OPTION_FIELDS = {"id": 1, "name": 1, "do": 0, "pros": 0, "cons": 0, "outcome": 0, "facts": 0}
ACTION_FIELDS = {"no": 1, "title": 1, "do": 1, "where": 1, "deadline": 0, "links": 0}
NOTICE_FIELDS = {"no": 1, "title": 1, "text": 1, "blocks": 0, "links": 0}
LINK_FIELDS = {"text": 1, "url": 1}
BLOCK_FIELDS = {
    "compare": {"type": 1, "title": 0, "rows": 1},
    "diff": {"type": 1, "title": 0, "before": 1, "after": 1},
    "bars": {"type": 1, "title": 0, "rows": 1},
    "flow": {"type": 1, "title": 0, "flows": 1},
    "html": {"type": 1, "title": 0, "html": 1},
    "image": {"type": 1, "title": 0, "path": 1, "alt": 1},
}
PER_OPTION = {"compare", "bars", "flow"}
BLOCK_TITLES = {"compare": "逐项对比", "diff": "改前 / 改后", "bars": "数字对比",
                "flow": "步骤对比", "html": "示意", "image": "截图"}
# 这些字段不是一段文字，各自单独校验
STRUCTURED = {"decisions", "actions", "notices", "controls", "options", "blocks", "links", "rows", "flows", "values",
              "preselect", "now", "intro", "recommend", "facts", "sent_alone"}

SECRET_PATTERNS = [
    (r"(?<![A-Za-z0-9])sk-[A-Za-z0-9_-]{6,}", "sk- 开头的密钥"),
    (r"(?:gh[pousr]_|github_pat_)[A-Za-z0-9_]{6,}", "GitHub token"),
    (r"(?:AKIA|ASIA)[0-9A-Z]{8,}", "AWS 密钥"),
    (r"xox[a-z]-[A-Za-z0-9-]{6,}", "Slack token"),
    (r"BEGIN (?:[A-Z]+ )*PRIVATE KEY", "私钥"),
    (r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}", "JWT"),
    (r"LTAI[0-9A-Za-z]{12,}", "阿里云 AccessKey"),
    (r"AIza[\w-]{30,}", "Google API key"),
    (r"glpat-[\w-]{10,}", "GitLab token"),
    (r"npm_\w{30,}", "npm token"),
    # 键名后跟一个没打码的值：password=x、"token": "x"、MYSQL_PASSWORD：x、pass x1；只有键名没有值的不拦
    (r"(?i)(?<![A-Za-z0-9?&])(?:[A-Za-z0-9]+[_-])*(?:password|passwd|pass|pwd|secret|token|api[_-]?key"
     r"|access[_-]?(?:token|key)|app[_-]?secret)(?![A-Za-z0-9])"
     r"(?:\s*[\"']?\s*[=:：]\s*[\"']?\s*|\s+(?=[!-~]*\d))(?![*\"'])(?![!-~]*\*\*)[!-~]{3,}", "口令或 token"),
    (r"(?:密码|口令)\s*(?:是|为)?\s*[=:：]?\s*(?![*])[!-~]{3,}", "口令（密码：xxx）"),
    (r"(?i)\b(?:bearer|basic)\s+[A-Za-z0-9._~+/=-]{8,}", "Authorization 头"),
    (r"://[^\s/:@]+:[^\s/@*]+@", "带口令的连接串"),
    (r"\w+:[^@\s*]+@tcp\(", "带口令的连接串"),
    (r"(?i)(?:\bmysql\w*|\s-u\S*)[^\n]*?\s-p[^\s*-]\S*", "命令行口令（-p）"),
    (r"(?i)(?:[?&#]|%3f|%26|%23)p=", "带 ?p= 的链接"),
]
# 飞书 applink 的 token 参数是打开会话用的，不是口令
APPLINK_TOKEN = re.compile(r"(?i)(applink\.(?:feishu\.cn|larksuite\.com)/[^\s\"'<>]*?[?&])token=")
EMAIL = re.compile(r"(?<![A-Za-z0-9._%+*-])[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")


class DataError(Exception):
    def __init__(self, errors):
        super().__init__("\n".join(errors))
        self.errors = errors


# ---------- 校验 ----------

def is_text(val):
    return isinstance(val, str) and bool(val.strip())


def check_fields(obj, spec, where, errs):
    if not isinstance(obj, dict):
        errs.append(f"{where}：应该是对象")
        return False
    for key in obj:
        if key not in spec:
            errs.append(f"{where} 字段 {key}：不认识的字段")
    for key, required in spec.items():
        val = obj.get(key)
        if val is None or (isinstance(val, str) and not val.strip()):
            if required:
                errs.append(f"{where} 字段 {key}：必填，缺失或为空")
        elif key == "no":
            if isinstance(val, bool) or not isinstance(val, (str, int)):
                errs.append(f"{where} 字段 no：应该是文字或整数")
        elif key not in STRUCTURED and not isinstance(val, str):
            errs.append(f"{where} 字段 {key}：应该是一段文字")
    return True


def as_list(obj, key, where, errs, minimum=0):
    val = obj.get(key)
    if val is None:
        return []
    if not isinstance(val, list):
        errs.append(f"{where} 字段 {key}：应该是列表")
        return []
    if len(val) < minimum:
        errs.append(f"{where} 字段 {key}：至少要 {minimum} 个，现在 {len(val)} 个")
    return val


def check_links(item, where, errs):
    for i, link in enumerate(as_list(item, "links", where, errs), 1):
        check_fields(link, LINK_FIELDS, f"{where} 字段 links 第 {i} 个", errs)


def check_block(block, n, where, base_dir, errs):
    """n 是选项个数；整件级的图块对应不到一组选项时 n 为 None。"""
    kind = block.get("type") if isinstance(block, dict) else None
    if not isinstance(kind, str) or kind not in BLOCK_FIELDS:
        errs.append(f"{where} 字段 type：应该是 {'、'.join(BLOCK_FIELDS)} 之一")
        return
    if kind in PER_OPTION and n is None:
        errs.append(f"{where}：{kind} 要对应一组选项，写在那一组 controls 的 blocks 里")
        return
    check_fields(block, BLOCK_FIELDS[kind], where, errs)
    if kind in ("compare", "bars"):
        spec = {"label": 1, "values": 1} if kind == "compare" else {"label": 1, "values": 1, "unit": 1}
        for i, row in enumerate(as_list(block, "rows", where, errs, 1), 1):
            at = f"{where} 字段 rows 第 {i} 行"
            if not check_fields(row, spec, at, errs):
                continue
            vals = as_list(row, "values", at, errs)
            if len(vals) != n:
                errs.append(f"{at} 字段 values：要和选项一样多（{n} 个），现在 {len(vals)} 个")
            for v in vals:
                if kind == "compare" and not is_text(v):
                    errs.append(f"{at} 字段 values：每格应该是文字，不能为空")
                if kind == "bars" and (isinstance(v, bool) or not isinstance(v, (int, float))
                                       or not math.isfinite(v) or v < 0):
                    errs.append(f"{at} 字段 values：应该是不小于 0 的数字")
    elif kind == "flow":
        flows = as_list(block, "flows", where, errs)
        if len(flows) != n:
            errs.append(f"{where} 字段 flows：要和选项一样多（{n} 条），现在 {len(flows)} 条")
        for flow in flows:
            if not isinstance(flow, list) or not flow or not all(is_text(s) for s in flow):
                errs.append(f"{where} 字段 flows：每条应该是不为空的文字列表")
    elif kind == "image" and isinstance(block.get("path"), str):
        path = image_path(block["path"], base_dir)
        if os.path.splitext(path)[1].lower() not in IMAGE_TYPES:
            errs.append(f"{where} 字段 path：只支持 {'、'.join(IMAGE_TYPES)}")
        elif not os.path.isfile(path):
            errs.append(f"{where} 字段 path：文件不存在 {block['path']}")


def check_control(ctl, where, base_dir, errs):
    if not check_fields(ctl, CONTROL_FIELDS, where, errs):
        return
    cat = ctl.get("category")
    if cat is not None and (not isinstance(cat, str) or cat not in CATEGORIES):
        errs.append(f"{where} 字段 category：只能是一个值，{'、'.join(CATEGORIES)} 之一（合并、发布、开开关分成几组写）")
    kind = ctl.get("type")
    if kind is not None and kind not in ("radio", "check"):
        errs.append(f"{where} 字段 type：应该是 radio 或 check")
    options = as_list(ctl, "options", where, errs, 2)
    ids, shapes = [], []
    for i, opt in enumerate(options, 1):
        at = f"{where} 字段 options 第 {i} 个"
        if not check_fields(opt, OPTION_FIELDS, at, errs):
            continue
        if opt.get("id") in ids:
            errs.append(f"{at} 字段 id：和前面的选项重复")
        ids.append(opt.get("id"))
        facts = opt.get("facts")
        if facts is not None and not (isinstance(facts, dict) and facts and all(is_text(v) for v in facts.values())):
            errs.append(f"{at} 字段 facts：应该是「维度: 文字」的对象，不能为空")
            facts = None
        # 并排的卡片要一行对一行，所以同一组选项写的维度要一样
        shape = [OPTION_ROWS[k] for k in OPTION_ROWS if opt.get(k)] + list(facts or {})
        if shapes and shape != shapes[0]:
            errs.append(f"{at}：写的维度（{'、'.join(shape) or '没有'}）和第 1 个选项（{'、'.join(shapes[0]) or '没有'}）不一样")
        shapes.append(shape)
    rec = ctl.get("recommend")
    if rec is not None:
        if kind == "check":
            if not isinstance(rec, list):
                errs.append(f"{where} 字段 recommend：多选写成选项 id 的列表，没有建议写 []")
                rec = []
        else:
            rec = [rec]
        for r in rec:
            if r not in ids:
                errs.append(f"{where} 字段 recommend：{r} 不是任何选项的 id")
    pre = ctl.get("preselect")
    if pre is not None and not isinstance(pre, bool):
        errs.append(f"{where} 字段 preselect：应该是 true 或 false")
    elif pre and (not isinstance(cat, str) or cat not in PRESELECT_OK):
        errs.append(f"{where} 字段 preselect：category 是 {cat} 的不能预选，只有 reversible 可以")
    elif pre and not rec:
        errs.append(f"{where} 字段 preselect：没有建议项，不能预选")
    for i, block in enumerate(as_list(ctl, "blocks", where, errs), 1):
        check_block(block, len(options), f"{where} 字段 blocks 第 {i} 个", base_dir, errs)


def check_text_or_list(obj, key, where, errs):
    val = obj.get(key)
    if val is not None and not isinstance(val, str) and not (isinstance(val, list) and val and all(map(is_text, val))):
        errs.append(f"{where} 字段 {key}：应该是一段文字，或短句的列表")


def check_decision(item, where, base_dir, errs):
    if not check_fields(item, DECISION_FIELDS, where, errs):
        return
    check_text_or_list(item, "now", where, errs)
    controls = as_list(item, "controls", where, errs, 1)
    names = []
    for i, ctl in enumerate(controls, 1):
        name = ctl.get("name") if isinstance(ctl, dict) else None
        at = f"{where} 第 {i} 组" + (f"「{name}」" if name else "")
        check_control(ctl, at, base_dir, errs)
        if name in names:
            errs.append(f"{at} 字段 name：和前面的组重复")
        names.append(name)
    only = controls[0] if len(controls) == 1 and isinstance(controls[0], dict) else {}
    n = len(only["options"]) if isinstance(only.get("options"), list) else None
    for i, block in enumerate(as_list(item, "blocks", where, errs), 1):
        check_block(block, n, f"{where} 字段 blocks 第 {i} 个", base_dir, errs)
    check_links(item, where, errs)


def scan_text(text, where, errs):
    # 内嵌图片的 base64 会碰巧匹配密钥前缀，先去掉
    text = re.sub(r"data:image/[^\s\"']*", "", html.unescape(text))
    text = APPLINK_TOKEN.sub(r"\1", text)
    for pattern, name in SECRET_PATTERNS:
        if re.search(pattern, text):
            errs.append(f"{where}：疑似{name}，删掉或打码")
    if EMAIL.search(text):
        errs.append(f"{where}：有完整邮箱地址，打码成 x***@y.com")


def scan(obj, where, errs):
    if isinstance(obj, str):
        scan_text(obj, where, errs)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            scan_text(k, where, errs)
            scan(v, f"{where} 字段 {k}", errs)
    elif isinstance(obj, list):
        for i, v in enumerate(obj, 1):
            scan(v, f"{where} 第 {i} 个", errs)


def validate(data, base_dir="."):
    errs = []
    if not check_fields(data, PAGE_FIELDS, "页面", errs):
        raise DataError(errs)
    check_text_or_list(data, "intro", "页面", errs)
    if data.get("sent_alone") is not None and not isinstance(data["sent_alone"], bool):
        errs.append("页面 字段 sent_alone：应该是 true 或 false")
    if not data.get("decisions") and not data.get("notices"):
        errs.append("页面：decisions 和 notices 至少要有一个（汇报页只放 notices）")
    scan({k: v for k, v in data.items() if k not in ("decisions", "actions", "notices")}, "页面", errs)
    seen = {}
    for key, label, spec in (("decisions", "要选的", DECISION_FIELDS), ("actions", "要动手的", ACTION_FIELDS),
                             ("notices", "告知的", NOTICE_FIELDS)):
        for i, item in enumerate(as_list(data, key, "页面", errs), 1):
            no = item.get("no") if isinstance(item, dict) else None
            where = f"{label}第 {i} 件" + (f"（编号 {no}）" if no is not None else "")
            if key == "decisions":
                check_decision(item, where, base_dir, errs)
            elif check_fields(item, spec, where, errs):
                check_links(item, where, errs)
                for j, block in enumerate(as_list(item, "blocks", where, errs), 1):
                    check_block(block, None, f"{where} 字段 blocks 第 {j} 个", base_dir, errs)
            scan(item, where, errs)
            if no is not None:
                if str(no) in seen:
                    errs.append(f"{where} 字段 no：和{seen[str(no)]}重复")
                seen.setdefault(str(no), where)
    if errs:
        raise DataError(errs)


# ---------- 文本 ----------

def esc(text):
    return html.escape(str(text), quote=True)


def inline(text):
    """转义后只认行内 `代码` 和 **加粗**。"""
    out = []
    for part in re.split(r"(`[^`\n]+`)", str(text)):
        if len(part) > 2 and part[0] == part[-1] == "`":
            out.append(f"<code>{esc(part[1:-1])}</code>")
        else:
            out.append(re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", esc(part)).replace("\n", "<br>"))
    return "".join(out)


def plain(text):
    """答复文字用：去掉标记和换行。"""
    text = re.sub(r"`([^`\n]+)`", r"\1", str(text))
    return re.sub(r"\s+", " ", re.sub(r"\*\*(.+?)\*\*", r"\1", text)).strip()


def links_html(item):
    out = []
    for link in item.get("links") or []:
        url = link["url"].strip()
        if re.fullmatch(r"(?i)(?:https?|claude)://[^\s\x00-\x1f]+", url):
            out.append(f'<a href="{esc(url)}" target="_blank" rel="noopener noreferrer">{inline(link["text"])}</a>')
        else:
            out.append(f"<span>{inline(link['text'])}（{esc(url)}）</span>")
    return f'<p class="links">{"".join(out)}</p>' if out else ""


# ---------- html 图块清洗 ----------

class Cleaner(HTMLParser):
    TAGS = set("""div span p br hr b strong i em u s small sub sup code pre ul ol li dl dt dd h3 h4 h5 h6 table thead
        tbody tfoot tr td th caption colgroup col img figure figcaption blockquote svg g path rect circle ellipse line
        polyline polygon text tspan defs marker lineargradient radialgradient stop clippath mask pattern use image
        desc""".split())
    VOID = {"br", "hr", "img", "col"}
    # 连内容一起丢；其余不认识的标签只丢标签、留文字
    DROP = {"script", "style", "iframe", "object", "template", "noscript", "foreignobject", "textarea", "title",
            "math", "xmp", "noembed", "noframes", "plaintext", "select", "video", "audio", "canvas"}
    ATTRS = set("""style id width height viewbox preserveaspectratio xmlns x y x1 y1 x2 y2 cx cy r rx ry d points dx dy
        transform fill fill-opacity fill-rule stroke stroke-width stroke-dasharray stroke-linecap stroke-linejoin
        stroke-opacity opacity font-size font-weight font-family text-anchor dominant-baseline letter-spacing
        marker-start marker-mid marker-end markerwidth markerheight markerunits orient refx refy offset stop-color
        stop-opacity gradientunits gradienttransform patternunits patterntransform clip-path mask colspan rowspan
        align valign alt title role aria-label""".split())
    LINKS = {"href", "xlink:href", "src"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.stack, self.dropping = [], [], []

    def attrs_html(self, tag, attrs):
        kept = []
        for name, value in attrs:
            value = value or ""
            flat = re.sub(r"[\s\x00-\x20]", "", value).lower()
            if name in self.LINKS:
                if not (re.fullmatch(r"#[\w-]+", flat)
                        or (tag in ("img", "image") and re.match(r"data:image/(png|jpeg|gif|webp);base64,", flat))):
                    continue
            elif name not in self.ATTRS or "javascript:" in flat:
                continue
            elif name == "style" and re.search(r"url\(|expression\(|@import|image-set|position:|\\|/\*", flat):
                continue
            elif "url(" in flat and not re.fullmatch(r"url\(#[\w-]+\)", flat):
                continue
            elif name == "id" and flat.startswith("dp-"):
                continue
            kept.append(f' {name}="{esc(value)}"')
        return "".join(kept)

    def handle_starttag(self, tag, attrs):
        if self.dropping or tag in self.DROP:
            if tag in self.DROP:
                self.dropping.append(tag)
            return
        if tag not in self.TAGS:
            return
        self.out.append(f"<{tag}{self.attrs_html(tag, attrs)}>")
        if tag not in self.VOID:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self.VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if self.dropping:
            if tag == self.dropping[-1]:
                self.dropping.pop()
            return
        # 多余的闭合标签不输出，免得把外层容器关掉
        if tag in self.stack:
            while True:
                top = self.stack.pop()
                self.out.append(f"</{top}>")
                if top == tag:
                    break

    def handle_data(self, data):
        if not self.dropping:
            self.out.append(html.escape(data, quote=False))


def clean_html(source):
    cleaner = Cleaner()
    cleaner.feed(source)
    cleaner.close()
    return "".join(cleaner.out) + "".join(f"</{t}>" for t in reversed(cleaner.stack))


# ---------- 差异图块 ----------

def image_path(path, base_dir):
    path = os.path.expanduser(path)
    return path if os.path.isabs(path) else os.path.join(base_dir, path)


def diff_pair(before, after):
    """按字比较：中文一字一个单位，英文和数字按词。返回 (改前, 改后) 的 HTML。"""
    a, b = (re.findall(r"[A-Za-z0-9_]+|\s+|.", t, re.S) for t in (before, after))
    ops = []
    codes = difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
    for n, (op, i1, i2, j1, j2) in enumerate(codes):
        # 夹在两段改动中间的单个相同字并进改动，否则红绿太碎看不清
        same = op == "equal" and not (0 < n < len(codes) - 1 and i2 - i1 == 1)
        if ops and ops[-1][0] == same:
            ops[-1][2], ops[-1][4] = i2, j2
        else:
            ops.append([same, i1, i2, j1, j2])
    sides = []
    for tokens, tag, lo, hi in ((a, "del", 1, 2), (b, "ins", 3, 4)):
        out = []
        for op in ops:
            chunk = esc("".join(tokens[op[lo]:op[hi]])).replace("\n", "<br>")
            if chunk:
                out.append(chunk if op[0] else f"<{tag}>{chunk}</{tag}>")
        sides.append("".join(out))
    return sides


def common_steps(x, y):
    """最长公共子序列。"""
    table = [[[] for _ in range(len(y) + 1)] for _ in range(len(x) + 1)]
    for i, s in enumerate(x):
        for j, t in enumerate(y):
            table[i + 1][j + 1] = table[i][j] + [s] if s == t else max(table[i][j + 1], table[i + 1][j], key=len)
    return table[-1][-1]


def flow_marks(flows):
    """每条步骤链 → [(步骤, 是否和别的选项不同)]。"""
    common = flows[0]
    for flow in flows[1:]:
        common = common_steps(common, flow)
    marked = []
    for flow in flows:
        rest, row = list(common), []
        for step in flow:
            same = bool(rest) and rest[0] == step
            if same:
                rest.pop(0)
            row.append((step, not same))
        marked.append(row)
    return marked


def cell_marks(values):
    """一行各格的标记：全相同 same；少数派 diff；多数派不标；没有多数派全标 each。"""
    counts = Counter(v.strip() for v in values).most_common()
    if len(counts) == 1:
        return ["same"] * len(values)
    if counts[0][1] == counts[1][1]:
        return ["each"] * len(values)
    return ["" if v.strip() == counts[0][0] else "diff" for v in values]


def letter(i):
    return chr(65 + i) if i < 26 else str(i + 1)


def recommended(ctl):
    return ctl["recommend"] if ctl["type"] == "check" else [ctl["recommend"]]


def opt_label(ctl, i):
    opt = ctl["options"][i]
    rec = '<span class="rec">建议</span>' if opt["id"] in recommended(ctl) else ""
    return f'<span class="let">{letter(i)}</span><span class="on-name">{inline(opt["name"])}</span>{rec}'


def render_block(block, ctl, base_dir):
    kind = block["type"]
    opts = ctl["options"] if ctl else []
    if kind == "compare":
        head = "".join(f'<th><div class="ol">{opt_label(ctl, i)}</div></th>' for i in range(len(opts)))
        body = ""
        for row in block["rows"]:
            marks = cell_marks(row["values"])
            cells = "".join(f'<td class="{m}">{inline(v)}</td>' for v, m in zip(row["values"], marks))
            body += f'<tr class="{"allsame" if marks[0] == "same" else ""}"><th>{inline(row["label"])}</th>{cells}</tr>'
        content = (f'<div class="scroll"><table class="cmp" style="min-width:{80 + 120 * len(opts)}px">'
                   f'<thead><tr><th></th>{head}</tr></thead><tbody>{body}</tbody></table></div>')
    elif kind == "diff":
        before, after = diff_pair(block["before"], block["after"])
        content = (f'<div class="dif"><div><h5>改前</h5><p>{before}</p></div>'
                   f'<div><h5>改后</h5><p>{after}</p></div></div>')
    elif kind == "bars":
        content = ""
        for row in block["rows"]:
            top = max(row["values"]) or 1
            bars = ""
            for i, v in enumerate(row["values"]):
                rec = " isrec" if opts[i]["id"] in recommended(ctl) else ""
                bars += (f'<div class="bar{rec}"><div class="ol">{opt_label(ctl, i)}</div><div class="track">'
                         f'<i style="width:{v / top * 100:.2f}%"></i></div>'
                         f'<b>{v:,} {esc(row["unit"])}</b></div>')
            content += f'<div class="bars"><h5>{inline(row["label"])}</h5>{bars}</div>'
    elif kind == "flow":
        content = ""
        for i, row in enumerate(flow_marks(block["flows"])):
            steps = "".join(f'<li class="{"diff" if d else "same"}">{inline(s)}</li>' for s, d in row)
            content += f'<div class="flow"><div class="ol">{opt_label(ctl, i)}</div><ol>{steps}</ol></div>'
    elif kind == "html":
        content = f'<div class="scroll raw">{clean_html(block["html"])}</div>'
    else:
        path = image_path(block["path"], base_dir)
        with open(path, "rb") as f:
            code = base64.b64encode(f.read()).decode()
        mime = IMAGE_TYPES[os.path.splitext(path)[1].lower()]
        content = f'<img src="data:image/{mime};base64,{code}" alt="{esc(block["alt"])}">'
    key = {"compare": "黄底的格子各选项不同，变淡的行各选项相同", "flow": "黄底的步骤各选项不同"}.get(kind)
    note = f"<small>{key}</small>" if key else ""
    title = inline(block.get("title") or BLOCK_TITLES[kind])
    return f'<figure class="blk b-{kind}"><figcaption>{title}{note}</figcaption>{content}</figure>'


def render_blocks(blocks, ctl, base_dir, per_option):
    out = "".join(render_block(b, ctl, base_dir) for b in blocks or [] if (b["type"] in PER_OPTION) == per_option)
    return f'<div class="blks">{out}</div>' if out else ""


# ---------- 整页 ----------

def line(label, body):
    return f'<div class="line"><em>{label}</em><div>{body}</div></div>'


def option_rows(opt):
    return [(OPTION_ROWS[k], opt[k]) for k in OPTION_ROWS if opt.get(k)] + list((opt.get("facts") or {}).items())


def render_control(ctl, ci, base_dir):
    cat, opts = ctl["category"], ctl["options"]
    tags = f'<span class="tag c-{cat}">{CATEGORIES[cat]}</span>'
    if ctl["type"] == "check":
        tags += '<span class="tag c-rule">可多选</span>'
    if ctl.get("preselect"):
        tags += '<span class="tag pre">已按建议预选，可改</span>'
    rows = [option_rows(o) for o in opts]
    depth = len(rows[0])
    marks = [cell_marks([r[k][1] for r in rows]) for k in range(depth)]
    cards = ""
    for i, opt in enumerate(opts):
        cells = "".join(f'<div class="f {marks[k][i]}"><em>{inline(label)}</em>{inline(v)}</div>'
                        for k, (label, v) in enumerate(rows[i]))
        cards += (f'<div class="opt" role="button" tabindex="0" aria-pressed="false" data-opt="{esc(opt["id"])}">'
                  f'<div class="oh"><i class="box"></i><div class="ol">{opt_label(ctl, i)}</div></div>{cells}</div>')
    kind = "rich" if depth else "compact"
    return (f'<div class="ctl {kind} t-{ctl["type"]}" data-ctl="{ci}"><h4>{inline(ctl["name"])}{tags}</h4>'
            f'{render_blocks(ctl.get("blocks"), ctl, base_dir, False)}'
            f'<div class="opts" style="--n:{min(len(opts), 4)};--r:{depth + 1}">{cards}</div>'
            f'{render_blocks(ctl.get("blocks"), ctl, base_dir, True)}</div>')


def intro_html(intro):
    if not intro:
        return ""
    if isinstance(intro, str):
        return f'<div class="intro"><p>{inline(intro)}</p></div>'
    return '<div class="intro"><ul>' + "".join(f"<li>{inline(t)}</li>" for t in intro) + "</ul></div>"


def render_decision(item, idx, base_dir):
    controls = item["controls"]
    due = f'<span class="tag due">期限 {inline(item["deadline"])}</span>' if item.get("deadline") else ""
    now = item["now"]
    if isinstance(now, str):
        now = inline(now)
    else:
        # 短句多时排两列，免得选项被推到屏幕外
        cls = ' class="two"' if len(now) >= 5 and max(map(len, now)) <= 34 else ""
        now = f"<ul{cls}>" + "".join(f"<li>{inline(n)}</li>" for n in now) + "</ul>"
    draft = ""
    if item.get("draft"):
        # 有对外发消息的选择时默认展开，不读草稿选不了
        is_open = " open" if any(c["category"] == "outbound" for c in controls) else ""
        draft = f'<details class="draft"{is_open}><summary>消息草稿</summary><p>{inline(item["draft"])}</p></details>'
    only = controls[0] if len(controls) == 1 else None
    tail = line("建议理由", inline(item["reason"]))
    for key, label in (("if_skip", "不选会怎样"), ("excludes", "不在这次里")):
        if item.get(key):
            tail += line(label, inline(item[key]))
    ctls = "".join(render_control(c, i, base_dir) for i, c in enumerate(controls))
    return (
        f'<section class="dec" id="dp-d{idx}" data-idx="{idx}">'
        f'<h3><span class="no">{esc(item["no"])}</span>{inline(item["title"])}{due}</h3>'
        f'{line("要做什么", inline(item["what"]))}{line("现状", now)}'
        f'{render_blocks(item.get("blocks"), only, base_dir, False)}{ctls}'
        f'{render_blocks(item.get("blocks"), only, base_dir, True)}{draft}{tail}{links_html(item)}'
        '<label class="note"><em>我自己写</em><textarea rows="1" placeholder="选了也可以附一句；都不合适就直接写"></textarea></label>'
        "</section>")


def render_plain(item, idx, prefix, fields, base_dir, source):
    rows = "".join(line(label, inline(item[k])) for k, label in fields if item.get(k))
    blocks = render_blocks(item.get("blocks"), None, base_dir, False)
    return (f'<section class="pl" id="dp-{prefix}{idx}"><h3><span class="no">{esc(item["no"])}</span>'
            f'{inline(item["title"])}{source}</h3>{rows}{blocks}{links_html(item)}</section>')


def js_json(obj):
    text = json.dumps(obj, ensure_ascii=False)
    for ch in "<>&  ":
        text = text.replace(ch, "\\u%04x" % ord(ch))
    return text


def toc_recommend(item):
    """目录里的建议：各组建议的选项名，相同的只写一次。"""
    out = []
    for ctl in item["controls"]:
        names = [o["name"] for o in ctl["options"] if o["id"] in recommended(ctl)]
        if ctl["type"] == "check":
            names = [f"勾 {len(names)} / {len(ctl['options'])} 个"] if names else []
        out += names
    return "建议 " + inline(" ／ ".join(dict.fromkeys(out))) if out else "没有建议"


def page_data(sources):
    """sources: [数据, ...]。合成页的 id 由各份 id 拼成，选择按它存。"""
    return {
        "id": "+".join(d["id"] for d in sources),
        # 同一个 id 换了内容时，旧的选择不带过来
        "hash": hashlib.sha256(json.dumps(sources, sort_keys=True).encode()).hexdigest()[:12],
        "sources": [{"code": plain(d["code"]), "title": plain(d["title"])} for d in sources],
        "items": [{"src": si, "no": str(d["no"]), "title": plain(d["title"]), "controls": [
            {"name": plain(c["name"]), "type": c["type"], "pre": recommended(c) if c.get("preselect") else [],
             "options": [{"id": o["id"], "name": plain(o["name"]), "do": plain(o.get("do") or "")} for o in c["options"]]}
            for c in d["controls"]]} for si, data in enumerate(sources) for d in data.get("decisions") or []],
    }


def render(data, base_dir="."):
    validate(data, base_dir)
    return render_sources([(data, base_dir)])


def render_merge(sources, title, names=None):
    """合成页：sources 是 [(数据, 数据所在目录), ...]，每份一个分组，答复按份分块。names 是各份的文件名，报错时用。"""
    if not sources:
        raise DataError(["合成页至少要一份数据"])
    errs = []
    if not is_text(title):
        errs.append("合成页：--title 必填")
    else:
        scan_text(title, "合成页 --title", errs)
    for i, (data, base_dir) in enumerate(sources, 1):
        label = names[i - 1] if names else f"第 {i} 份数据（{data.get('id') if isinstance(data, dict) else None}）"
        try:
            validate(data, base_dir)
        except DataError as e:
            errs += [f"{label}：{x}" for x in e.errors]
            continue
        if not is_text(data.get("session_id")):
            errs.append(f"{label}：合成时 session_id 必填，大总管按它把答复转回会话")
        if not data.get("decisions") and not data.get("actions"):
            errs.append(f"{label}：只有 notices，是汇报页，不交大总管合成，自己出页、链接发在自己会话")
    if errs:
        raise DataError(errs)
    return render_sources(sources, title)


def render_sources(sources, merged_title=None):
    merged = merged_title is not None
    datas = [d for d, _ in sources]
    n_dec = sum(len(d.get("decisions") or []) for d in datas)
    n_act = sum(len(d.get("actions") or []) for d in datas)
    n_note = sum(len(d.get("notices") or []) for d in datas)
    toc = body = rest = act = note = ""
    di = ai = ni = 0
    for data, base_dir in sources:
        decisions, actions, notices = (data.get(k) or [] for k in ("decisions", "actions", "notices"))
        source = ""
        if merged:
            alone = '<span class="tag pre">已单独发过链接</span>' if data.get("sent_alone") else ""
            head = f'{inline(data["title"])}（来自 {inline(data["session"])}，{esc(data["code"])}）{alone}'
            source = f'<span class="from">来自 {inline(data["session"])}</span>'
            if decisions or not n_dec:
                toc += f'<p class="src">{head}</p>'
            if decisions:
                body += (f'<h2 class="grp">{head}<small>{len(decisions)} 件</small></h2>'
                         + intro_html(data.get("intro")))
        group = None
        for d in decisions:
            if d.get("group") and d["group"] != group:
                count = sum(1 for x in decisions if x.get("group") == d["group"])
                toc += f'<p>{inline(d["group"])}</p>'
                body += f'<h2 class="grp{" sub" if merged else ""}">{inline(d["group"])}<small>{count} 件</small></h2>'
            group = d.get("group")
            due = f'<span class="tag due">{inline(d["deadline"])}</span>' if d.get("deadline") else ""
            toc += (f'<a href="#dp-d{di}" data-toc="{di}"><span class="no">{esc(d["no"])}</span>'
                    f'<span class="tt">{inline(d["title"])}{due}</span><span class="tr">{toc_recommend(d)}</span>'
                    f'<span class="ts"></span></a>')
            body += render_decision(d, di, base_dir)
            di += 1
        for it in actions:
            due = f"期限 {inline(it['deadline'])}" if it.get("deadline") else ""
            rest += (f'<a href="#dp-a{ai}"><span class="no">{esc(it["no"])}</span><span class="tt">{inline(it["title"])}'
                     f'</span><span class="tr">{due}</span><span class="ts">要动手</span></a>')
            act += render_plain(it, ai, "a", (("do", "做什么"), ("where", "在哪做"), ("deadline", "期限")),
                                base_dir, source)
            ai += 1
        for it in notices:
            if not n_dec:
                # 汇报页：目录列告知的每一件
                toc += (f'<a href="#dp-n{ni}"><span class="no">{esc(it["no"])}</span><span class="tt">'
                        f'{inline(it["title"])}</span><span class="tr"></span><span class="ts">告知</span></a>')
            note += render_plain(it, ni, "n", (("text", "内容"),), base_dir, source)
            ni += 1
    if n_note and n_dec:
        rest += ('<a href="#dp-notices"><span></span><span class="tt">只是告知的 '
                 f'{n_note} 件</span><span class="tr"></span><span class="ts">不用答</span></a>')
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    if merged:
        title, meta = merged_title, f"合成 {len(datas)} 份 · 生成于 {esc(now)}"
        intro, back = "", "选完点右边，把文字贴回发你这个链接的会话"
    else:
        data = datas[0]
        title, intro = data["title"], intro_html(data.get("intro"))
        meta = (f'{esc(data["code"])} · 来自会话「{inline(data["session"])}」 · '
                f'生成于 {esc(data.get("generated_at") or now)}')
        back = f'选完点右边，把文字贴回会话「{inline(data["session"])}」'
    bar = ('<div id="dp-bar"><textarea id="dp-manual" hidden readonly></textarea><div><span id="dp-count"></span>'
           f'<span id="dp-msg">{back}</span><button id="dp-copy" type="button">复制答复</button></div></div>')
    values = {
        "INTRO": intro, "META": meta,
        "TITLE": inline(title), "TITLE_TEXT": esc(plain(title)),
        "N": str(n_dec), "M": str(n_act), "K": str(n_note),
        "TOC": f'<div class="toc">{toc}</div>' + (f'<div class="toc rest">{rest}</div>' if rest else ""),
        "DECISIONS": f"<h2>要你选的 {n_dec} 件</h2>{body}" if n_dec else "",
        "ACTIONS": f'<h2>要你动手的 {n_act} 件</h2>{act}' if act else "",
        # 汇报页没有要选的，告知的默认展开，也不要复制答复
        "NOTICES": (f'<details id="dp-notices"{"" if n_dec else " open"}><summary>只是告知的 {n_note} 件</summary>'
                    f'{note}</details>') if note else "",
        "BAR": bar if n_dec else "",
        "DATA": js_json(page_data(datas)), "LOGIC": LOGIC_JS, "UI": UI_JS, "CSS": CSS,
    }
    # 一次替换完，数据里碰巧出现占位符也不会再被替换
    return re.sub(r"@@([A-Z_]+)@@", lambda m: values[m.group(1)], PAGE)


LOGIC_JS = r"""
function initState(page) {
  return page.items.map(function (it) {
    return { note: '', c: it.controls.map(function (c) { return { pick: c.pre.slice(), touched: false }; }) };
  });
}
function cleanNote(note) { return (note || '').trim().replace(/\s*\n+\s*/g, ' / '); }
function pickedCount(st) { return st.c.filter(function (c) { return c.pick.length; }).length; }
function isEmpty(st) { return !pickedCount(st) && !cleanNote(st.note); }
// 一件算已选：每组都有选择，或者一组都没选、但写了附言
function isAnswered(st) { return pickedCount(st) === st.c.length || (!pickedCount(st) && !!cleanNote(st.note)); }
function countAnswered(state) { return state.filter(isAnswered).length; }
function controlText(ctl, cs) {
  var chosen = ctl.options.filter(function (o) { return cs.pick.indexOf(o.id) >= 0; });
  if (!chosen.length) return ctl.name + '=没选';
  var names = chosen.map(function (o) {
    return o.name + (o.do ? '（' + o.do.replace(/[。；;.]+$/, '') + '）' : '');
  });
  return ctl.name + '=' + names.join(' ＋ ') +
    (ctl.type === 'check' && chosen.length < ctl.options.length ? '（其余不勾）' : '') +
    (ctl.pre.length && !cs.touched ? '（预选没改）' : '');
}
// 每份数据一块，块的格式和单页答复一样，合成页按块原样转回各会话
function buildAnswer(page, state) {
  var blocks = [];
  page.sources.forEach(function (src, si) {
    var lines = ['[' + src.code + ' ' + src.title + '] 决定页答复'], skipped = [], has = false;
    page.items.forEach(function (it, i) {
      if (it.src !== si) return;
      has = true;
      var st = state[i], note = cleanNote(st.note), head = it.no + ' ' + it.title;
      if (isEmpty(st)) { skipped.push(head); return; }
      var parts = pickedCount(st)
        ? it.controls.map(function (c, k) { return controlText(c, st.c[k]); }).concat(note ? ['附言：' + note] : [])
        : ['没选选项，我自己写：' + note];
      lines.push(head + '｜' + parts.join('；'));
    });
    if (!has) return;
    if (skipped.length) lines.push('没选：' + skipped.join('、'));
    blocks.push(lines.join('\n'));
  });
  return blocks.join('\n\n');
}
"""

UI_JS = r"""
(function () {
  var page = JSON.parse(document.getElementById('dp-data').textContent);
  // 页面可能被放进 iframe，不靠地址栏的 # 跳转
  document.querySelectorAll('a[href^="#dp-"]').forEach(function (a) {
    a.addEventListener('click', function (e) {
      var el = document.getElementById(a.getAttribute('href').slice(1));
      if (!el) return;
      e.preventDefault();
      if (el.tagName === 'DETAILS') el.open = true;
      el.scrollIntoView({ block: 'start' });
    });
  });
  if (!page.items.length) return;
  var key = 'decision-page:' + page.id, state = initState(page);
  try {
    var saved = JSON.parse(localStorage.getItem(key));
    if (saved && saved.hash === page.hash) state = saved.state;
  } catch (e) {}
  function save() {
    try { localStorage.setItem(key, JSON.stringify({ hash: page.hash, state: state })); } catch (e) {}
  }
  var secs = [].slice.call(document.querySelectorAll('.dec'));
  function status(i) {
    var st = state[i], n = pickedCount(st), total = st.c.length;
    if (!n) return cleanNote(st.note) ? '已写' : '没选';
    if (n < total) return '选了 ' + n + ' / ' + total + ' 组';
    var untouched = st.c.every(function (c, k) { return page.items[i].controls[k].pre.length && !c.touched; });
    var head = untouched ? '预选' : '已选';
    if (total > 1 || page.items[i].controls[0].type === 'check') return head;
    var k = page.items[i].controls[0].options.map(function (o) { return o.id; }).indexOf(st.c[0].pick[0]);
    return head + ' ' + String.fromCharCode(65 + k);
  }
  function paint() {
    secs.forEach(function (sec, i) {
      var st = state[i], ok = isAnswered(st);
      sec.classList.toggle('done', ok);
      sec.querySelectorAll('.ctl').forEach(function (box) {
        var pick = st.c[+box.dataset.ctl].pick;
        box.querySelectorAll('.opt').forEach(function (el) {
          var on = pick.indexOf(el.dataset.opt) >= 0;
          el.classList.toggle('on', on);
          el.setAttribute('aria-pressed', on ? 'true' : 'false');
        });
      });
      var row = document.querySelector('[data-toc="' + i + '"]');
      row.classList.toggle('done', ok);
      row.querySelector('.ts').textContent = status(i);
    });
    document.getElementById('dp-count').textContent = '已选 ' + countAnswered(state) + ' / ' + page.items.length;
  }
  secs.forEach(function (sec, i) {
    var ta = sec.querySelector('textarea');
    function grow() { ta.style.height = 'auto'; ta.style.height = ta.scrollHeight + 2 + 'px'; }
    sec.querySelectorAll('.ctl').forEach(function (box) {
      var ci = +box.dataset.ctl, multi = page.items[i].controls[ci].type === 'check';
      function toggle(id) {
        var cs = state[i].c[ci], at = cs.pick.indexOf(id);
        if (at >= 0) cs.pick.splice(at, 1);
        else if (multi) cs.pick.push(id);
        else cs.pick = [id];
        cs.touched = true;
        save(); paint();
      }
      box.querySelectorAll('.opt').forEach(function (el) {
        var down = null;
        el.addEventListener('mousedown', function (e) { down = [e.clientX, e.clientY]; });
        el.addEventListener('click', function (e) {
          // 按住拖动是在选文字，不当成点选
          if (down && Math.abs(e.clientX - down[0]) + Math.abs(e.clientY - down[1]) > 6) return;
          toggle(el.dataset.opt);
        });
        el.addEventListener('keydown', function (e) {
          if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggle(el.dataset.opt); }
        });
      });
    });
    ta.value = state[i].note;
    ta.addEventListener('input', function () { state[i].note = ta.value; save(); paint(); grow(); });
    if (ta.value) grow();
  });
  var msg = document.getElementById('dp-msg'), manual = document.getElementById('dp-manual');
  function done() { manual.hidden = true; msg.textContent = '已复制，贴回会话'; }
  function fallback(text) {
    var ta = document.createElement('textarea'), ok = false;
    ta.value = text;
    ta.style.cssText = 'position:fixed;left:0;top:0;opacity:0';
    document.body.appendChild(ta);
    ta.select();
    try { ok = document.execCommand('copy'); } catch (e) {}
    ta.remove();
    if (ok) return done();
    msg.textContent = '复制不了，请手动复制上面的文字';
    manual.value = text;
    manual.hidden = false;
    manual.focus();
    manual.select();
  }
  document.getElementById('dp-copy').addEventListener('click', function () {
    var text = buildAnswer(page, state);
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(done, function () { fallback(text); });
    } else {
      fallback(text);
    }
  });
  window.addEventListener('keydown', function (e) { if (e.key === 'Escape') manual.hidden = true; });
  paint();
})();
"""

CSS = r"""
:root{color-scheme:light dark;--bg:#f4f5f7;--card:#fff;--fg:#1b1f24;--mut:#5b6470;--line:#d8dce2;--soft:#eef0f3;
--acc:#1a5fd0;--accbg:#e8f0fd;--rec:#0d6b4f;--recfg:#fff;--hot:#a8321a;--diff:#ffe9a8;--difffg:#3d2c00;--diffline:#c99700;
--del:#ffd9d4;--delfg:#8a1c0c;--ins:#cdeeda;--insfg:#0a4d2c;--bar:#9aa4b2}
@media (prefers-color-scheme:dark){:root{--bg:#14171b;--card:#1d2126;--fg:#e6e9ed;--mut:#a0a9b5;--line:#373e47;--soft:#272c33;
--acc:#7fb0ff;--accbg:#1b2b45;--rec:#58c9a0;--recfg:#06251a;--hot:#ff9c86;--diff:#4d3d0c;--difffg:#ffe7a0;--diffline:#b08a1c;
--del:#54211b;--delfg:#ffc4b8;--ins:#14432a;--insfg:#b5f0ce;--bar:#6d7886}}
*{box-sizing:border-box}
html{scroll-padding-bottom:90px}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.6 -apple-system,"PingFang SC","Microsoft YaHei",sans-serif;
overflow-wrap:anywhere;padding:0 20px 110px;-webkit-text-size-adjust:100%}
main{max-width:1200px;margin:0 auto}
h1,h2,h3,h4,h5,p,ol,ul,figure{margin:0;padding:0}
h1{font-size:23px;line-height:1.35;margin-top:20px}
h2{font-size:18px;margin:30px 0 12px;scroll-margin-top:12px}
h2 small{font-size:13px;font-weight:400;color:var(--mut);margin-left:8px}
h3{font-size:17px;display:flex;flex-wrap:wrap;gap:6px 8px;align-items:center;margin-bottom:8px}
h4{font-size:14px;display:flex;flex-wrap:wrap;gap:4px 8px;align-items:center}
h5{font-size:13px;color:var(--mut);font-weight:600;margin-bottom:4px}
code{font:.9em ui-monospace,Menlo,monospace;background:var(--soft);padding:1px 5px;border-radius:4px}
a{color:var(--acc)}
em{font-style:normal}
.meta{color:var(--mut);font-size:13px;margin-top:2px}
.intro{margin-top:8px;max-width:900px;font-size:14px}
.intro ul{padding-left:18px}
.sum{display:flex;flex-wrap:wrap;gap:4px 28px;margin:8px 0 10px;font-size:16px}
.sum b{font-size:23px;margin:0 4px;font-variant-numeric:tabular-nums}
.sum .go b{color:var(--acc)}
.no{display:inline-block;min-width:26px;padding:0 7px;text-align:center;border-radius:6px;background:var(--fg);color:var(--card);
font-size:13px;line-height:22px;font-weight:700;flex:none;overflow-wrap:normal;white-space:nowrap}
.toc{background:var(--card);border:1px solid var(--line);border-radius:10px;overflow:hidden}
.toc.rest{margin-top:8px}
.toc p.src{background:var(--fg);color:var(--card);font-size:13px;padding:3px 14px}
.toc p.src .tag{margin-left:8px;color:var(--card);border-color:var(--card)}
.grp.sub{font-size:15px;margin-top:16px}
.from{font-size:12px;font-weight:400;color:var(--mut)}
.toc p{background:var(--soft);font-size:12px;font-weight:700;color:var(--mut);padding:1px 14px}
.toc a{display:grid;grid-template-columns:54px minmax(0,1.25fr) minmax(0,1fr) 92px;gap:10px;align-items:center;padding:4px 14px;
color:inherit;text-decoration:none;border-top:1px solid var(--line);font-size:14px;line-height:1.5}
.toc a:first-child,.toc p+a{border-top:0}
.toc a:hover{background:var(--soft)}
.toc .no{justify-self:start;line-height:20px;font-size:12px}
.toc .tt{font-weight:600}
.toc .tt .tag{margin-left:8px}
.toc .tr{color:var(--mut);font-size:13px}
.toc .ts{color:var(--mut);text-align:right;white-space:nowrap;font-size:13px}
.toc [data-toc] .ts{color:var(--hot);font-weight:700}
.toc .done .ts{color:var(--acc)}
.toc.rest .no,.pl .no{background:var(--soft);color:var(--fg)}
.toc.rest .tt{font-weight:400}
.dec,.pl{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 18px 16px;margin-bottom:16px;scroll-margin-top:12px}
.dec.done{border-color:var(--acc)}
.pl{padding:12px 18px;margin-bottom:10px}
.pl h3{font-size:15px;margin-bottom:4px}
.tag{font-size:12px;font-weight:600;line-height:19px;padding:0 8px;border-radius:10px;border:1px solid var(--hot);color:var(--hot);white-space:nowrap}
.tag.c-reversible,.tag.c-rule{border-color:var(--line);color:var(--mut)}
.tag.due{background:var(--hot);color:var(--card)}
.tag.pre{border-color:var(--acc);color:var(--acc)}
.line{display:grid;grid-template-columns:78px minmax(0,1fr);gap:10px;margin-top:3px}
.line em,.note em{color:var(--mut);font-size:13px;line-height:24px}
.line ul{padding-left:18px}
.line ul.two{columns:2;column-gap:36px}
.line li{break-inside:avoid}
.ctl{margin:12px 0}
.ctl.compact{display:grid;grid-template-columns:330px minmax(0,1fr);gap:6px 14px;align-items:center;border-top:1px solid var(--line);padding-top:8px;margin:8px 0}
.compact .blks{grid-column:1/-1}
.rich h4{margin-bottom:8px}
.rich .opts{display:grid;grid-template-columns:repeat(var(--n),minmax(0,1fr));gap:0 12px}
.compact .opts{display:flex;flex-wrap:wrap;gap:8px}
.compact.t-check .opts{flex-direction:column}
.opt{border:2px solid var(--line);border-radius:9px;padding:8px 12px;cursor:pointer;min-width:0}
.rich .opt{grid-row:span var(--r);display:grid;grid-template-rows:subgrid;margin-bottom:10px;align-content:start}
.compact .opt{padding:5px 12px}
.opt:hover{border-color:var(--bar)}
.opt:focus-visible{outline:2px solid var(--acc);outline-offset:2px}
.opt.on{border-color:var(--acc);background:var(--accbg)}
.oh{display:flex;gap:8px;align-items:flex-start}
.oh .ol{font-size:15px;font-weight:700}
.compact .oh .ol{font-size:14px;font-weight:600}
.box{flex:none;width:18px;height:18px;margin-top:3px;border:2px solid var(--bar);border-radius:50%;position:relative}
.t-check .box{border-radius:4px}
.on .box{border-color:var(--acc);background:var(--acc)}
.on .box::after{content:"";position:absolute;left:4px;top:0;width:4px;height:9px;border:solid var(--card);border-width:0 2px 2px 0;transform:rotate(45deg)}
.ol{display:flex;flex-wrap:wrap;gap:3px 7px;align-items:center;min-width:0}
.on-name{min-width:0}
.let{flex:none;font-weight:700;color:var(--mut)}
.rec{flex:none;background:var(--rec);color:var(--recfg);font-size:12px;line-height:19px;padding:0 7px;border-radius:5px;font-weight:700}
.f{font-size:14px;border-top:1px solid var(--line);padding:4px 6px;margin:0 -6px;line-height:1.5}
.rich .oh{padding-bottom:6px}
.f em{display:block;color:var(--mut);font-size:12px;line-height:1.4}
.f.same{color:var(--mut)}
.f.diff{background:var(--diff);color:var(--difffg)}
.f.diff em{color:inherit}
.blks{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin:12px 0}
.blk{background:var(--bg);border-radius:8px;padding:10px 14px 14px;min-width:0}
.b-compare,.b-flow,.b-diff,.blk:only-child{grid-column:1/-1}
figcaption{font-weight:700;font-size:14px;margin-bottom:8px}
figcaption small{font-weight:400;color:var(--mut);font-size:12px;margin-left:10px}
.scroll{overflow-x:auto}
.cmp{width:100%;border-collapse:separate;border-spacing:0;background:var(--card);border:1px solid var(--line);border-radius:6px;font-size:14px;table-layout:fixed}
.cmp th,.cmp td{text-align:left;padding:6px 10px;vertical-align:top;border-top:1px solid var(--line);border-left:1px solid var(--line);font-weight:400}
.cmp thead th{border-top:0;font-weight:700}
.cmp tr>:first-child{border-left:0;width:120px;color:var(--mut)}
.cmp td.diff,.cmp td.each{background:var(--diff);color:var(--difffg);font-weight:600}
.cmp .allsame td,.cmp .allsame th{color:var(--mut);opacity:.85}
.dif{display:grid;grid-template-columns:1fr 1fr;gap:12px}
.dif>div{background:var(--card);border:1px solid var(--line);border-radius:6px;padding:8px 12px;min-width:0}
del{background:var(--del);color:var(--delfg);border-radius:3px;padding:0 1px}
ins{background:var(--ins);color:var(--insfg);text-decoration:none;font-weight:600;border-radius:3px;padding:0 1px}
.bars+.bars{margin-top:12px}
.bar{display:grid;grid-template-columns:minmax(0,1.1fr) minmax(0,1.4fr) 92px;gap:10px;align-items:center;font-size:13px;padding:2px 0}
.track{height:18px;background:var(--soft);border-radius:3px}
.track i{display:block;height:100%;min-width:2px;background:var(--bar);border-radius:3px}
.isrec .track i{background:var(--rec)}
.bar b{font-variant-numeric:tabular-nums;font-size:14px}
.flow{display:grid;grid-template-columns:180px minmax(0,1fr);gap:12px;align-items:center;font-size:14px;padding:5px 0}
.flow+.flow{border-top:1px solid var(--line)}
.flow ol{list-style:none;display:flex;flex-wrap:wrap;gap:6px 0}
.flow li{background:var(--card);border:1px solid var(--line);border-radius:6px;padding:2px 10px;color:var(--mut);position:relative;margin-right:26px}
.flow li:not(:last-child)::after{content:"→";position:absolute;left:calc(100% + 6px);top:2px;color:var(--mut);font-weight:400}
.flow li.diff{background:var(--diff);border-color:var(--diffline);color:var(--difffg);font-weight:600}
.blk img,.raw svg{max-width:100%;height:auto;display:block}
.draft{margin:10px 0;border-left:3px solid var(--acc);background:var(--bg);border-radius:0 8px 8px 0;padding:6px 14px}
.draft summary{font-size:13px;margin:0}
.draft p{margin:4px 0 6px;font-size:14px}
.links{display:flex;flex-wrap:wrap;gap:4px 18px;margin-top:8px;font-size:14px}
.note{display:grid;grid-template-columns:78px minmax(0,1fr);gap:10px;margin-top:10px}
textarea{width:100%;font:inherit;font-size:16px;color:inherit;background:var(--bg);border:1px solid var(--line);border-radius:6px;padding:5px 10px;resize:vertical;min-height:38px}
textarea::placeholder{color:var(--mut);opacity:1;font-size:14px}
#dp-notices{margin-top:28px;scroll-margin-top:12px}
summary{font-size:18px;font-weight:700;cursor:pointer;margin-bottom:12px}
#dp-bar{position:fixed;left:0;right:0;bottom:0;background:var(--card);border-top:1px solid var(--line);padding:10px 20px calc(10px + env(safe-area-inset-bottom))}
#dp-bar>div{max-width:1200px;margin:0 auto;display:flex;gap:16px;align-items:center}
#dp-count{font-size:17px;font-weight:700;white-space:nowrap}
#dp-msg{color:var(--mut);font-size:13px;flex:1;min-width:0}
#dp-copy{font:inherit;font-weight:700;border:0;border-radius:8px;padding:8px 22px;background:var(--acc);color:var(--card);cursor:pointer;white-space:nowrap}
#dp-manual{display:block;max-width:1200px;margin:0 auto 10px;height:150px;font-size:14px}
#dp-manual[hidden]{display:none}
@media (max-width:760px){
body{padding:0 12px 110px}
h1{font-size:20px;margin-top:14px}
.sum{gap:2px 16px;font-size:14px}.sum b{font-size:20px}
.toc a{grid-template-columns:44px minmax(0,1fr) auto;gap:0 8px;padding:5px 10px}
.toc .tr{display:none}
.dec,.pl{padding:12px}
.rich .opts,.blks,.dif,.flow,.ctl.compact{grid-template-columns:minmax(0,1fr)}
.rich .opts{gap:0}
.flow{gap:4px}
.f{display:grid;grid-template-columns:76px minmax(0,1fr);gap:8px}
.line,.note{grid-template-columns:minmax(0,1fr);gap:0}
.line ul.two{columns:auto}
.cmp tr>:first-child{width:80px}
.blk{padding:10px}
figcaption small{display:block;margin:0}
.bar{grid-template-columns:minmax(0,1fr) auto}
.bar .track{grid-column:1/-1;grid-row:2;height:14px}
#dp-bar{padding-left:12px;padding-right:12px}
#dp-bar>div{gap:10px}
}
"""

PAGE = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer"><title>@@TITLE_TEXT@@</title><style>@@CSS@@</style></head><body><main>
<h1>@@TITLE@@</h1>
<p class="meta">@@META@@</p>
@@INTRO@@
<p class="sum"><span class="go">要你选<b>@@N@@</b>件</span><span>要你动手<b>@@M@@</b>件</span><span>只是告知<b>@@K@@</b>件</span></p>
<nav>@@TOC@@</nav>
@@DECISIONS@@
@@ACTIONS@@
@@NOTICES@@
</main>
@@BAR@@
<script type="application/json" id="dp-data">@@DATA@@</script>
<script>@@LOGIC@@@@UI@@</script>
</body></html>
"""


def main(argv=None):
    parser = argparse.ArgumentParser(description="决定页：数据 JSON → 单文件 HTML")
    parser.add_argument("data", nargs="*")
    parser.add_argument("-o", "--output", required=True)
    parser.add_argument("--merge", action="store_true", help="把几份数据合成一张页，每份一个分组，答复按份分块")
    parser.add_argument("--title", help="合成页标题，--merge 时必填")
    args = parser.parse_args(argv)
    if not args.merge and len(args.data) != 1:
        parser.error("不加 --merge 时只能给一份数据")
    try:
        sources = []
        for path in args.data:
            with open(path, encoding="utf-8") as f:
                sources.append((json.load(f), os.path.dirname(os.path.abspath(path))))
        page = render_merge(sources, args.title, args.data) if args.merge else render(*sources[0])
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(page)
    except DataError as e:
        print("数据有问题，没有出页：", *e.errors, sep="\n  ", file=sys.stderr)
        return 1
    except (OSError, ValueError) as e:
        print(f"没有出页：{e}", file=sys.stderr)
        return 1
    print(args.output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
