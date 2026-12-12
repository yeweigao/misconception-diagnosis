#!/usr/bin/env python3
"""孩子的错题本：一个错因一张卡，状态跟着之后的作答自动走。

档案 <孩子>/learner.json，三样东西：

  错因 causes      一句关于孩子的话：他哪里想错了（「分子都是 1 时，把分母当整数比」）。
                   带类别（概念 / 方法 / 触发 / 习惯）、挂的知识点、同类题长什么样、
                   这个想法会写成什么样、归因的依据。
  看到的 sightings 每一次拍照：学校作业、卷子，或者做完的举一反三卷。逐题记：
                   题号、题干、孩子写的、对错、涂改、属于哪个错因；错题切图存进 错题/。
  卷子 papers      每一张出给他的举一反三卷：每题的答案、属于哪个错因、做什么用、
                   「还是原来那个想法会写成什么」。出卷工具 paperkit 直接写出这份记录。

错因的状态不手填，每次从作答记录算（规则写死，保守）：

  新错     认出来、归了因
  练习中   做过举一反三卷，这个错因的练习题对了六成以上（或者没练过、隔开 ≥ 3 天自己做对了一次）
  已掌握   练习中之后，离上一次错 ≥ 3 天，在学校作业里、或卷子的「复查」题里（混在别的题中间）又做对
  归档     已掌握后，隔 ≥ 1 周、≥ 2 周两次复查都对
  复发     已掌握 / 归档之后同样的错又出现 → 回去重新练，也回头看归因对不对
  推翻     归因被否掉（写 ruled_out）
  大人提示过的作答（helped）照记，但不算证据。

用法：
  learner.py add     <孩子> <batch.json>        合并一次识别 / 一张卷子的记录（格式见 references/learner-record.md）
  learner.py collect <孩子> <回收.json>         收回的举一反三卷：逐题对答案和预写错答，写进错题本
  learner.py book    <孩子> [--html]            错题本：每个错因一张卡；--html 写出带切图的 错题本.html
  learner.py due     <孩子> [--on 日期]          到期：哪些错因该练、该复查
  learner.py next    <孩子> [--on 日期] [--json]  下一张卷子：该放哪些错因、每类题几道（配方见 recipes.json）
  learner.py show    <孩子>                     全档案：错因、待收回的卷子、按知识点看
  learner.py crop    <孩子> <照片> x0 y0 x1 y1 [名字]   试切一块，看清再写进 box（坐标可用 0–1 的比例）
  learner.py map     <孩子>                     知识地图（静态 HTML）
  learner.py dashboard <孩子>                   3D 知识图谱工作台
  learner.py path    <孩子>                     打印档案目录

档案放在 $MD_LEARNERS（默认 ~/Documents/错题图谱）/<孩子>/ 下，不进 skill 仓库。
"""

from __future__ import annotations

import difflib
import html as htmlmod
import json
import os
import re
import shutil
import subprocess
import sys
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("MD_LEARNERS", Path.home() / "Documents" / "错题图谱"))
RECIPES = json.loads((HERE / "recipes.json").read_text(encoding="utf-8"))
KINDS = list(RECIPES["kinds"])
ROLES = list(RECIPES["roles"])
STATES = ["新错", "复发", "练习中", "已掌握", "归档", "推翻"]
SPACING = 3          # 已掌握：离上一次错至少几天
REVIEW_GAP = 7       # 已掌握之后每隔几天复查一次
PRACTICE_PASS = 0.6  # 举一反三卷上，这个错因的练习题对几成算「练习中」


def folder(child: str) -> Path:
    return ROOT / child


def today() -> date:
    return date.today()


def day(text: str | None) -> date | None:
    return date.fromisoformat(text) if text else None


# ═════════════════════════ 读写 ═════════════════════════

def empty(child: str) -> dict:
    return {"version": 2, "child": {"name": child}, "causes": [], "sightings": [], "papers": []}


def load(child: str) -> dict:
    path = folder(child) / "learner.json"
    if not path.exists():
        return empty(child)
    record = json.loads(path.read_text(encoding="utf-8"))
    if record.get("version") != 2:
        record = migrate(record, child)
    for key in ("causes", "sightings", "papers"):
        record.setdefault(key, [])
    return record


def save(child: str, record: dict) -> Path:
    path = folder(child) / "learner.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        shutil.copyfile(path, path.with_suffix(".json.bak"))
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def migrate(old: dict, child: str) -> dict:
    """第一版档案（beliefs / experiments）→ 错题本。原文件留成 learner.json.bak。"""
    record = empty(child)
    record["child"].update(old.get("child", {}))
    status_map = {"猜测": True, "有支持": False, "测实": False, "已解决": False, "推翻": False}
    for b in old.get("beliefs", []):
        cause = {
            "id": b["id"], "kind": b.get("kind", "概念"), "claim": b["claim"],
            "nodes": b.get("nodes", []), "related": b.get("related", []),
            "pending": status_map.get(b.get("status"), False), "since": b.get("since", ""),
            "next": b.get("next", ""),
            "notes": [{"date": e.get("date", ""), "what": e.get("what", ""), "source": e.get("source", ""),
                       "dir": e.get("dir", "支持")} for e in b.get("evidence", [])],
        }
        if b.get("polarity") == "会":
            cause["polarity"] = "会"
        if b.get("status") == "推翻":
            cause["ruled_out"] = {"date": cause["notes"][-1]["date"] if cause["notes"] else "", "why": "旧档案标为推翻"}
        if b.get("status") == "已解决":
            cause["legacy_mastered"] = max((e.get("date", "") for e in b.get("evidence", [])), default="")
        record["causes"].append(cause)
    for e in old.get("experiments", []):
        record["papers"].append({"id": e["id"], "date": e.get("date", ""), "title": e.get("title", ""),
                                 "file": e.get("file", ""), "causes": e.get("tests", []), "items": [],
                                 "status": e.get("status", "待做"), "outcome": e.get("outcome", "")})
    for s in old.get("sightings", []):
        s = dict(s)
        s.setdefault("kind", "举一反三" if s.get("experiment") else "学校")
        if s.get("experiment"):
            s["paper"] = s.pop("experiment")
        s["items"] = [{**it, "no": it.get("no", it.get("item", ""))} for it in s.get("items", [])]
        s.setdefault("id", sighting_id(s))
        record["sightings"].append(s)
    return record


