// 循环演示 · 第二步：给两个错因出一张举一反三卷（孩子是虚构的「示例」）。
// 读法：先看数学（答案和每种错答都是参数的函数），再看错因声明，然后顺着卷面往下读。
// 运行：node build_worksheet.mjs   →  p1-学生卷.pdf、p1-答案.pdf、p1.paper.json
//       python3 ../../scripts/learner.py round 示例 p1.paper.json   （真实使用时 meta 里写 child，构建完自动登记）

import { fileURLToPath } from "node:url";
import { Paper, answerBox, bar, circle, frac } from "../../scripts/paperkit.mjs";

// ───────── 数学：对的做法，和两个错因各自的做法 ─────────

const value = ([n, d]) => n / d;
const show = ([n, d]) => `${n}/${d}`;
const cmp = (x, y) => (x > y ? ">" : x < y ? "<" : "=");
const compare = (a, b) => cmp(value(a), value(b));                  // 对的
const byDenominator = (a, b) => cmp(a[1], b[1]);                    // c1：把分母当整数比
const ascending = (list) => [...list].sort((a, b) => value(a) - value(b)).map(show).join("<");   // 对的
const smallestThenCopy = (list) => {                                // c2：挑出最小的，其余照题面抄
  const min = list.reduce((m, x) => (value(x) < value(m) ? x : m));
  return [min, ...list.filter((x) => x !== min)].map(show).join("<");
};
const fracs = (list) => list.map(([n, d]) => frac(n, d)).join("、");

// ───────── 参数 ─────────

const bridge = { cells: [3, 5], unit: [[1, 4], [1, 8]] };
const variants = [[[1, 4], [1, 6]], [[1, 9], [1, 2]], [[1, 7], [1, 5]]];
const contrast = [[2, 7], [5, 7]];
const rope = [4, 7];
const scaffold = [[1, 3], [1, 9], [1, 6]];
const orders = [[[3, 7], [1, 7], [2, 7]], [[1, 2], [1, 8], [1, 4]]];
const original = { pair: [[1, 3], [1, 5]], list: [[3, 4], [1, 5], [1, 4]] };   // 作业上的原题

// ───────── 卷子 ─────────

const P = new Paper({
  id: "p1", grade: "三上", date: "2026-11-13", numbering: "paper",
  eyebrow: "小学数学 · 错题本 · 举一反三",
  title: "分数比大小",
  route: "看图比一比 → 比一比 → 换个样子 → 排一排 → 原题再做",
  running: "举一反三 p1",
}).graph([
  { id: "cnm_p079", name: "认识几分之一", role: "先修", where: "条形模型：一份有多大" },
  { id: "cnm_p227", name: "简单的分数大小比较", role: "本卷节点", where: "全卷" },
]).causes([
  { id: "c1", kind: "概念", claim: "分子都是 1 时，把分母当整数比：分母大的分数大" },
  { id: "c2", kind: "方法", claim: "两两比较都对，排成一串时只挑出最小的，其余照题面抄" },
]);

P.section("看图比一比", { nodes: ["cnm_p079", "cnm_p227"], intro: "两条一样长。" })
  .q({ cause: "c1", role: "搭桥", key: "甲", wrong: "乙", choice: true },
    `涂色的部分，哪条长？圈出来：甲 / 乙`,
    bar([{ name: "甲", cells: bridge.cells[0], shade: 1 }, { name: "乙", cells: bridge.cells[1], shade: 1 }], { total: "1" }))
  .q({ cause: "c1", role: "搭桥", key: show(bridge.unit[0]), wrong: show(bridge.unit[1]) },
    `在甲条上涂出 ${frac(...bridge.unit[0])}，乙条上涂出 ${frac(...bridge.unit[1])}。哪个大？${answerBox()}`,
    bar([{ name: "甲", cells: bridge.unit[0][1] }, { name: "乙", cells: bridge.unit[1][1] }]));

P.section("比一比", { nodes: ["cnm_p227"], intro: "在 ○ 里填 ＞、＜ 或 ＝。" });
for (const [a, b] of variants) {
  P.q({ cause: "c1", role: "变式", key: compare(a, b), wrong: byDenominator(a, b) },
    `${frac(...a)} ${circle()} ${frac(...b)}`);
}
P.q({ cause: "c1", role: "对照", key: compare(...contrast), wrong: cmp(contrast[1][0], contrast[0][0]) },
  `${frac(...contrast[0])} ${circle()} ${frac(...contrast[1])}`);

P.section("换个样子", { nodes: ["cnm_p227"] })
  .q({ cause: "c1", role: "换外壳", key: `剪成${rope[0]}段的`, wrong: `剪成${rope[1]}段的`, choice: true },
    `两根一样长的绳子，一根平均剪成 ${rope[0]} 段，一根平均剪成 ${rope[1]} 段。哪根上的一段长？`,
    `（剪成 ${rope[0]} 段的 / 剪成 ${rope[1]} 段的），圈一个。`);

P.newPage().section("排一排", { nodes: ["cnm_p227"], intro: "从小到大排，排好后从左往右，相邻两个读一遍。" })
  .q({ cause: "c2", role: "搭桥", key: ascending(scaffold), wrong: smallestThenCopy(scaffold) },
    `${fracs(scaffold)}`,
    `先比 ${frac(...scaffold[0])} 和 ${frac(...scaffold[1])}：${answerBox("6em")}　再比 ${frac(...scaffold[0])} 和 ${frac(...scaffold[2])}：${answerBox("6em")}`,
    `接成一串：${answerBox("12em")}`);
for (const list of orders) {
  P.q({ cause: "c2", role: "变式", key: ascending(list), wrong: smallestThenCopy(list) },
    `${fracs(list)}　${answerBox("12em")}`);
}

P.section("原题再做", { nodes: ["cnm_p227"] })
  .q({ cause: "c1", role: "原题", key: compare(...original.pair), wrong: byDenominator(...original.pair) },
    `${frac(...original.pair[0])} ${circle()} ${frac(...original.pair[1])}`)
  .q({ cause: "c2", role: "原题", key: ascending(original.list), wrong: smallestThenCopy(original.list) },
    `把 ${fracs(original.list)} 从小到大排：${answerBox("12em")}`);

P.parent("答案与对照", "对着改。写成「如果写成」那一栏的样子，说明还是原来那个想法；表里没有的写法照抄下来，拍照时一起拍。")
  .heading("答案").answers()
  .heading("对照表").judge()
  .newPage().heading("图谱").coverage();

P.build(fileURLToPath(new URL("./p1", import.meta.url)));
