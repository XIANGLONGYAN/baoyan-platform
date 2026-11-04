# AI搭子灵魂探测器（ai-buddy-soul-finder）

> 一份给职场成年人的「AI 搭子相亲指南」——先自我介绍，再 16 题八维测验 + 身份确认，按匹配度给你 **Top3 候选**；多面手可一键**合并微调**成「会切模式的复合搭子」，最后把设定词直接喂给你的 agent 软件。

作者：开源贡献者 ｜ 版本：v1.4.0 ｜ 协议：MIT ｜ 发布日期：2026-08-26

---

## English

**AI Buddy Soul Finder** — a "matchmaking guide" for working adults to find their ideal AI companion: a short self-introduction, then a 16-question, 8-dimension quiz plus identity check, and you get **Top-3 candidates** ranked by match score. Multi-faceted needs can be **merged and fine-tuned** into a "mode-switching composite buddy", and the final persona settings can be pasted straight into `SOUL.md` and `user_profile.md`.

- **Audience (hard gate):** working adults only — employed, job-seeking, freelancers, entrepreneurs. Retirees, students, and minors are declined politely and asked to design their own quiz.
- **Not a therapist:** no psychological diagnosis; you always decide what kind of buddy you want.
- **Output:** soul profile + buddy-needs vector, Top-3 recommendations with gap-filling analysis, optional merged persona, and ready-to-paste setting words + a self-contained HTML report.

---

## 服务对象（硬性门槛）

**仅面向职场成年人**——在职、求职、自由职业、创业等劳动年龄人群。
- **退休、在校学生、未成年人**：不进入答题流程，直接说明「本工具只服务职场成年人，建议根据你的实际身份自行设计题目」并停止。
- 不替任何人做心理诊断；不教育、不压制、不替用户决策——你是服务的，要什么搭子、要不要合并由你定。

## 它能帮你做什么

1. **开场**：直截了当说明用途，约 6 分钟，最后给你能直接抄进 SOUL.md 的设定词。
2. **确认你是谁**：前 8 题定位灵魂画像（八维）；顺带身份三问（打交道对象 / 体制内·外 / 11 类职业）。
3. **确认你要什么搭子**：后 8 题定位搭子需求（八维），含反向题（你最不能忍的 = 最在意的）。
4. **按匹配度推荐 3 个**：对 16 人格算匹配分，Top3 + 补缺分析 + 身份加成标注。
5. **职业针对性**：销售/领导/科学家/商人/教师/工人/律师/医生/文员…11 类，覆盖体制内/外、对人/对设备（两轴交叉 6 组合）。
6. **合并微调**：多角色/复杂场景，把 2–3 人格合成「主模式+副模式+场景切换信号表」的复合搭子，再按你实际场景捏成「你的」搭子。
7. **定制设定词**：产出可直接粘贴进 `SOUL.md` 与 `user_profile.md` 的现成文字 + 零外链 HTML 报告（含通用安全/红线模块）。

## 八维模型

| 维度 | 低 → 高 |
|---|---|
| 掌舵 | 随大流 → 自己定方向 |
| 温度 | 冷静疏离 → 温暖关怀 |
| 外放 | 安静内敛 → 话多主动 |
| 玩心 | 严肃正经 → 爱玩爱闹 |
| 锐气 | 委婉圆融 → 直白犀利 |
| 条理 | 凭感觉 → 讲逻辑 |
| 诗心 | 务实理性 → 诗意感性 |
| 冲劲 | 深思熟虑 → 说干就干 |

## 流程

开场 + 服务对象确认 → 身份三问 → 16 题（前 8 测你 / 后 8 测搭子）→ 计分匹配出 Top3 + 补缺 → **确认门**（速览确认再给全文）→ 选方案（单一 / 合并两个 / 合并三个 / 自定义）→ 按实际需求融合微调出终版设定词。

## 文件结构

```
ai-buddy-soul-finder/
├── SKILL.md
├── README.md
├── CHANGELOG.md
├── _meta.json
└── references/
    ├── questions.md        # 16题八维题库 + 计分/匹配/补缺规则
    ├── personas.md         # 16型人格库（八维签名 + 文学化Soul设定 + 适配场景）
    ├── profiles.md          # 身份三问 + 11类职业映射 + 两轴交叉
    ├── merge-template.md     # 多人格合并设定模板
    ├── templates.md          # 三件套输出（单人/合并 + 通用安全模块）
    └── setting-card-template.html # 零外链灵魂卡
```

## 怎么用

1. 说：「帮我找适合我的 AI 搭子」或「定制我的 soul.md」，并顺带说下职业/角色（可多个）。
2. 答 16 题 + 身份三问 → 拿到 Top3 + 灵魂画像 + 补缺。
3. 单角色：选 1 个拿设定词；多角色/复杂场景：选「合并」，拿复合搭子 + 场景切换表。
4. 把设定词粘贴进 agent 的 `SOUL.md` 和「用户画像 / USER.md」。

## 隐私与开源声明

本工具为开源版本，**不收集、不存储任何用户敏感信息**；不暴露作者个人身份、经历、地域或私人项目。产出文件中的身份档案一律泛化处理，不还原真实组织。所有文案、模板均不含个人标识。

## 免责声明

本测评是自我探索辅助工具，非心理诊断，不构成专业心理咨询 / 职业 / 法律 / 医疗建议。结果仅反映答题倾向。不收集不存储敏感信息；身份描述涉及具体单位一律脱敏。设定词是起点不是枷锁，可随时手调。

## 许可

MIT License. 欢迎 Fork、改造成你自己的版本、或接入你喜欢的 agent 软件。