# ═════════════════════════ 图谱（可选：有数据就校验节点、超纲） ═════════════════════════

_TAXONOMY: dict | None = None


def taxonomy() -> dict | None:
    """cn-math 的 topics 与 id 别名。找不到数据返回 None（只警告，不挡写档）。"""
    global _TAXONOMY
    if _TAXONOMY is None:
        candidates = [os.environ.get("CNMT_DATA"), str(Path.home() / "workspace/.cn-math-taxonomy/data")]
        root = next((Path(c).expanduser() for c in candidates if c and (Path(c).expanduser() / "topics.json").exists()), None)
        if root is None:
            _TAXONOMY = {}
        else:
            data = json.loads((root / "topics.json").read_text(encoding="utf-8"))
            topics = data if isinstance(data, list) else data.get("topics", [])
            aliases_path = root / "id-aliases.json"
            aliases = json.loads(aliases_path.read_text(encoding="utf-8")).get("aliases", {}) if aliases_path.exists() else {}
            _TAXONOMY = {"topics": {t["id"]: t for t in topics}, "aliases": aliases}
    return _TAXONOMY or None


def is_curriculum(node: str) -> bool:
    return bool(re.match(r"^cn[a-z]*_", node))


def check_nodes(nodes: set[str], done: list[str]) -> None:
    tax = taxonomy()
    curriculum = sorted(n for n in nodes if is_curriculum(n))
    if not curriculum:
        return
    if tax is None:
        done.append("（没找到 cn-math 数据，课标节点 id 没校验）")
        return
    for n in curriculum:
        if n in tax["topics"]:
            continue
        if n in tax["aliases"]:
            alias = tax["aliases"][n]
            raise ValueError(f"节点 {n}（{alias.get('name', '')}）已在上游合并，改挂到其中之一：{'、'.join(alias.get('targets', []))}")
        close = difflib.get_close_matches(n, tax["topics"].keys(), n=3, cutoff=0.8)
        hint = "；像不像：" + "、".join(f"{c} {tax['topics'][c]['name']}" for c in close) if close else ""
        raise ValueError(f"图谱里没有节点 {n}{hint}")


def node_name(node: str) -> str:
    tax = taxonomy()
    if tax and node in tax["topics"]:
        return tax["topics"][node]["name"]
    return node


# ═════════════════════════ 照片与切图 ═════════════════════════

def slug(text: str) -> str:
    text = re.sub(r"[\\/:*?\"<>|\s（）()《》【】]+", "-", str(text)).strip("-")
    return text[:24] or "x"


def resolve_photo(child: str, photo: str) -> Path | None:
    for candidate in (folder(child) / photo, Path(photo).expanduser()):
        if candidate.exists():
            return candidate.resolve()
    return None


def keep_photo(child: str, sighting: dict, done: list[str]) -> None:
    """照片收进孩子目录的 照片/ 下，记录里存相对路径：档案自带证据，换台电脑也打得开。"""
    photo = sighting.get("photo")
    if not photo:
        return
    src = resolve_photo(child, photo)
    if src is None:
        done.append(f"（照片 {photo} 找不到，没收进档案；切图也会跳过）")
        return
    home = folder(child).resolve()
    if home in src.parents:
        sighting["photo"] = str(src.relative_to(home))
        return
    dest = home / "照片" / f"{sighting['date']}-{src.name}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        shutil.copyfile(src, dest)
    sighting["photo"] = str(dest.relative_to(home))
    done.append(f"照片收进 {sighting['photo']}")


def crop_image(src: Path, box: list[float], out: Path, margin: float = 0.012) -> Path:
    """按 box 切一块。box 是 [x0, y0, x1, y1]：都 ≤ 1 时按比例，否则按像素。四周留一点边。"""
    try:
        from PIL import Image
    except ImportError:
        Image = None
    if Image is not None:
        with Image.open(src) as im:
            width, height = im.size
            x0, y0, x1, y1 = to_pixels(box, width, height, margin)
            out.parent.mkdir(parents=True, exist_ok=True)
            im.crop((x0, y0, x1, y1)).save(out)
        return out
    if shutil.which("convert") and shutil.which("identify"):
        width, height = map(int, subprocess.check_output(["identify", "-format", "%w %h", str(src)]).split())
        x0, y0, x1, y1 = to_pixels(box, width, height, margin)
        out.parent.mkdir(parents=True, exist_ok=True)
        subprocess.check_call(["convert", str(src), "-crop", f"{x1 - x0}x{y1 - y0}+{x0}+{y0}", "+repage", str(out)])
        return out
    raise RuntimeError("切图需要 Pillow（pip install pillow）或 ImageMagick")


