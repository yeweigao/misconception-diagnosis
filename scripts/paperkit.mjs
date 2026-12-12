// paperkit —— 出卷骨架。规矩由结构承重，不靠出卷人的记性：
//
//   图谱定内容   graph() 声明节点，section() 标出处。节点没有落点、大题没有出处，构建即失败。
//                给了 meta.grade（如 "三上"），节点在图谱里晚于这个年级学期就是超纲，构建失败。
//   错因定题     causes() 声明这张卷子练哪几个错因；每道题挂一个错因、一个用途（role，见 recipes.json），
//                交出可判分的答案 key 和「还是原来那个想法会写成什么」wrong。
//                wrong 和 key 一样，这道题就测不出这个错因 —— 构建失败。
//   答案分区     答案只进登记簿，只有答案页取得出来。学生卷、答案页分成两个文件。
//                学生卷上出现某道题的答案（长答案逐字出现）—— 构建失败。
//   分值         可选。meta.full 给了满分，每题就得报分、合计必须等于满分；不给就不计分。
//   排版         KaTeX 本地 SSR + SVG + HTML/CSS，无头 Chromium 打印，全程离线。
//
// 构建写出：<base>-学生卷.pdf、<base>-答案.pdf（及同名 .html），声明了错因的卷子另写 <base>.paper.json ——
// 直接 learner.py add 进错题本，收回时 learner.py collect 拿它逐题对。
//
// 答案同源（答案是题目参数的函数）由出卷脚本保证：key / wrong 写成参数的算式，不写死数。
// examples/ 下的脚本是调用示例。

import { execFileSync, spawnSync } from "node:child_process";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { homedir } from "node:os";
import { basename, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const RECIPES = JSON.parse(readFileSync(new URL("./recipes.json", import.meta.url), "utf-8"));
export const ROLES = Object.keys(RECIPES.roles);

// ═════════════════════════ 一、字与式 ═════════════════════════

const KATEX_DIR = process.env.KATEX_DIR ?? join(homedir(), "workspace/tools/katex");
const katex = await loadKatex();

async function loadKatex() {
  const entry = join(KATEX_DIR, "katex.min.js");
  if (!existsSync(entry)) {
    throw new Error(
      `找不到 KaTeX：${entry}\n` +
      "把 KaTeX 发行包（katex.min.js、katex.min.css、fonts/）放到 ~/workspace/tools/katex/，或用环境变量 KATEX_DIR 指向它。");
  }
  return (await import(pathToFileURL(entry).href)).default;
}

// 每段公式前后带一对注释记号，构建时用它把题干还原成纯文字（算字数、查泄题、写进 paper.json）。
const escTex = (src) => src.replace(/--/g, "‐‐");
/** 行内数学式。分数一律走这里，不手工拼叠式。 */
export const tex = (src) =>
  `<!--tex:${escTex(src)}-->${katex.renderToString(src, { displayMode: false, strict: false })}<!--/tex-->`;
export const frac = (a, b) => tex(`\\dfrac{${a}}{${b}}`);
/** 小号分数：用在答案、注释这类不占行高的地方。 */
export const tfrac = (a, b) => tex(`\\tfrac{${a}}{${b}}`);
/** 分母待填的分数：a/□。 */
export const fracBox = (a = 1) => tex(`\\dfrac{${a}}{\\boxed{\\phantom{0}}}`);
/** 整个待填的分数：分数线上下各一个空格——空的形状告诉孩子该写什么。 */
export const fracBlank = () => tex("\\dfrac{\\boxed{\\phantom{0}}}{\\boxed{\\phantom{0}}}");

export const blank = (width = "3em") => `<span class="blank" style="min-width:${width}"></span>`;
/** 作答框：孩子只在框里写，收回拍照时一眼找到。 */
export const answerBox = (width = "4.2em") => `<span class="abox" style="min-width:${width}"></span>`;
/** 比大小用的空圆圈：孩子在里面填 ＞ ＜ ＝。 */
export const circle = () => `<span class="circle"></span>`;
export const note = (text) => `<span class="note">${text}</span>`;
export const big = (html) => `<span class="big">${html}</span>`;
export const candidates = (values) => `<span class="cands">${values.join(" ")}</span>`;
export const panel = (html) => `<div class="panel">${html}</div>`;
/** 小表格：rows 是二维数组，每行第一格是行名。 */
export const grid = (rows) =>
  `<table class="grid">${rows.map(([head, ...cells]) =>
    `<tr><th>${head}</th>${cells.map((cell) => `<td>${cell}</td>`).join("")}</tr>`).join("")}</table>`;
/** 插一张图（比如错题原题里没法重画的图）。只切图形部分，别把孩子写的字切进来。 */
export const img = (path, widthMm = 80) =>
  `<img class="pic" src="${pathToFileURL(resolve(path)).href}" style="width:${widthMm}mm">`;

/** 题干的纯文字：公式还原成 a/b，□ 记成 □，标签去掉。 */
export function plainText(html) {
  const fromTex = (src) => src
    .replace(/\\[dt]?frac\{([^{}]*)\}\{([^{}]*)\}/g, "$1/$2")
    .replace(/\\boxed\{\\phantom\{0\}\}/g, "□")
    .replace(/\\(?:times)/g, "×").replace(/\\(?:div)/g, "÷")
    .replace(/\\[a-zA-Z]+/g, "").replace(/[{}]/g, "").replace(/‐‐/g, "--");
  return String(html)
    .replace(/<!--tex:([\s\S]*?)-->[\s\S]*?<!--\/tex-->/g, (_, src) => fromTex(src))
    .replace(/<svg[\s\S]*?<\/svg>/g, " ")
    .replace(/<[^>]+>/g, "")
    .replace(/&nbsp;/g, " ").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&amp;/g, "&")
    .replace(/\s+/g, " ").trim();
}

const norm = (value) => String(value).replace(/\s+/g, "")
  .replace(/＜/g, "<").replace(/＞/g, ">").replace(/＝/g, "=").replace(/[，、]/g, ",")
  .replace(/（/g, "(").replace(/）/g, ")").replace(/／/g, "/").toLowerCase();
const escapeHtml = (text) => String(text).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

// ═════════════════════════ 二、图形：图是参数的函数 ═════════════════════════

