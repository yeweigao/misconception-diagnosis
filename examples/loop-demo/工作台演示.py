#!/usr/bin/env python3
"""工作台演示：编一个孩子「小满」五周的错题本，画出 工作台.html。孩子、作业、照片全是编的。

  python3 examples/loop-demo/工作台演示.py            档案写在临时目录，打印工作台的路径
  MD_LEARNERS=某目录 python3 …/工作台演示.py          写到指定目录

剧本（今天是 2026-11-26），每一种状态和要做的事都出现一次：
  c1 分母当整数比        练过、作业里隔开对了 → 已掌握 → 两次复查都对 → 归档
  c2 排队只挑最小        三张卷子都没练过（中间换过一次路）→ 当面讲
  c3 同分子紧跟同分母串线  练过 → 已掌握 → 复查一次 → 复查到期，等作业
  c4 抄错数（习惯）       练过 → 已掌握 → 11-24 作业又错 → 复发，排进下一张
  cA / cB 数轴两种说法    判别卷收回：cA 命中 3 道 → 查清，cB 推翻；cA 的第一张练习卷还没收回
作业照片用 Pillow 现画（印刷体题目、蓝笔作答、红笔批改），错题按 box 切图、按 answer_box 出空白版。
"""

from __future__ import annotations

import os
import sys
import tempfile
from datetime import date
from pathlib import Path

os.environ.setdefault("MD_LEARNERS", tempfile.mkdtemp(prefix="md-workboard-"))
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import learner  # noqa: E402
import workboard  # noqa: E402

CHILD = "小满"
TODAY = date(2026, 11, 26)
FONT = "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"

CAUSES = [
    {"id": "c1", "kind": "概念", "claim": "分子都是 1 时，把分母当整数比：分母大的分数大", "nodes": ["cnm_p227", "份越多每份越小"],
     "looks_like": "1/3 ○ 1/5", "wrong_as": "1/3 ○ 1/5 填 <",
     "notes": [{"source": "作业照片", "what": "第 2 题 1/3 ○ 1/5 填了 <；同页同分母的两题都对，排除「整个不会比」"}]},
    {"id": "c2", "kind": "方法", "claim": "排成一串时只挑出最小的，其余照题面抄", "nodes": ["cnm_p227", "排队把两次比较接成一条链"],
     "looks_like": "三个分数从小到大排", "wrong_as": "3/4、1/5、1/4 排成 1/5<3/4<1/4",
     "notes": [{"source": "作业照片", "what": "草稿里两两比较都写对了，最后一串里 3/4、1/4 保持了题面顺序"}]},
]
LATER = [
    {"id": "c3", "kind": "触发", "claim": "同分子题紧跟在同分母题后面，沿用了「看分子」", "nodes": ["cnm_p227"],
     "looks_like": "同分母题后面接同分子题", "wrong_as": "3/8 ○ 3/5 填 >",
     "notes": [{"source": "作业照片", "what": "第 5 题紧跟三道同分母题；家长说单独问她会"}]},
    {"id": "c4", "kind": "习惯", "claim": "竖式抄题时把两位数的个位十位抄反", "nodes": ["cnm_p033"],
     "looks_like": "两位数加减竖式", "wrong_as": "46+27 抄成 64+27",
     "notes": [{"source": "作业照片", "what": "横式 46+27，竖式上写的是 64；同页别的竖式都对"}]},
]
RIVALS = [
    {"id": "cA", "kind": "概念", "claim": "数轴上数刻度点当份数：0 到 1 之间 5 个点就说是 5 份", "nodes": ["cnm_p226", "点和段不分"],
     "pending": True, "looks_like": "数轴上标分数", "wrong_as": "平均分 4 份的数轴上，第 1 格标成 1/5",
     "notes": [{"source": "作业照片", "what": "数轴题标成 1/5；同页涂色题 1/4 写对了"}]},
    {"id": "cB", "kind": "习惯", "claim": "会数份，只是从 1 开始数刻度、把 0 漏了", "nodes": ["cnm_p226"], "pending": True,
     "looks_like": "数轴上标分数", "wrong_as": "第 1 格标成第 2 格的数"},
]


# ───────── 现画作业照片 ─────────