def to_pixels(box: list[float], width: int, height: int, margin: float) -> tuple[int, int, int, int]:
    if len(box) != 4:
        raise ValueError(f"box 要四个数 [x0, y0, x1, y1]，收到 {box}")
    x0, y0, x1, y1 = box
    if max(box) <= 1:
        x0, x1, y0, y1 = x0 * width, x1 * width, y0 * height, y1 * height
    pad_x, pad_y = margin * width, margin * height
    x0, x1 = sorted((x0, x1))
    y0, y1 = sorted((y0, y1))
    x0, y0 = max(0, int(x0 - pad_x)), max(0, int(y0 - pad_y))
    x1, y1 = min(width, int(x1 + pad_x)), min(height, int(y1 + pad_y))
    if x1 - x0 < 4 or y1 - y0 < 4:
        raise ValueError(f"box {box} 切出来太小了")
    return x0, y0, x1, y1


def crop_items(child: str, sighting: dict, done: list[str]) -> None:
    """错题（以及写了 keep_crop 的题）按 box 切下来，存进 错题/。已经切过的不重切。"""
    photo = resolve_photo(child, sighting["photo"]) if sighting.get("photo") else None
    for item in sighting.get("items", []):
        if not item.get("box") or item.get("crop"):
            continue
        if item.get("correct") and not item.get("keep_crop"):
            continue
        src = resolve_photo(child, item["photo"]) if item.get("photo") else photo
        if src is None:
            done.append(f"（{item.get('no')} 有 box 但没有照片，没切）")
            continue
        name = f"{sighting['date']}-{slug(sighting.get('source', ''))}-{slug(item.get('no', ''))}.png"
        out = folder(child) / "错题" / name
        try:
            crop_image(src, item["box"], out)
        except Exception as error:  # noqa: BLE001 — 切不了不挡写档
            done.append(f"（{item.get('no')} 没切成：{error}）")
            continue
        item["crop"] = str(out.relative_to(folder(child)))
        done.append(f"切图 {item['crop']}")


# ═════════════════════════ 合并 ═════════════════════════

def sighting_id(s: dict) -> str:
    return "|".join(str(x) for x in (s.get("date", ""), s.get("kind", ""), s.get("paper") or s.get("source", "")))


def as_list(value) -> list:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def merge(record: dict, batch: dict, child: str | None = None) -> list[str]:
    """把一批记录并进档案；返回做了什么。出错抛 ValueError，档案不落盘。

    同一个 id 再写一次是更新，不会重复：错因按 id、卷子按 id、看到的按 id（默认 日期|类型|来源）、
    看到的里面的题按题号、归因依据按内容。
    """
    child = child or record["child"].get("name", "")
    done: list[str] = []
    stamp = today().isoformat()
    nodes = {n for c in batch.get("causes", []) for n in [*c.get("nodes", []), *c.get("related", [])]}
    nodes |= {n for s in batch.get("sightings", []) for it in s.get("items", []) for n in it.get("nodes", [])}
    check_nodes(nodes, done)   # 先校验，再动照片和切图
    record["child"].update(batch.get("child", {}))

    causes = {c["id"]: c for c in record["causes"]}
    for item in batch.get("causes", []):
        if "id" not in item:
            raise ValueError(f"错因缺 id：{json.dumps(item, ensure_ascii=False)[:60]}")
        if item["id"] in causes:
            cause = causes[item["id"]]
            notes = item.pop("notes", [])
            cause.update(item)
            seen = {n.get("what") for n in cause.setdefault("notes", [])}
            for n in notes:
                n.setdefault("date", stamp)
                if n.get("what") not in seen:      # 同一句依据只记一次
                    cause["notes"].append(n)
                    seen.add(n.get("what"))
            done.append(f"错因 {item['id']} 更新")
        else:
            for key in ("claim", "kind"):
                if key not in item:
                    raise ValueError(f"新错因 {item['id']} 缺 {key}")
            item.setdefault("nodes", [])
            seen_on = [s.get("date", stamp) for s in batch.get("sightings", [])
                       if any(item["id"] in as_list(it.get("cause")) for it in s.get("items", []))]
            item.setdefault("since", min(seen_on) if seen_on else stamp)   # 首见：本批里第一次出现它的那次作业
            item.setdefault("notes", [])
            for n in item["notes"]:
                n.setdefault("date", item["since"])
            record["causes"].append(item)
            causes[item["id"]] = item
            done.append(f"错因 {item['id']} 新建（{item['kind']}）：{item['claim']}")
        cause = causes[item["id"]]
        if cause["kind"] not in KINDS:
            raise ValueError(f"错因 {cause['id']} 的类别「{cause['kind']}」不认识；可用：{'、'.join(KINDS)}")

    papers = {p["id"]: p for p in record["papers"]}
    for item in batch.get("papers", []):
        if "id" not in item:
            raise ValueError("卷子缺 id")
        for c in item.get("causes", []):
            if c not in causes:
                raise ValueError(f"卷子 {item['id']} 检验的错因 {c} 不在错题本里")
        for it in item.get("items", []):
            for c in as_list(it.get("cause")):
                if c not in causes:
                    raise ValueError(f"卷子 {item['id']} 第 {it.get('no')} 题挂的错因 {c} 不在错题本里")
        if item["id"] in papers:
            papers[item["id"]].update(item)
            done.append(f"卷子 {item['id']} 更新")
        else:
            item.setdefault("date", stamp)
            item.setdefault("status", "待做")
            record["papers"].append(item)
            papers[item["id"]] = item
            done.append(f"卷子 {item['id']} 登记：{item.get('title', '')}（{len(item.get('items', []))} 题）")

    sightings = {s.get("id") or sighting_id(s): s for s in record["sightings"]}
    for item in batch.get("sightings", []):
        item.setdefault("date", stamp)
        item.setdefault("kind", "学校")
        if item["kind"] not in ("学校", "举一反三"):
            raise ValueError(f"看到的类型「{item['kind']}」不认识：学校 或 举一反三")
        if item.get("paper") and item["paper"] not in papers:
            raise ValueError(f"看到的记录引用了不存在的卷子 {item['paper']}")
        item.setdefault("id", sighting_id(item))
        for it in item.get("items", []):
            if "no" not in it:
                raise ValueError(f"{item['id']} 里有一题没写题号 no")
            if "correct" not in it and not it.get("blank") and not it.get("skipped"):
                raise ValueError(f"{item['id']} 第 {it['no']} 题没写对错（correct）")
            for c in as_list(it.get("cause")):
                if c not in causes:
                    raise ValueError(f"{item['id']} 第 {it['no']} 题挂的错因 {c} 不在错题本里：先在 causes 里建它")
        if child:
            keep_photo(child, item, done)
        if item["id"] in sightings:
            old = sightings[item["id"]]
            by_no = {it["no"]: it for it in old.get("items", [])}
            for it in item.pop("items", []):
                if it["no"] in by_no:
                    by_no[it["no"]].update(it)
                else:
                    old.setdefault("items", []).append(it)
            old.update(item)
            target = old
            done.append(f"看到 {item['id']} 更新")
        else:
            record["sightings"].append(item)
            sightings[item["id"]] = item
            target = item
            wrong = sum(1 for it in item.get("items", []) if not it.get("correct"))
            done.append(f"看到 {item['date']} {item.get('source', '')}：{len(item.get('items', []))} 题，错 {wrong}")
        if child:
            crop_items(child, target, done)

    return done


