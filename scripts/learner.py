#!/usr/bin/env python3
"""孩子的错题本：一个错因一张卡，状态跟着之后的作答自动走。

家长那头只有两件事：拍照发过来、把卷子打印给孩子。agent 这头平时只用一条命令：

  learner.py round <孩子> <本轮.json> [--on 日期]

本轮.json 里放这一轮看到的一切（格式见 references/learner-record.md）：
  causes      新认出的错因（或更新）                sightings  学校作业 / 卷子的逐题识别
  collect     收回的举一反三卷（一张或几张）         papers     出卷时写出的卷子记录（paperkit 给了 child 会自动登记）
round 一次做完：合并、切图、回收对账、判别谁输谁赢、刷新错题本，写出 <孩子>/下一张.json，
最后打印两段话：「给家长」（两三句）和「给出卷」（下一张卷子的配方）。

错因的状态不手填，每次从作答记录算（规则写死，保守）：

  新错     认出来、归了因
  练习中   举一反三卷上这个错因的练习题对了六成以上（或者没练过、隔开 ≥ 3 天自己做对了一次）
  已掌握   练习中之后，离上一次错 ≥ 3 天，在学校作业里、或卷子的「复查」题里（混在别的题中间）又做对
  归档     已掌握后，隔 ≥ 1 周、≥ 2 周两次复查都对
  复发     已掌握 / 归档之后同样的错又出现 → 回去重新练，也回头看归因对不对
  推翻     归因被否掉（写 ruled_out，或判别题替你写）
  大人提示过的作答（helped）照记，但不算证据。

卡住了不死磕：新错 / 复发时连着两张卷子练不过六成 → 下一张「换路」（测前一级知识、更多图示）；
三张还不过 → 「当面讲」：告诉家长花 5 分钟、怎么问。

其他命令（排查、单步用）：
  add / collect <孩子> <json>        只合并 / 只回收（round 的一部分）
  book <孩子> [--html]               错题本；--html 写出带切图的 错题本.html
  due / next <孩子> [--on 日期] [--json]   到期的错因 / 下一张卷子的配方
  show <孩子>                        全档案
  crop <孩子> <照片> x0 y0 x1 y1 [名字] [--answer x0 y0 x1 y1]... [--ink]
                                     试切一块看清再写进 box；--answer 把作答区涂白、--ink 去掉彩色笔迹（原题重做用）
  map / dashboard <孩子>             静态知识地图 / 3D 工作台（按需生成）
  path <孩子>                        打印档案目录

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
STUCK_SWITCH = 2     # 连着几张卷子练不过 → 换路
STUCK_TALK = 3       # 连着几张卷子练不过 → 请家长当面讲
DECIDE_HITS = 2      # 判别题：一种想法命中几道、另一种一道没中，就算查清
NOT_PRACTICE = ("复查", "前置")   # 不算这个错因的练习题：复查看留没留住，前置测的是上游的节点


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


def taxonomy_root() -> Path | None:
    candidates = [os.environ.get("CNMT_DATA"), str(Path.home() / "workspace/.cn-math-taxonomy/data")]
    return next((Path(c).expanduser() for c in candidates if c and (Path(c).expanduser() / "topics.json").exists()), None)


def taxonomy() -> dict | None:
    """cn-math 的 topics、id 别名、先修边和题库。找不到数据返回 None（只警告，不挡写档）。"""
    global _TAXONOMY
    if _TAXONOMY is None:
        root = taxonomy_root()
        if root is None:
            _TAXONOMY = {}
        else:
            data = json.loads((root / "topics.json").read_text(encoding="utf-8"))
            topics = data if isinstance(data, list) else data.get("topics", [])
            aliases_path = root / "id-aliases.json"
            aliases = json.loads(aliases_path.read_text(encoding="utf-8")).get("aliases", {}) if aliases_path.exists() else {}
            _TAXONOMY = {"topics": {t["id"]: t for t in topics}, "aliases": aliases, "root": root}
    return _TAXONOMY or None


def _extra(name: str) -> list:
    tax = taxonomy()
    if not tax:
        return []
    if name not in tax:
        path = tax["root"] / f"{name}.json"
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
        tax[name] = data if isinstance(data, list) else data.get(name, [])
    return tax[name]


HAN = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}


def grade_key(text) -> float | None:
    """"三上" / "3上" / "四年级下" → 可比较的数（和 paperkit 同一套）。"""
    m = re.search(r"([一二三四五六七八九]|\d+)\D*([上下全])?", str(text or ""))
    if not m:
        return None
    grade = HAN.get(m.group(1)) or int(m.group(1))
    return grade * 2 + {"上": 0, "全": 0.5, "下": 1}.get(m.group(2) or "下", 1)


def prereq_probes(nodes: list[str], grade: str = "", limit: int = 3) -> list[dict]:
    """前置探测：挂的课标节点往上 1–2 跳的 hard 先修，不超过孩子的年级；每个带诊断题和题库里核验过的题。"""
    tax = taxonomy()
    if not tax:
        return []
    edges = defaultdict(list)
    for e in _extra("dependencies"):
        if e.get("strength", "hard") == "hard":
            edges[e["topicId"]].append(e["prerequisiteId"])
    bank = defaultdict(list)
    for q in _extra("questions"):
        bank[q.get("topicId")].append(q)
    ceiling = grade_key(grade)
    seen, out = set(nodes), []
    frontier = [n for n in nodes if is_curriculum(n)]
    for hop in (1, 2):
        nxt = []
        for node in frontier:
            for pre in edges.get(node, []):
                if pre in seen or pre not in tax["topics"]:
                    continue
                seen.add(pre)
                nxt.append(pre)
                topic = tax["topics"][pre]
                at = topic.get("grade", 0) * 2 + {"上": 0, "全": 0.5, "下": 1}.get(topic.get("semester"), 0)
                if ceiling is not None and at > ceiling:
                    continue
                items = [q for q in bank.get(pre, []) if q.get("type") in ("choice", "numeric") and not q.get("figure")
                         and not any(c.get("figure") for c in q.get("choices", []))]
                out.append({"node": pre, "name": topic["name"], "hop": hop, "for": node,
                            "grade": f"{topic.get('grade', '')}{topic.get('semester', '')}",
                            "diagnostic": topic.get("diagnostic_question"),
                            "questions": [{k: q[k] for k in ("id", "prompt", "answer", "choices") if k in q} for q in items[:2]]})
        frontier = nxt
        if len(out) >= limit:
            break
    return out[:limit]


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


def blank_copy(src: Path, out: Path, answer_boxes: list[list[float]] = (), ink: bool = False) -> Path:
    """原题重做用的空白版：作答区涂白（answer_boxes，和 box 同一套坐标），ink 再去掉彩色笔迹（蓝、红笔）。

    铅笔字和印刷字都是灰黑，分不开：铅笔作答靠 answer_boxes 涂白。彩色印刷的图会被 ink 一起擦掉，看一眼再用。
    """
    from PIL import Image, ImageChops
    with Image.open(src) as im:
        im = im.convert("RGB")
        if ink:
            _, sat, val = im.convert("HSV").split()
            mask = ImageChops.multiply(sat.point(lambda x: 255 if x > 80 else 0), val.point(lambda x: 255 if x > 50 else 0))
            im.paste((255, 255, 255), mask=mask)
        for box in answer_boxes:
            x0, y0, x1, y1 = to_pixels(box, *im.size, margin=0)
            im.paste((255, 255, 255), (x0, y0, x1, y1))
        out.parent.mkdir(parents=True, exist_ok=True)
        im.save(out)
    return out


def box_list(value) -> list[list[float]]:
    """answer_box 可以是一个框 [x0, y0, x1, y1]，也可以是几个框 [[…], […]]。"""
    if not value:
        return []
    return value if isinstance(value[0], list) else [value]


def crop_items(child: str, sighting: dict, done: list[str]) -> None:
    """错题（以及写了 keep_crop 的题）按 box 切下来，存进 错题/。已经切过的不重切。"""
    photo = resolve_photo(child, sighting["photo"]) if sighting.get("photo") else None
    for item in sighting.get("items", []):
        wants_blank = item.get("answer_box") or item.get("erase") == "ink"
        if not item.get("box") or (item.get("crop") and (item.get("blank_crop") or not wants_blank)):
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
        if item.get("answer_box") or item.get("erase") == "ink":
            try:
                whole = blank_copy(src, out.with_name(out.stem + "-整页空白.png"),
                                   box_list(item.get("answer_box")), ink=item.get("erase") == "ink")
                blank = crop_image(whole, item["box"], out.with_name(out.stem + "-空白.png"))
                whole.unlink()
                item["blank_crop"] = str(blank.relative_to(folder(child)))
                done.append(f"空白原题 {item['blank_crop']}")
            except Exception as error:  # noqa: BLE001
                done.append(f"（{item.get('no')} 没做成空白版：{error}）")


# ═════════════════════════ 合并 ═════════════════════════

def sighting_id(s: dict) -> str:
    return "|".join(str(x) for x in (s.get("date", ""), s.get("kind", ""), s.get("paper") or s.get("source", "")))


def as_list(value) -> list:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


KEY_ALIASES = {"题号": "no", "题": "no", "题干": "stem", "孩子写的": "answer", "答案": "answer", "作答": "answer",
               "对错": "correct", "ok": "correct", "right": "correct", "错因": "cause", "框": "box", "知识点": "nodes"}
TRUE = {"对", "✓", "√", "true", "yes", "1", "正确"}
FALSE = {"错", "✗", "×", "x", "false", "no", "0", "错误"}


def numbers(value):
    """"0.1, 0.2 0.3,0.4" → [0.1, 0.2, 0.3, 0.4]；已经是列表的原样返回。"""
    if isinstance(value, str):
        return [float(v) for v in re.split(r"[\s,，]+", value.strip()) if v]
    return value


def tidy_item(it: dict, fixed: list[str]) -> dict:
    out = {}
    for key, value in it.items():
        name = KEY_ALIASES.get(key, key)
        if name != key:
            fixed.append(f"{key}→{name}")
        out[name] = value
    if "no" in out and not isinstance(out["no"], str):
        out["no"] = str(out["no"])
    if isinstance(out.get("correct"), str):
        text = out["correct"].strip().lower()
        if text in TRUE or text in FALSE:
            out["correct"] = text in TRUE
            fixed.append(f"对错「{it.get('correct', it.get('对错'))}」→{out['correct']}")
    for key in ("box", "answer_box"):
        if isinstance(out.get(key), str):
            out[key] = numbers(out[key])
            fixed.append(f"{key} 写成了字符串")
    if isinstance(out.get("nodes"), str):
        out["nodes"] = [n for n in re.split(r"[\s,，、]+", out["nodes"]) if n]
    for key in ("answer", "final", "first"):
        if isinstance(out.get(key), (int, float)) and not isinstance(out.get(key), bool):
            out[key] = str(out[key])
    return out


def tidy(batch: dict) -> list[str]:
    """宽容的输入：常见的别名、字符串写的对错和坐标、数字题号，就地改成标准写法，返回改了什么。"""
    fixed: list[str] = []
    for s in batch.get("sightings", []):
        s["items"] = [tidy_item(it, fixed) for it in s.get("items", [])]
    for c in batch.get("causes", []):
        if isinstance(c.get("nodes"), str):
            c["nodes"] = [n for n in re.split(r"[\s,，、]+", c["nodes"]) if n]
    collects = batch.get("collect")
    for r in ([collects] if isinstance(collects, dict) else collects or []):
        if isinstance(r.get("items"), list):
            r["items"] = {str(it.get("no", it.get("题号"))): it for it in (tidy_item(x, fixed) for x in r["items"])}
            fixed.append("回收 items 写成了列表")
        r["items"] = {str(k): tidy_item(v if isinstance(v, dict) else {"final": v}, fixed) for k, v in r.get("items", {}).items()}
    return sorted(set(fixed))


def merge(record: dict, batch: dict, child: str | None = None) -> list[str]:
    """把一批记录并进档案；返回做了什么。出错抛 ValueError，档案不落盘。

    同一个 id 再写一次是更新，不会重复：错因按 id、卷子按 id、看到的按 id（默认 日期|类型|来源）、
    看到的里面的题按题号、归因依据按内容。
    """
    child = child or record["child"].get("name", "")
    done: list[str] = []
    fixed = tidy(batch)
    if fixed:
        done.append("自动纠正：" + "；".join(fixed))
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


def mark(history: list, when: date, state: str) -> None:
    """状态历史：变了才记一笔。"""
    if history[-1][1] != state:
        history.append((when, state))


def status(cause: dict, tries: list[dict], on: date | None = None) -> dict:
    """一个错因现在在哪：state、上一次错、掌握日、已复查几次、卡了几轮、复发几次、下一步做什么、什么时候。"""
    on = on or today()
    base = {"ok": sum(t["ok"] for t in tries if not t["helped"]),
            "wrong": sum(not t["ok"] for t in tries if not t["helped"])}
    if cause.get("ruled_out"):
        return {**base, "state": "推翻", "due": None, "todo": None, "stuck": 0, "relapses": 0, "papers": 0}
    first = min((t["date"] for t in tries), default=None)
    last_wrong = min(filter(None, [day(cause.get("since")), first])) if (cause.get("since") or first) else on
    state, mastered, reviews, entered = "新错", None, 0, last_wrong
    stuck = relapses = 0
    papers: set[str] = set()
    if cause.get("legacy_mastered") and not tries:
        state, mastered = "已掌握", day(cause["legacy_mastered"])

    groups: dict[int, list[dict]] = defaultdict(list)
    for t in tries:
        if not t["helped"] and t["role"] != "前置":
            groups[t["group"]].append(t)
    history = [(last_wrong, state)]
    for _, group in sorted(groups.items()):
        when = group[0]["date"]
        practice = [t for t in group if t["kind"] == "举一反三" and t["role"] not in NOT_PRACTICE]
        checks = [t for t in group if t not in practice]
        if practice:
            papers.add(practice[0]["sighting"])
            if any(not t["ok"] for t in practice):
                last_wrong = max(last_wrong, when)
            if state in ("新错", "复发"):
                if sum(t["ok"] for t in practice) / len(practice) >= PRACTICE_PASS:
                    state, entered, stuck = "练习中", when, 0
                else:
                    stuck += 1
        if any(not t["ok"] for t in checks):      # 同一次里先看错的：有错，这一天就不算掌握
            last_wrong = max(last_wrong, when)
            if state in ("已掌握", "归档"):
                state, mastered, reviews, stuck = "复发", None, 0, 0
                relapses += 1
            mark(history, when, state)
            continue
        if not checks:
            mark(history, when, state)
            continue
        spaced = (when - last_wrong).days >= SPACING
        if state in ("新错", "复发") and spaced:      # 没经过练习就做对：先算练习中，再隔开对一次才算掌握
            state, entered, stuck = "练习中", when, 0
        elif state == "练习中" and spaced:
            state, mastered, reviews = "已掌握", when, 0
        elif state == "已掌握" and (when - mastered).days >= REVIEW_GAP * (reviews + 1):
            reviews += 1
            if reviews >= 2:
                state = "归档"
        mark(history, when, state)

    if state in ("新错", "复发"):
        due = on
        todo = "当面讲" if stuck >= STUCK_TALK else "换路" if stuck >= STUCK_SWITCH else "举一反三"
    elif state == "练习中":
        due, todo = max(last_wrong, entered) + timedelta(days=SPACING), "复查"
    elif state == "已掌握":
        due, todo = mastered + timedelta(days=REVIEW_GAP * (reviews + 1)), "复查"
    else:
        due, todo = None, None
    return {**base, "state": state, "last_wrong": last_wrong, "mastered": mastered, "reviews": reviews,
            "due": due, "todo": todo, "stuck": stuck, "relapses": relapses, "papers": len(papers),
            "history": history}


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


def originals(record: dict, cause_id: str) -> list[dict]:
    """学校作业里这个错因的错题：原题重做用（有空白切图的优先）。"""
    out = []
    for sg in sorted(record["sightings"], key=lambda x: x["date"]):
        if sg.get("kind") != "学校":
            continue
        for it in sg.get("items", []):
            if cause_id in as_list(it.get("cause")) and not it.get("correct") and not it.get("skipped"):
                out.append({"date": sg["date"], "source": sg.get("source", ""), "no": it["no"], "stem": it.get("stem", ""),
                            "answer": it.get("answer", ""), "crop": it.get("crop", ""), "blank_crop": it.get("blank_crop", "")})
    return sorted(out, key=lambda o: (not o["blank_crop"], o["date"]))


def plan_next(record: dict, on: date | None = None) -> dict:
    """下一张卷子：每个到期的错因出哪几类题、各几道；卡住的换路；到期复查的混进同一张。"""
    on = on or today()
    states = statuses(record, on)
    grade = record["child"].get("grade", "")
    out = [p for p in record["papers"] if p.get("status") != "已回收"]
    waiting = {c: p["id"] for p in out for c in p.get("causes", [])}
    plan = []
    for c in record["causes"]:
        st = states[c["id"]]
        if not st["todo"] or st["due"] > on or c["id"] in waiting:   # 卷子还没收回的错因，先等它
            continue
        if st["todo"] == "复查":
            roles = {"复查": RECIPES["review"][st["state"]]}
            mode = "复查"
        elif st["todo"] in ("换路", "当面讲"):
            roles = dict(RECIPES["换路"])
            mode = st["todo"]
        elif c.get("pending"):      # 还没查清：先判别，不急着练（练错了方向是白练）
            grouped = any(e["pending"] and set(e["nodes"]) & set(c.get("nodes", [])) for e in plan)
            roles = {} if grouped else dict(RECIPES["pending"])
            mode = "判别"
        else:
            roles = dict(RECIPES["kinds"][c["kind"]])
            mode = "练"
        entry = {"id": c["id"], "kind": c["kind"], "claim": c["claim"], "state": st["state"],
                 "mode": mode, "pending": bool(c.get("pending")), "roles": roles, "stuck": st["stuck"],
                 "nodes": c.get("nodes", []), "looks_like": c.get("looks_like", ""),
                 "wrong_as": c.get("wrong_as", ""), "ask": c.get("ask") or RECIPES["ask"][c["kind"]],
                 "originals": originals(record, c["id"])[:2]}
        if "前置" in roles and roles["前置"][1]:
            entry["probes"] = prereq_probes(c.get("nodes", []), grade)
            if not entry["probes"]:
                roles.pop("前置")
        if c.get("pending"):
            entry["rivals"] = [o["id"] for o in record["causes"]
                               if o is not c and o.get("pending") and not o.get("ruled_out")
                               and set(o.get("nodes", [])) & set(c.get("nodes", []))]
        plan.append(entry)
    order = {"当面讲": 0, "换路": 1, "判别": 2, "练": 3, "复查": 4}
    plan.sort(key=lambda e: order[e["mode"]])
    count = sum((lo + hi + 1) // 2 for e in plan for lo, hi in e["roles"].values())
    # 只有一两道复查到期：先等学校作业（同类题自然会出现），等不到再出小卷
    wait_school = bool(plan) and all(e["mode"] == "复查" for e in plan) and count < 3
    return {"date": on.isoformat(), "grade": grade, "causes": plan, "items": count,
            "minutes": round(count * RECIPES["minutes_per_item"]), "wait_school": wait_school,
            "waiting": sorted({p["id"] for p in out})}


MODE_TEXT = {
    "练": "举一反三",
    "判别": "先查清：几种说法并列，出判别题（wrong 写成 {错因 id: 答案}），收回自动判；同组的判别题算在第一个候选名下",
    "复查": "复查：一两道同类题，打散混在别的题中间",
    "换路": "换路：前两张没练过来。先测前一级的知识（probes），再用更多图示从头搭；别再出同样的题",
    "当面讲": "当面讲：三张都没练过来。答案页顶上写清给家长的 5 分钟（talk），卷子只留几道",
}


def next_text(plan: dict) -> str:
    if not plan["causes"]:
        wait = f"（卷子 {'、'.join(plan['waiting'])} 还没收回）" if plan.get("waiting") else ""
        return f"现在没有要出卷的错因{wait}。下次拍作业时，看看在册错因有没有同类题。"
    lines = [f"# 下一张卷子（{plan['date']}，{plan['grade'] or '年级未填'}）：约 {plan['items']} 题、{plan['minutes']} 分钟"]
    for c in plan["causes"]:
        lines.append(f"\n## [{c['id']}] {MODE_TEXT[c['mode']]} · {c['kind']} · {c['state']}{'，归因待定' if c['pending'] else ''}")
        lines.append(c["claim"])
        if c["looks_like"]:
            lines.append(f"同类题：{c['looks_like']}")
        if c["wrong_as"]:
            lines.append(f"会写成：{c['wrong_as']}（每道题都要算出这个想法下的错答，且和正确答案不同）")
        if c.get("rivals"):
            lines.append(f"并列的候选：{'、'.join(c['rivals'])} —— 判别题的 wrong 写成 {{错因 id: 答案}}，收回自动判谁输谁赢")
        for role, (low, high) in c["roles"].items():
            if not high:
                continue
            count = f"{low}" if low == high else f"{low}–{high}"
            lines.append(f"- {role} × {count}：{RECIPES['roles'][role]}")
        for o in c["originals"]:
            pic = o["blank_crop"] or o["crop"]
            lines.append(f"  原题可用：{o['date']} {o['source']} 第{o['no']}题 {o['stem']}" + (f"（图 {pic}）" if pic else ""))
        for pr in c.get("probes", []):
            q = (pr["questions"] or [None])[0]
            ask = f"；题库 {q['id']}：{q['prompt']} → {q['answer']}" if q else ""
            diag = pr["diagnostic"] or {}
            lines.append(f"  前置可测：{pr['node']} {pr['name']}（{pr['grade']}）诊断题：{diag.get('question', '—')} → {diag.get('answer', '—')}{ask}")
        lines.append(f"家长追问（答案页顶上）：{c['ask']}")
    if plan.get("wait_school"):
        lines.append("\n只有复查到期、题很少：先等这周的学校作业；3 天内作业里没有同类题，再出一张 3 题小卷（复查题之间夹两道别的题）。")
    lines.append("\n复查题和别的题打散，不扎堆；同一错因同一用途不连着出 4 道（孩子会照着模仿）。")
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
        if st.get("stuck"):
            todo += f'　· 连着 {st["stuck"]} 张卷子没练过'
        if st.get("relapses"):
            todo += f'　· 复发过 {st["relapses"]} 次'
        cards.append(f'''<section class="card s-{esc(st["state"])}"><h2><span class="st">{esc(st["state"])}</span>{esc(c["claim"])}</h2>
<div class="meta">{esc(c["kind"])}类 · {nodes}{" · 归因待定" if c.get("pending") else ""}</div>
{f'<div class="meta">同类题：{esc(c["looks_like"])}</div>' if c.get("looks_like") else ""}
{f'<div class="meta">会写成：{esc(c["wrong_as"])}</div>' if c.get("wrong_as") else ""}
<table>{"".join(rows)}</table><div class="todo">{todo}</div></section>''')
    name = esc(record["child"].get("name", child))
    pg = progress(record)
    hit = f'{pg["hit"][0]}/{pg["hit"][1]}' if pg["hit"][1] else "—"
    counts = " · ".join(f"{k} {v}" for k, v in pg["counts"].items() if v)
    summary = (f'<div class="sum"><div><b>{counts or "还没有错因"}</b></div>'
               f'<div class="m">预测命中 {hit}（我们猜的错法和孩子写的对不对得上）'
               f' · 到掌握平均 {pg["papers_to_master"] if pg["papers_to_master"] is not None else "—"} 张卷子'
               f' · 复发 {pg["relapses"]} 次</div></div>')
    nodes = node_states(record)
    node_rows = "".join(f'<li><b>{esc(node_name(n))}</b> {esc(st["state"])} <span class="m">{esc("；".join(st["why"]))}</span></li>'
                        for n, st in sorted(nodes.items(), key=lambda kv: (OBSERVED.index(kv[1]["state"]), kv[0])))
    node_part = f'<details><summary>按知识点看（{len(nodes)} 个）</summary><ul>{node_rows}</ul></details>' if nodes else ""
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
.sum {{ background:#fff; border:1px solid #e2e2e6; border-radius:8px; padding:10px 14px; }}
details {{ margin:18px 0; font-size:14px; }} summary {{ cursor:pointer; color:#1f5f99; }} li {{ margin:4px 0; }}
</style></head><body><main><h1>{name} 的错题本</h1>{summary}{"".join(cards) or "<p>还没有错因。</p>"}{node_part}</main></body></html>"""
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
    if item.get("role") == "前置" and wrong in (None, ""):
        out["match"] = "前置没过"
        return out
    if isinstance(wrong, dict):
        hit = next((label for label, value in wrong.items() if norm(value) == norm(final)), None)
        out["match"] = f"判别：{hit}" if hit else "新错法"
    elif wrong not in (None, "") and norm(wrong) == norm(final):
        out["match"] = "原错法"
    else:
        out["match"] = "新错法"
    return out