const SHADE = "#c9d8ea";
const svg = (width, height, body, viewBox = `0 0 ${width} ${height}`) =>
  `<svg class="fig" width="${width}" height="${height}" viewBox="${viewBox}">${body}</svg>`;
const line = (x1, y1, x2, y2, width = 1.2) =>
  `<line x1="${x1.toFixed(1)}" y1="${y1}" x2="${x2.toFixed(1)}" y2="${y2}" stroke="#1a1a1a" stroke-width="${width}"/>`;
const label = (x, y, text, cls = "", anchor = "middle") =>
  `<text x="${x.toFixed(1)}" y="${y}" text-anchor="${anchor}" class="${cls}">${text}</text>`;

/**
 * 纸带：平均分成 n 份、涂 k 份。label: true 时在右侧标出它表示的分数。
 * 默认不标——「看图写分数」「哪个大」这类题，标了就泄题。
 */
export function strip(n, k = 1, { label: withLabel = false, width = 330 } = {}) {
  const h = 21;
  const cell = width / n;
  const cells = Array.from({ length: n }, (_, i) =>
    `<rect x="${(i * cell).toFixed(1)}" y="0" width="${cell.toFixed(1)}" height="${h}" ` +
    `fill="${i < k ? SHADE : "#fff"}" stroke="#1a1a1a" stroke-width="1.1"/>`).join("");
  return `<span class="strip">${svg(width, h, cells)}${withLabel ? frac(k, n) : ""}</span>`;
}

/**
 * 条形模型（新加坡 CPA 的图示层主力）：一行一条，左边写名字。
 *   rows   [{ name, cells = 1, shade = 0 | [下标…], len = 1, note }]
 *          len 是相对长度（比较模型里两条不一样长）；shade 给数字就涂前几格；note 写在条的右边
 *   total  在第一条上方加大括号和文字（如 "1" 或 "?"）
 */
export function bar(rows, { width = 330, total, height = 22, gap = 12 } = {}) {
  const left = 52;
  const right = rows.some((r) => r.note) ? 70 : 8;
  const maxLen = Math.max(...rows.map((r) => r.len ?? 1));
  const top = total != null ? 24 : 4;
  const parts = [];
  rows.forEach((row, ri) => {
    const len = ((row.len ?? 1) / maxLen) * width;
    const n = row.cells ?? 1;
    const cell = len / n;
    const y = top + ri * (height + gap);
    const shaded = Array.isArray(row.shade) ? new Set(row.shade)
      : new Set(Array.from({ length: row.shade ?? 0 }, (_, i) => i));
    for (let i = 0; i < n; i++) {
      parts.push(`<rect x="${(left + i * cell).toFixed(1)}" y="${y}" width="${cell.toFixed(1)}" height="${height}" ` +
        `fill="${shaded.has(i) ? SHADE : "#fff"}" stroke="#1a1a1a" stroke-width="1.1"/>`);
    }
    if (row.name) parts.push(label(left - 8, y + height * 0.7, row.name, "fig-s", "end"));
    if (row.note) parts.push(label(left + len + 8, y + height * 0.7, row.note, "", "start"));
  });
  if (total != null) {
    const len = ((rows[0].len ?? 1) / maxLen) * width;
    const y = top - 6;
    parts.push(`<path d="M${left},${y + 4} Q${left},${y - 4} ${left + 10},${y - 4} L${left + len / 2 - 6},${y - 4} ` +
      `Q${left + len / 2},${y - 4} ${left + len / 2},${y - 10} Q${left + len / 2},${y - 4} ${left + len / 2 + 6},${y - 4} ` +
      `L${left + len - 10},${y - 4} Q${left + len},${y - 4} ${left + len},${y + 4}" fill="none" stroke="#1a1a1a" stroke-width="1"/>`);
    parts.push(label(left + len / 2, y - 13, total, "fig-b"));
  }
  const h = top + rows.length * (height + gap) - gap + 4;
  return svg(left + width + right, total != null ? h + 2 : h, parts.join(""),
    `0 ${total != null ? -12 : 0} ${left + width + right} ${total != null ? h + 14 : h}`);
}

/**
 * 数轴：0 到 1 平均分成 n 段。
 *   shade   涂色的段（下标从 0 起）       stars   站着 ★ 的刻度
 *   bellies 每段上方画一个待编号的小圆圈   labels  刻度下的字：{ 刻度: "文字" | "_"（待填） }
 *   ends    两端标 0 和 1（默认标；给了 labels 就不标）
 */
export function numberLine(n, { shade = [], stars = [], bellies = false, labels, ends = !labels, width = 540 } = {}) {
  const pad = 18;
  const seg = width / n;
  const top = stars.length || bellies ? 30 : 12;
  const below = ends || labels ? 28 : 10;
  const x = (i) => pad + i * seg;
  const parts = [
    ...shade.map((i) => `<rect x="${x(i).toFixed(1)}" y="${top - 9}" width="${seg.toFixed(1)}" height="18" fill="${SHADE}"/>`),
    line(x(0), top, x(n), top, 1.6),
    ...Array.from({ length: n + 1 }, (_, i) => line(x(i), top - 7, x(i), top + 7)),
    ...stars.map((k) => label(x(k), top - 12, "★", "fig-star")),
    ...(bellies ? Array.from({ length: n }, (_, i) =>
      `<circle cx="${x(i + 0.5).toFixed(1)}" cy="${top - 17}" r="7.5" fill="none" stroke="#6b6b6b" stroke-width="0.8"/>`) : []),
    ...(ends ? [label(x(0), top + 24, "0", "fig-b"), label(x(n), top + 24, "1", "fig-b")] : []),
    ...Object.entries(labels ?? {}).map(([i, text]) => text === "_"
      ? line(x(+i) - 13, top + 26, x(+i) + 13, top + 26, 1.1)
      : label(x(+i), top + 24, text, "fig-b")),
  ];
  return svg(width + 2 * pad, top + below, parts.join(""));
}

/**
 * 尺子：刻度 lo..hi，上面摆一件从 from 到 to 的东西。broken 表示左端断掉（0 那截不在了）。
 */