# ═════════════════════════ 状态：从作答记录算 ═════════════════════════

def attempts(record: dict) -> dict[str, list[dict]]:
    """每个错因的作答：按日期排，同一次拍照的放一组。"""
    out: dict[str, list[dict]] = defaultdict(list)
    for order, s in enumerate(sorted(record["sightings"], key=lambda s: s["date"])):
        for it in s.get("items", []):
            if it.get("skipped"):
                continue
            for c in as_list(it.get("cause")):
                out[c].append({
                    "date": day(s["date"]), "group": order, "kind": s.get("kind", "学校"),
                    "role": it.get("role", ""), "ok": bool(it.get("correct")) and not it.get("blank"),
                    "helped": bool(s.get("helped") or it.get("helped")), "match": it.get("match", ""),
                    "no": it["no"], "answer": it.get("answer", ""), "source": s.get("source", ""),
                    "crop": it.get("crop", ""), "sighting": s.get("id", ""),
                })
    return out


def status(cause: dict, tries: list[dict], on: date | None = None) -> dict:
    """一个错因现在在哪：state、上一次错、掌握日、已复查几次、下一步做什么、什么时候。"""
    on = on or today()
    base = {"ok": sum(t["ok"] for t in tries if not t["helped"]),
            "wrong": sum(not t["ok"] for t in tries if not t["helped"])}
    if cause.get("ruled_out"):
        return {**base, "state": "推翻", "due": None, "todo": None}
    first = min((t["date"] for t in tries), default=None)
    last_wrong = min(filter(None, [day(cause.get("since")), first])) if (cause.get("since") or first) else on
    state, mastered, reviews, entered = "新错", None, 0, last_wrong
    if cause.get("legacy_mastered") and not tries:
        state, mastered = "已掌握", day(cause["legacy_mastered"])

    groups: dict[int, list[dict]] = defaultdict(list)
    for t in tries:
        if not t["helped"]:
            groups[t["group"]].append(t)
    for _, group in sorted(groups.items()):
        when = group[0]["date"]
        practice = [t for t in group if t["kind"] == "举一反三" and t["role"] != "复查"]
        checks = [t for t in group if t not in practice]
        if practice:
            if any(not t["ok"] for t in practice):
                last_wrong = max(last_wrong, when)
            if state in ("新错", "复发") and sum(t["ok"] for t in practice) / len(practice) >= PRACTICE_PASS:
                state, entered = "练习中", when
        if any(not t["ok"] for t in checks):      # 同一次里先看错的：有错，这一天就不算掌握
            last_wrong = max(last_wrong, when)
            if state in ("已掌握", "归档"):
                state, mastered, reviews = "复发", None, 0
            continue
        if not checks:
            continue
        spaced = (when - last_wrong).days >= SPACING
        if state in ("新错", "复发") and spaced:      # 没经过练习就做对：先算练习中，再隔开对一次才算掌握
            state, entered = "练习中", when
        elif state == "练习中" and spaced:
            state, mastered, reviews = "已掌握", when, 0
        elif state == "已掌握" and (when - mastered).days >= REVIEW_GAP * (reviews + 1):
            reviews += 1
            if reviews >= 2:
                state = "归档"

    if state in ("新错", "复发"):
        due, todo = on, "举一反三"
    elif state == "练习中":
        due, todo = max(last_wrong, entered) + timedelta(days=SPACING), "复查"
    elif state == "已掌握":
        due, todo = mastered + timedelta(days=REVIEW_GAP * (reviews + 1)), "复查"
    else:
        due, todo = None, None
    return {**base, "state": state, "last_wrong": last_wrong, "mastered": mastered, "reviews": reviews,
            "due": due, "todo": todo}