def decide(record: dict, paper: dict, items: list[dict], sighting: dict) -> dict:
    """判别题对账：wrong 的键是错因 id 时，数每个候选命中几道。一个命中 ≥ 2、其余 0 → 查清：
    赢的去掉 pending，输的写 ruled_out。命中 1 道 → 只说倾向，下一张再判。有人提示过不判。"""
    causes = {c["id"]: c for c in record["causes"]}
    tally: dict[tuple, dict[str, int]] = {}
    clean = 0
    for it, row in zip(paper["items"], items):
        wrong = it.get("wrong")
        if it.get("role") != "判别" or not isinstance(wrong, dict) or row.get("skipped") or row.get("blank"):
            continue
        rivals = tuple(sorted(k for k in wrong if k in causes))
        if len(rivals) < 2:
            continue
        counts = tally.setdefault(rivals, dict.fromkeys(rivals, 0))
        if row.get("correct"):      # 写对了：哪种想法本来就会写对，算它命中
            hit = next((k for k in rivals if norm(wrong[k]) == norm(it["answer"])), None)
        else:
            hit = str(row.get("match", "")).removeprefix("判别：")
        if hit in counts:
            counts[hit] += 1
        elif row.get("correct"):
            clean += 1
    updates, lines = [], []
    for rivals, counts in tally.items():
        names = "、".join(f"{c}「{causes[c]['claim'][:16]}」" for c in rivals)
        top = max(counts, key=counts.get)
        others = sum(v for k, v in counts.items() if k != top)
        if sighting.get("helped"):
            lines.append(f"判别（{names}）：有人提示过，不判")
        elif counts[top] >= DECIDE_HITS and others == 0:
            updates.append({"id": top, "pending": False,
                            "notes": [{"date": sighting["date"], "source": f"判别·{paper['id']}",
                                       "what": f"判别题 {counts[top]} 道都写成它预测的样子"}]})
            for c in rivals:
                if c != top:
                    updates.append({"id": c, "ruled_out": {"date": sighting["date"],
                                                           "why": f"{paper['id']} 判别题 {counts[top]} 道都写成 {top} 的样子，没有一道像它"}})
            lines.append(f"查清：是 {top}「{causes[top]['claim']}」；{'、'.join(c for c in rivals if c != top)} 推翻")
        elif counts[top] and others == 0:
            lines.append(f"判别：倾向 {top}（命中 {counts[top]} 道），还不够，下一张再放判别题")
        elif counts[top]:
            lines.append(f"判别：几种想法都有命中（{counts}）—— 可能不止一个问题，都留着")
        else:
            lines.append(f"判别：{names} 都没出现（判别题对了 {clean} 道）—— 可能已经自己好了，先按练习走")
    return {"updates": updates, "lines": lines}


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
            if graded["correct"] or graded.get("match") in ("原错法", "前置没过") or str(graded.get("match", "")).startswith("判别："):
                hits += 1
        mark = "✓" if graded["correct"] else "✗"
        report.append(f"  {it['no']}  {mark} {graded.get('answer', '')}  {'' if graded['correct'] else graded.get('match', '')}"
                      f"  ［{it.get('role', '')}·{it.get('cause', '')}］")
    sighting = {"date": responses.get("date", today().isoformat()), "kind": "举一反三", "paper": paper_id,
                "source": paper.get("title", paper_id), "helped": bool(responses.get("helped")),
                "photo": responses.get("photo"), "summary": responses.get("note", ""), "items": items}
    if not sighting["photo"]:
        sighting.pop("photo")
    decided = decide(record, paper, items, sighting)
    done = merge(record, {"sightings": [sighting], "papers": [{"id": paper_id, "status": "已回收"}],
                          "causes": decided["updates"]}, child)
    after = statuses(record)

    lines = [f"# 回收 {paper_id}《{paper.get('title', '')}》 {sighting['date']}", *report]
    if sighting["helped"]:
        lines.append("\n这次有人提示过：作答照记，不算证据，错因状态不动。")
    if answered:
        lines.append(f"\n预测命中率 {hits}/{answered}（对，或者错成预写的样子）")
    new = [r for r in items if r.get("match") == "新错法"]
    if new:
        lines.append(f"新错法 {len(new)} 道：{'、'.join(r['no'] for r in new)} —— 预写的错答没料到，回去重看这几题的归因")
    lines += decided["lines"]
    for r in items:
        if r.get("match") == "前置没过":
            names = "、".join(f"{n} {node_name(n)}" for n in r.get("nodes", [])) or "上游节点"
            lines.append(f"前置 第 {r['no']} 题没过（{names}）：病根可能在上游 —— 建一个挂在这个节点上的错因，下一张从它练起")
    for c in paper.get("causes", []):
        rows = [r for r in items if c in as_list(r.get("cause")) and not r.get("skipped")]
        ok = sum(1 for r in rows if r.get("correct"))
        pick = [r["match"] for r in rows if str(r.get("match", "")).startswith("判别：")]
        change = f"{before[c]['state']} → {after[c]['state']}" if before[c]["state"] != after[c]["state"] else f"仍是 {after[c]['state']}"
        lines.append(f"[{c}] 对 {ok}/{len(rows)} · {change}" + (f" · 判别结果：{'、'.join(pick)}" if pick else ""))
    return done, "\n".join(lines)


