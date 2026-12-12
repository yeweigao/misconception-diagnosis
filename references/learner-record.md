# 错题本的格式

错题本是 `<孩子>/learner.json`，三样东西：错因 `causes`、看到的 `sightings`、卷子 `papers`。
用 `scripts/learner.py add <孩子> <batch.json>` 写入：batch 只写这次新增或变化的部分，脚本负责合并。
同一个 id 再写一次是更新，不会重复：错因、卷子按 id；看到的按 id（默认「日期|类型|来源」），里面的题按题号；归因依据按内容。
写入前会校验：引用的错因要存在、类别要认识、每题要写对错、课标节点 id 要在图谱里。不过就整批不写，原档案不动；写入时旧档案留一份 `learner.json.bak`。

完整的一轮见 `examples/loop-demo/`：`01-作业识别.json` → `p1.paper.json`（出卷时自动写出）→ `03-回收.json`（collect）→ `04-作业复查.json`。

## 一次识别的 batch

```json
{
  "child": { "grade": "三上" },
  "causes": [{
    "id": "c1", "kind": "概念",
    "claim": "分子都是 1 时，把分母当整数比：分母大的分数大",
    "nodes": ["cnm_p227", "份越多每份越小"],
    "looks_like": "分子都是 1 的两个分数比大小，如 1/3 ○ 1/5",
    "wrong_as": "1/3 ○ 1/5 填 <",
    "notes": [{ "source": "作业照片", "what": "第 2 题填了 <；同页同分母的两题全对，排除「整个不会比」" }]
  }],
  "sightings": [{
    "date": "2026-11-12", "kind": "学校", "source": "课时3 作业", "photo": "/path/to/作业.jpg",
    "items": [
      { "no": "1", "stem": "2/9、4/9、6/9 从小到大", "answer": "2/9<4/9<6/9", "correct": true, "nodes": ["cnm_p227"] },
      { "no": "2", "stem": "1/3 ○ 1/5", "answer": "<", "correct": false, "cause": "c1",
        "nodes": ["cnm_p227"], "box": [0.06, 0.28, 0.60, 0.44] }
    ]
  }]
}
```

## 字段

**错因 causes**

| 字段 | 说明 |
|---|---|
| `id` | 档案内唯一，如 `c1` |
| `kind` | 概念 / 方法 / 触发 / 习惯（决定举一反三的配方，见 `scripts/recipes.json`） |
| `claim` | 一句关于孩子、能被否掉的话：哪里想错了 |
| `nodes` | 挂在哪些知识点上：课标用 `cnm_…`；课标以下的认知节点用一句短命题当名字 |
| `looks_like` | 同类题长什么样：以后在学校作业里认出它 |
| `wrong_as` | 这个想法会写成什么：出卷时每道题照着它算错答 |
| `notes` | 归因依据：`{date, source, what}`，指得回卷面上的哪一笔 |
| `since` | 首见日期。不写就取本批里第一次出现它的那次作业的日期 |
| `pending` | 归因待定（和另一个错因并列）：下一张卷子带判别题 |
| `ruled_out` | 推翻：`{date, why}` |
| `related` | 可选：相关但本身没问题的课标节点（如被「借」来规则的整数比大小），地图上会画出来 |

状态不写：每次从作答记录算，规则见 `scripts/learner.py` 文件头和 SKILL.md 第 5 节。

**看到的 sightings**：每一次拍照。

| 字段 | 说明 |
|---|---|
| `date`, `source` | 哪天、什么作业 |
| `kind` | `学校`（学校作业、卷子、教辅）或 `举一反三`（我们出的卷子，由 collect 写，带 `paper`） |
| `photo` | 照片路径：写入时收进 `<孩子>/照片/`，记录里改成相对路径 |
| `helped` | 大人提示过：照记，不算证据。也可以写在单题上 |
| `items[]` | 逐题：`no` 题号、`stem` 题干、`answer` 孩子写的（最终）、`first` 先写的、`correct`、`blank` 空白、`skipped` 没做到、`cause` 挂的错因（做对的同类题也挂）、`nodes`、`box` 切图框（0–1 比例或像素）、`crop` 切图路径（自动写）、`note`、`role` 与 `match`（回收卷子时自动写） |

错题有 `box` 就自动切图存进 `<孩子>/错题/`；对题不切，要切写 `keep_crop: true`。

**卷子 papers**：由 paperkit 构建时写进 `<名字>.paper.json`，直接 add。

```json
{ "id": "p1", "date": "2026-11-13", "title": "分数比大小", "file": "p1-学生卷.pdf", "status": "待做",
  "causes": ["c1", "c2"],
  "items": [{ "no": "3", "cause": "c1", "role": "变式", "answer": ">", "wrong": "<",
              "nodes": ["cnm_p227"], "stem": "1/4 ○ 1/6" }] }
```

判别题的 `wrong` 是 `{ "想法A": 答案, "想法B": 答案 }`。`accept` 是其他也算对的写法。

## 回收记录（collect 用）

```json
{ "paper": "p1", "date": "2026-11-14", "helped": false, "photo": "/path/to/收回.jpg",
  "items": { "3": { "final": ">" }, "11": { "final": "<", "first": ">" },
             "9": { "blank": true }, "12": { "skipped": true }, "10": { "final": "1/2<1/4<1/8", "box": [0.1, 0.5, 0.9, 0.6] } } }
```

题号要和卷子上的一致；卷子上没有的题号会被拒绝。没写的题按空白算。

## 想加字段

格式不是封闭的：脚本原样保留它不认识的字段。觉得某类信息值得长期记（比如教材版本、常犯的书写问题），直接加；用了几次确实有用，再回来补进这份说明。

## 第一版档案

第一版的档案（`beliefs` / `experiments`）读的时候自动迁移：猜测变错因（「猜测」状态的标成待定，「推翻」写 `ruled_out`），实验变卷子。下次写入时存成新格式，旧文件留在 `learner.json.bak`。
