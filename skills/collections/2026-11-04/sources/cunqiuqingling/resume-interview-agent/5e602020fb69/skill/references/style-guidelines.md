# Style Guidelines

Use these guidelines when selecting templates, colors, and output format.

## Templates

Read `template-catalog.md` for the 10 template choices, selection matrix, asset paths, and shared placeholder contract. Recommend templates only after career stage and `content_density` are known.

## Color Themes

25 preset themes. During Stage 11, present by color family and let the user choose. Each theme defines `primary` (headings, borders), `accent` (highlights, sidebar border, decorative elements), and `background` (page exterior).

### 🔵 Blue Family

| Name | Primary | Accent | Background |
| --- | --- | --- | --- |
| Trust Blue | `#1F4E79` | `#4F8CC9` | `#F7FAFC` |
| Ocean | `#0D3B66` | `#3A7CA5` | `#F0F4F8` |
| Navy | `#1B2A4A` | `#5B7FA5` | `#F5F6FA` |
| Sky | `#2563EB` | `#60A5FA` | `#EFF6FF` |
| Steel | `#374F6B` | `#7897B4` | `#F3F6F9` |

### 🟢 Green Family

| Name | Primary | Accent | Background |
| --- | --- | --- | --- |
| Forest Green | `#1F6F5B` | `#8AB17D` | `#FAFBF7` |
| Sage | `#4A7C59` | `#8FBC8F` | `#F7F9F6` |
| Emerald | `#047857` | `#34D399` | `#ECFDF5` |
| Teal | `#0F766E` | `#5EEAD4` | `#F0FDFA` |
| Mint | `#15847A` | `#4FC9B7` | `#F2FAF8` |

### 🟣 Purple Family

| Name | Primary | Accent | Background |
| --- | --- | --- | --- |
| Royal Purple | `#4C1D95` | `#8B5CF6` | `#F5F3FF` |
| Plum | `#6B21A8` | `#C084FC` | `#FAF5FF` |
| Lavender | `#5B21B6` | `#A78BFA` | `#F8F7FF` |

### 🔴 Red Family

| Name | Primary | Accent | Background |
| --- | --- | --- | --- |
| Crimson | `#991B1B` | `#F87171` | `#FEF2F2` |
| Rose | `#BE123C` | `#FDA4AF` | `#FFF1F2` |
| Rust | `#C2410C` | `#FB923C` | `#FFF7ED` |
| Wine | `#7B1D3E` | `#D65A7A` | `#FDF6F8` |

### 🟠 Orange Family

| Name | Primary | Accent | Background |
| --- | --- | --- | --- |
| Amber | `#B45309` | `#FBBF24` | `#FFFBEB` |
| Coral | `#D84315` | `#FF8A65` | `#FFF5F0` |

### ⚫ Dark Family

| Name | Primary | Accent | Background |
| --- | --- | --- | --- |
| Ink Neutral | `#1F2937` | `#6B7280` | `#FFFFFF` |
| Charcoal | `#374151` | `#9CA3AF` | `#F9FAFB` |
| Slate | `#334155` | `#94A3B8` | `#F8FAFC` |

### 🌸 Pink / Light Family

| Name | Primary | Accent | Background |
| --- | --- | --- | --- |
| Pearl | `#3D4B63` | `#CBD5E1` | `#FAFBFC` |
| Cherry | `#9D174D` | `#F472B6` | `#FDF2F8` |

### 🌊 Cyan Family

| Name | Primary | Accent | Background |
| --- | --- | --- | --- |
| Cyan | `#155E75` | `#67E8F9` | `#ECFEFF` |

**Total: 25 themes**

### Custom Colors (Other)

If the user selects "自定义 / Other" during Stage 11, offer two sub-options:

#### Option A: Custom Three Colors

Ask for three hex color values:

1. **Primary** — heading text, section borders, name color.
2. **Accent** — highlights, sidebar left-border, decorative elements, tag backgrounds.
3. **Background** — page exterior color (visible around the main card).

Example: `#1E3A5F #E8B960 #FAF9F6`

#### Option B: Single-Color Smart Palette（单色智能搭配）

User provides ONE hex color. The agent auto-derives 4 harmonious colors using HSL color-space arithmetic:

