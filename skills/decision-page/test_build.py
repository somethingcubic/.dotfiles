import contextlib
import copy
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

import build

HERE = os.path.dirname(os.path.abspath(__file__))


def opts(*names, **extra):
    return [dict({"id": "o%d" % i, "name": n}, **extra) for i, n in enumerate(names)]


def control(**kw):
    return dict({"name": "怎么做", "type": "radio", "category": "merge", "options": opts("先合", "不合"),
                 "recommend": "o0"}, **kw)


def decision(**kw):
    return dict({"no": 1, "title": "短标题", "what": "定一种做法", "now": "还没定", "reason": "简单",
                 "controls": [control()]}, **kw)


def page(*decisions, **kw):
    return dict({"id": "t", "code": "模块-1", "title": "页面", "session": "会话",
                 "decisions": list(decisions) or [decision()]}, **kw)


def errors(data, base_dir=HERE):
    try:
        build.validate(data, base_dir)
    except build.DataError as e:
        return "\n".join(e.errors)
    return ""


def one(**ctl):
    return page(decision(controls=[control(**ctl)]))


class PreselectTest(unittest.TestCase):
    def test_only_reversible(self):
        for cat in build.CATEGORIES:
            err = errors(one(category=cat, preselect=True))
            if cat == "reversible":
                self.assertEqual(err, "")
            else:
                self.assertIn("第 1 件（编号 1） 第 1 组「怎么做」 字段 preselect", err, cat)

    def test_mixed_controls_in_one_item(self):
        a = control(name="改文案", category="reversible", preselect=True)
        self.assertEqual(errors(page(decision(controls=[a, control(name="合进 main")]))), "")
        out = build.render(page(decision(controls=[a, control(name="合进 main")])))
        self.assertEqual(out.count("已按建议预选，可改"), 1)
        self.assertIn("preselect", errors(page(decision(controls=[a, control(preselect=True)]))))

    def test_category_required_and_single(self):
        data = one()
        del data["decisions"][0]["controls"][0]["category"]
        self.assertIn("字段 category：必填", errors(data))
        for bad in (["merge", "release"], "merge,release", "other"):
            self.assertIn("字段 category：只能是一个值", errors(one(category=bad)))

    def test_check_without_recommend_cannot_preselect(self):
        self.assertEqual(errors(one(type="check", recommend=[])), "")
        self.assertIn("没有建议项", errors(one(type="check", recommend=[], category="reversible", preselect=True)))


