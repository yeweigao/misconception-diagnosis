#!/usr/bin/env python3
"""工作台：把孩子的错题本画成一页（单文件 HTML，离线、手机能看），每轮 round 自动刷新。

  python3 scripts/workboard.py <孩子> [--on 日期]    写出 <孩子>/工作台.html

一页回答一个问题：孩子在进步吗、这周我该做什么。
  总览    五个数（在练、已掌握、预测命中、到掌握几张卷子、复发）· 错因旅程（每个错因一条泳道：
          状态色带、学校作业的对错、每张卷子的逐题结果、今天线、下一次到期）· 这周要做的事 · 最近收回的卷子
  错题墙  学校原题的切图，配上之后每一次同类题的对错；可以打印
  病根地图 挂过错因的知识点和它们的先修，按年级从左往右排：问题在哪一层一眼看到

页面是 workboard/workboard.html 模板，数据以 JSON 内联；切图按相对路径引用孩子目录里的 错题/。
"""

from __future__ import annotations

import json
import sys
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import learner  # noqa: E402

TEMPLATE = HERE / "workboard" / "workboard.html"
ATTENTION = {"当面讲": 0, "换路": 1}
STATE_ORDER = {"复发": 2, "新错": 3, "练习中": 4, "已掌握": 5, "归档": 6, "推翻": 7}


def iso(d) -> str | None:
    return d.isoformat() if d else None


def build_data(record: dict, child: str, on: date | None = None) -> dict:
    on = on or learner.today()
    states = learner.statuses(record, on)
    tries = learner.attempts(record)
    plan = learner.plan_next(record, on)
    planned = {e["id"]: e for e in plan["causes"]}
    papers = {p["id"]: p for p in record["papers"]}
    sightings = {s["id"]: s for s in record["sightings"]}

    causes = []
    for c in record["causes"]:
        st = states[c["id"]]
        events = []
        for t in tries.get(c["id"], []):
            sg = sightings.get(t["sighting"], {})
            item = next((it for it in sg.get("items", []) if it.get("no") == t["no"]), {})
            events.append({"date": iso(t["date"]), "src": t["kind"], "paper": sg.get("paper"), "no": t["no"],
                           "ok": t["ok"], "role": t["role"], "answer": str(t["answer"]), "match": t["match"],
                           "helped": t["helped"], "crop": item.get("crop", ""), "blank": item.get("blank_crop", ""),
                           "stem": item.get("stem", ""), "source": t["source"]})
        sheets = []
        for sg in sorted(record["sightings"], key=lambda s: s["date"]):
            if sg.get("kind") != "举一反三":
                continue
            rows = [it for it in sg.get("items", []) if c["id"] in learner.as_list(it.get("cause"))
                    or (isinstance(_wrong(papers, sg, it), dict) and c["id"] in _wrong(papers, sg, it))]
            if rows:
                sheets.append({"paper": sg.get("paper"), "date": sg["date"], "helped": bool(sg.get("helped")),
                               "items": [{"no": it["no"], "role": it.get("role", ""), "ok": bool(it.get("correct")),
                                          "match": it.get("match", ""), "skipped": bool(it.get("skipped"))} for it in rows]})
        entry = planned.get(c["id"], {})
        causes.append({
            "id": c["id"], "claim": c["claim"], "short": learner.short(c["claim"]), "kind": c["kind"],
            "state": st["state"], "todo": st["todo"], "due": iso(st["due"]), "stuck": st.get("stuck", 0),
            "relapses": st.get("relapses", 0), "pending": bool(c.get("pending")), "ruled_out": c.get("ruled_out"),
            "since": c.get("since"), "looks_like": c.get("looks_like", ""), "wrong_as": c.get("wrong_as", ""),
            "ask": c.get("ask") or learner.RECIPES["ask"][c["kind"]], "notes": c.get("notes", []),
            "nodes": [{"id": n, "name": learner.node_name(n)} for n in c.get("nodes", [])],
            "history": [[iso(d), s] for d, s in st.get("history", [])],
            "events": events, "sheets": sheets, "mode": entry.get("mode"),
            "waiting": next((p["id"] for p in record["papers"]
                             if p.get("status") != "已回收" and c["id"] in p.get("causes", [])), None),
        })
    causes.sort(key=lambda c: (ATTENTION.get(c["mode"] or "", 9), STATE_ORDER.get(c["state"], 8), c["since"] or ""))

    dates = [s["date"] for s in record["sightings"]] + [c["since"] for c in record["causes"] if c.get("since")]
    start = min(dates) if dates else on.isoformat()
    future = [c["due"] for c in causes if c["due"] and c["state"] != "推翻"]
    end = max([on.isoformat(), *[d for d in future if d <= (on + timedelta(days=21)).isoformat()]])

    return {
        "child": {"name": record["child"].get("name", child), "grade": record["child"].get("grade", "")},
        "today": on.isoformat(), "start": start, "end": end,
        "kpi": kpis(record, states, on), "causes": causes,
        "actions": actions(record, states, plan, on, child),
        "papers": [{"id": p["id"], "date": p.get("date", ""), "title": p.get("title", ""), "status": p.get("status", ""),
                    "causes": p.get("causes", []), "count": len(p.get("items", []))} for p in record["papers"]],
        "latest": latest_sheet(record, states),
        "map": node_map(record, states),
        "has3d": (learner.folder(child) / "知识图谱.html").exists(),
    }


