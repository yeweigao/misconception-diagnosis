#!/usr/bin/env python3
"""自测：一条命令跑完错题本的规则、切图、回收对账，以及出卷工具的构建检查和全部范例。

  python3 scripts/selftest.py           全跑（出卷部分需要 Node、KaTeX、Chromium；缺了就跳过并说明）
  python3 scripts/selftest.py --quick   只跑错题本部分（只要 Python）

档案写在临时目录里，不碰 $MD_LEARNERS。
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
TMP = Path(tempfile.mkdtemp(prefix="md-selftest-"))
os.environ["MD_LEARNERS"] = str(TMP / "learners")
sys.path.insert(0, str(HERE))
import learner  # noqa: E402

PASSED, FAILED, SKIPPED = [], [], []


def case(name):
    def wrap(fn):
        try:
            fn()
            PASSED.append(name)
            print(f"  ✓ {name}")
        except Exception as error:  # noqa: BLE001
            FAILED.append(name)
            print(f"  ✗ {name}：{error!r}")
        return fn
    return wrap


def raises(fn, text: str):
    try:
        fn()
    except ValueError as error:
        assert text in str(error), f"报错了，但不是预期的：{error}"
        return
    raise AssertionError(f"应该报错（{text}），却通过了")


def demo(name: str) -> dict:
    return json.loads((REPO / "examples/loop-demo" / name).read_text(encoding="utf-8"))


def fresh(child: str) -> dict:
    shutil.rmtree(learner.folder(child), ignore_errors=True)
    return learner.load(child)


def states(record: dict, on: str) -> dict[str, str]:
    return {k: v["state"] for k, v in learner.statuses(record, date.fromisoformat(on)).items()}


def school(on: str, cause: str, ok: bool, no: str = "x", **extra) -> dict:
    return {"sightings": [{"date": on, "kind": "学校", "source": f"作业{on}", **extra,
                           "items": [{"no": no, "answer": "?", "correct": ok, "cause": cause}]}]}


print("错题本")


@case("完整循环（round）：识别 → 出卷登记 → 回收 → 学校作业复查")
def _():
    r = fresh("循环")
    step = lambda name, on: learner.round_trip(r, demo(name), "循环", date.fromisoformat(on))  # noqa: E731
    first = step("01-作业识别.json", "2026-11-12")
    assert states(r, "2026-11-12") == {"c1": "新错", "c2": "新错"}
    assert [c["id"] for c in first["plan"]["causes"]] == ["c1", "c2"] and "搭桥" in first["plan"]["causes"][0]["roles"]
    assert "错 2 题" in first["brief"] and "下一张" in first["brief"], first["brief"]
    issued = step("p1.paper.json", "2026-11-13")
    assert issued["plan"]["causes"] == [] and "登记好了" in issued["brief"], "卷子没收回之前，不再给同一个错因出卷"
    back = step("03-回收.json", "2026-11-14")
    assert "预测命中率 11/12" in back["reports"][0], back["reports"]
    assert "新错法 1 道：10" in back["reports"][0], back["reports"]
    assert states(r, "2026-11-14") == {"c1": "练习中", "c2": "新错"}
    assert "进步" in back["brief"] and "对 9/12" in back["brief"], back["brief"]
    step("04-作业复查.json", "2026-11-18")
    assert states(r, "2026-11-18") == {"c1": "已掌握", "c2": "练习中"}
    due = learner.statuses(r, date(2026, 11, 26))
    assert due["c1"]["due"] == date(2026, 11, 25) and due["c2"]["due"] == date(2026, 11, 21)
    assert learner.progress(r)["hit"] == (11, 12)
    learner.save("循环", r)


def failures():
    import importlib.util
    spec = importlib.util.spec_from_file_location("failures", REPO / "examples/loop-demo/两种失败.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@case("做了还是不会：两张不过 → 换路（带前置探测），三张不过 → 当面讲")
def _():
    out = failures().stuck(say=lambda _: None)
    assert out[4]["plan"]["causes"][0]["mode"] == "换路" and "换个练法" in out[4]["brief"], out[4]["brief"]
    if learner.taxonomy() is not None:
        probes = out[4]["plan"]["causes"][0].get("probes", [])
        assert probes and probes[0]["node"] in ("cnm_p226", "cnm_p079"), probes
    assert out[6]["plan"]["causes"][0]["mode"] == "当面讲" and "当面" in out[6]["brief"], out[6]["brief"]
    assert "新错 → 练习中" in out[8]["brief"], out[8]["brief"]


@case("今天会明天忘：卷子全对只算练习中；隔开再对才掌握；到期排复查；再错 → 复发")
def _():
    out = failures().forget(say=lambda _: None)
    assert "新错 → 练习中" in out[2]["brief"] and "练习中 → 已掌握" in out[3]["brief"]
    assert out[4]["plan"]["causes"][0]["mode"] == "复查" and out[4]["plan"]["wait_school"], out[4]["plan"]
    assert "学会后又忘了" in out[5]["brief"] and out[5]["plan"]["causes"][0]["mode"] == "练"
    r = learner.load("遗忘")
    assert learner.statuses(r)["c1"]["relapses"] == 1


@case("两种说法分不清：先判别不急着练；判别题收回自动判出输赢")
def _():
    out = failures().rivals(say=lambda _: None)
    first = out[0]["plan"]["causes"]
    assert [e["mode"] for e in first] == ["判别", "判别"] and not first[1]["roles"], first
    assert "查清了" in out[2]["brief"], out[2]["brief"]
    r = learner.load("判别")
    causes = {c["id"]: c for c in r["causes"]}
    assert causes["cA"]["pending"] is False and causes["cB"].get("ruled_out")


@case("宽容输入：中文键名、字符串对错和坐标、数字题号、列表式回收")
def _():
    r = fresh("宽容")
    batch = {"causes": [{"id": "c1", "kind": "概念", "claim": "x", "nodes": "cnm_p227"}],
             "sightings": [{"date": "2026-11-01", "items": [{"题号": 2, "孩子写的": 5, "对错": "错", "错因": "c1",
                                                              "box": "0.1, 0.2, 0.5, 0.6"}]}]}
    done = learner.merge(r, batch, "宽容")
    it = r["sightings"][0]["items"][0]
    assert it["no"] == "2" and it["correct"] is False and it["box"] == [0.1, 0.2, 0.5, 0.6] and it["answer"] == "5"
    assert r["causes"][0]["nodes"] == ["cnm_p227"] and done[0].startswith("自动纠正")
    responses = {"collect": {"paper": "p", "items": [{"no": 1, "final": 3}]}}
    learner.tidy(responses)
    assert responses["collect"]["items"] == {"1": {"no": "1", "final": "3"}}


@case("同一批写两次：不重复")
def _():
    r = fresh("去重")
    learner.merge(r, demo("01-作业识别.json"), "去重")
    learner.merge(r, demo("01-作业识别.json"), "去重")
    assert len(r["sightings"]) == 1 and len(r["sightings"][0]["items"]) == 4
    assert all(len(c["notes"]) == 1 for c in r["causes"])


@case("引用不存在的错因、类别写错、没写对错：拒绝写入")
def _():
    r = fresh("拒绝")
    raises(lambda: learner.merge(r, school("2026-11-12", "c9", False), "拒绝"), "不在错题本里")
    raises(lambda: learner.merge(r, {"causes": [{"id": "c1", "kind": "粗心", "claim": "x"}]}, "拒绝"), "类别")
    bad = {"sightings": [{"date": "2026-11-12", "items": [{"no": "1", "answer": "3"}]}]}
    raises(lambda: learner.merge(r, bad, "拒绝"), "没写对错")
    raises(lambda: learner.merge(r, {"papers": [{"title": "无 id"}]}, "拒绝"), "卷子缺 id")


@case("节点 id 写错：拒绝并给出相近的")
def _():
    if learner.taxonomy() is None:
        SKIPPED.append("节点校验（没有 cn-math 数据）")
        return
    r = fresh("节点")
    raises(lambda: learner.merge(r, {"causes": [{"id": "c1", "kind": "概念", "claim": "x", "nodes": ["cnm_p2277"]}]}, "节点"),
           "图谱里没有节点 cnm_p2277")


@case("大人提示过的作答不算证据")
def _():
    r = fresh("提示")
    learner.merge(r, {"causes": [{"id": "c1", "kind": "概念", "claim": "x"}], **school("2026-11-01", "c1", False)}, "提示")
    learner.merge(r, school("2026-11-05", "c1", True, helped=True), "提示")
    learner.merge(r, school("2026-11-09", "c1", True, helped=True), "提示")
    assert states(r, "2026-11-10") == {"c1": "新错"}


@case("学校作业：新错 → 练习中 → 已掌握 → 归档；掌握后再错 → 复发")
def _():
    r = fresh("状态")
    learner.merge(r, {"causes": [{"id": "c1", "kind": "触发", "claim": "x"}], **school("2026-11-01", "c1", False)}, "状态")
    learner.merge(r, school("2026-11-02", "c1", True), "状态")   # 隔不到 3 天：不算
    assert states(r, "2026-11-02") == {"c1": "新错"}
    learner.merge(r, school("2026-11-05", "c1", True), "状态")
    assert states(r, "2026-11-05") == {"c1": "练习中"}
    learner.merge(r, school("2026-11-09", "c1", True), "状态")
    assert states(r, "2026-11-09") == {"c1": "已掌握"}
    learner.merge(r, school("2026-11-16", "c1", True), "状态")
    learner.merge(r, school("2026-11-23", "c1", True), "状态")
    assert states(r, "2026-11-23") == {"c1": "归档"}
    learner.merge(r, school("2026-12-01", "c1", False), "状态")
    assert states(r, "2026-12-01") == {"c1": "复发"}


@case("同一页上又对又错：这一天不算掌握")
def _():
    r = fresh("同页")
    learner.merge(r, {"causes": [{"id": "c1", "kind": "概念", "claim": "x"}], **school("2026-11-01", "c1", False)}, "同页")
    learner.merge(r, {"sightings": [{"date": "2026-11-06", "kind": "学校", "source": "p", "items": [
        {"no": "1", "correct": True, "cause": "c1"}, {"no": "2", "correct": False, "cause": "c1"}]}]}, "同页")
    assert states(r, "2026-11-06") == {"c1": "新错"}


@case("推翻：写了 ruled_out 就不再出题")
def _():
    r = fresh("推翻")
    learner.merge(r, {"causes": [{"id": "c1", "kind": "概念", "claim": "x"}]}, "推翻")
    learner.merge(r, {"causes": [{"id": "c1", "ruled_out": {"date": "2026-11-03", "why": "判别题选了另一种"}}]}, "推翻")
    assert states(r, "2026-11-03") == {"c1": "推翻"}
    assert learner.plan_next(r, date(2026, 11, 3))["causes"] == []


@case("回收判分：全角、空格不计；判别题对到是哪一种")
def _():
    item = {"answer": "1/5<1/4<3/4", "wrong": {"甲": "1/5<3/4<1/4", "乙": "3/4<1/4<1/5"}}
    assert learner.grade_item(item, {"final": " 1/5 ＜ 1/4 ＜ 3/4"})["correct"]
    assert learner.grade_item(item, {"final": "1/5＜3/4＜1/4"})["match"] == "判别：甲"
    assert learner.grade_item(item, {"final": "1/4<1/5<3/4"})["match"] == "新错法"
    assert learner.grade_item(item, {"blank": True})["match"] == "空白"
    assert learner.grade_item(item, {"skipped": True}) == {"skipped": True}


@case("切图：比例坐标、照片收进档案")
def _():
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        SKIPPED.append("切图（没装 Pillow）")
        return
    photo = TMP / "作业.png"
    im = Image.new("RGB", (1000, 800), "white")
    ImageDraw.Draw(im).rectangle((100, 400, 600, 500), fill="black")
    im.save(photo)
    r = fresh("切图")
    batch = {"causes": [{"id": "c1", "kind": "概念", "claim": "x"}],
             "sightings": [{"date": "2026-11-01", "source": "作业", "photo": str(photo),
                            "items": [{"no": "3", "correct": False, "cause": "c1", "box": [0.1, 0.5, 0.6, 0.625]},
                                      {"no": "4", "correct": True, "box": [0, 0, 0.5, 0.5]}]}]}
    learner.merge(r, batch, "切图")
    items = r["sightings"][0]["items"]
    crop = learner.folder("切图") / items[0]["crop"]
    assert crop.exists() and "crop" not in items[1], "错题切、对题不切"
    with Image.open(crop) as c:
        assert abs(c.size[0] - 524) <= 2 and abs(c.size[1] - 119) <= 2, c.size   # 500×100 加四周各 1.2%
    assert r["sightings"][0]["photo"].startswith("照片/")
    # 原题重做：作答区涂白，出一张空白切图
    ImageDraw.Draw(im).rectangle((450, 420, 550, 480), fill="blue")
    im.save(photo)
    again = {"sightings": [{"date": "2026-11-02", "source": "作业", "photo": str(photo),
                            "items": [{"no": "3", "correct": False, "cause": "c1", "box": [0.1, 0.5, 0.6, 0.625],
                                       "answer_box": [0.44, 0.51, 0.56, 0.61]}]}]}
    learner.merge(r, again, "切图")
    blank = learner.folder("切图") / r["sightings"][1]["items"][0]["blank_crop"]
    with Image.open(blank) as b:
        x0 = 524 * (0.44 - 0.1) / 0.5     # 涂白区在切图里的位置大致在这里
        assert b.convert("RGB").getpixel((int(x0) + 20, 50)) == (255, 255, 255), "作答区没涂白"


@case("第一版档案自动迁移")
def _():
    child = "迁移"
    path = learner.folder(child) / "learner.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    old = {"child": {"name": child}, "beliefs": [{"id": "b1", "claim": "x", "nodes": ["cnm_p227"], "status": "有支持",
                                                  "evidence": [{"dir": "支持", "what": "y", "date": "2026-11-01"}]}],
           "sightings": [{"date": "2026-11-01", "source": "s", "items": [{"item": "1", "correct": False}]}],
           "experiments": [{"id": "e1", "date": "2026-11-02", "tests": ["b1"], "status": "待做"}]}
    path.write_text(json.dumps(old, ensure_ascii=False), encoding="utf-8")
    r = learner.load(child)
    assert r["version"] == 2 and r["causes"][0]["id"] == "b1" and r["papers"][0]["causes"] == ["b1"]
    assert r["sightings"][0]["items"][0]["no"] == "1"
    learner.show(r)
    learner.book(r)


@case("视图：错题本 HTML、知识地图、3D 工作台都能生成")
def _():
    r = learner.load("循环")
    assert learner.book_html(r, "循环").exists()
    if learner.taxonomy() is None:
        SKIPPED.append("知识地图 / 工作台（没有 cn-math 数据）")
        return
    from dashboard import build_dashboard
    from learner_map import infer, project, render
    from taxonomy_lookup import CN, Graph
    sub = project(r, Graph(CN))
    assert "错因" in render(r, sub, infer(sub))
    assert build_dashboard("循环", verbose=False).exists()
    page = learner.book_html(r, "循环").read_text(encoding="utf-8")
    assert "预测命中 11/12" in page and "按知识点看" in page


@case("工作台：一页总览，数字和错题本对得上，这周该做的排对")
def _():
    import importlib.util
    import workboard
    spec = importlib.util.spec_from_file_location("board_demo", REPO / "examples/loop-demo/工作台演示.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    page = module.main().read_text(encoding="utf-8")
    assert "/*__DATA__*/null" not in page and "<title>小满 · 错题本工作台</title>" in page
    data = workboard.build_data(learner.load("小满"), "小满", module.TODAY)
    k = data["kpi"]
    assert (k["open"], k["mastered"], k["archived"], k["relapses"], k["mastered_delta"]) == (3, 2, 1, 1, -1), k
    assert k["hit"] == [28, 29], k["hit"]
    states = {c["id"]: c["state"] for c in data["causes"]}
    assert states == {"c1": "归档", "c2": "新错", "c3": "已掌握", "c4": "复发", "cA": "新错", "cB": "推翻"}, states
    assert [c["id"] for c in data["causes"]][:2] == ["c2", "c4"], "要管的排前面"
    assert data["causes"][0]["id"] == "c2" and data["causes"][0]["mode"] == "当面讲"
    kinds = [a["kind"] for a in data["actions"]]
    assert kinds[0] == "talk" and "collect" in kinds and "print" in kinds, kinds
    assert all(c["history"] for c in data["causes"] if c["state"] != "推翻"), "旅程缺状态历史"
    learner.refresh_views("循环")
    assert (learner.folder("循环") / "工作台.html").exists()


# ═════════════════════════ 出卷 ═════════════════════════

def node_ready() -> str | None:
    if not shutil.which("node"):
        return "没有 Node"
    katex = Path(os.environ.get("KATEX_DIR", Path.home() / "workspace/tools/katex"))
    if not (katex / "katex.min.js").exists():
        return f"没有 KaTeX（{katex}）"
    return None


PROBE = r"""
import { Paper, circle, frac } from "%s";
const make = (extra = {}) => new Paper({ id: "t", grade: "三上", numbering: "paper", eyebrow: "", title: "t", route: "", running: "t", ...extra })
  .graph([{ id: "cnm_p227", name: "简单的分数大小比较", role: "本卷节点" }])
  .causes([{ id: "c1", kind: "概念", claim: "分母当整数比" }]);