class ValidateTest(unittest.TestCase):
    def test_missing_fields(self):
        for key in ("no", "title", "what", "now", "reason", "controls"):
            data = page()
            del data["decisions"][0][key]
            self.assertIn(f"字段 {key}：必填", errors(data))
        for key in ("name", "type", "options", "recommend"):
            data = one()
            del data["decisions"][0]["controls"][0][key]
            self.assertIn(f"字段 {key}：必填", errors(data))
        for key in ("id", "code", "title", "session"):
            data = page()
            del data[key]
            self.assertIn(f"页面 字段 {key}：必填", errors(data))
        for empty in (None, []):
            data = page()
            data["decisions"] = empty
            self.assertIn("decisions 和 notices 至少要有一个", errors(data))
        self.assertIn("要动手的第 1 件（编号 9） 字段 where：必填", errors(page(actions=[{"no": 9, "title": "a", "do": "b"}])))
        self.assertIn("告知的第 1 件（编号 9） 字段 text：必填", errors(page(notices=[{"no": 9, "title": "a", "text": " "}])))

    def test_unknown_field(self):
        self.assertIn("字段 dealine：不认识", errors(page(decision(dealine="今天"))))

    def test_duplicate_no_across_blocks(self):
        data = page(decision(no="1"), notices=[{"no": 1, "title": "a", "text": "b"}])
        self.assertIn("告知的第 1 件（编号 1） 字段 no：和要选的第 1 件（编号 1）重复", errors(data))

    def test_options(self):
        self.assertIn("至少要 2 个，现在 1 个", errors(one(options=opts("先合"))))
        self.assertIn("recommend：x 不是任何选项", errors(one(recommend="x")))
        uneven = opts("a", "b")
        uneven[0]["pros"] = "快"
        self.assertIn("写的维度（没有）和第 1 个选项（好处）不一样", errors(one(options=uneven)))
        same_id = opts("a", "b")
        same_id[1]["id"] = "o0"
        self.assertIn("字段 id：和前面的选项重复", errors(one(options=same_id)))

    def test_blocks(self):
        rows = [{"label": "x", "values": ["1"]}]
        self.assertIn("要和选项一样多（2 个），现在 1 个", errors(one(blocks=[{"type": "compare", "rows": rows}])))
        self.assertIn("不小于 0 的数字", errors(one(blocks=[
            {"type": "bars", "rows": [{"label": "x", "unit": "元", "values": [1, "2"]}]}])))
        self.assertIn("现在 1 条", errors(one(blocks=[{"type": "flow", "flows": [["a"]]}])))
        self.assertIn("文件不存在 no.png", errors(one(blocks=[{"type": "image", "path": "no.png", "alt": "x"}])))
        self.assertIn("字段 type", errors(one(blocks=[{"type": "pie"}])))
        two = decision(controls=[control(), control(name="发布", category="release")],
                       blocks=[{"type": "flow", "flows": [["a"], ["b"]]}])
        self.assertIn("写在那一组 controls 的 blocks 里", errors(page(two)))

    def test_secrets(self):
        bad = ["sk-" + "a" * 20, "gh" + "p_" + "a" * 36, "AK" + "IA" + "A" * 16, "xo" + "xb-" + "1" * 12,
               "-----BEGIN RSA " + "PRIVATE KEY-----", "pass" + "word=abc123", "https://a.com/x?" + "p=abc",
               "https://a.com/x?a=1&" + "p=abc", "mysql://root:" + "abc@db"]
        for text in bad:
            self.assertIn("要选的第 1 件（编号 1） 字段 what：疑似", errors(page(decision(what=text))), text)
        for where in (page(title=bad[1]), page(notices=[{"no": 2, "title": "a", "text": bad[1]}]),
                      page(decision(links=[{"text": "a", "url": bad[6]}])), page(decision(draft=bad[1])),
                      one(blocks=[{"type": "html", "html": f"<p>{bad[1]}</p>"}])):
            self.assertIn("疑似", errors(where))
        for text in ("task-123456789", "https://a.com/?page=2", "password=***"):
            self.assertEqual(errors(page(decision(what=text))), "", text)

    def test_secret_variants(self):
        v = "abc" + "123"
        bad = ["password: hunter22", '{"password":"%s"}' % v, "password " + v, "pass=" + v,
               "MYSQL_PASSWORD：" + v, "密码是 " + v, "口令：" + v, "密码：@#abc1", "token=" + "x9" * 10,
               "token: " + "x9" * 10, '"access_token": "%s"' % ("x9" * 10), "Authorization: Bearer " + "x9" * 10,
               "app_secret: " + v, "root:" + v + "@tcp(1.2.3.4:3306)/db", "mysql -uroot -pAbc123",
               "LT" + "AI" + "x" * 16, "AI" + "za" + "x" * 33, "gl" + "pat-" + "x" * 20, "np" + "m_" + "x" * 36,
               "https://a.com/x#" + "p=abc", "https://a.com/x%3F" + "p=abc", "https://a.com/x?" + "P=abc",
               "Pwd = " + v, "x-api-key: " + v]
        for text in bad:
            self.assertIn("疑似", errors(page(decision(what=text))), text)
        ok = ["password 这个词", "password 字段不打印", "密码已换", "token 过期了", "口令已作废",
              "https://applink.feishu.cn/client/chat/open?openChatId=oc_1&token=" + "x9" * 10,
              "https://a.com/?page=2", "PR #2047", "提交 2480a53f9c1e", "x***@y.com", "bypass 拦截", "测试 passed 了",
              "password=***", "token: ***abc", "pass 3 项", "mkdir -p dir", "sk-learn", "密码: ***"]
        for text in ok:
            self.assertEqual(errors(page(decision(what=text))), "", text)

    def test_email(self):
        self.assertIn("完整邮箱", errors(page(decision(now=["联系 xiao.ming@example.com 确认"]))))
        for text in ("x***@y.com", "a***b@y.com"):
            self.assertEqual(errors(page(decision(what=text))), "", text)

    def test_exit_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = os.path.join(tmp, "d.json"), os.path.join(tmp, "p.html")
            with open(src, "w") as f:
                json.dump(one(preselect=True), f)
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(build.main([src, "-o", dst]), 1)
            self.assertIn("字段 preselect", err.getvalue())
            self.assertFalse(os.path.exists(dst))


