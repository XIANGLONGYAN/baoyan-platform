<div align="center">

**English** | [简体中文](./README.md)

</div>

<div align="center">

# DeepTutor

### Comprehensive Academic Advisor Investigation & Evaluation System

Before committing years of your life to a graduate advisor, let AI run a deep due diligence investigation. DeepTutor automatically searches a professor's publications, student outcomes, social reputation, and lab culture, then delivers a standalone HTML report to help you make a smarter decision.

![Version](https://img.shields.io/badge/version-v1.4.1-blue)
![License](https://img.shields.io/badge/license-MIT-green)
![Platform](https://img.shields.io/badge/platform-Claude_Code%20|%20Codex_CLI%20|%20Cursor%20|%20OpenCode%20|%20OpenClaw-purple)
![Spec](https://img.shields.io/badge/spec-agents.md%20|%20agentskills.io-orange)

<!-- screenshot of example report -->

</div>

---

## Features

- **10-Phase Investigation Pipeline** — Identity verification, student tracking, publication analysis, co-author network mapping, funding analysis, social reputation search, field macro trend analysis, multi-dimensional scoring, sharp critique, and report generation
- **Dual China/International Strategy** — Automatically detects the institution's region and switches search engines and evaluation criteria accordingly
  - **Chinese advisors**: Zhihu, Xiaomuchong, Baidu Scholar, Eeban, Xiaohongshu, and Kaoyan.com
  - **International advisors**: Reddit, RateMyProfessors, GradCafe, LinkedIn, Glassdoor
  - **Hong Kong / Macau / Taiwan**: Hybrid approach combining both tracks, plus PTT, LIHKG, and Dcard
- **Chinese/English Reports** — Chinese input produces a Chinese report and English input produces an English report; these are the two languages currently supported by the renderer.
- **5 Advisor Type Classifications** — Research-Focused, Grant/Project-Driven, Semi-Independent, Mentorship-Heavy, and Hands-Off
- **The Ceiling Principle** — Student outcomes are the single most predictive signal: your ceiling equals your seniors' ceiling
- **PUA/Exploitation Risk Assessment** — Surfaces potential risks from public, corroborated student trajectories and multi-source evidence without treating a single anonymous post as fact
- **Sharp Critique (v1.1)** — 7-question deep analysis + Deal-Breaker veto mechanism, gives clear recommend/don't-recommend verdicts
- **Field Macro Trend (v1.1)** — Lifecycle positioning (Emerging/Growth/Mature/Declining/Sunset) + job market outlook + tech disruption risk
- **Retirement & Stability Risk (v1.1)** — Assesses whether the advisor will remain active for the student's full degree
- **Multi-Advisor Comparison Mode** — Side-by-side comparison of multiple professors with a synthesized recommendation
- **Standalone HTML Reports** — Single-file delivery with zero external dependencies, viewable offline
- **Multi-Platform Support (v1.4)** — Works out of the box with Claude Code (`SKILL.md`), Codex CLI / OpenCode / OpenClaw / Aider / Cline / Roo / GitHub Copilot CLI (`AGENTS.md`), and Cursor (`.cursor/rules/`). One source, multiple entry points, kept in sync via symlinks
- **agents.md Spec Compliance (v1.4)** — Root-level `AGENTS.md` follows the [agents.md](https://agents.md) open spec; any compliant tool works without extra config

---

## Installation

```bash
# Method 1: npx (recommended, global install)
npx skills add jiadizhunine/deeptutor -g

# Method 2: Git Clone (Claude Code)
git clone https://github.com/jiadizhunine/deeptutor.git ~/.claude/skills/deeptutor

# For a manual Codex install, use:
# git clone https://github.com/jiadizhunine/deeptutor.git ~/.codex/skills/deeptutor

# Method 3: Manual Download
# Download the latest release from GitHub Releases and extract to ~/.claude/skills/deeptutor/
```

---

## Usage

Type a natural-language prompt in any supported agent such as Codex or Claude Code. In Codex, you can also invoke `$deeptutor` explicitly:

```
Investigate Prof. Smith at MIT Biology department
```

```
帮我调查一下北京大学生命科学学院的张教授
```

```
Compare these three advisors: Prof. Wang at Peking University, Prof. Li at Tsinghua, and Prof. Johnson at Stanford
```

DeepTutor automatically detects the language and region, launches the appropriate investigation pipeline, and generates a standalone `.html` report.

---

## Report Examples

- [English fictional demo: Sarah Mitchell, MIT](https://jiadizhunine.github.io/deeptutor/examples/sarah_mitchell_MIT.html)
- [中文虚构演示：张伟\_北京大学](https://jiadizhunine.github.io/deeptutor/examples/张伟_北京大学.html)

> Both examples use synthetic data to demonstrate report structure and visual design. They do not describe real people and must not be used for advisor selection.

---

## Evaluation Dimensions

DeepTutor scores advisors across **11 weighted dimensions** (International version):

| # | Dimension | Weight | Description |
|---|-----------|--------|-------------|
| 1 | Field Macro Trend | 10% | Lifecycle positioning, funding trends, job market, tech disruption risk |
| 2 | Publication Output & Quality | 12% | Total output, h-index, journal tier distribution, trends |
| 3 | Student Outcome Track Record | 13% | Alumni placements, time-to-degree, student publications |
| 4 | Institution & Lab Resources | 12% | Funding, equipment, collaborations, department ranking |
| 5 | Mentorship & Independence Balance | 8% | Meeting frequency, project autonomy, first-author opportunities |
| 6 | Career Trajectory & Momentum | 5% | Promotion pace, awards, growing influence |
| 7 | Toxicity / Exploitation Risk | 10% | Online reports, attrition rate, overwork signals |
| 8 | Work-Life Balance & Flexibility | 8% | Vacation policy, expected hours, conference and internship support |
| 9 | Goal-Advisor Match | 7% | Alignment between advisor style and your career goals |
| 10 | **Advisor Sharp Critique** | 10% | 7-question deep analysis, Deal-Breaker veto, synthesized verdict |
| 11 | **Retirement & Stability Risk** | 5% | Official term/retirement plans, tenure status, funding expiry, succession planning |

> The Chinese version uses adapted dimensions (e.g., "时间自由度" evaluates freedom for civil service exams and internships). See [SKILL.md](./SKILL.md) for the full specification.

---

## Advisor Types

| Type | Description | Best For |
|------|-------------|----------|
| Research-Focused | Deep academic focus, pushes for top-tier publications | Students aiming for academic careers and high-impact papers |
| Grant/Project-Driven | Funded by applied or industry projects | Students seeking project experience and industry connections |
| Semi-Independent | Moderate guidance with room to explore | Self-motivated students who want flexibility |
| Mentorship-Heavy | Hands-on guidance, frequent meetings, structured feedback | Students new to research or who thrive with structure |
| Hands-Off | Minimal supervision, students largely self-directed | Students with clear goals and strong self-discipline; risky otherwise |

---

## Project Structure

```
deeptutor/
├── SKILL.md                                      # Core skill definition (detailed, Claude Code / agentskills.io entry)
├── AGENTS.md                                     # agents.md spec entry (Codex CLI / OpenCode / Aider / Cline / etc.)
├── .claude/skills/deeptutor/SKILL.md → ../../../SKILL.md   # symlink, no drift
├── .agents/skills/deeptutor/SKILL.md → ../../../SKILL.md   # symlink
├── .cursor/rules/deeptutor.mdc                   # Cursor IDE adapter (short pointer)
├── .opencode/AGENTS.md → ../AGENTS.md            # symlink
├── .openclaw/AGENTS.md → ../AGENTS.md            # symlink
├── agents/openai.yaml                            # Codex display metadata and default prompt
├── THIRD_PARTY_NOTICES.md                       # Third-party MIT copyright and license notice
├── scripts/                                      # Self-contained tools (zero dependencies)
│   ├── robust_fetch.py                           # Safe web fetch pinned to validated public IPs
│   ├── search_social.py                          # Chinese social platform search
│   └── generate_report.py                        # JSON → HTML report renderer
├── references/                                   # Reference documents
│   ├── advisor_evaluation_framework.md
│   ├── chinese_academic_system.md
│   ├── international_academic_system.md
│   ├── publication_search_protocol.md
│   ├── report_template.md
│   ├── web_rooter_integration.md                 # Web access fallback strategy
│   └── lite_mode.md                              # Lite mode specification
├── tests/                                        # Standard-library unit and security regression tests
└── examples/                                     # Fictional report demos
```

> **v1.4 design principle**: `SKILL.md` (detailed) and `AGENTS.md` (concise) are the only two sources of truth, each serving a different tool ecosystem. Every file under `.claude/`, `.agents/`, `.opencode/`, `.openclaw/` is a symlink — edit once, propagate everywhere, zero drift.

## Local Validation

```bash
python3 -m py_compile scripts/*.py
python3 -m unittest discover -s tests -v
```

GitHub Actions runs the same checks on Python 3.9 and 3.13.

---

## License

This project is open-sourced under the [MIT License](./LICENSE). See [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md) for bundled third-party notices.

## Privacy & Responsible Use

- Use only public, professionally relevant information; do not collect or disclose private contact details, family information, personal accounts, or data behind access controls.
- `search_social.py` sends the query to Bing and may fall back to Sogou; both paths reuse the pinned-public-IP fetcher, but you still must not include private or sensitive information in a query.
- Treat search snippets and anonymous posts as leads. Corroborate serious allegations and separate facts, allegations, and inferences.
- Do not infer age, health, gender, or other sensitive traits from names, photos, publication pace, or proxies.
- A report supports due diligence; it is not a misconduct finding and does not replace speaking with current and former students.

---

## Credits

- Designed for interoperable agent environments including Codex, Claude Code, Cursor, OpenCode, and OpenClaw
- Web access helpers adapted from [Web-Rooter](https://github.com/baojiachen0214/web-rooter) (MIT License; see [third-party notices](./THIRD_PARTY_NOTICES.md))
- Following [agentskills.io](https://agentskills.io) specification