const expect = (name, fn, text) => {
  try { fn(); console.log(`FAIL ${name}：没报错`); }
  catch (e) { console.log(e.message.includes(text) ? `OK ${name}` : `FAIL ${name}：${e.message}`); }
};
expect("测不出错因", () => make().section("s", { nodes: ["cnm_p227"] })
  .q({ cause: "c1", role: "变式", key: "<", wrong: "<" }, `${frac(2, 9)} ${circle()} ${frac(4, 9)}`), "测不出错因");
expect("变式题缺 wrong", () => make().section("s", { nodes: ["cnm_p227"] })
  .q({ cause: "c1", role: "变式", key: "<" }, "x"), "要写 wrong");
expect("没挂错因", () => make().section("s", { nodes: ["cnm_p227"] }).q({ key: "<" }, "x"), "没挂错因");
expect("判别分不开", () => make().section("s", { nodes: ["cnm_p227"] })
  .q({ cause: "c1", role: "判别", key: "1", wrong: { 甲: "2", 乙: "2" } }, "x"), "分不开");
expect("泄题", () => make().section("s", { nodes: ["cnm_p227"] })
  .q({ cause: "c1", role: "变式", key: "1/5<1/4<3/4", wrong: "1/5<3/4<1/4" }, "排一排：1/5 &lt; 1/4 &lt; 3/4")
  .parent("答案", "").answers().judge().coverage().build("%s"), "印在了学生卷上");