def sheet(name: str, rows: list[tuple[str, str, str, bool]]) -> tuple[Path, list[dict]]:
    """rows: (题号, 题目, 孩子写的, 对不对)。返回照片路径和每题的 box / answer_box（0–1 比例）。"""
    from PIL import Image, ImageDraw, ImageFont
    W, H = 1400, 160 + 150 * len(rows)
    im = Image.new("RGB", (W, H), (252, 251, 246))
    d = ImageDraw.Draw(im)
    try:
        f, hand, small = (ImageFont.truetype(FONT, s) for s in (44, 50, 30))
    except OSError:
        f = hand = small = ImageFont.load_default()
    d.text((60, 46), "数学课堂作业", font=small, fill=(90, 90, 90))
    d.line((60, 100, W - 60, 100), fill=(180, 180, 180), width=2)
    boxes = []
    for i, (no, stem, wrote, ok) in enumerate(rows):
        y = 140 + 150 * i
        d.text((70, y + 20), f"{no}.  {stem}", font=f, fill=(26, 26, 26))
        ax = 70 + d.textlength(f"{no}.  {stem}", font=f) + 30
        d.text((ax, y + 12), wrote, font=hand, fill=(34, 64, 178))
        aw = d.textlength(wrote, font=hand)
        mark = (ax + aw + 40, y + 10)
        if ok:
            d.line((mark[0], mark[1] + 30, mark[0] + 18, mark[1] + 50, mark[0] + 52, mark[1] + 2), fill=(206, 40, 40), width=6)
        else:
            d.line((mark[0], mark[1] + 4, mark[0] + 46, mark[1] + 50), fill=(206, 40, 40), width=6)
            d.line((mark[0] + 46, mark[1] + 4, mark[0], mark[1] + 50), fill=(206, 40, 40), width=6)
        x1 = min(W - 40, mark[0] + 80)
        boxes.append({"box": [50 / W, (y - 6) / H, x1 / W, (y + 96) / H],
                      "answer_box": [(ax - 10) / W, (y + 2) / H, x1 / W, (y + 86) / H]})
    path = Path(tempfile.mkdtemp(prefix="md-photo-")) / f"{name}.png"
    im.save(path)
    return path, boxes


def school(on: str, source: str, rows: list[tuple[str, str, str, bool, str | None]], extra: dict | None = None) -> dict:
    photo, boxes = sheet(f"{on}-{source}", [r[:4] for r in rows])
    items = []
    for (no, stem, wrote, ok, cause), b in zip(rows, boxes):
        item = {"no": no, "stem": stem, "answer": wrote, "correct": ok}
        if cause:
            item["cause"] = cause
        if not ok:
            item.update(b)
        items.append(item)
    return {**(extra or {}), "sightings": [{"date": on, "kind": "学校", "source": source, "photo": str(photo), "items": items}]}


# ───────── 卷子（只有记录，演示不排版） ─────────

def paper(pid: str, on: str, title: str, items: list[tuple]) -> dict:
    """items: (错因, 用途, 答案, 那个想法会写成, 题目)。"""
    causes = sorted({c for c, *_ in items}, key=lambda c: [x[0] for x in items].index(c))
    return {"papers": [{"id": pid, "date": on, "title": title, "causes": causes,
                        "items": [{"no": str(i + 1), "cause": c, "role": r, "answer": k, "stem": stem,
                                   **({"wrong": w} if w is not None else {})} for i, (c, r, k, w, stem) in enumerate(items)]}]}


def back(pid: str, on: str, finals: list[str]) -> dict:
    return {"collect": {"paper": pid, "date": on, "items": {str(i + 1): {"final": v} for i, v in enumerate(finals)}}}


C1 = [("c1", "搭桥", "甲", "乙", "条形图：哪条涂色长"), ("c1", "变式", ">", "<", "1/4 ○ 1/6"), ("c1", "变式", "<", ">", "1/9 ○ 1/2"),
      ("c1", "变式", "<", ">", "1/7 ○ 1/5"), ("c1", "对照", "<", ">", "2/7 ○ 5/7"), ("c1", "换外壳", "剪4段的", "剪7段的", "绳子剪 4 段和 7 段"),
      ("c1", "原题", ">", "<", "1/3 ○ 1/5")]
C2 = [("c2", "搭桥", "1/9<1/6<1/3", "1/9<1/3<1/6", "先比再接成一串"), ("c2", "变式", "1/7<2/7<3/7", "1/7<3/7<2/7", "3/7、1/7、2/7"),
      ("c2", "变式", "1/8<1/4<1/2", "1/8<1/2<1/4", "1/2、1/8、1/4"), ("c2", "原题", "1/5<1/4<3/4", "1/5<3/4<1/4", "3/4、1/5、1/4")]