def _wrong(papers: dict, sg: dict, it: dict):
    paper = papers.get(sg.get("paper"), {})
    return next((x.get("wrong") for x in paper.get("items", []) if x.get("no") == it.get("no")), None)


def hit_of(sg: dict) -> tuple[int, int]:
    answered = hits = 0
    for it in sg.get("items", []):
        if it.get("skipped") or it.get("blank"):
            continue
        answered += 1
        if it.get("correct") or it.get("match") in ("原错法", "前置没过") or str(it.get("match", "")).startswith("判别："):
            hits += 1
    return hits, answered


def kpis(record: dict, states: dict, on: date) -> dict:
    live = {k: v for k, v in states.items() if v["state"] != "推翻"}
    split = {k: sum(1 for v in live.values() if v["state"] == k) for k in ("复发", "新错", "练习中")}
    week_ago = on - timedelta(days=7)
    good = ("已掌握", "归档")

    def state_on(st, when):
        cur = None
        for d, s in st.get("history", []):
            if d <= when:
                cur = s
        return cur

    mastered_now = sum(1 for v in live.values() if v["state"] in good)
    mastered_then = sum(1 for v in live.values() if state_on(v, week_ago) in good)
    series = []
    for sg in sorted(record["sightings"], key=lambda s: s["date"]):
        if sg.get("kind") == "举一反三" and not sg.get("helped"):
            h, a = hit_of(sg)
            if a:
                series.append({"paper": sg.get("paper"), "date": sg["date"], "h": h, "a": a})
    pg = learner.progress(record)
    recent = sum(1 for v in live.values() for d, s in v.get("history", []) if s == "复发" and (on - d).days <= 14)
    return {"open": sum(split.values()), "split": split, "mastered": mastered_now,
            "archived": sum(1 for v in live.values() if v["state"] == "归档"),
            "mastered_delta": mastered_now - mastered_then, "hit": list(pg["hit"]), "series": series,
            "ptm": pg["papers_to_master"], "relapses": pg["relapses"], "relapses_recent": recent,
            "ruled": sum(1 for v in states.values() if v["state"] == "推翻"), "total": len(live)}


def actions(record: dict, states: dict, plan: dict, on: date, child: str) -> list[dict]:
    name = record["child"].get("name", child)
    causes = {c["id"]: c for c in record["causes"]}
    out = []
    for e in plan["causes"]:
        if e["mode"] == "当面讲":
            out.append({"kind": "talk", "tone": "warn", "title": "当面讲 5 分钟", "cause": e["id"],
                        "meta": learner.short(e["claim"], 22), "detail": e["ask"]})
    for p in record["papers"]:
        if p.get("status") == "已回收":
            continue
        days = (on - (learner.day(p.get("date")) or on)).days
        out.append({"kind": "collect", "tone": "warn" if days >= 5 else "accent", "title": f"收回卷子 {p['id']}",
                    "meta": f"{p.get('title', '')} · 已发 {days} 天", "paper": p["id"],
                    "copy": f"{name} 做完了卷子 {p['id']}，照片在这里："})
    practice = [e for e in plan["causes"] if e["mode"] in ("练", "换路", "当面讲", "判别") and e["roles"]]
    if practice:
        switch = any(e["mode"] == "换路" for e in practice)
        out.append({"kind": "print", "tone": "accent", "title": "出下一张" + ("（换路）" if switch else ""),
                    "meta": f"约 {plan['items']} 题 · {plan['minutes']} 分钟 · {len(practice)} 个错因",
                    "copy": f"给 {name} 出下一张卷子"})
    reviews = [e for e in plan["causes"] if e["mode"] == "复查"]
    for e in reviews:
        st = states[e["id"]]
        late = (on - st["due"]).days if st["due"] else 0
        out.append({"kind": "review", "tone": "warn" if late > 3 else "muted",
                    "title": "复查小卷" if late > 3 else "复查 · 等作业", "cause": e["id"],
                    "meta": f"{learner.short(e['claim'], 18)} · 到期 {st['due'].strftime('%m-%d') if st['due'] else '—'}",
                    "copy": f"给 {name} 出一张 3 题复查小卷" if late > 3 else None})
    upcoming = sorted((st["due"], cid) for cid, st in states.items()
                      if st["todo"] == "复查" and st["due"] and st["due"] > on and not any(a.get("cause") == cid for a in out))
    for due, cid in upcoming[:2]:
        out.append({"kind": "later", "tone": "muted", "title": f"{due.strftime('%m-%d')} 复查", "cause": cid,
                    "meta": learner.short(causes[cid]["claim"], 22)})
    return out


