#!/usr/bin/env python3
"""两种最怕的失败，系统会不会发现、会不会换路。孩子和作答都是编的，档案写在临时目录。

  一、做了还是不会：连着两张卷子练不过 → 换路（测前一级知识、多用图）；三张还不过 → 请家长当面讲
  二、今天会明天忘：练过了、隔几天学校作业也对了 → 已掌握；到期自动排复查；复查时又错 → 复发、重练
  三、两种说法分不清：并列两个候选，判别题收回后自动判出谁输谁赢

运行：python3 examples/loop-demo/两种失败.py      每一轮打印「给家长」的那几句话
scripts/selftest.py 用同样的剧本做回归。
"""

from __future__ import annotations

import os
import sys
import tempfile
from datetime import date
from pathlib import Path

os.environ.setdefault("MD_LEARNERS", tempfile.mkdtemp(prefix="md-demo-"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import learner  # noqa: E402

C1 = {"id": "c1", "kind": "概念", "claim": "分子都是 1 时，把分母当整数比：分母大的分数大",
      "nodes": ["cnm_p227"], "looks_like": "1/3 ○ 1/5", "wrong_as": "1/3 ○ 1/5 填 <"}
C2 = {"id": "c2", "kind": "方法", "claim": "排成一串时只挑出最小的，其余照题面抄",
      "nodes": ["cnm_p227"], "looks_like": "三个分数从小到大排", "wrong_as": "3/4、1/5、1/4 排成 1/5<3/4<1/4"}


def school(on: str, rows: list[tuple[str, str, bool]]) -> dict:
    """学校作业：[(题号, 错因, 对不对)]。"""
    return {"sightings": [{"date": on, "kind": "学校", "source": f"作业 {on}",
                           "items": [{"no": no, "answer": "?", "correct": ok, "cause": c} for no, c, ok in rows]}]}


def paper(pid: str, on: str, cause: str, roles: list[str]) -> dict:
    """一张只有记录的卷子（演示用，不排版）：每题答案都是 A，原来那个想法写 B。"""
    return {"papers": [{"id": pid, "date": on, "title": f"练习 {pid}", "causes": [cause],
                        "items": [{"no": str(i + 1), "cause": cause, "role": r, "answer": "A", "wrong": "B"}
                                  for i, r in enumerate(roles)]}]}


def back(pid: str, on: str, answers: str) -> dict:
    """收回：answers 每个字是一题的作答（A 对、B 原错法）。"""
    return {"collect": {"paper": pid, "date": on, "items": {str(i + 1): {"final": a} for i, a in enumerate(answers)}}}


def play(child: str, steps: list[tuple[str, dict]], say=print) -> list[dict]:
    record = learner.load(child)
    results = []
    for on, batch in steps:
        result = learner.round_trip(record, batch, child, date.fromisoformat(on))
        learner.save(child, record)
        results.append(result)
        say(f"\n— {on} —\n{result['brief']}")
    return results


PRACTICE = ["搭桥", "变式", "变式", "原题"]


def stuck(say=print) -> list[dict]:
    """一、做了还是不会。"""
    return play("卡住", [
        ("2026-11-02", {"child": {"grade": "三上"}, "causes": [C2], **school("2026-11-02", [("4", "c2", False)])}),
        ("2026-11-03", paper("p1", "2026-11-03", "c2", PRACTICE)),
        ("2026-11-04", back("p1", "2026-11-04", "ABBB")),          # 1/4：没练过
        ("2026-11-05", paper("p2", "2026-11-05", "c2", PRACTICE)),
        ("2026-11-06", back("p2", "2026-11-06", "AABB")),          # 2/4：还是没过 → 换路
        ("2026-11-07", paper("p3", "2026-11-07", "c2", ["前置", "搭桥", "搭桥", "变式", "原题"])),
        ("2026-11-08", back("p3", "2026-11-08", "AABBB")),         # 还是不过 → 当面讲
        ("2026-11-10", paper("p4", "2026-11-10", "c2", ["搭桥", "变式", "原题"])),
        ("2026-11-11", back("p4", "2026-11-11", "AAA")),           # 当面讲过之后：过了
    ], say)


def forget(say=print) -> list[dict]:
    """二、今天会明天忘。"""
    return play("遗忘", [
        ("2026-11-02", {"child": {"grade": "三上"}, "causes": [C1], **school("2026-11-02", [("2", "c1", False)])}),
        ("2026-11-03", paper("p1", "2026-11-03", "c1", PRACTICE)),
        ("2026-11-04", back("p1", "2026-11-04", "AAAA")),          # 卷子上全对：只算练习中，还不算会
        ("2026-11-08", school("2026-11-08", [("3", "c1", True)])),  # 隔 4 天学校作业也对 → 已掌握
        ("2026-11-15", {}),                                        # 一周到期：排复查
        ("2026-11-16", school("2026-11-16", [("5", "c1", False)])),  # 复查时又错 → 复发
    ], say)


def rivals(say=print) -> list[dict]:
    """三、两种说法分不清：判别题判。"""
    a = {"id": "cA", "kind": "概念", "claim": "分母大的分数大（把分母当整数比）", "nodes": ["cnm_p227"], "pending": True}
    b = {"id": "cB", "kind": "习惯", "claim": "会比，只是把 ＞ ＜ 写反了", "nodes": ["cnm_p227"], "pending": True}
    # 判别题：两种想法写出的答案不同（其中一种可能正好写对）。答案和每种想法的写法都由出卷脚本算出来，这里直接写结果。
    judge = {"papers": [{"id": "p1", "date": "2026-11-03", "title": "判别", "causes": ["cA", "cB"], "items": [
        {"no": "1", "cause": "cA", "role": "判别", "answer": "1/3", "wrong": {"cA": "1/5", "cB": "1/3"},
         "stem": "1/3 和 1/5，哪个大？写出那个分数"},
        {"no": "2", "cause": "cA", "role": "判别", "answer": "<", "wrong": {"cA": "<", "cB": ">"}, "stem": "2/7 ○ 5/7"},
        {"no": "3", "cause": "cA", "role": "判别", "answer": "剪3段的", "wrong": {"cA": "剪5段的", "cB": "剪3段的"},
         "stem": "两根一样长的绳子，一根剪 3 段、一根剪 5 段，哪根的一段长"}]}]}
    return play("判别", [
        ("2026-11-02", {"child": {"grade": "三上"}, "causes": [a, b], **school("2026-11-02", [("2", "cA", False)])}),
        ("2026-11-03", judge),
        ("2026-11-04", {"collect": {"paper": "p1", "date": "2026-11-04",
                                    "items": {"1": {"final": "1/5"}, "2": {"final": "<"}, "3": {"final": "剪5段的"}}}}),
    ], say)


if __name__ == "__main__":
    for title, fn in (("一、做了还是不会", stuck), ("二、今天会明天忘", forget), ("三、两种说法分不清", rivals)):
        print(f"\n══════ {title} ══════")
        fn()
