---
name: gufappt-generate
description: Generate and export traditional Chinese PowerPoint-style decks with the local 古法 PPT Skill package. Use when the user asks to create 学术汇报, 政务红色汇报, 学校作业, 工作汇报, old-school/non-AI-looking PPTs, or wants Agent/CodeDesk/Codex/Claude Code/Cursor to generate PPTX directly.
---

# 古法 PPT 生成

Use this skill to generate traditional report-style PPTX files through the local package. The normal flow is: first confirm whether the user has source materials or only a topic, create/confirm an outline, collect or generate visual assets, compose a deck spec, then export a PPTX directly. Keep the flow inside the Skill and local scripts. Do not ask the user for an API key.

Whenever project behavior changes in a way that affects deck generation, layout choice, image sourcing, template use, charts, or export, update this Skill in the same change. The Skill is the contract future Agents will follow.

## Opening Interaction

When this skill is first invoked in a user-facing conversation, begin with a concise welcome:

> 欢迎使用古法 PPT。我会先帮你确认资料和大纲，再直接导出 PPTX。

Then immediately ask which starting mode applies:

1. 已经准备好资料：请提供文件、文件夹、文字、网址或图片。
2. 还没有资料：请给我主题、听众、页数和风格，我先拟一版大纲。

Do not skip this welcome-and-mode step unless the user has already explicitly supplied materials or an approved outline in the same request.

## Workflow

1. Find the project root containing `package.json` with name `gufappt`.
2. Before making any deck, use the opening interaction above and ask the user which starting mode applies:
   - **Mode A: user has prepared materials.** Ask them to provide files, folders, pasted text, URLs, or images. Collect/analyze those materials first.
   - **Mode B: user has no materials yet.** Ask them for a topic, audience, approximate slide count, and desired style. Then create an outline yourself.
3. Do not produce PPTX immediately after receiving only a topic. First present the proposed outline and wait for explicit user confirmation or revision. Start asset collection and PPTX generation only after the outline is confirmed.
4. Decompose the user's intent before writing slides:
   - audience: teacher/classmates, academic committee, public-sector org, customer, internal leadership, general public
   - purpose: introduce, persuade, report progress, defend research, teach, summarize, compare, train, quote/recite
   - expected tone: traditional academic, civic red, courseware, business report, technology proposal, culture/literature
   - proof objects: tables, charts, timelines, comparison matrices, image evidence, quote pages, case pages
   - constraints: slide count, required source files, output language, whether online image search is allowed
5. Do **not** start by hard-applying a template. First build a visual-material plan:
   - Generate 2-4 topic-specific background images or visual-route images with imagegen. These are used as the basis for cover, section, closing, and selected content-page backgrounds.
   - Search the web for content images that enrich the body: historical photos, public-domain paintings, official diagrams, product screenshots, document evidence, location images, or source material. These are for explanation/evidence inside the slide, not for decorative background.
   - Decide which visual route the generated backgrounds imply: academic ink, civic red, classroom fresh, classic business, technology screen, festival/courseware, etc.
   - Only after that, choose or adapt the closest template family. The template is a layout starting point, not a hard skin.
6. Before writing the deck spec, read and apply `docs/layout-playbook.md`. Internally choose a layout rhythm from the Skill's page archetypes:
   - `cover_full_bleed_or_hero` for strong cover pages;
   - `toc_index_cards` for directory pages;
   - `section_band_title` or `section_title` for chapter breaks;
   - `large_photo_story`, `photo_text_split`, or `image_collage` for image-led content;
   - `module_card_grid`, `dense_report_matrix`, `chart_dashboard`, or `table_report` for report/evidence pages;
   - `left_rail_section_or_content` for academic or formal navigation;
   - quote/callout pages only when the content really has a sentence worth highlighting.
   Do not expose this design planning as visible slide text.
7. Choose a template from the full template library in `src/lib/templates/index.ts`; do not rely only on the examples below. When in doubt, inspect `listTemplates()` or read the template registry. The current library includes 29 templates:
   - Academic: `academic-defense`, `academic-green-thesis`, `academic-red-geometry`, `academic-ink-thesis`, `academic-paper-minimal`, `academic-translucent-minimal`, `culture-ink-literature`
   - Civic: `civic-red-report`, `civic-clean-report`, `civic-gold-policy`, `civic-youth-red`
   - School: `school-homework`, `school-blue-course`, `school-blackboard`, `school-fresh-teaching`, `school-medical-health`, `school-acrylic-campus`, `handdrawn-classroom`
   - Work/business: `proposal-classic`, `work-report`, `work-gray-briefing`, `work-annual-summary`, `work-tech-product`, `work-corporate-profile`, `work-mountain-summary`, `work-agri-green`, `business-black-gold`, `project-application-report`, `work-resume-panel`