export function ruler({ lo, hi, from, to, name, broken = false, width = 540 }) {
  const pad = 30;
  const unit = width / (hi - lo);
  const x = (v) => pad + (v - lo) * unit;
  const ticks = Array.from({ length: hi - lo + 1 }, (_, i) => lo + i);
  const parts = [
    `<rect x="${x(from).toFixed(1)}" y="2" width="${((to - from) * unit).toFixed(1)}" height="13" rx="3" fill="${SHADE}" stroke="#1a1a1a"/>`,
    label(x((from + to) / 2), 12.5, name, "fig-s"),
    `<rect x="${x(lo)}" y="17" width="${width}" height="27" fill="none" stroke="#1a1a1a" stroke-width="1.3"/>`,
    ...ticks.map((v) => line(x(v), 17, x(v), v % 5 === 0 || v === lo || v === hi ? 28 : 25, 1)),
    ...ticks.map((v) => label(x(v), 62, v)),
    ...(broken ? [
      `<polyline points="${x(lo)},44 ${x(lo) - 5},38 ${x(lo)},33 ${x(lo) - 5},28 ${x(lo)},22" fill="none" stroke="#1a1a1a" stroke-width="1.4"/>`,
      `<text x="${x(lo) - 9}" y="62" text-anchor="end" class="fig-s fig-grey">断口</text>`,
    ] : []),
  ];
  return svg(width + 2 * pad, 68, parts.join(""));
}

// ═════════════════════════ 三、图谱数据（可选：超纲检查用） ═════════════════════════

const HAN_GRADE = { 一: 1, 二: 2, 三: 3, 四: 4, 五: 5, 六: 6, 七: 7, 八: 8, 九: 9 };
const SEMESTER = { 上: 0, 全: 0.5, 下: 1 };

/** "三上" / "3上" / "四年级下" → 可比较的数；认不出返回 null。 */
function gradeKey(text) {
  const m = String(text ?? "").match(/([一二三四五六七八九]|\d+)\D*([上下全])?/);
  if (!m) return null;
  const grade = HAN_GRADE[m[1]] ?? Number(m[1]);
  return grade * 2 + (SEMESTER[m[2] ?? "下"] ?? 1);
}

function loadTopics() {
  for (const dir of [process.env.CNMT_DATA, join(homedir(), "workspace/.cn-math-taxonomy/data")]) {
    if (dir && existsSync(join(dir, "topics.json"))) {
      const data = JSON.parse(readFileSync(join(dir, "topics.json"), "utf-8"));
      return new Map((Array.isArray(data) ? data : data.topics).map((t) => [t.id, t]));
    }
  }
  return null;
}

// ═════════════════════════ 四、试卷 ═════════════════════════

const NUMERALS = "一二三四五六七八九十";
const numeral = (i) => NUMERALS[i] ?? String(i + 1);
const sum = (numbers) => numbers.reduce((a, b) => a + b, 0);
const BREAK = Symbol("换页");

export class Paper {
  #meta;
  #nodes = new Map();   // 图谱节点：id → { name, role, where | outside }
  #causes = new Map();  // 错因：id → { kind, claim, mode, pending }
  #sections = [];       // 大题：{ title, nodes, note, questions }
  #student = [];        // 学生卷的块。惰性渲染：小计、编号、得分表要等全卷写完才知道
  #parent = [];         // 答案页的块
  #sink = this.#student;
  #issued = { answers: false, coverage: false, judge: false };
  #warnings = [];