class RenderTest(unittest.TestCase):
    def test_escape(self):
        evil = "</script><script>alert(1)</script>"
        d = decision(title=evil, what=evil, now=[evil], reason=evil, draft=evil, group=evil, deadline=evil,
                     links=[{"text": evil, "url": "https://a.com/" + evil}],
                     controls=[control(name=evil, options=opts("a" + evil, "b", facts={evil: evil}))])
        out = build.render(page(d, title=evil, session=evil, code=evil, generated_at=evil))
        self.assertNotIn("<script>alert", out)
        self.assertEqual(out.count("<script"), 2)
        self.assertEqual(out.count("</script>"), 2)

    def test_intro(self):
        for intro in ("为什么有这张页：`决7` 要你**今天**定", ["上下文一", "为什么有这张页：`决7` 要你**今天**定"]):
            out = build.render(page(intro=intro)).split("</style>")[1]
            self.assertIn("<code>决7</code> 要你<b>今天</b>定", out)
            self.assertLess(out.index('class="intro"'), out.index('class="toc"'))
            self.assertLess(out.index("<h1>"), out.index('class="intro"'))
        self.assertNotIn('class="intro"', build.render(page()).split("</style>")[1])
        for bad in ([], [""], 3):
            self.assertIn("页面 字段 intro：应该是一段文字，或短句的列表", errors(page(intro=bad)))
        self.assertIn("页面 字段 intro 第 1 个：疑似", errors(page(intro=["pass" + "word=abc123"])))

    def test_placeholder_in_data(self):
        self.assertIn("@@CSS@@", build.render(page(decision(what="@@CSS@@"))))

    def test_block_order(self):
        blocks = [{"type": "flow", "flows": [["a"], ["b"]]}, {"type": "diff", "before": "甲", "after": "乙"}]
        for data in (one(blocks=blocks), page(decision(blocks=blocks))):
            out = build.render(data).split("</style>")[1]
            self.assertLess(out.index("b-diff"), out.index('class="opts'))
            self.assertLess(out.index('class="opts'), out.index("b-flow"))

    def test_inline_marks(self):
        self.assertEqual(build.inline("a `**x**<b>` **重点**"), "a <code>**x**&lt;b&gt;</code> <b>重点</b>")

    def test_links(self):
        urls = ["https://a.com", "claude://x/y", "javascript:alert(1)", "file:///etc/hosts"]
        out = build.links_html({"links": [{"text": "t", "url": u} for u in urls]})
        self.assertEqual(re.findall(r'href="([^"]+)"', out), urls[:2])

    def test_diff(self):
        self.assertEqual(build.diff_pair("等 3 天发货", "等 1 天发货"),
                         ["等 <del>3</del> 天发货", "等 <ins>1</ins> 天发货"])
        self.assertEqual(build.diff_pair("<b>", "<b>"), ["&lt;b&gt;", "&lt;b&gt;"])

    def test_marks(self):
        self.assertEqual(build.cell_marks(["a", "a"]), ["same", "same"])
        self.assertEqual(build.cell_marks(["a", "b"]), ["each", "each"])
        self.assertEqual(build.cell_marks(["a", "a", "b"]), ["", "", "diff"])
        self.assertEqual(build.flow_marks([["甲", "乙", "丙"], ["甲", "丁", "丙"]]),
                         [[("甲", False), ("乙", True), ("丙", False)], [("甲", False), ("丁", True), ("丙", False)]])

    def test_example(self):
        with open(os.path.join(HERE, "example.json"), encoding="utf-8") as f:
            data = json.load(f)
        out = build.render(data, HERE)
        for kind in build.BLOCK_FIELDS:
            self.assertIn(f"b-{kind}", out.split("</style>")[1])
        self.assertNotRegex(out, r'(?:src|url)\s*[=(]\s*["\']?(?:https?:)?//')
        self.assertNotIn("<link", out)