8. If the user provides files or a folder path, collect readable materials with `npm run materials:collect -- --input <path> --output <materials.json> --context <context.txt>`.
9. Analyze the collected context yourself as the Agent. Identify audience, purpose, structure, key claims, tables, metrics, background-image needs, body-image needs, chart needs, and missing sections.
10. Create a detailed deck spec JSON from the confirmed outline and analysis. Every non-trivial content deck should include:
   - topic-specific background images on cover/section/closing and selected content pages when it improves the page design;
   - body images from web/user/generation on evidence or explanation pages;
   - enough explanatory text for a real report, not only coarse keywords;
   - layout rhythm selected from the content's needs, not from a desire to showcase every available layout.
   If the cover slide has no `image`, the composer automatically uses the selected template's default cover background. Provide a cover `image` only when you intentionally want to override the template background with a topic-specific or user-provided image.
11. Run `npm run deck:compose -- --spec <spec.json> --pptx <output.pptx>`. Add `--json <deck.json>` only for debugging or tests, not as a user-facing deliverable.
12. Audit the exported file before reporting completion. For any image-led topic, run the full audit command from **QA Gates**, including media, repeated-layout, adjacent-layout, text-risk, blank-placeholder, and section-page-number checks. If the audit fails, revise the spec and regenerate.
13. Report only the PPTX path and any important source/asset notes.

## Agent Image Capability

- If running in Codex or another Agent environment that supports image generation, use that capability for topic-specific backgrounds or original illustrative assets.
- If running in Cursor, Claude Code, Hermes, CodeDesk, or another Agent without image generation, do not block and do not ask for API keys. Search the web for public-domain, Creative Commons, official, or user-provided images and build the PPTX from those assets.
- If neither image generation nor network image access is available, make a clean text/table/chart deck and clearly state that image assets were unavailable.

## File/Folder Flow

When the user says "用这个文件夹生成 PPT", "分析这些资料", "导入文件", "根据这个目录做汇报", or gives a local path:

```bash
npm run materials:collect -- --input /path/to/materials --output /tmp/gufappt-materials.json --context /tmp/gufappt-context.txt
```

Read `/tmp/gufappt-context.txt`, then write a deck spec. Keep the old-style PPT structure, not a marketing deck.

## Deck Spec

Write a JSON file shaped like this:

```json
{
  "templateId": "academic-defense",
  "title": "课题进展汇报",
  "subtitle": "研究背景、阶段成果与下一步计划",
  "slides": [
    {
      "layout": "cover",
      "title": "课题进展汇报"
    },
    {
      "layout": "toc",
      "title": "目录",
      "bullets": ["研究背景", "阶段成果", "问题分析", "下一步计划"]
    },
    {
      "layout": "content",
      "title": "研究背景",
      "bullets": ["问题来源于实际教学场景", "现有方法重展示、轻过程", "本课题关注可复用的流程与指标"],
      "image": {
        "src": "assets/content-assets/example/background.jpg",
        "alt": "研究场景配图",
        "caption": "图片来源：公开资料或用户提供",
        "placement": "right"
      }
    },
    {
      "layout": "chart",
      "title": "阶段数据",
      "bullets": ["整体趋势稳定提升", "第三阶段出现明显改善"],
      "chart": {
        "title": "完成度变化",
        "chartType": "line",
        "labels": ["阶段一", "阶段二", "阶段三", "阶段四"],
        "values": [35, 48, 72, 81]
      }
    },
    {
      "layout": "summary",
      "title": "总结与展望",
      "bullets": ["已完成基础框架", "继续完善实验和案例", "形成可复用报告模板"]
    },
    {
      "layout": "thanks",
      "title": "谢谢"
    }
  ]
}
```

## Style Rules

- Prefer pre-AI PPT report structure: cover, toc, section, content, chart/table, summary, thanks.
- Keep content useful for academic, government, school, and work reporting.
- Avoid marketing landing-page language, giant vague slogans, and overly futuristic visual claims.
- Use sober headings, numbered logic, tables, and chart notes.
- Keep headings concise, but body content must be specific enough for a real presentation. Avoid one-word or slogan-only pages unless it is an intentional divider.
- For classroom, academic, report, and culture decks, prefer 4-7 meaningful bullets per content page or a table/timeline/matrix with explanatory entries.
- Do not leave unexplained decorative placeholders. A circle, bar, badge, page number, icon, or frame must either carry meaning, hold content, or be part of a consistent visual system.
- Decorative single-character labels must match the topic. Use `诗/詩` only for poetry or ci-poetry; use `文` for literature, text, articles, or culture; use `史` for history or historical figures; use `卷` for books, classics, or reading. Do not repeat the same decorative character on every page.
- Chapter/section divider pages are title pages, not normal content pages. Do not put prominent page numbers on them unless the chosen template explicitly treats chapter numbers as part labels.
- Never expose generation or design reasoning in visible slide copy. Do not write sentences like "this page is suitable for a table", "avoid using a matrix", or "this layout is chosen because...". Put such reasoning in notes or keep it internal; visible copy must address the presentation audience.