def latest_sheet(record: dict, states: dict, n: int = 4) -> list[dict]:
    """最近收回的几张卷子，新的在上：每题的结果。"""
    done = sorted((s for s in record["sightings"] if s.get("kind") == "举一反三"), key=lambda s: s["date"], reverse=True)[:n]
    causes = {c["id"]: c for c in record["causes"]}
    out = []
    for sg in done:
        paper = next((p for p in record["papers"] if p["id"] == sg.get("paper")), {})
        items = []
        for it in sg.get("items", []):
            cid = learner.as_list(it.get("cause"))[0] if it.get("cause") else ""
            items.append({"no": it["no"], "role": it.get("role", ""), "ok": bool(it.get("correct")),
                          "match": it.get("match", ""), "answer": str(it.get("answer", "")),
                          "skipped": bool(it.get("skipped")), "blank": bool(it.get("blank")),
                          "short": learner.short(causes[cid]["claim"], 16) if cid in causes else ""})
        h, a = hit_of(sg)
        out.append({"paper": sg.get("paper"), "title": paper.get("title", sg.get("source", "")), "date": sg["date"],
                    "helped": bool(sg.get("helped")), "hit": [h, a], "items": items,
                    "ok": sum(1 for it in sg.get("items", []) if it.get("correct")),
                    "count": sum(1 for it in sg.get("items", []) if not it.get("skipped"))})
    return out


def node_map(record: dict, states: dict) -> dict:
    """病根地图：挂过错因 / 出现在作答里的知识点，加它们 1 跳的 hard 先修；按年级学期分列。"""
    tax = learner.taxonomy()
    observed = learner.node_states(record)
    nodes, edges = {}, set()
    for c in record["causes"]:
        st = states[c["id"]]["state"]
        curriculum = [n for n in c.get("nodes", []) if learner.is_curriculum(n)]
        for n in c.get("nodes", []):
            node = nodes.setdefault(n, {"id": n, "name": learner.node_name(n), "causes": [], "cog": not learner.is_curriculum(n)})
            node["causes"].append({"id": c["id"], "state": st})
            if node["cog"] and curriculum:
                node["anchor"] = curriculum[0]
                edges.add((n, curriculum[0], "cog"))
    for n, st in observed.items():
        node = nodes.setdefault(n, {"id": n, "name": learner.node_name(n), "causes": [], "cog": not learner.is_curriculum(n)})
        node["seen"] = st["state"]
    if tax:
        deps = learner._extra("dependencies")
        touched = {n for n in nodes if learner.is_curriculum(n)}
        for e in deps:
            if e.get("strength", "hard") != "hard" or e["topicId"] not in touched:
                continue
            pre = e["prerequisiteId"]
            if pre not in tax["topics"]:
                continue
            nodes.setdefault(pre, {"id": pre, "name": learner.node_name(pre), "causes": [], "cog": False, "ghost": True})
            edges.add((pre, e["topicId"], "pre"))
        for n in nodes.values():
            topic = tax["topics"].get(n["id"])
            if topic:
                n["grade"] = f"{topic.get('grade', '')}{topic.get('semester', '')}"
                n["key"] = learner.grade_key(n["grade"])
    for n in nodes.values():
        if n["cog"] and n.get("anchor") in nodes:
            n["key"] = nodes[n["anchor"]].get("key")
    return {"nodes": list(nodes.values()), "edges": [list(e) for e in sorted(edges)]}


def render(data: dict) -> str:
    html = TEMPLATE.read_text(encoding="utf-8")
    payload = json.dumps(data, ensure_ascii=False, default=str).replace("</", "<\\/")
    return (html.replace("__TITLE__", f"{data['child']['name']} · 错题本工作台")
                .replace("/*__DATA__*/null", payload))


def build(child: str, on: date | None = None, record: dict | None = None) -> Path:
    record = record if record is not None else learner.load(child)
    out = learner.folder(child) / "工作台.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(build_data(record, child, on)), encoding="utf-8")
    return out


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    when = learner.day(learner.option(sys.argv, "--on"))
    print(f"写出 {build(sys.argv[1], when)}")