  /**
   * @param meta
   *   eyebrow, title, subtitle?, route   卷头四行
   *   running                            学生卷页脚的卷名
   *   id          卷子 id（声明了错因就必须给，如 "p3"），写进 paper.json
   *   grade       孩子的年级学期（"三上"）：超纲检查、题干字数上限都按它
   *   date        出卷日期，默认今天
   *   numbering   "paper"（全卷 1. 2. 3. 连续编号，题号就是回收时的 no）| "section"（每道大题内（1）（2）…）
   *   scoreTable  长卷：信息栏改为 班级/姓名/座号，并按大题生成得分表
   *   gap         每道题后面的留白（毫米），调全卷松紧用，默认 0
   *   full        满分。给了就计分并配平；不给（默认）卷面不出现分数
   *   stemLimit   每道题题干的汉字上限，默认按年级（recipes.json 的 stem_limit）
   *   child       孩子的称呼：给了就在构建后自动登记进他的错题本
   */
  constructor(meta) {
    this.#meta = { full: null, numbering: "section", scoreTable: false, gap: 0,
      date: new Date().toISOString().slice(0, 10), ...meta };
  }

  // ── 图谱：出卷目录从这里来 ──

  /** 声明本卷涉及的图谱节点。在卷内的写 where（落点说明），不在卷内的写 outside（理由）。 */
  graph(nodes) {
    for (const { id, ...node } of nodes) this.#nodes.set(id, node);
    return this;
  }

  /**
   * 声明本卷练的错因：[{ id, kind, claim, mode, pending, ask, talk }]。learner.py round / next 会打印这一行。
   *   mode   练 | 判别 | 复查 | 换路 | 当面讲（照 learner 给的抄）
   *   ask    答案页顶上给家长的一句追问；不写就按类别取 recipes.json 的 ask
   *   talk   当面讲时给家长的 5 分钟（几句话：先做什么、问什么、看到什么就停）
   */
  causes(list) {
    for (const { id, ...cause } of list) {
      if (!RECIPES.kinds[cause.kind]) throw new Error(`错因 ${id} 的类别「${cause.kind}」不认识；可用：${Object.keys(RECIPES.kinds).join("、")}`);
      this.#causes.set(id, { mode: "练", ...cause });
      if (cause.mode === "当面讲" && !cause.talk) throw new Error(`错因 ${id} 要当面讲：写 talk，给家长的 5 分钟怎么做。`);
    }
    return this;
  }

  // ── 学生卷 ──

  /** 开一道大题。nodes 是它在图谱里的出处；intro 是题头下的一句引导；note 写在小计前（如「每题 2 分」）。 */
  section(title, { nodes = [], intro, note } = {}) {
    const section = { title, nodes, note, questions: [] };
    const index = this.#sections.push(section) - 1;
    this.#student.push(() => {
      const total = this.#scored ? `共 ${sum(section.questions.map((q) => q.pts))} 分` : null;
      const points = [note, total].filter(Boolean).join("，");
      return `<div class="sec"><span>${numeral(index)}、${title}</span><span class="pts">${points}</span></div>` +
        (intro ? `<div class="intro">${intro}</div>` : "");
    });
    return this;
  }

  /**
   * 一道题。
   *   key      可判分的答案（纯文字，如 ">"、"1/5<1/4<3/4"）。回收时拿它逐字对（空格、全半角不计）
   *   ans      答案页上显示的答案（HTML）。不给就用 key
   *   accept   其他也算对的写法
   *   cause    挂哪个错因（声明了错因的卷子必填）     role   用途：判别 / 搭桥 / 变式 / 换外壳 / 对照 / 原题 / 复查
   *   wrong    还是原来那个想法会写成什么（判别题写成 { "想法A": 答案, "想法B": 答案 }）
   *   choice   选择题、圈一圈：答案本来就印在选项里，不查泄题
   *   ask      这道题做错时，家长问的一句话（不写用错因的 ask）
   *   pts      分值，计分卷才要
   * 题干里的 {分} 在计分卷上换成「（n 分）」，不计分时删去；后续各行缩进排在题干下；air 是各行之间额外的留白（毫米）。
   */
  q({ pts, ans, key, accept = [], cause, role, wrong, choice = false, ask, air = 0 }, stem, ...lines) {
    const section = this.#sections.at(-1);
    if (!section) throw new Error("先开大题（section），再出题。");
    const head = plainText(stem).slice(0, 16);
    if (ans == null && key == null) throw new Error(`「${head}…」没有答案。每道题都要在出题时交出答案。`);
    const question = { pts, ans: ans ?? escapeHtml(key), key, accept, cause, role, wrong, choice, ask, section, stem, lines };
    if (this.#causes.size) this.#checkItem(question, head);
    section.questions.push(question);
    this.#student.push(() => {
      const gap = air ? ` style="margin-bottom:${air}mm"` : "";
      return `<div class="item">${this.#label(question)}${stem.replace("{分}", this.#scored ? `（${pts} 分）` : "")}</div>` +
        lines.map((html) => `<div class="item indent"${gap}>${html}</div>`).join("");
    });
    if (this.#meta.gap) this.space(this.#meta.gap);
    return this;
  }

  #checkItem(q, head) {
    const where = `「${head}…」`;
    const ids = Array.isArray(q.cause) ? q.cause : [q.cause];
    if (q.cause == null) throw new Error(`${where}没挂错因（cause）。这张卷子声明了错因，每道题都要说清是为哪个错因出的。`);
    for (const id of ids) if (!this.#causes.has(id)) throw new Error(`${where}挂的错因 ${id} 没在 causes() 里声明。`);
    if (!ROLES.includes(q.role)) throw new Error(`${where}的用途 role「${q.role}」不认识；可用：${ROLES.join("、")}`);
    if (q.key == null) throw new Error(`${where}缺可判分的答案 key（纯文字）：回收时要拿它逐题对。`);
    if (RECIPES.needs_wrong.includes(q.role) && q.wrong == null) {
      throw new Error(`${where}是「${q.role}」题，要写 wrong：还是原来那个想法，他会写成什么。`);
    }
    if (q.wrong == null) return;
    if (typeof q.wrong === "object") {
      // 判别：几种想法写出的答案两两不同。其中一种正好写对也可以（写对本身就是信号），但不能都写对
      const values = Object.entries(q.wrong);
      const seen = new Map();
      for (const [name, value] of values) {
        const k = norm(value);
        if (seen.has(k)) throw new Error(`${where}分不开「${name}」和「${seen.get(k)}」：两者都会写成 ${value}。换个参数。`);
        seen.set(k, name);
      }
      if (values.length < 2) throw new Error(`${where}判别题至少要两种想法：{ 错因A: 答案, 错因B: 答案 }。`);
      if (values.every(([, value]) => norm(value) === norm(q.key) || q.accept.some((a) => norm(a) === norm(value)))) {
        throw new Error(`${where}几种想法都会写对，判别不了。`);
      }
    } else if (norm(q.wrong) === norm(q.key) || q.accept.some((a) => norm(a) === norm(q.wrong))) {
      throw new Error(`${where}测不出错因 ${ids.join("、")}：还是原来那个想法，也会写成 ${q.key}，和正确答案一样。换个参数。`);
    }
  }

  /** 卷面上一个带底色的框（做完自查之类）。 */
  box(html) { return this.#push(panel(html)); }

  // ── 答案页：调用 parent() 之后，后面的内容都进答案页 ──

  parent(title, lead) {
    this.#sink = this.#parent;
    this.#push(`<h1 class="title">${title}</h1><div class="route">${lead}</div><div class="rule2"></div>`);
    if (this.#causes.size) this.#parent.push(() => this.#brief());
    return this;
  }

  /** 答案页顶上给家长的框：要当面讲的先说；然后最多 4 道值得盯的题，各配一句追问。其余对着答案改。 */
  #brief() {
    const talks = [...this.#causes.values()].filter((c) => c.talk);
    const rank = { 判别: 0, 原题: 1, 复查: 2, 前置: 3, 变式: 4, 换外壳: 5 };
    // 每个错因先挑一道最值得盯的（判别 > 原题 > 复查 > 前置 > 变式），再按同样的顺序补满 4 道；同一错因同一用途只挑一道
    const pool = this.#questions().filter((q) => (q.role in rank && q.wrong != null) || q.role === "前置")
      .sort((a, b) => rank[a.role] - rank[b.role]);
    const picks = [];
    const tag = (q) => `${[q.cause].flat()[0]}|${q.role}`;
    for (const id of this.#causes.keys()) {
      const q = pool.find((x) => [x.cause].flat()[0] === id);
      if (q) picks.push(q);
    }
    for (const q of pool) {
      if (picks.length >= 4) break;
      if (!picks.some((x) => tag(x) === tag(q))) picks.push(q);
    }
    picks.splice(4);
    picks.sort((a, b) => this.#questions().indexOf(a) - this.#questions().indexOf(b));
    const askOf = (q) => q.ask ?? this.#causes.get([q.cause].flat()[0])?.ask ?? RECIPES.ask[this.#causes.get([q.cause].flat()[0])?.kind] ?? "";
    const wrongs = (q) => typeof q.wrong === "object"
      ? Object.values(q.wrong).filter((v) => norm(v) !== norm(q.key)).map(escapeHtml).join(" 或 ")
      : escapeHtml(q.wrong ?? "");
    const rows = picks.map((q) => q.role === "前置"
      ? `<li>第 ${this.#id(q)} 题（前一级的知识）：答案 ${q.ans}。错了不用讲，拍下来就行。</li>`
      : `<li>第 ${this.#id(q)} 题：答案 ${q.ans}。要是写了 <b>${wrongs(q)}</b> → ${escapeHtml(askOf(q))}</li>`);
    return `<div class="brief"><div class="bh">家长只看这一框</div>` +
      talks.map((c) => `<p><b>先当面 5 分钟：</b>${c.talk}</p>`).join("") +
      `<ul>${rows.join("")}</ul><p class="small">其他题对着下面的答案改。做完整张拍照发回来，写错的地方别擦。</p></div>`;
  }

  heading(text) { return this.#push(`<div class="ph">${text}</div>`); }
  p(html) { return this.#push(`<p>${html}</p>`); }

  /** 全卷答案。只在答案页有效——这是答案离开登记簿的唯一出口。 */
  answers() {
    if (this.#sink !== this.#parent) throw new Error("答案只能出现在答案页：先调用 parent()。");
    this.#issued.answers = true;
    this.#parent.push(() => this.#sections.map((section, i) => {
      const [joint, end] = this.#meta.numbering === "paper" ? ["　", ""] : ["；", "。"];
      return `<p>${numeral(i)}、${section.questions.map((q) => this.#label(q) + q.ans).join(joint)}${end}</p>`;
    }).join(""));
    return this;
  }

  /** 对照表：每道挂了错因的题，答案、「如果写成 X」、说明。由 wrong 直接生成，大人对着改。 */
  judge() {
    if (this.#sink !== this.#parent) throw new Error("对照表只能出现在答案页：先调用 parent()。");
    this.#issued.judge = true;
    this.#parent.push(() => {
      const row = (q) => {
        const no = this.#id(q);
        if (q.role === "前置") return [`<tr><td>${no}</td><td>${q.ans}</td><td>—</td><td>前置：错了说明病根在上一级</td></tr>`];
        if (q.wrong == null) return [`<tr><td>${no}</td><td>${q.ans}</td><td>—</td><td>${q.role}</td></tr>`];
        if (typeof q.wrong === "object") {
          return Object.entries(q.wrong).map(([name, value], i) =>
            `<tr>${i ? "<td></td><td></td>" : `<td>${no}</td><td>${q.ans}</td>`}<td>${escapeHtml(value)}</td>` +
            `<td>判别：是「${escapeHtml(this.#causes.get(name)?.claim ?? name)}」</td></tr>`);
        }
        const why = q.role === "对照" ? "对照：刚修好的那条用过了头" : `${q.role}：还是这个错因`;
        return [`<tr><td>${no}</td><td>${q.ans}</td><td>${escapeHtml(q.wrong)}</td><td>${why}</td></tr>`];
      };
      const groups = [...this.#causes].map(([id, cause]) => {
        const qs = this.#questions().filter((q) => [q.cause].flat()[0] === id);
        return qs.length ? `<tr class="grp"><td colspan="4">${escapeHtml(cause.claim)}（${cause.kind}类）</td></tr>` + qs.flatMap(row).join("") : "";
      });
      return `<table class="cov judge"><tr><th style="width:9%">题</th><th style="width:24%">答案</th>` +
        `<th style="width:24%">如果写成</th><th>说明</th></tr>${groups.join("")}</table>` +
        `<p class="small">写成别的样子（表里没有的），照抄下来：那是没料到的想法，最有用。</p>`;
    });
    return this;
  }

  /** 图谱覆盖表：每个节点在图谱里的位置、在本卷的落点（或不在本卷的理由）。 */
  coverage() {
    this.#issued.coverage = true;
    this.#parent.push(() => {
      const rows = [...this.#nodes].map(([id, node]) =>
        `<tr><td>${node.name}（${id}）</td><td>${node.role}</td><td>${this.#landing(id, node)}</td></tr>`);
      return `<table class="cov"><tr><th style="width:31%">图谱节点</th><th style="width:22%">在图谱里</th>` +
        `<th>在本卷哪里</th></tr>${rows.join("")}</table>`;
    });
    return this;
  }

  // ── 版面 ──

  space(mm) { return this.#push(`<div style="height:${mm}mm"></div>`); }
  newPage() { this.#sink.push(BREAK); return this; }

  // ── 构建：先过检，再成文 ──

  /** 写出 <base>-学生卷.html/.pdf、<base>-答案.html/.pdf；声明了错因的另写 <base>.paper.json。 */
  build(base) {
    this.#inspect();
    const student = paginate(this.#student, "student");
    const parent = paginate(this.#parent, "parent");
    this.#checkLeaks(student);
    const outputs = {};
    for (const [kind, pages, suffix] of [["student", student, "学生卷"], ["parent", parent, "答案"]]) {
      const html = `${base}-${suffix}.html`;
      writeFileSync(html, this.#document(pages));
      const pdf = printPdf(html, `${base}-${suffix}.pdf`);
      if (pdf && pageCount(pdf) > pages.length) {
        throw new Error(`${suffix}有页面写满溢出了：排了 ${pages.length} 页，打印出 ${pageCount(pdf)} 页。打开 ${pdf} 看是哪一页，重排内容或换页。`);
      }
      outputs[kind] = pdf ?? html;
    }
    if (this.#causes.size) {
      writeFileSync(`${base}.paper.json`, JSON.stringify({ papers: [this.#record(`${basename(base)}-学生卷.pdf`)] }, null, 2) + "\n");
      outputs.paper = `${base}.paper.json`;
      if (this.#meta.child) outputs.登记 = register(this.#meta.child, outputs.paper);
    }
    console.table({
      ...(this.#scored && { 总分: sum(this.#questions().map((q) => q.pts)) }),
      大题: this.#sections.map((s, i) => `${numeral(i)} ${s.questions.length} 题` +
        (this.#scored ? ` ${sum(s.questions.map((q) => q.pts))} 分` : "")).join(" / "),
      页数: `学生卷 ${student.length} + 答案 ${parent.length}`,
      ...(this.#causes.size && { 错因: this.#recipeSummary() }),
      学生卷: outputs.student, 答案: outputs.parent, ...(outputs.paper && { 错题本记录: outputs.paper }),
      ...(!outputs.student.endsWith(".pdf") && { 注意: "没找到 Chromium，PDF 未打印：用环境变量 CHROME 指定浏览器后重跑" }),
    });
    for (const w of this.#warnings) console.warn(`⚠ ${w}`);
  }

  get #scored() { return this.#meta.full != null; }

  #questions() { return this.#sections.flatMap((section) => section.questions); }

  /** 题号：回收时的 no，也印在卷面上。 */
  #id(question) {
    if (this.#meta.numbering === "paper") return String(this.#questions().indexOf(question) + 1);
    const si = this.#sections.indexOf(question.section);
    const { questions } = question.section;
    return questions.length > 1 ? `${numeral(si)}(${questions.indexOf(question) + 1})` : numeral(si);
  }

  #label(question) {
    if (this.#meta.numbering === "paper") return `<b>${this.#questions().indexOf(question) + 1}.</b> `;
    const { questions } = question.section;
    return questions.length > 1 ? `（${questions.indexOf(question) + 1}）` : "";
  }

  #record(file) {
    return {
      id: this.#meta.id, date: this.#meta.date, title: this.#meta.title, file, status: "待做",
      causes: [...this.#causes.keys()],
      items: this.#questions().map((q) => ({
        no: this.#id(q), cause: q.cause, role: q.role, answer: q.key, ...(q.accept.length && { accept: q.accept }),
        ...(q.wrong != null && { wrong: q.wrong }), nodes: q.section.nodes.filter((n) => this.#nodes.has(n)),
        stem: plainText([q.stem.replace("{分}", ""), ...q.lines].join(" ")).slice(0, 120),
      })),
    };
  }

  #recipeSummary() {
    return [...this.#causes].map(([id, cause]) => {
      const counts = {};
      for (const q of this.#questions()) if ([q.cause].flat().includes(id)) counts[q.role] = (counts[q.role] ?? 0) + 1;
      return `${id}：` + Object.entries(counts).map(([role, n]) => `${role}${n}`).join(" ");
    }).join("；");
  }

  #inspect() {
    if (this.#scored) {
      const { full } = this.#meta;
      const total = sum(this.#questions().map((q) => q.pts ?? NaN));
      if (total !== full) throw new Error(`分值不平：各题合计 ${total} 分，应为 ${full} 分（计分卷每题都要报分）。`);
    }
    for (const [i, section] of this.#sections.entries()) {
      if (!section.nodes.length) throw new Error(`第${numeral(i)}大题没有标图谱出处（nodes）。`);
      for (const id of section.nodes) {
        if (!this.#nodes.has(id)) throw new Error(`第${numeral(i)}大题引用了未声明的节点 ${id}。`);
      }
    }
    for (const [id, node] of this.#nodes) {
      const lands = this.#sections.some((section) => section.nodes.includes(id));
      if (!lands && !node.outside) throw new Error(`节点 ${id} 在卷内没有落点；确实不出题，就写明 outside 理由。`);
      if (lands && node.outside) throw new Error(`节点 ${id} 写了 outside，卷内却有大题引用它。`);
    }
    if (!this.#issued.answers) throw new Error("答案页没有答案：在 parent() 之后调用 answers()。");
    if (!this.#issued.coverage) throw new Error("答案页没有图谱覆盖表：在 parent() 之后调用 coverage()。");
    this.#checkGrade();
    this.#checkStems();
    if (this.#causes.size) {
      if (!this.#meta.id) throw new Error("声明了错因的卷子要有 id（meta.id，如 \"p3\"），回收时靠它对上。");
      if (!this.#issued.judge) throw new Error("答案页没有对照表：在 parent() 之后调用 judge()。");
      const ids = this.#questions().map((q) => this.#id(q));
      const dup = ids.find((id, i) => ids.indexOf(id) !== i);
      if (dup) throw new Error(`题号 ${dup} 重复了：回收时对不上。用 numbering: "paper"。`);
      this.#checkRecipes();
    }
  }

  /** 超纲：节点在图谱里的年级学期晚于孩子当前的。没有图谱数据或没给年级，只提醒。 */
  #checkGrade() {
    const child = gradeKey(this.#meta.grade);
    if (child == null) {
      this.#warnings.push("没给 meta.grade（如 \"三上\"），没做超纲检查。");
      return;
    }
    const topics = loadTopics();
    if (!topics) {
      this.#warnings.push("没找到 cn-math 数据，没做超纲检查。");
      return;
    }
    for (const [id, node] of this.#nodes) {
      const topic = topics.get(id);
      if (!topic || node.outside) continue;
      const at = topic.grade * 2 + (SEMESTER[topic.semester] ?? 0);
      if (at > child && !node.beyond) {
        throw new Error(`超纲：${id}「${topic.name}」是 ${topic.grade} 年级${topic.semester ?? ""}的内容，孩子在 ${this.#meta.grade}。` +
          "确实要出（比如孩子已经学过），给这个节点写 beyond 理由。");
      }
    }
  }

  /** 读题负担：题干汉字数超过年级上限，提醒（不挡构建）。 */
  #checkStems() {
    const grade = gradeKey(this.#meta.grade);
    const limit = this.#meta.stemLimit ?? (grade ? RECIPES.stem_limit[String(Math.floor(grade / 2))] : null);
    if (!limit) return;
    for (const q of this.#questions()) {
      const chars = (plainText(q.stem).match(/[一-鿿]/g) ?? []).length;
      if (chars > limit) this.#warnings.push(`第 ${this.#id(q)} 题题干 ${chars} 个字，超过 ${limit}：能用图说的不用字。`);
    }
  }

  /** 配方：每个错因各类题的数量对照 recipes.json，不够或太多就提醒（宁少勿滥，不挡构建）。 */
  #checkRecipes() {
    for (const [id, cause] of this.#causes) {
      const recipe = cause.mode === "复查" ? { 复查: RECIPES.review.已掌握 }
        : ["换路", "当面讲"].includes(cause.mode) ? { ...RECIPES["换路"], 前置: [0, 2] }
        : cause.pending || cause.mode === "判别" ? { 判别: RECIPES.pending.判别 }
        : RECIPES.kinds[cause.kind];
      const counts = {};
      for (const q of this.#questions()) {
        const named = typeof q.wrong === "object" && q.wrong != null && id in q.wrong;   // 判别题算在每个被它分辨的候选名下
        if ([q.cause].flat().includes(id) || named) counts[q.role] = (counts[q.role] ?? 0) + 1;
      }
      for (const [role, [low, high]] of Object.entries(recipe)) {
        const n = counts[role] ?? 0;
        if (n < low) this.#warnings.push(`错因 ${id}（${cause.kind}·${cause.mode}）：${role}题 ${n} 道，配方至少 ${low} 道。`);
        if (n > high) this.#warnings.push(`错因 ${id}：${role}题 ${n} 道，配方最多 ${high} 道。`);
      }
      if (!Object.keys(counts).length) this.#warnings.push(`错因 ${id} 声明了，卷子里却一道题都没有。`);
    }
    // 扎堆：同一错因同一用途连着 4 道，第三道起就是照着模仿；复查题挨在一起，等于提醒他「这几道是一类」
    const qs = this.#questions();
    for (let i = 0, run = 1; i < qs.length; i++) {
      const same = i > 0 && [qs[i].cause].flat()[0] === [qs[i - 1].cause].flat()[0] && qs[i].role === qs[i - 1].role;
      run = same ? run + 1 : 1;
      if (run === 4) this.#warnings.push(`第 ${this.#id(qs[i - 3])}–${this.#id(qs[i])} 题：同一错因的${qs[i].role}题连着 4 道，打散。`);
      if (same && qs[i].role === "复查") this.#warnings.push(`第 ${this.#id(qs[i - 1])}、${this.#id(qs[i])} 题：同一错因的复查题挨着，打散到别的题中间。`);
    }
  }

  /** 泄题：学生卷的文字里出现某道题的答案（长答案逐字出现）就失败。选择题、圈一圈（choice）除外。 */
  #checkLeaks(pages) {
    const text = norm(pages.map(({ blocks }) => blocks.map((render) => plainText(render())).join(" ")).join(" "));
    for (const q of this.#questions()) {
      if (q.choice) continue;
      for (const answer of [q.key, plainText(q.ans)].filter((a) => a != null)) {
        const k = norm(answer);
        if (k.length >= 5 && text.includes(k)) {
          throw new Error(`第 ${this.#id(q)} 题的答案「${answer}」印在了学生卷上。真是选择题就写 choice: true。`);
        }
      }
    }
  }

  #landing(id, node) {
    if (node.outside) return node.outside;
    const hits = this.#sections.flatMap((section, i) => (section.nodes.includes(id) ? [numeral(i)] : []));
    const where = hits.length === this.#sections.length ? "全卷" : `第${hits.join("、")}大题`;
    return node.where ? `${where}：${node.where}` : where;
  }

  #head() {
    const { eyebrow, title, subtitle, route, scoreTable, full } = this.#meta;
    const columns = [...this.#sections.map((_, i) => numeral(i)), "总分"];
    const info = scoreTable
      ? `<span>班级 __________　姓名 __________　座号 ______</span>` +
        `<table class="score"><tr>${columns.map((c) => `<th>${c}</th>`).join("")}</tr>` +
        `<tr>${columns.map(() => "<td></td>").join("")}</tr></table>`
      : `<span>姓名 ____________</span><span>日期 __________</span><span>用时 ______ 分钟</span>` +
        (full != null ? `<span><b>满分 ${full}</b></span>` : "");
    return `<div class="eyebrow">${eyebrow}</div><h1 class="title">${title}</h1>` +
      (subtitle ? `<div class="subtitle">${subtitle}</div>` : "") +
      `<div class="route">${route}</div><div class="inforow">${info}</div><div class="rule2"></div>`;
  }

  #document(pages) {
    const body = pages.map(({ kind, blocks }, i) => {
      const count = `第 ${i + 1} 页（共 ${pages.length} 页）`;
      const student = kind === "student";
      return `<div class="page ${kind}">` +
        (student ? `<div class="bind"><span>装订线</span></div>` : "") +
        (student && i === 0 ? this.#head() : "") +
        blocks.map((render) => render()).join("") +
        `<div class="footer">${student ? `${this.#meta.running} · ${count}` : `${this.#meta.running} · 答案 · ${count}`}</div></div>`;
    }).join("");
    const css = pathToFileURL(join(KATEX_DIR, "katex.min.css")).href;
    return `<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">` +
      `<link rel="stylesheet" href="${css}"><style>${CSS}</style></head><body>${body}</body></html>`;
  }

  #push(html) { this.#sink.push(() => html); return this; }
}

function paginate(blocks, kind) {
  const pages = [[]];
  for (const block of blocks) {
    if (block === BREAK) pages.push([]); else pages.at(-1).push(block);
  }
  return pages.filter((page) => page.length).map((blocks) => ({ kind, blocks }));
}

/** meta.child 给了，构建完直接登记进错题本（learner.py add），省掉一步。登记不上只提醒，不挡出卷。 */
function register(child, paperJson) {
  const learner = fileURLToPath(new URL("./learner.py", import.meta.url));
  const run = spawnSync(process.env.PYTHON ?? "python3", [learner, "add", child, paperJson], { encoding: "utf-8" });
  if (run.status === 0) return `已登记进 ${child} 的错题本`;
  const why = (run.stdout + run.stderr).trim().split("\n").at(-1);
  return `没登记上（${why}）：手动跑 learner.py add ${child} ${paperJson}`;
}

// ═════════════════════════ 五、打印 ═════════════════════════

const CHROME_CANDIDATES = [
  process.env.CHROME,
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  "/Applications/Chromium.app/Contents/MacOS/Chromium",
  "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
  "/usr/bin/chromium", "/usr/bin/chromium-browser", "/usr/bin/google-chrome",
  "/opt/pw-browsers/chromium/chrome-linux/chrome",
];

/** PDF 的页数。一页排不下的内容会被浏览器挤到下一页，页数对不上就是有页面溢出。 */
const pageCount = (pdfPath) => (readFileSync(pdfPath, "latin1").match(/\/Type\s*\/Page(?![a-zA-Z])/g) ?? []).length;

function printPdf(htmlPath, pdfPath) {
  const chrome = CHROME_CANDIDATES.find((path) => path && existsSync(path));
  if (!chrome) return null;
  execFileSync(chrome, [
    "--headless", "--no-sandbox", "--disable-gpu", "--no-pdf-header-footer",
    `--print-to-pdf=${pdfPath}`, pathToFileURL(htmlPath).href,
  ], { stdio: "ignore" });
  return pdfPath;
}

// ═════════════════════════ 六、版式 ═════════════════════════
// 正式试卷：眉题、居中标题、信息栏、双线、装订线、页脚页码。宋体正文、黑体题头，不用细字重。

const SERIF = `"Noto Serif SC", "Noto Serif CJK SC", "Songti SC", "SimSun", serif`;
const SANS = `"Noto Sans SC", "Noto Sans CJK SC", "PingFang SC", "Heiti SC", "SimHei", sans-serif`;
const INK = "#1a1a1a";
const GREY = "#6b6b6b";

const CSS = `
@page { size: A4; margin: 0; }
* { margin: 0; padding: 0; box-sizing: border-box; }
body { font-family: ${SERIF}; color: ${INK}; font-size: 11pt; }
.page { width: 210mm; min-height: 296mm; padding: 13mm 15mm 13mm 19mm; position: relative; page-break-after: always; }
.page.parent { font-size: 10.5pt; padding-left: 15mm; }
.bind { position: absolute; left: 9mm; top: 8mm; bottom: 8mm; border-left: 1px dashed #9a9a9a; }
.bind span { position: absolute; top: 46%; left: -6.5mm; writing-mode: vertical-rl; color: #9a9a9a; font-family: ${SANS}; font-size: 8pt; letter-spacing: 2px; }
.eyebrow { text-align: center; font-family: ${SANS}; font-size: 9.5pt; color: ${GREY}; }
h1.title { text-align: center; font-size: 19pt; font-weight: 900; margin: 3mm 0 1.5mm; }
.subtitle { text-align: center; font-size: 10.5pt; color: ${GREY}; margin-bottom: 1.5mm; }
.route { text-align: center; font-family: ${SANS}; font-size: 9pt; color: ${GREY}; margin-bottom: 3.5mm; }
.inforow { display: flex; justify-content: space-between; align-items: flex-end; font-family: ${SANS}; font-size: 10pt; }
table.score { border-collapse: collapse; font-size: 9pt; }
table.score th, table.score td { border: 0.8px solid ${INK}; width: 9.5mm; height: 5.6mm; text-align: center; font-weight: 700; }
.rule2 { border-top: 2.2px solid ${INK}; border-bottom: 0.6px solid ${INK}; height: 2.6px; margin: 1.8mm 0 5mm; }
.sec { display: flex; justify-content: space-between; align-items: baseline; font-family: ${SANS}; font-weight: 700; font-size: 12.5pt; margin: 5mm 0 2.5mm; }
.sec .pts { font-weight: 400; font-size: 9.5pt; color: ${GREY}; }
.intro { font-size: 10pt; color: ${GREY}; margin: -1mm 0 2mm; }
.item { line-height: 2.05; margin-bottom: 2.2mm; }
.item .katex { font-size: 1.06em; }
.indent { margin-left: 7mm; }
.blank { display: inline-block; border-bottom: 1.4px solid ${INK}; height: 1em; }
.abox { display: inline-block; height: 8.5mm; border: 1.2px solid ${INK}; border-radius: 1mm; vertical-align: middle; margin: 0 1.2mm; }
.circle { display: inline-block; width: 7mm; height: 7mm; border: 1.2px solid ${INK}; border-radius: 50%; vertical-align: middle; margin: 0 1.6mm; }
.note { font-family: ${SANS}; font-size: 9pt; color: ${GREY}; }
.big { font-size: 11.5pt; }
.cands { font-size: 12.5pt; letter-spacing: 6px; }
.strip { display: inline-flex; align-items: center; gap: 4mm; margin: 0.4mm 0; }
.fig { display: block; }
.fig text { font-family: ${SERIF}; font-size: 10.5pt; fill: ${INK}; }
.fig .fig-b { font-weight: 700; }
.fig .fig-s { font-family: ${SANS}; font-size: 8.5pt; }
.fig .fig-grey { fill: ${GREY}; }
.fig .fig-star { font-family: ${SANS}; font-size: 12pt; }
.pic { display: block; border: 0.6px solid #bbb; }
.panel { background: #f3f3f3; border-radius: 1.4mm; padding: 2mm 3.5mm; line-height: 1.9; margin: 1mm 0; }
table.grid { border-collapse: collapse; }
table.grid th, table.grid td { border: 0.8px solid ${INK}; min-width: 15mm; height: 8mm; text-align: center; padding: 0 3mm; line-height: 1.4; }
table.grid th { font-weight: 700; }
.footer { position: absolute; bottom: 8mm; left: 0; right: 0; text-align: center; font-family: ${SANS}; font-size: 8.5pt; color: ${GREY}; }
.ph { font-family: ${SANS}; font-weight: 700; font-size: 12.5pt; margin: 3.8mm 0 2mm; }
.parent p { line-height: 1.72; margin-bottom: 1mm; }
.parent p.small { font-size: 9pt; color: ${GREY}; }
table.cov { border-collapse: collapse; width: 100%; margin: 2mm 0 3mm; font-size: 9.8pt; }
table.cov td, table.cov th { border: 0.7px solid #888; padding: 1.1mm 2.2mm; line-height: 1.5; text-align: left; }
table.cov th { font-family: ${SANS}; background: #f2efe8; }
.brief { border: 1.6px solid ${INK}; border-radius: 2mm; padding: 2.5mm 4mm; margin: 0 0 4mm; }
.brief .bh { font-family: ${SANS}; font-weight: 700; font-size: 11.5pt; margin-bottom: 1mm; }
.brief ul { margin: 1mm 0 1mm 5mm; line-height: 1.75; }
table.cov tr.grp td { font-family: ${SANS}; font-weight: 700; background: #faf8f3; }
`;