## Text Capacity Rules

These rules are mandatory. They prevent Chinese text from overflowing fixed PPT text boxes and overlapping images, cards, and title areas.

- Treat slide titles as labels, not paragraphs. A normal slide title should be 6-18 Chinese characters. If a title exceeds 24 Chinese characters, rewrite it shorter and move the detail into bullets or notes.
- Never put a full paragraph into a `title`. For food, travel, culture, product, or case pages, use a compact title such as `及第粥` or `传统点心代表`, then put the explanation in bullets.
- Keep one bullet to 16-34 Chinese characters for card, matrix, timeline, process, quote-support, and image-grid pages. If a bullet exceeds 45 Chinese characters, split it into two bullets or use a content/table page.
- For 2x2 card pages, use at most 4 cards. Each card should have a short card heading of 2-8 Chinese characters plus 1 sentence of 24-42 Chinese characters. Do not place 80+ character paragraphs inside each card.
- For image-left/image-right pages, use one short headline plus 3-5 bullets. Total body copy should usually stay under 180 Chinese characters. If the source paragraph is longer, split it into another slide.
- For large-photo or photo-caption pages, do not cover the image with dense text. Use 1 headline and 2-3 short annotations.
- Do not choose `image-left`, `image-right`, `image-grid`, or `photo-caption` unless the slide has a real `image` object. If no image is available, use `content`, `quote`, `comparison`, `matrix`, or another text-native layout instead.
- Never leave a large blank image placeholder. Any rectangle larger than one-third of the slide must contain an image, a headline/quote, a table/chart, or a deliberate full-slide visual background.
- For quote/callout pages, the main quote should be one sentence. If the quote or highlighted sentence wraps beyond 2 lines, reduce it or make it a normal content page.
- For tables, keep cell text short. If a cell needs more than 20 Chinese characters, rewrite as a concise phrase or move the explanation into notes.
- When using generated or downloaded images, reserve a text-safe zone. Do not place text over visually busy food, faces, buildings, screenshots, or high-contrast details unless there is a solid translucent panel behind it.
- If a slide needs more text than these limits allow, add a second slide. A clean extra slide is better than a crowded one.
- Before export, mentally check every slide: title area, body area, image area, and footer/page number must not compete for the same space. If two elements would occupy the same visual zone, choose a different layout or split the content.

## Layout Rules

Do not generate every slide as the same bullet list, but also do not hard-use every layout type. Choose the few layouts that fit the analyzed content:

- First choose a template family, then choose 4-6 compatible page rhythms inside that family. Do not mix every possible layout into one deck.
- Use the layout archetypes deliberately. A poet/city/festival deck should visibly use large-photo story, photo-text split, image collage, quote/callout, and summary rhythms. A report/academic deck should visibly use left rail, dense matrix, chart/table, and evidence rhythms.
- If a deck would otherwise become the same `content` page repeatedly, change the spec before export. Swap some pages to `photo-caption`, `image-left`, `image-right`, `timeline`, `comparison`, `quote`, `chart`, `data-table`, or `summary` according to content.
- Use `toc` only when the deck has a real multi-part structure.
- Use `section` only for chapter breaks; keep it simple, atmospheric, and free of body-page chrome.
- Use `image-left`, `image-right`, or `photo-caption` when an image is evidence or the audience needs to inspect it.
- If an image-led layout has no image source, either find/generate one before composing the deck or change the slide to a text-native layout. Do not let the renderer create an empty picture frame.
- Use `timeline` only for chronological development.
- Use `process` only for actual step-by-step workflow.
- Use `comparison` only for two-sided contrast.
- Use `matrix`/`swot` only for true 2x2 reasoning, not to force variety.
- Use `chart` only when data or a defensible estimate helps the explanation.
- Use `data-table` only when dense schedules, categories, or facts are clearer in rows.

For a deck of 8+ slides, usually repeat 3-5 compatible page rhythms. Consistency beats novelty. If the content only needs 2-3 rhythms, prefer coherence over forced diversity.

## Chart Rules

Charts should match the user's story, not default to bar charts:

- `bar`: category comparison.
- `line`: trend over stages/time.
- `area`: cumulative or volume trend.
- `pie` / `doughnut`: composition with few categories.
- `scatter`: relationship between two ranked/ordered dimensions.
- `radar`: multi-dimensional capability comparison.

Only create charts when there is real or reasonable structured data in the source. Otherwise use tables, matrices, timelines, or callouts.