def statuses(record: dict, on: date | None = None) -> dict[str, dict]:
    tries = attempts(record)
    return {c["id"]: status(c, tries.get(c["id"], []), on) for c in record["causes"]}


# ═════════════════════════ 知识点视图（知识地图与工作台用） ═════════════════════════

OBSERVED = ["问题·测实", "有问题", "存疑", "会·测实", "看到会"]
CAUSE_TO_NODE = {"复发": "问题·测实", "新错": "有问题", "练习中": "有问题", "已掌握": "会·测实", "归档": "会·测实"}


def node_states(record: dict) -> dict[str, dict]:
    """每个出现过的节点：{state, why}。挂着错因的，按错因状态；只出现在作答里的，按对错。"""
    signals: dict[str, dict[str, list[str]]] = {}

    def note(node: str, label: str, why: str) -> None:
        signals.setdefault(node, {}).setdefault(label, []).append(why)

    states = statuses(record)
    for c in record["causes"]:
        st = states[c["id"]]["state"]
        if st == "推翻":
            continue
        label = "存疑" if c.get("pending") else CAUSE_TO_NODE[st]
        if c.get("polarity") == "会":
            label = "看到会"
        for node in c.get("nodes", []):
            note(node, label, f"{c['id']}·{st}")
    for s in record["sightings"]:
        tested = s.get("kind") == "举一反三"
        for it in s.get("items", []):
            for node in it.get("nodes", []):
                if it.get("correct"):
                    note(node, "会·测实" if tested else "看到会", "对")
                elif not it.get("cause"):
                    note(node, "存疑", "错（未归因）")
    out = {}
    for node, labels in signals.items():
        state = next(label for label in OBSERVED if label in labels)
        why = [f"{w}×{labels[k].count(w)}" if labels[k].count(w) > 1 else w
               for k in labels for w in dict.fromkeys(labels[k])]
        out[node] = {"state": state, "why": why}
    return out


# ═════════════════════════ 视图 ═════════════════════════

def fmt(d: date | None) -> str:
    return d.isoformat() if d else "—"


def cause_line(c: dict, st: dict) -> str:
    pending = "，归因待定" if c.get("pending") else ""
    return f"[{c['id']}] {st['state']}{pending} · {c['kind']} · {c['claim']}"


def book(record: dict, on: date | None = None) -> str:
    states = statuses(record, on)
    tries = attempts(record)
    lines = [f"# {record['child'].get('name', '')} 的错题本"]
    order = {s: i for i, s in enumerate(STATES)}
    for c in sorted(record["causes"], key=lambda c: (order[states[c["id"]]["state"]], c["id"])):
        st = states[c["id"]]
        lines.append(f"\n## {cause_line(c, st)}")
        if c.get("nodes"):
            lines.append("知识点：" + "、".join(f"{n} {node_name(n)}" if is_curriculum(n) else n for n in c["nodes"]))
        if c.get("looks_like"):
            lines.append(f"同类题：{c['looks_like']}")
        if c.get("wrong_as"):
            lines.append(f"会写成：{c['wrong_as']}")
        for t in tries.get(c["id"], []):
            mark = "✓" if t["ok"] else "✗"
            extra = f"  {t['match']}" if t["match"] and not t["ok"] else ""
            helped = "（有提示，不计）" if t["helped"] else ""
            role = f"·{t['role']}" if t["role"] else ""
            lines.append(f"  {fmt(t['date'])} {t['kind']}{role} {t['source']} 第{t['no']}题 {mark} {t['answer']}{extra}{helped}")
        if st["todo"]:
            lines.append(f"下一步：{st['todo']}（{fmt(st['due'])} 起）")
        if c.get("ruled_out"):
            lines.append(f"推翻：{c['ruled_out'].get('why', '')}")
    loose = [(s, it) for s in record["sightings"] for it in s.get("items", [])
             if not it.get("correct") and not it.get("cause") and not it.get("skipped")]
    if loose:
        lines.append("\n## 还没归因的错题")
        for s, it in loose:
            lines.append(f"- {s['date']} {s.get('source', '')} 第{it['no']}题：{it.get('answer', '')}  {it.get('note', '')}")
    return "\n".join(lines)


def due(record: dict, on: date | None = None) -> str:
    on = on or today()
    states = statuses(record, on)
    now, later = [], []
    for c in record["causes"]:
        st = states[c["id"]]
        if not st["todo"]:
            continue
        line = f"- {cause_line(c, st)} → {st['todo']}（{fmt(st['due'])}）"
        (now if st["due"] <= on else later).append((st["due"], line))
    out = [f"# {on.isoformat()} 到期"]
    out += [line for _, line in sorted(now)] or ["（没有到期的）"]
    if later:
        out.append("\n## 之后")
        out += [line for _, line in sorted(later)]
    return "\n".join(out)