# ═════════════════════════ 一轮：一进一出 ═════════════════════════

ORDER = {"新错": 0, "复发": 0, "练习中": 1, "已掌握": 2, "归档": 3}


def short(text: str, n: int = 26) -> str:
    """家长看的短说法：冒号前那半句够用就用它，否则截断。"""
    head = re.split(r"[：:]", text)[0]
    text = head if len(head) >= 8 else text
    return text if len(text) <= n else text[:n - 1] + "…"


def round_trip(record: dict, batch: dict, child: str, on: date | None = None) -> dict:
    """一轮：合并这次看到的、回收卷子、判别，算下一张。出错抛 ValueError（调用方不落盘）。"""
    before = statuses(record, on)
    known = set(before)
    pending = {c["id"] for c in record["causes"] if c.get("pending")}
    merged = {k: batch[k] for k in ("child", "causes", "papers", "sightings") if k in batch}
    done = merge(record, merged, child) if merged else []
    collects = batch.get("collect")
    reports = []
    for responses in ([collects] if isinstance(collects, dict) else collects or []):
        more, report = collect(record, responses, child)
        done += more
        reports.append(report)
    after = statuses(record, on)
    plan = plan_next(record, on)
    return {"done": done, "reports": reports, "plan": plan,
            "brief": parent_brief(record, batch, before, after, known, plan, pending)}