class CleanTest(unittest.TestCase):
    def test_removed(self):
        for bad in ('<script>alert(1)</script>', '<SCRIPT src=//x></SCRIPT>', '<script>alert(1)',
                    '<style>@import "//x"</style>', '<iframe src="//x"></iframe>', '<link rel=stylesheet href="//x">',
                    '<svg><foreignObject><p>alert</p></foreignObject></svg>', '<form action="//x"><input></form>',
                    '<base href="//x">', '<img src="https://x/a.png">', '<image xlink:href="//x"/>',
                    '<p onclick="alert(1)">a</p>', '<svg/onload=alert(1)>', '<a href="javascript:alert(1)">a</a>',
                    '<a href="java&#10;script:alert(1)">a</a>', '<p style="background:url(//x)">a</p>',
                    '<rect fill="url(//x)"/>', '<p style="position:fixed">a</p>', '<!-- x --><p>a</p>'):
            out = build.clean_html(bad).lower()
            for word in ("script", "alert", "//x", "on", "<style", "iframe", "<form", "<input", "<base", "url(", "fixed", "<!--"):
                self.assertNotIn(word, out, bad)

    def test_kept(self):
        svg = '<svg viewBox="0 0 9 9"><g id="g"><rect fill="url(#g)" x="1"/></g><text>一</text></svg>'
        out = build.clean_html(svg)
        for part in ('viewbox="0 0 9 9"', '<rect fill="url(#g)" x="1"></rect>', "<text>一</text>"):
            self.assertIn(part, out)
        self.assertIn("data:image/png;base64,AA", build.clean_html('<img src="data:image/png;base64,AA">'))

    def test_cannot_close_outer(self):
        self.assertEqual(build.clean_html("</div></section><div><p>a"), "<div><p>a</p></div>")