def plan_next(record: dict, on: date | None = None) -> dict:
    """下一张卷子：每个到期的错因出哪几类题、各几道。"""
    on = on or today()
    states = statuses(record, on)
    plan = []
    for c in record["causes"]:
        st = states[c["id"]]
        if not st["todo"] or st["due"] > on:
            continue
        if st["todo"] == "举一反三":
            roles = dict(RECIPES["kinds"][c["kind"]])
            if c.get("pending"):
                roles = {**RECIPES["pending"], **roles}
            mode = "练"
        else:
            roles = {"复查": RECIPES["review"][st["state"]]}
            mode = "复查"
        plan.append({"id": c["id"], "kind": c["kind"], "claim": c["claim"], "state": st["state"],
                     "mode": mode, "pending": bool(c.get("pending")), "roles": roles,
                     "nodes": c.get("nodes", []), "looks_like": c.get("looks_like", ""),
                     "wrong_as": c.get("wrong_as", "")})
    return {"date": on.isoformat(), "grade": record["child"].get("grade", ""), "causes": plan}


def next_text(plan: dict) -> str:
    if not plan["causes"]:
        return "现在没有到期的错因：不用出卷。下次拍作业时，看看在册错因有没有同类题。"
    lines = [f"# 下一张卷子（{plan['date']}，{plan['grade'] or '年级未填'}）"]
    total = [0, 0]
    for c in plan["causes"]:
        lines.append(f"\n## [{c['id']}] {c['mode']} · {c['kind']} · {c['state']}{'，归因待定' if c['pending'] else ''}")
        lines.append(c["claim"])
        if c["looks_like"]:
            lines.append(f"同类题：{c['looks_like']}")
        if c["wrong_as"]:
            lines.append(f"会写成：{c['wrong_as']}（每道题都要算出这个想法下的错答，且和正确答案不同）")
        for role, (low, high) in c["roles"].items():
            total[0] += low
            total[1] += high
            count = f"{low}" if low == high else f"{low}–{high}"
            lines.append(f"- {role} × {count}：{RECIPES['roles'][role]}")
    lines.append(f"\n共 {total[0]}–{total[1]} 题。复查题混在别的题中间，不扎堆。")
    lines.append("paperkit 声明：P.causes(" + json.dumps(
        [{"id": c["id"], "kind": c["kind"], "claim": c["claim"], "mode": c["mode"], "pending": c["pending"]}
         for c in plan["causes"]], ensure_ascii=False) + ")")
    return "\n".join(lines)


def show(record: dict) -> str:
    states = statuses(record)
    lines = [f"# {record['child'].get('name', '')} 的档案"]
    extra = "，".join(f"{k}：{v}" for k, v in record["child"].items() if k != "name")
    if extra:
        lines.append(extra)
    for state in STATES:
        group = [c for c in record["causes"] if states[c["id"]]["state"] == state]
        if group:
            lines.append(f"\n## {state}（{len(group)}）")
            for c in group:
                st = states[c["id"]]
                lines.append(f"- {cause_line(c, st)}  ·  对 {st['ok']} 错 {st['wrong']}  ·  节点 {', '.join(c.get('nodes', [])) or '—'}")
    pending = [p for p in record["papers"] if p.get("status") != "已回收"]
    if pending:
        lines.append("\n## 待收回的卷子")
        for p in pending:
            lines.append(f"- [{p['id']}] {p.get('date', '')} {p.get('title', '')}  ·  {len(p.get('items', []))} 题  ·  错因 {', '.join(p.get('causes', []))}")
    nodes = node_states(record)
    if nodes:
        lines.append("\n## 按知识点看")
        order = {s: i for i, s in enumerate(OBSERVED)}
        for node, st in sorted(nodes.items(), key=lambda kv: (order[kv[1]["state"]], kv[0])):
            lines.append(f"- {node} {node_name(node) if is_curriculum(node) else ''}：{st['state']}  ·  {'；'.join(st['why'])}")
    return "\n".join(lines)


def book_html(record: dict, child: str) -> Path:
    """可打印的错题本：每个错因一张卡，附错题切图和之后每次的作答。"""
    states = statuses(record)
    tries = attempts(record)
    esc = htmlmod.escape
    cards = []
    order = {s: i for i, s in enumerate(STATES)}
    for c in sorted(record["causes"], key=lambda c: (order[states[c["id"]]["state"]], c["id"])):
        st = states[c["id"]]
        rows = []
        for t in tries.get(c["id"], []):
            img = f'<img src="{esc(t["crop"])}">' if t["crop"] else ""
            mark = "✓" if t["ok"] else "✗"
            rows.append(f'<tr class="{"ok" if t["ok"] else "no"}"><td>{fmt(t["date"])}</td><td>{esc(t["kind"])}'
                        f'{"·" + esc(t["role"]) if t["role"] else ""}<br><span class="m">{esc(t["source"])} 第{esc(str(t["no"]))}题</span></td>'
                        f'<td>{mark} {esc(str(t["answer"]))}{"<br><span class=m>" + esc(t["match"]) + "</span>" if t["match"] and not t["ok"] else ""}</td>'
                        f'<td>{img}</td></tr>')
        nodes = "、".join(esc(node_name(n)) for n in c.get("nodes", []))
        todo = f'下一步：{esc(st["todo"])}（{fmt(st["due"])} 起）' if st["todo"] else ""
        cards.append(f'''<section class="card s-{esc(st["state"])}"><h2><span class="st">{esc(st["state"])}</span>{esc(c["claim"])}</h2>
<div class="meta">{esc(c["kind"])}类 · {nodes}{" · 归因待定" if c.get("pending") else ""}</div>
{f'<div class="meta">同类题：{esc(c["looks_like"])}</div>' if c.get("looks_like") else ""}
{f'<div class="meta">会写成：{esc(c["wrong_as"])}</div>' if c.get("wrong_as") else ""}
<table>{"".join(rows)}</table><div class="todo">{todo}</div></section>''')
    name = esc(record["child"].get("name", child))
    page = f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{name} 的错题本</title><style>