def parent_brief(record: dict, batch: dict, before: dict, after: dict, known: set, plan: dict,
                 pending: set = frozenset()) -> str:
    """给家长的两三句话：这次看到什么、谁进步了、哪条卡住了、下一步。"""
    causes = {c["id"]: c for c in record["causes"]}
    lines = []
    school = [sg for sg in batch.get("sightings", []) if sg.get("kind", "学校") == "学校"]
    if school:
        items = [it for sg in school for it in sg.get("items", []) if not it.get("skipped")]
        wrong = [it for it in items if not it.get("correct")]
        new = [c for c in causes if c not in known and c in after]
        again = sorted({c for it in wrong for c in as_list(it.get("cause"))
                        if c in known and not (after[c]["state"] == "复发" and before[c]["state"] != "复发")})
        part = [f"这次作业 {len(items)} 题，错 {len(wrong)} 题"]
        if new:
            part.append("新找到 " + "、".join(f"「{short(causes[c]['claim'])}」" for c in new))
        if again:
            part.append("老问题又出现：" + "、".join(f"「{short(causes[c]['claim'])}」" for c in again))
        lines.append("，".join(part) + "。")
    for responses in ([batch["collect"]] if isinstance(batch.get("collect"), dict) else batch.get("collect") or []):
        paper = next((p for p in record["papers"] if p["id"] == responses.get("paper")), {})
        rows = [it for sg in record["sightings"] if sg.get("paper") == paper.get("id") for it in sg.get("items", [])
                if not it.get("skipped")]
        ok = sum(1 for it in rows if it.get("correct"))
        lines.append(f"举一反三卷《{paper.get('title', paper.get('id', ''))}》对 {ok}/{len(rows)}。")
    if batch.get("papers") and not school and not batch.get("collect") and not batch.get("causes"):
        ids = "、".join(p["id"] for p in batch["papers"])
        return f"卷子 {ids} 登记好了。打印给孩子，做完整张拍照发回来。"
    up = [c for c in after if c in before and ORDER.get(after[c]["state"], -1) > ORDER.get(before[c]["state"], 9)]
    if up:
        lines.append("进步：" + "；".join(f"「{short(causes[c]['claim'])}」{before[c]['state']} → {after[c]['state']}" for c in up) + "。")
    back = [c for c in after if after[c]["state"] == "复发" and before.get(c, {}).get("state") in ("已掌握", "归档", "练习中")]
    if back:
        lines.append("学会后又忘了：" + "、".join(f"「{short(causes[c]['claim'])}」" for c in back)
                     + "。正常，重新练一轮。")
    winners = [c for c in pending if c in causes and not causes[c].get("pending") and not causes[c].get("ruled_out")]
    if winners:
        lines.append("查清了：问题是" + "、".join(f"「{short(causes[c]['claim'])}」" for c in winners) + "，另一种说法排除了。")
    talk = [e for e in plan["causes"] if e["mode"] == "当面讲"]
    switch = [e for e in plan["causes"] if e["mode"] == "换路"]
    if talk:
        e = talk[0]
        lines.append(f"需要你：「{short(e['claim'])}」三张卷子都没练过来，纸上讲不通。花 5 分钟当面，{e['ask']}"
                     "（让孩子自己说、自己画，你别给答案）。")
    if switch:
        lines.append("换个练法：" + "、".join(f"「{short(e['claim'])}」" for e in switch) + "两张卷子没起色，这次先查前一级的知识、多用图。")
    if plan["causes"] and plan.get("wait_school"):
        lines.append("到期复查 " + "、".join(f"「{short(e['claim'])}」" for e in plan["causes"])
                     + "：先看这周作业里有没有同类题，有就拍过来；3 天内没有，我再出一张 3 题小卷。")
    elif plan["causes"]:
        sort_out = [e for e in plan["causes"] if e["mode"] == "判别" and e["roles"]]
        if sort_out:
            lines.append("先查清：" + "；".join(f"「{short(e['claim'])}」还是另一种说法" for e in sort_out)
                         + "，下一张里有几道题专门分辨，不急着练。")
        practice = [e for e in plan["causes"] if e["mode"] in ("练", "换路", "当面讲")]
        review = [e for e in plan["causes"] if e["mode"] == "复查"]
        what = "、".join(filter(None, [f"分辨 {len(sort_out)} 组" if sort_out else "",
                                       f"练 {len(practice)} 条" if practice else "", f"复查 {len(review)} 条" if review else ""]))
        tail = "；这周作业里要是正好有同类题，拍过来也算数" if review and not practice and not sort_out else ""
        lines.append(f"下一张：约 {plan['items']} 题、{plan['minutes']} 分钟（{what}）{tail}。")
    elif plan.get("waiting"):
        lines.append(f"卷子 {'、'.join(plan['waiting'])} 还没收回：做完拍过来。")
    else:
        lines.append("这次不用出卷，下次作业照常拍过来。")
    return "\n".join(lines)