| Role | Formula | Purpose |
|------|---------|---------|
| **Primary** | user's hex, unchanged | Headings, name, section borders |
| **Heading** | same H, S×1.1 (cap 1.0), L = 22% | Deeper variant for strong contrast borders |
| **Accent** | H+120° (triadic complement), S = 65%, L = 48% | Highlights, sidebar left-border, tags |
| **Panel** | same H, S×0.15, L = 95% | Sidebar and card backgrounds |
| **Background** | same H, S×0.02, L = 98.5% | Page exterior |

**Algorithm (HSL):**

```
1. Convert user's hex to HSL (H, S, L).
2. Primary    = unchanged hex.
3. Heading    = hsl(H, min(1.0, S*1.1), 0.22).
4. Accent     = hsl((H+120) mod 360, 0.65, 0.48).
5. Panel      = hsl(H, S*0.15, 0.95).
6. Background = hsl(H, S*0.02, 0.985).
```

**Examples:**

| User picks → | Primary | Heading | Accent | Panel | Background |
|-------------|---------|---------|--------|-------|-------------|
| `#2563EB` (蓝) | `#2563EB` | `#143D8A` | `#2B8A3F` | `#F0F4FE` | `#F8FAFF` |
| `#DC2626` (红) | `#DC2626` | `#8B1A1A` | `#26768B` | `#FEF2F2` | `#FFF8F8` |
| `#7C3AED` (紫) | `#7C3AED` | `#4C1D8A` | `#A6B814` | `#F7F3FE` | `#FBF9FF` |
| `#059669` (绿) | `#059669` | `#045D42` | `#96055A` | `#F0FAF5` | `#F8FCFA` |

Avoid low contrast, neon-heavy palettes, decorative gradients, and colors that make printed resumes hard to read.

## Output Formats

Preserve JSON, Markdown, and HTML as the editable source package. Read `output-and-export.md` for file naming, layout validation, PDF conversion, and revision behavior.

### PDF Export

Export only after the HTML passes the checks in `output-and-export.md`. Browser-generated PDF must remain searchable and selectable; never flatten the page into screenshots.

### Design Principles（简历生成原则）

All generated resumes must follow these principles:

#### Layout（排版）

- **一页优先**：默认生成一页 PDF。专业人士内容过密且删减会损害信息时可使用两页。
- **布局服从模板和内容量**：双栏模板通常使用 26%-32% 的辅助栏；单栏模板保持自然阅读顺序。稀疏内容不得用极端间距硬撑满页面。
- **排列有序，彼此平行**：各板块整齐对齐，同级条目视觉上平行排列。
- **内容分版块展示**：用明确的 section 标题区分版块，版块之间留白清晰。

#### Fonts（字体）

- **中英文字体分流**：中文使用 `PingFang SC / Hiragino Sans GB / Microsoft YaHei` 字体栈；英文使用 `Inter / system-ui / Segoe UI` 字体栈。
- **标题加粗或略大一号**：所有 h2/h3 标题 `font-weight: 700`。
- **时间斜体**：所有日期、时间范围使用 `font-style: italic`。
- **小圆点列表**：所有 bullet 项前使用 accent 色实心小圆点（`list-style: none` + `::before` 伪元素画圆），不使用系统默认 bullet。

#### Links（链接）

- **链接与项目在一起**：论文链接跟在论文条目下，项目链接跟在项目条目下。不把链接单独抽到一个 sidebar 区块。

#### UI Design（界面设计）

- **简约、大气、现代、科技感、研究感**
- **务实、智慧、美感、有审美、不呆板**
- **多同色系搭配**：优先使用单色智能搭配算法推导同色系 5 色。
- **活力、积极**：Panel 色保留轻微色相，Accent 提供层次但不得压过内容。

### HTML Styling Rules

HTML output should:

- Use language-appropriate font stacks (CJK vs Latin).
- Keep content selectable.
- Use semantic headings and lists with custom disc bullets.
- Avoid image-based text.
- Keep page width print-friendly (max-width ~960px).
- Preserve clean black-and-white readability if printed.
- **Page exterior shows `--background` color** — main card has subtle `border` and `box-shadow`.
- Follow the selected template's grid; do not force all templates into the same sidebar layout.
- Use localized label placeholders rather than hard-coded Chinese section labels.
- **Dates** must use `font-style: italic`.
- **Photo** renders top-left, 90×110px, rounded corners, accent border.
