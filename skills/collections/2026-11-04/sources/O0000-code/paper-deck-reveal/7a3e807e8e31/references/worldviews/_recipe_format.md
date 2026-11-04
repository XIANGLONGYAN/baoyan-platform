# _recipe_format — 世界观 recipe 的统一格式（每个 `worldviews/<world>.md` 都按此写）

> 一个世界观 = **一份「机器契约（YAML token）+ 人类教义（散文 doctrine）」**，叠加**科学不变量引用**与**两速接口**。
> 顶部必声明：**「本 recipe 继承 `science_invariants.md` 全部冻结条款，仅覆盖 L1-craft；复用档判定见 `reuse_spectrum.md`。」**
> 每一格标 `[craft]`（随世界变）/ `[science→指针]`（冻结、指向 science_invariants）。

## A 层 · YAML 机器契约
- **`vibe`（压缩种子·最载荷）[craft]**：一段散文 + **一个具体现实物件**（"被研究者批注归档的现代研究手册"/"现代量化研究公报"/"现代文学杂志专题"）+ 点名字体角色 + 调色哲学 + mood。**拿不准任何决策回这段问"那个物件会怎么做"。必须现代、非复古、非黑底。**
- `colors` [craft]：诗意/材料命名的**闭合小调色板**（含派生色）。守去饱和高级感方法论（要点见 `science_invariants.md` 色彩底线） + **accent 取暖/中性、远离论文真图金/蓝/绿**（science A2）。
- `color-aliases` [craft]：角色→值语义层（一致性强制器；别名指向极少 hex，物理上用不出第 N+1 色）。
- `typography` [craft 值 / science 存在]：按角色命名的字阶（display/title/…/body/eyebrow/footer），**必含科学内容 token**（`stat-figure`/`stat-symbol-italic`/`table-cell-num`/`fig-caption`/`source-line`——存在冻结、字体字号随世界）。1280×720 尺度；守投影下限。
- `fonts` [craft]：display+text+utilitarian(常 mono) 三角色；distinctive、**非 Inter/Arial**；**全部本地 woff2 入 `assets/worldviews/fonts/`（零 CDN，science E15）**。
- `spacing` / `canvas`(1280×720 [science]) / `components`（带"何时用"+ **复用档标 A/B/C** 的组件词汇表）。

## B 层 · 散文教义（固定章节）
1. **继承声明**（见上·指向 science_invariants）。
2. **Overview**：vibe 深化 + **density 教义**（sparse/medium/high）+ **"什么算 broken"诊断**（本世界的失败形态）+ Key Characteristics。
3. **Colors / Typography 注解 + Defaults**（"拿不准用哪个"）+ **Signature Treatments（硬规则）**。
4. **Layout + 固定 Chrome 框**（eyebrow/页码/footer 固定坐标 + 字体角色——deck 内复用、随世界换）。
5. **唯一深度法 + 形状法**（半透明 only / flat+hairline / … 二选一，全世界服从一套物理）。
6. **Decorative Element Types**（**signature device 在此命名**——[craft]：deck 内复用 / 世界观间替换 / **嗓音页〔封面·分割页·收尾〕发力最重**）。
7. **两速接口**：本世界下，A 类组件如何换皮（指向 `assets/worldviews/<world>/components.html`）、B 类旋钮在本皮肤下怎么变、C 类如何按本世界语法生成（"any new X uses Y" 迭代律）。
8. **Do's / Don'ts** + **CJK 章**（中英配对/盘古之白/全角标点/行高/CJK 字距归零）。
9. **Iteration Guide**（生成式扩展律 "any new X uses Y"——治过度套用核心：没见过的新页也属于这个世界）。
10. **Known Gaps**。

## 8 条统一机制自检（每个 recipe 必须条条答得上 = 这个世界立得住）
①单一压缩种子 ②闭合+角色锁死字体 ③闭合+配给制调色板 ④一个签名装置 ⑤固定 chrome 框 ⑥统一深度法+形状法 ⑦密度教义+broken 诊断 ⑧生成式扩展律。

## 反过拟合
recipe 须证明在 **案例 A（multi-study）＋案例 B（single）** 两篇上都能生成（Iteration Guide / "如何适配不同论文结构"一节），不为某篇过拟合。