def progress(record: dict) -> dict:
    """进步的三个数：预测命中率、到掌握用了几张卷子、复发次数。"""
    answered = hits = 0
    for sg in record["sightings"]:
        if sg.get("kind") != "举一反三" or sg.get("helped"):
            continue
        for it in sg.get("items", []):
            if it.get("skipped") or it.get("blank"):
                continue
            answered += 1
            if it.get("correct") or it.get("match") in ("原错法", "前置没过") or str(it.get("match", "")).startswith("判别："):
                hits += 1
    states = statuses(record)
    done = [st["papers"] for st in states.values() if st["state"] in ("已掌握", "归档")]
    return {"hit": (hits, answered), "mastered": len(done),
            "papers_to_master": round(sum(done) / len(done), 1) if done else None,
            "relapses": sum(st.get("relapses", 0) for st in states.values()),
            "counts": {k: sum(1 for st in states.values() if st["state"] == k) for k in STATES}}


# ═════════════════════════ 命令行 ═════════════════════════

def refresh_views(child: str, on: date | None = None) -> None:
    """写档之后顺手刷视图。刷不上只报一声：档案已经落盘。"""
    try:
        import workboard
        board = workboard.build(child, on)
        book_html(load(child), child)
        refreshed = "工作台.html、错题本.html"
        if (folder(child) / "知识图谱.html").exists():      # 用过工作台的才顺手刷它
            from dashboard import build_dashboard
            build_dashboard(child, verbose=False)
            refreshed += "、知识图谱.html"
        print(f"  {refreshed} 已刷新 → {board}")
    except Exception as error:  # noqa: BLE001 — 任何原因都不能挡写档
        print(f"  （视图没刷上：{error}）")