@unittest.skipUnless(shutil.which("node"), "没有 node")
class AnswerTest(unittest.TestCase):
    def setUp(self):
        self.page = build.page_data([page(
            decision(no="决1", title="**文案**", controls=[control(
                category="reversible", preselect=True, options=opts("写日期", "不改", do="接 `日期` 接口。"))]),
            decision(no="决2", title="上线", controls=[control(name="合进 main"), control(name="发布", category="release")]),
            decision(no="决3", title="派单", controls=[control(
                name="派出去", type="check", options=opts("甲", "乙", "丙"), recommend=["o0"])]),
            decision(no="决4", title="归档"))])

    def run_js(self, steps):
        code = (build.LOGIC_JS + f"var page={json.dumps(self.page)},s=initState(page);{steps};"
                "console.log(JSON.stringify([buildAnswer(page,s),countAnswered(s)]))")
        out = subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout
        text, count = json.loads(out)
        return text.split("\n"), count

    def test_untouched(self):
        lines, count = self.run_js("")
        self.assertEqual(lines, ["[模块-1 页面] 决定页答复", "决1 文案｜怎么做=写日期（接 日期 接口）（预选没改）",
                                 "没选：决2 上线、决3 派单、决4 归档"])
        self.assertEqual(count, 1)

    def test_partial_multi_and_note(self):
        lines, count = self.run_js(
            "s[0].c[0]={pick:['o0'],touched:true};s[1].c[0].pick=['o0'];s[1].note=' 先测\\n\\n再合 ';"
            "s[2].c[0].pick=['o2','o0'];s[3].note='再等等'")
        self.assertEqual(lines[1:], ["决1 文案｜怎么做=写日期（接 日期 接口）",
                                     "决2 上线｜合进 main=先合；发布=没选；附言：先测 / 再合",
                                     "决3 派单｜派出去=甲 ＋ 丙（其余不勾）",
                                     "决4 归档｜没选选项，我自己写：再等等"])
        self.assertEqual(count, 3)

    def test_cancel_preselect_and_check_all(self):
        lines, _ = self.run_js("s[0].c[0]={pick:[],touched:true};s[2].c[0].pick=['o0','o1','o2']")
        self.assertEqual(lines[1:], ["决3 派单｜派出去=甲 ＋ 乙 ＋ 丙", "没选：决1 文案、决2 上线、决4 归档"])

    def test_state_is_not_shared_with_page(self):
        lines, _ = self.run_js("s[0].c[0].pick.push('o1')")
        self.assertEqual(self.page["items"][0]["controls"][0]["pre"], ["o0"])
        self.assertIn("写日期", lines[1])


def run_answer(data, steps):
    code = (build.LOGIC_JS + f"var page={json.dumps(data)},s=initState(page);{steps};"
            "console.log(JSON.stringify(buildAnswer(page,s)))")
    return json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)


def body(html_text):
    return html_text.split("</style>")[1]


class MergeTest(unittest.TestCase):
    def setUp(self):
        self.a = page(decision(no=1, title="文案"), decision(no=2, title="上线"), id="a", code="工具-1", title="改文案",
                      session="模块：工具", session_id="local_aaa", notices=[{"no": "知1", "title": "已合", "text": "x"}])
        self.b = page(decision(no=1, title="归档"), id="b", code="SSG-3", title="归档旧会话", session="模块：SSG",
                      session_id="local_bbb", sent_alone=True)
        self.out = build.render_merge([(self.a, HERE), (self.b, HERE)], "大总管 · 11-30 合成")

    def test_page(self):
        out = body(self.out)
        self.assertIn("<h1>大总管 · 11-30 合成</h1>", out)
        self.assertIn("改文案（来自 模块：工具，工具-1）", out)
        self.assertIn("归档旧会话（来自 模块：SSG，SSG-3）", out)
        self.assertEqual(out.count("已单独发过链接"), 2)  # 目录和分组标题各一次
        self.assertIn("要你选<b>3</b>件", out)
        self.assertEqual(len(re.findall(r'id="dp-d\d"', out)), 3)
        self.assertNotIn("local_", out.split('id="dp-data"')[0])
        self.assertLess(out.index("改文案（来自"), out.index("归档旧会话（来自"))

    @unittest.skipUnless(shutil.which("node"), "没有 node")
    def test_answer_blocks(self):
        data = build.page_data([self.a, self.b])
        self.assertEqual(data["id"], "a+b")
        text = run_answer(data, "s[0].c[0].pick=['o0'];s[2].note='先不归'")
        self.assertEqual(text, "[工具-1 改文案] 决定页答复\n1 文案｜怎么做=先合\n没选：2 上线\n\n"
                               "[SSG-3 归档旧会话] 决定页答复\n1 归档｜没选选项，我自己写：先不归")
        # 每块和这份数据单独出页时的答复一样
        self.assertEqual(text.split("\n\n")[0], run_answer(build.page_data([self.a]), "s[0].c[0].pick=['o0']"))

    @unittest.skipUnless(shutil.which("node"), "没有 node")
    def test_report_source_has_no_block(self):
        report = page(id="r", code="查-1", title="结论", decisions=[], notices=[{"no": 1, "title": "根因", "text": "x"}])
        text = run_answer(build.page_data([report, self.b]), "")
        self.assertEqual(text, "[SSG-3 归档旧会话] 决定页答复\n没选：1 归档")

    def test_errors(self):
        with self.assertRaises(build.DataError) as e:
            build.render_merge([], "标题")
        self.assertIn("至少要一份数据", e.exception.errors[0])
        bad = copy.deepcopy(self.b)
        bad["sent_alone"] = "yes"
        with self.assertRaises(build.DataError) as e:
            build.render_merge([(self.a, HERE), (bad, HERE)], " ")
        self.assertEqual(e.exception.errors, ["合成页：--title 必填", "第 2 份数据（b）：页面 字段 sent_alone：应该是 true 或 false"])

    def test_session_id_required(self):
        bad = copy.deepcopy(self.b)
        del bad["session_id"]
        with self.assertRaises(build.DataError) as e:
            build.render_merge([(self.a, HERE), (bad, HERE)], "合成", ["a.json", "b.json"])
        self.assertEqual(e.exception.errors, ["b.json：合成时 session_id 必填，大总管按它把答复转回会话"])

    def test_report_rejected(self):
        report = page(id="r", code="查-1", title="结论", session_id="local_r", decisions=[],
                      notices=[{"no": 1, "title": "根因", "text": "x"}])
        with self.assertRaises(build.DataError) as e:
            build.render_merge([(report, HERE), (self.b, HERE)], "合成")
        self.assertEqual(e.exception.errors, ["第 1 份数据（r）：只有 notices，是汇报页，不交大总管合成，自己出页、链接发在自己会话"])

    def test_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = []
            for d in (self.a, self.b):
                paths.append(os.path.join(tmp, d["id"] + ".json"))
                with open(paths[-1], "w") as f:
                    json.dump(d, f)
            dst = os.path.join(tmp, "p.html")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(build.main(["--merge", "--title", "合成", "-o", dst] + paths), 0)
            with open(dst) as f:
                self.assertIn("归档旧会话（来自", f.read())
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(build.main(["--merge", "--title", "合成", "-o", dst]), 1)
            self.assertIn("至少要一份数据", err.getvalue())