expect("判别两种写法一样", () => make().section("s", { nodes: ["cnm_p227"] })
  .q({ cause: "c1", role: "判别", key: "1", wrong: { 甲: "1", 乙: "1 " } }, "x"), "分不开");
expect("判别只有一种想法", () => make().section("s", { nodes: ["cnm_p227"] })
  .q({ cause: "c1", role: "判别", key: "1", wrong: { 甲: "1" } }, "x"), "至少要两种");
expect("判别几种都写对", () => make().section("s", { nodes: ["cnm_p227"] })
  .q({ cause: "c1", role: "判别", key: "1", accept: ["一"], wrong: { 甲: "1", 乙: "一" } }, "x"), "判别不了");
expect("当面讲要写 talk", () => new Paper({ id: "t", eyebrow: "", title: "t", route: "", running: "t" })
  .causes([{ id: "c1", kind: "概念", claim: "x", mode: "当面讲" }]), "talk");
expect("超纲", () => new Paper({ grade: "二下", eyebrow: "", title: "t", route: "", running: "t" })
  .graph([{ id: "cnm_p227", name: "简单的分数大小比较", role: "本卷节点" }])
  .section("s", { nodes: ["cnm_p227"] }).q({ ans: "x" }, "x").parent("答案", "").answers().coverage().build("%s"), "超纲");