## Image Rules

- Treat images as part of template design, not just decoration.
- First generate or collect background/style images for the deck. Use these to decide title placement, contrast blocks, section divider style, white-space areas, and whether pages should use left rail, split image/text, framed evidence, or full-bleed background. Template backgrounds under `assets/template-assets` are the default skin; topic-specific backgrounds are optional route images for cover, chapter, closing, or selected content pages when they improve the deck.
- Then search for relevant content images for the topic before composing the final spec.
- Image-led topics include 人物介绍、诗词文学、城市介绍、节日文化、历史、旅游、美食、艺术、产品展示、校园展示、读书报告. These must not be delivered as text-only decks.
- Cover slides inherit the selected template's default background automatically when no cover `image` is provided. Agents do not need to copy template background paths into the spec. Provide a cover `image` only to override the default.
- For an 8+ slide image-led deck, use at least 4 real media files in the PPTX package: normally 1 cover/section/background route image plus at least 3 content images. For 12+ slides, use at least 6 media files when sources are available.
- For literature or poet decks, collect images such as author portrait, historical location, museum/artwork/manuscript, poem scene, route/map, or public-domain painting before writing the final spec.
- Use public-domain, Creative Commons, official, or user-provided sources when browsing. Keep source URLs or file names in `sources`, `caption`, or `notes`.
- Put downloaded or generated images under `assets/content-assets/<deck-slug>/`.
- Each template has a dedicated template background under `assets/template-assets`; do not mismatch template backgrounds across families. If you add a topic-specific background, use it as content/route imagery and adapt the layout around it.
- Each substantial content deck should include images on multiple content slides when the topic benefits from visuals.
- Use `image.placement` to diversify layout: `left`, `right`, `top`, `background`, or `auto`.
- If an image is only decorative/background, use it to redesign the slide composition around its visual weight. If it is content evidence, add a caption and source/provenance.
- Do not place a random generated picture into an unchanged fixed template. If a generated image is used, the slide should be laid out around it.
- Cover pages with generated backgrounds must not clone unrelated template placeholders. Remove template artifacts such as random circles, empty badges, unused photo frames, and unrelated leaves/ribbons unless they are part of the selected visual route.
- If image search/generation is unavailable, say that before generation and ask whether the user accepts a text-only PPTX. Do not silently deliver a no-image deck for an image-led topic.

## QA Gates

Before final response, the exported PPTX must pass these checks:

- **Media gate:** image-led decks must contain enough files under `ppt/media/`. A 10-slide poet/culture deck with 0 images is a failed output, even if the text is correct.
- **Layout variety gate:** do not reuse the same numbered-card/bullet skeleton for most content slides. For 8+ slides, use at least 4 compatible rhythms such as cover, directory, timeline, image-left/right, quote page, poem close-read, comparison, map/location, summary.
- **Archetype gate:** for 8+ slide decks, the internal plan must cover at least 4 of the layout archetypes in `docs/layout-playbook.md`. If thumbnails would read as one skeleton with changed text, regenerate.
- **Adjacency gate:** no more than 2 adjacent content slides should share the same visual skeleton unless they are an intentional sequence.
- **Evidence gate:** when using web images, keep file/source notes in `caption`, `notes`, or `sources`.
- **Audit command:** run `npm run deck:audit -- --pptx <output.pptx> --min-media 4 --max-repeated-layout 3 --max-adjacent-layout 2 --min-image-page-ratio 0.25 --max-slide-text-chars 520 --max-text-run-chars 70 --max-large-blank-shapes 1 --forbid-section-page-numbers` for an 8-11 slide image-led deck. Raise `--min-media` to 6 for 12+ slides.
- **Regeneration rule:** if the audit reports too few media files or repeated layouts, fix the deck spec and regenerate before telling the user it is done.

## Commands

Generate PPTX:

```bash
npm run deck:compose -- --spec /tmp/gufappt-spec.json --pptx /tmp/gufappt-output.pptx
```

Generate PPTX and optional debug DeckSchema JSON:

```bash
npm run deck:compose -- --spec /tmp/gufappt-spec.json --pptx /tmp/gufappt-output.pptx --json /tmp/gufappt-deck.json
```

Collect local materials:

```bash
npm run materials:collect -- --input /path/to/folder --output /tmp/gufappt-materials.json --context /tmp/gufappt-context.txt
```

Audit generated PPTX:

```bash
npm run deck:audit -- --pptx /tmp/gufappt-output.pptx --min-media 4 --max-repeated-layout 3 --max-adjacent-layout 2 --min-image-page-ratio 0.25 --max-slide-text-chars 520 --max-text-run-chars 70 --max-large-blank-shapes 1 --forbid-section-page-numbers
```