body {{ font-family:"PingFang SC","Noto Sans CJK SC","Microsoft YaHei",sans-serif; color:#1d1d1f; background:#fafaf8; margin:0; }}
main {{ max-width:860px; margin:0 auto; padding:24px 16px 48px; }}
h1 {{ font-size:22px; }} h2 {{ font-size:16px; margin:0 0 6px; }}
.card {{ background:#fff; border:1px solid #e2e2e6; border-left:5px solid #999; border-radius:8px; padding:12px 14px; margin:14px 0; break-inside:avoid; }}
.s-新错, .s-复发 {{ border-left-color:#c0392b; }} .s-练习中 {{ border-left-color:#d4a017; }}
.s-已掌握, .s-归档 {{ border-left-color:#2e7d4f; }} .s-推翻 {{ border-left-color:#bbb; opacity:.7; }}
.st {{ display:inline-block; font-size:12px; border:1px solid currentColor; border-radius:4px; padding:0 5px; margin-right:8px; vertical-align:2px; }}
.meta {{ color:#6b6b70; font-size:13px; margin:2px 0; }}
table {{ width:100%; border-collapse:collapse; margin-top:8px; font-size:13.5px; }}
td {{ border-top:1px solid #eee; padding:6px; vertical-align:top; }} td:first-child {{ white-space:nowrap; color:#6b6b70; }}
tr.no td:nth-child(3) {{ color:#c0392b; }} .m {{ color:#8a8a90; font-size:12px; }}
img {{ max-width:320px; max-height:180px; border:1px solid #ddd; border-radius:4px; }}
.todo {{ margin-top:8px; font-size:13px; color:#1f5f99; }}
</style></head><body><main><h1>{name} 的错题本</h1>{"".join(cards) or "<p>还没有错因。</p>"}</main></body></html>"""
    out = folder(child) / "错题本.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    return out


# ═════════════════════════ 回收：收回的举一反三卷 ═════════════════════════

FULLWIDTH = str.maketrans({"＜": "<", "＞": ">", "＝": "=", "，": ",", "、": ",", "（": "(", "）": ")",
                           "／": "/", "－": "-", "＋": "+", "×": "*", "÷": "/"})


def norm(value) -> str:
    return re.sub(r"\s+", "", str(value)).translate(FULLWIDTH).lower()


def grade_item(item: dict, response: dict) -> dict:
    """一道题：对 / 原错法 / 判别到哪一种 / 新错法 / 空白 / 没做到。"""
    if response.get("skipped"):
        return {"skipped": True}
    final = response.get("final")
    if response.get("blank") or final in (None, ""):
        return {"correct": False, "blank": True, "answer": "", "match": "空白"}
    keys = {norm(item["answer"]), *(norm(a) for a in item.get("accept", []))}
    out = {"answer": final, "correct": norm(final) in keys}
    if response.get("first") not in (None, ""):
        out["first"] = response["first"]
    if out["correct"]:
        return out
    wrong = item.get("wrong")
    if isinstance(wrong, dict):
        hit = next((label for label, value in wrong.items() if norm(value) == norm(final)), None)
        out["match"] = f"判别：{hit}" if hit else "新错法"
    elif wrong not in (None, "") and norm(wrong) == norm(final):
        out["match"] = "原错法"
    else:
        out["match"] = "新错法"
    return out


def collect(record: dict, responses: dict, child: str) -> tuple[list[str], str]:
    """把收回的卷子对一遍，写成一条「举一反三」看到的记录并入档案；返回（做了什么, 报告）。"""
    paper_id = responses.get("paper")
    papers = {p["id"]: p for p in record["papers"]}
    if paper_id not in papers:
        raise ValueError(f"错题本里没有卷子 {paper_id}；先 add 出卷时写出的 .paper.json")
    paper = papers[paper_id]
    answers = responses.get("items", {})
    before = statuses(record)
    items, report = [], []
    hits = answered = 0
    unknown = [no for no in answers if no not in {it["no"] for it in paper["items"]}]
    if unknown:
        raise ValueError(f"回收里有卷子上没有的题号：{'、'.join(unknown)}")
    for it in paper["items"]:
        graded = grade_item(it, answers.get(it["no"], {}))
        row = {"no": it["no"], "cause": it.get("cause"), "role": it.get("role", ""), "nodes": it.get("nodes", []),
               "stem": it.get("stem", ""), **graded}
        if answers.get(it["no"], {}).get("box"):
            row["box"] = answers[it["no"]]["box"]
        items.append(row)
        if graded.get("skipped"):
            report.append(f"  {it['no']}  没做到")
            continue
        if not graded.get("blank"):
            answered += 1
            if graded["correct"] or graded.get("match") in ("原错法",) or str(graded.get("match", "")).startswith("判别："):
                hits += 1
        mark = "✓" if graded["correct"] else "✗"
        report.append(f"  {it['no']}  {mark} {graded.get('answer', '')}  {'' if graded['correct'] else graded.get('match', '')}"
                      f"  ［{it.get('role', '')}·{it.get('cause', '')}］")
    sighting = {"date": responses.get("date", today().isoformat()), "kind": "举一反三", "paper": paper_id,
                "source": paper.get("title", paper_id), "helped": bool(responses.get("helped")),
                "photo": responses.get("photo"), "summary": responses.get("note", ""), "items": items}
    if not sighting["photo"]:
        sighting.pop("photo")
    done = merge(record, {"sightings": [sighting], "papers": [{"id": paper_id, "status": "已回收"}]}, child)
    after = statuses(record)

    lines = [f"# 回收 {paper_id}《{paper.get('title', '')}》 {sighting['date']}", *report]
    if sighting["helped"]:
        lines.append("\n这次有人提示过：作答照记，不算证据，错因状态不动。")
    if answered:
        lines.append(f"\n预测命中率 {hits}/{answered}（对，或者错成预写的样子）")
    new = [r for r in items if r.get("match") == "新错法"]
    if new:
        lines.append(f"新错法 {len(new)} 道：{'、'.join(r['no'] for r in new)} —— 预写的错答没料到，回去重看这几题的归因")
    for c in paper.get("causes", []):
        rows = [r for r in items if c in as_list(r.get("cause")) and not r.get("skipped")]
        ok = sum(1 for r in rows if r.get("correct"))
        pick = [r["match"] for r in rows if str(r.get("match", "")).startswith("判别：")]
        change = f"{before[c]['state']} → {after[c]['state']}" if before[c]["state"] != after[c]["state"] else f"仍是 {after[c]['state']}"
        lines.append(f"[{c}] 对 {ok}/{len(rows)} · {change}" + (f" · 判别结果：{'、'.join(pick)}" if pick else ""))
    return done, "\n".join(lines)


# ═════════════════════════ 命令行 ═════════════════════════

def refresh_views(child: str) -> None:
    """写档之后顺手刷视图。刷不上只报一声：档案已经落盘。"""
    try:
        book_html(load(child), child)
        from dashboard import build_dashboard
        build_dashboard(child, verbose=False)
        print("  错题本.html、知识图谱已刷新")
    except Exception as error:  # noqa: BLE001 — 任何原因都不能挡写档
        print(f"  （视图没刷上：{error}）")


def option(argv: list[str], name: str) -> str | None:
    if name in argv:
        i = argv.index(name)
        if i + 1 < len(argv):
            return argv[i + 1]
    return None


def main(argv: list[str]) -> int:
    commands = ("show", "book", "add", "collect", "due", "next", "crop", "map", "dashboard", "path")
    if len(argv) < 3 or argv[1] not in commands:
        print(__doc__)
        return 2
    command, child = argv[1], argv[2]
    on = day(option(argv, "--on"))
    if command == "path":
        print(folder(child))
        return 0
    if command == "dashboard":
        from dashboard import build_dashboard
        build_dashboard(child)
        return 0
    if command == "crop":
        if len(argv) < 8:
            print("crop <孩子> <照片> x0 y0 x1 y1 [名字]")
            return 2
        src = resolve_photo(child, argv[3])
        if src is None:
            print(f"找不到照片 {argv[3]}")
            return 1
        name = argv[8] if len(argv) > 8 else "_预览"
        out = crop_image(src, [float(v) for v in argv[4:8]], folder(child) / "错题" / f"{name}.png")
        print(out)
        return 0
    record = load(child)
    if command == "show":
        print(show(record))
    elif command == "book":
        if "--html" in argv:
            print(f"写出 {book_html(record, child)}")
        else:
            print(book(record, on))
    elif command == "due":
        print(due(record, on))
    elif command == "next":
        plan = plan_next(record, on)
        print(json.dumps(plan, ensure_ascii=False, indent=2, default=str) if "--json" in argv else next_text(plan))
    elif command == "map":
        from learner_map import infer, project, render
        from taxonomy_lookup import CN, Graph
        sub = project(record, Graph(CN))
        out = folder(child) / "知识地图.html"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(render(record, sub, infer(sub)), encoding="utf-8")
        print(f"写出 {out}（课标节点 {len(sub['nodes'])} 个，认知节点 {len(sub['anchors'])} 个）")
    elif command in ("add", "collect"):
        if len(argv) < 4:
            print(f"{command} 需要一个 json 文件")
            return 2
        batch = json.loads(Path(argv[3]).read_text(encoding="utf-8"))
        try:
            if command == "add":
                done, report = merge(record, batch, child), ""
            else:
                done, report = collect(record, batch, child)
        except ValueError as error:
            print(f"没有写入：{error}")
            return 1
        print(f"写入 {save(child, record)}")
        print("\n".join(f"  {d}" for d in done))
        if report:
            print("\n" + report)
        refresh_views(child)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
