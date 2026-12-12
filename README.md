# 错题图谱诊断（misconception-diagnosis）

孩子的数学错题本 + 举一反三，做成一个 AI skill。

学校作业拍个照 → 认出错题、切图存档 → 找到错因 → 举一反三出一张卷子 → 下次作业再拍照，看错因还在不在。

这就是「自适应学习」。原来要靠教育公司的题库、算法和天天在 App 上做题的孩子；这里用一个 skill 做，而且：

- **错因归到想法上**：不是「分数比大小掌握度 62%」，而是「分子都是 1 时，他把分母当整数比了」。
- **题按错因现场造**：每道题的答案，和「还是那个想法会写成什么」，都由代码算出来；测不出错因的题、超纲的题、泄题的卷子，构建时直接拦下。
- **数据来自学校作业**：孩子不多做任何事。错因修没修好、留没留住，看之后的学校作业。

## 一个循环

家长只做两件事：拍照发过来、把卷子打印给孩子。每一轮 agent 跑一条命令 `learner.py round <孩子> <本轮.json>`，回给家长两三句话，需要时再加一份卷子。

| 步 | 做什么 | 工具 |
|---|---|---|
| 识别 | 整页逐题记：题号、题干、孩子写的、对错、涂改；错题切图，要重做的原题涂白作答区 | `round`（自动收照片、切图） |
| 归因 | 错因分四类（概念 / 方法 / 触发 / 习惯），落到一句能被否掉的话；分不清就并列几个候选，出判别题排除 | `taxonomy_lookup.py` 查课标、先修与误解研究 |
| 举一反三 | 按配方出一两页：搭桥、变式、换外壳、对照、原题、复查、前置；答案页顶上给家长一框 | `round` 给配方 → `paperkit.mjs` |
| 回收 | 做完的卷子逐题对答案和预写错答，判别题自动判谁输谁赢；之后的学校作业里认出同类题 | `round` |
| 错题本 | 新错 → 练习中 → 已掌握 → 归档，或复发；练不过换路、三张不过请家长当面讲；到期复查先等学校作业 | `工作台.html` + `错题本.html`（每轮自动刷新） |

## 仓库结构

| 路径 | 是什么 |
|---|---|
| `SKILL.md` | 给 AI 的说明：一进一出、每轮五步、几条不做的事（细则在 references/） |
| `scripts/learner.py` | 错题本：`round` 一轮做完写入、切图、回收对账、判别、状态推算、下一张卷子和给家长的话 |
| `scripts/paperkit.mjs` | 出卷：错因声明、key / wrong 检查、超纲、泄题、字数、溢出；学生卷与答案分两个 PDF，另写错题本记录 |
| `scripts/recipes.json` | 举一反三配方：每类错因出哪几类题、各几道（learner.py 与 paperkit 共用） |
| `scripts/taxonomy_lookup.py` | 查图谱：课标骨架（cn-math）与误解研究（Marble） |
| `scripts/selftest.py` | 自测：错题本规则、切图、回收、出卷检查、全部范例构建 |
| `scripts/workboard.py` + `scripts/workboard/` | 工作台：家长看的一页（五个数、错因旅程、这周要做的、收回的卷子、错题墙、病根地图），单文件、可离线打开 |
| `scripts/learner_map.py`、`scripts/dashboard.py` + `scripts/dashboard/` | 另两个视图：静态知识地图、3D 知识图谱 |
| `references/learner-record.md` | 错题本与本轮.json 的格式 |
| `references/reading-and-attribution.md` | 识别与归因的细则：读法经验、判别、前置探测 |
| `references/paper-rules.md` | 出卷的细则：配方、硬要求、答案页、换路与当面讲 |
| `references/question-patterns.md` | 题型构造的想法库、已见的误解模式 |
| `references/taxonomy-source.md` | 两个图谱来源：怎么查、许可、可信度、测过的版本 |
| `references/dashboard.md` | 3D 工作台的说明 |
| `examples/loop-demo/` | 完整循环演示（虚构的孩子）、`两种失败.py`、`工作台演示.py`，新写法以它为准 |
| `examples/` 其余四个 | 早期的深度诊断案例（看归因能追多深） |

## 快速开始

图谱数据不随仓库分发，先克隆两个数据源（也可以用环境变量 `CNMT_DATA` / `MARBLE_DATA` 指定其他位置）：

```bash
git clone https://github.com/xiaoyang111222/cn-math-taxonomy ~/workspace/.cn-math-taxonomy
git clone https://github.com/withmarbleapp/os-taxonomy ~/workspace/.os-taxonomy
```

错题本只要 Python（切图要 Pillow 或 ImageMagick）。出卷要 Node、本地 KaTeX（默认 `~/workspace/tools/katex/`，可用 `KATEX_DIR` 另指）和本机 Chromium（可用 `CHROME` 另指），全程离线。

```bash
python3 scripts/selftest.py                     # 自测；--quick 只测错题本

python3 scripts/learner.py round <孩子> 本轮.json   # 每一轮就这一条：作业识别、收回的卷子都放进本轮.json
node    <卷子目录>/出卷.mjs                       # 照「给出卷」出卷；meta.child 写了就自动登记
python3 examples/loop-demo/两种失败.py            # 看卡住换路、遗忘复发、判别查清怎么走
python3 examples/loop-demo/工作台演示.py          # 一个月的虚构档案 → 工作台.html，打开看看
```

孩子的档案默认放在 `~/Documents/错题图谱/<孩子>/`（可用 `MD_LEARNERS` 另指），不在仓库里。

## 许可与数据来源

- 本 skill 的文本与脚本：MIT。
- cn-math-taxonomy：CC BY-NC 4.0（商用需另行授权），© 其作者。
- Marble os-taxonomy：图数据 ODbL 1.0、文本 CC BY-SA 4.0；引用其误解或教学文本须署名，并以相同许可分发。
- 孩子的作答照片、成品试卷和档案都不进仓库。