def option(argv: list[str], name: str) -> str | None:
    if name in argv:
        i = argv.index(name)
        if i + 1 < len(argv):
            return argv[i + 1]
    return None


def main(argv: list[str]) -> int:
    commands = ("round", "show", "book", "add", "collect", "due", "next", "crop", "map", "dashboard", "path")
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
        rest = argv[8:]
        name = rest[0] if rest and not rest[0].startswith("--") else "_预览"
        answers = [[float(v) for v in rest[i + 1:i + 5]] for i, a in enumerate(rest) if a == "--answer"]
        box = [float(v) for v in argv[4:8]]
        out = crop_image(src, box, folder(child) / "错题" / f"{name}.png")
        print(out)
        if answers or "--ink" in rest:
            whole = blank_copy(src, folder(child) / "错题" / f"{name}-整页空白.png", answers, ink="--ink" in rest)
            print(crop_image(whole, box, folder(child) / "错题" / f"{name}-空白.png"))
            whole.unlink()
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
    elif command == "round":
        if len(argv) < 4:
            print("round 需要本轮的 json 文件")
            return 2
        batch = json.loads(Path(argv[3]).read_text(encoding="utf-8"))
        try:
            result = round_trip(record, batch, child, on)
        except ValueError as error:
            print(f"没有写入：{error}")
            return 1
        print(f"写入 {save(child, record)}")
        print("\n".join(f"  {d}" for d in result["done"]))
        for report in result["reports"]:
            print("\n" + report)
        plan_path = folder(child) / "下一张.json"
        plan_path.write_text(json.dumps(result["plan"], ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
        refresh_views(child, on)
        print("\n═══ 给家长 ═══\n" + result["brief"])
        print("\n═══ 给出卷 ═══\n" + next_text(result["plan"]) + f"\n（配方也写进了 {plan_path}）")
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
        refresh_views(child, on)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
