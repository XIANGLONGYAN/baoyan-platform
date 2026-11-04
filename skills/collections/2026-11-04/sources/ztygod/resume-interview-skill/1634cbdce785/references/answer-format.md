# Question and answer format

Use this format for every question when the user requests both questions and answers. Preserve
the section order. Match the user's language.

## Required rendering order

```text
问题描述：[short title]
优先级：[高/中/低]｜考察：[two or three dimensions]

问题
[one focused interview question]

简历依据
[minimum resume or repository evidence]

面试官关注
● [point]
● [point]
● [point]

回答结构
1. [step]
2. [step]
3. [step]

可能追问
● [follow-up]
● [follow-up]
● [follow-up]

一、先一句话总结
[one sentence]

二、核心要点
[two to four numbered points]

三、[question-specific implementation or process title]
[three to five concise steps]

四、面试完整答案
[one spoken answer]

[optional evidence caveat or rehearsal disclosure]
```

Use these exact four numbered answer sections:

- Section one gives a one-sentence summary.
- Section two gives the core points, including important boundaries or trade-offs.
- Section three explains how the mechanism works or how the candidate implemented it.
- Section four is titled `面试完整答案` and gives the complete spoken response.

Put important boundaries, failure handling, trade-offs, common confusions, and forward-looking
improvements into section two or weave them briefly into section four. Do not create extra
numbered answer sections.

## Concision rules

Target roughly 900–1,500 Chinese characters or 550–900 English words per question unless the
user asks for more depth.

- Keep the question-introduction area to about 20 lines.
- Limit `面试官关注` to 3–5 bullets, `回答结构` to 3–6 steps, and `可能追问` to 3–5 bullets.
- Keep section one to one sentence.
- Keep section two to 2–4 points. Use one or two sentences per point.
- Keep section three to 3–5 concise implementation or execution steps.
- Keep section four speakable in about 60–90 seconds. It is the only section that may restate the
  full argument.
- Do not include type definitions, pseudocode, or long execution traces unless the question
  specifically tests code-level design.
- Mention a fact in detail once. Elsewhere, refer to it briefly instead of explaining it again.
- Prefer the project's actual mechanism over generic Agent, system-design, or framework theory.

## Evidence disclosure

Do not interrupt the spoken answer with evidence labels. Put missing facts and permitted rehearsal
details in a short note after section four:

```text
证据说明
● 待确认：[missing fact]
● 演练补充：[permitted rehearsal detail]
```

Omit the note when there are no missing or rehearsal details.