class ReportTest(unittest.TestCase):
    def test_notices_only(self):
        notices = [{"no": "结1", "title": "根因", "text": "锁等待", "blocks": [
            {"type": "diff", "before": "等 3 秒", "after": "等 1 秒"},
            {"type": "html", "html": "<svg><text>图</text></svg>"}]},
            {"no": "结2", "title": "影响", "text": "两天 40 单"}]
        out = body(build.render(page(decisions=[], notices=notices)))
        self.assertIn('<details id="dp-notices" open>', out)
        self.assertNotIn('id="dp-bar"', out)
        self.assertNotIn("复制答复", out)
        self.assertNotIn("要你选的", out)
        self.assertIn('href="#dp-n0"', out.split("</nav>")[0])
        self.assertIn('href="#dp-n1"', out.split("</nav>")[0])
        self.assertIn("b-diff", out)
        self.assertIn("<text>图</text>", out)
        with_decision = body(build.render(page(notices=notices)))
        self.assertIn('<details id="dp-notices">', with_decision)
        self.assertIn('id="dp-bar"', with_decision)

    def test_notice_blocks_checked(self):
        bad = [{"no": 1, "title": "a", "text": "b", "blocks": [{"type": "flow", "flows": [["a"], ["b"]]}]}]
        self.assertIn("告知的第 1 件（编号 1） 字段 blocks 第 1 个：flow 要对应一组选项", errors(page(notices=bad)))


class HashTest(unittest.TestCase):
    def test_content_change_changes_hash(self):
        a = page()
        b = copy.deepcopy(a)
        b["decisions"][0]["what"] = "换了"
        self.assertNotEqual(build.page_data([a])["hash"], build.page_data([b])["hash"])


if __name__ == "__main__":
    unittest.main()