STEPS = [
    ("2026-10-20", school("2026-10-20", "课时3 作业", [
        ("1", "2/9、4/9、6/9 从小到大", "2/9<4/9<6/9", True, None), ("2", "1/3 ○ 1/5", "<", False, "c1"),
        ("3", "4/5 ○ 3/5", ">", True, None), ("4", "3/4、1/5、1/4 从小到大", "1/5<3/4<1/4", False, "c2")],
        {"child": {"grade": "三上"}, "causes": CAUSES})),
    ("2026-10-21", paper("p1", "2026-10-21", "分数比大小", C1 + C2)),
    ("2026-10-22", back("p1", "2026-10-22", ["甲", ">", "<", "<", ">", "剪4段的", ">",
                                            "1/9<1/3<1/6", "1/7<3/7<2/7", "1/8<1/4<1/2", "1/4<1/5<3/4"])),
    ("2026-10-27", school("2026-10-27", "课时5 作业", [
        ("1", "1/4 ○ 1/7", ">", True, "c1"), ("2", "5/8 ○ 3/8", ">", True, None), ("3", "3/8 ○ 3/5", ">", False, "c3"),
        ("4", "46 + 27（列竖式）", "91", False, "c4")], {"causes": LATER})),
    ("2026-10-28", paper("p2", "2026-10-28", "排一排 · 混着比", [
        *C2, ("c3", "变式", "<", ">", "4/9 ○ 4/7（前面三道同分母）"), ("c3", "变式", ">", "<", "2/3 ○ 2/5"),
        ("c3", "对照", ">", "<", "5/6 ○ 1/6"), ("c3", "原题", "<", ">", "3/8 ○ 3/5"),
        ("c4", "变式", "81", "99", "38 + 43 竖式"), ("c4", "原题", "73", "91", "46 + 27 竖式")])),
    ("2026-10-29", back("p2", "2026-10-29", ["1/9<1/6<1/3", "1/7<3/7<2/7", "1/8<1/2<1/4", "1/5<1/4<3/4",
                                            "<", ">", ">", "<", "81", "73"])),
    ("2026-11-03", school("2026-11-03", "课时7 作业", [
        ("1", "1/6 ○ 1/9", ">", True, "c1"), ("2", "35 + 48（竖式）", "83", True, "c4"), ("3", "2/5 + 1/5", "3/5", True, None)])),
    ("2026-11-10", school("2026-11-10", "第 7 单元练习", [
        ("1", "1/2 ○ 1/8", ">", True, "c1"), ("3", "2/9 ○ 2/7（接在同分母题后）", "<", True, "c3"),
        ("4", "1/3、2/3、1/6 从小到大", "1/3<1/6<2/3", False, "c2"), ("6", "53 + 29（竖式）", "82", True, "c4")])),
    ("2026-11-17", school("2026-11-17", "课时9 作业", [
        ("1", "在数轴上标出 1/4（0 到 1 平均分 4 份）", "1/5", False, "cA"), ("2", "涂色表示 1/4", "1/4", True, None),
        ("3", "5/7 ○ 5/9（接在同分母题后）", ">", True, "c3")], {"causes": RIVALS})),
    ("2026-11-18", paper("p5", "2026-11-18", "数轴上的分数 · 判别", [
        ("cA", "判别", "1/3", {"cA": "1/4", "cB": "2/3"}, "数轴平均分 3 份，第 1 格"),
        ("cA", "判别", "2/5", {"cA": "2/6", "cB": "3/5"}, "数轴平均分 5 份，第 2 格"),
        ("cA", "判别", "1/2", {"cA": "1/3", "cB": "1/2"}, "数轴平均分 2 份，第 1 格")])),
    ("2026-11-19", back("p5", "2026-11-19", ["1/4", "2/6", "1/3"])),
    ("2026-11-21", paper("p3", "2026-11-21", "排一排 · 换个路", [
        ("c2", "前置", "1/3", None, "1/3 和 1/6 哪个大"), ("c2", "搭桥", "1/6<1/3<1/2", "1/6<1/2<1/3", "条形图：三条比一比"),
        ("c2", "搭桥", "1/8<1/5<1/2", "1/8<1/2<1/5", "条形图：先比两条，再接一条"),
        ("c2", "变式", "1/9<2/9<5/9", "1/9<5/9<2/9", "5/9、1/9、2/9"), ("c2", "原题", "1/5<1/4<3/4", "1/5<3/4<1/4", "3/4、1/5、1/4")])),
    ("2026-11-22", back("p3", "2026-11-22", ["1/3", "1/6<1/2<1/3", "1/8<1/5<1/2", "1/9<5/9<2/9", "1/5<3/4<1/4"])),
    ("2026-11-24", school("2026-11-24", "课时11 作业", [
        ("1", "62 + 19（竖式）", "107", False, "c4"), ("2", "1/5 ○ 1/3", "<", True, "c1"), ("3", "7/10 - 3/10", "4/10", True, None)])),
    ("2026-11-25", paper("p6", "2026-11-25", "数轴上数份", [
        ("cA", "搭桥", "1/4", "1/5", "纸条对折再对折，标出第 1 份"), ("cA", "变式", "2/3", "2/4", "平均分 3 份的数轴，第 2 格"),
        ("cA", "变式", "3/5", "3/6", "平均分 5 份的数轴，第 3 格"), ("cA", "对照", "4", "5", "数轴上 0 到 1 有几段")])),
]


def main() -> Path:
    learner.shutil.rmtree(learner.folder(CHILD), ignore_errors=True)
    record = learner.load(CHILD)
    for on, batch in STEPS:
        learner.round_trip(record, batch, CHILD, date.fromisoformat(on))
        learner.save(CHILD, record)
    return workboard.build(CHILD, TODAY)


if __name__ == "__main__":
    print(main())