"""


def paperkit_tests() -> None:
    print("\n出卷")
    missing = node_ready()
    if missing:
        SKIPPED.append(f"出卷检查与范例构建（{missing}）")
        print(f"  — 跳过：{missing}")
        return
    probe = TMP / "probe.mjs"
    base = TMP / "probe-paper"
    probe.write_text(PROBE % ((HERE / "paperkit.mjs").as_uri(), base, base), encoding="utf-8")
    out = subprocess.run(["node", str(probe)], capture_output=True, text=True)
    for line in (out.stdout + out.stderr).splitlines():
        if line.startswith(("OK ", "FAIL ")):
            name = "构建检查：" + line.split(" ", 1)[1].split("：")[0]
            if line.startswith("OK "):
                PASSED.append(name)
                print(f"  ✓ {name}")
            else:
                FAILED.append(name)
                print(f"  ✗ {line[5:]}")
    if out.returncode and "OK" not in out.stdout:
        FAILED.append("构建检查脚本")
        print(out.stderr[-800:])
    for script in sorted(REPO.glob("examples/*/build_worksheet.mjs")):
        name = f"范例构建：{script.parent.name}"
        run = subprocess.run(["node", str(script)], cwd=script.parent, capture_output=True, text=True)
        if run.returncode == 0:
            PASSED.append(name)
            note = "（没找到 Chromium，只出了 HTML）" if "没找到 Chromium" in run.stdout else ""
            print(f"  ✓ {name}{note}")
        else:
            FAILED.append(name)
            print(f"  ✗ {name}\n{run.stderr[-600:]}")


if __name__ == "__main__":
    if "--quick" not in sys.argv:
        paperkit_tests()
    print(f"\n通过 {len(PASSED)}，失败 {len(FAILED)}" + (f"，跳过：{'；'.join(SKIPPED)}" if SKIPPED else ""))
    shutil.rmtree(TMP, ignore_errors=True)
    sys.exit(1 if FAILED else 0)
