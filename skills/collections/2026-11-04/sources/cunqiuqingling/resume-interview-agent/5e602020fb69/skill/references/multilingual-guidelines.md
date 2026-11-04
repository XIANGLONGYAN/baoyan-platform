# Multilingual Guidelines

Support Chinese and English by default. For other languages, ask the user whether they prefer a local convention or a direct professional translation.

## Chinese Resume

- Use concise, concrete language.
- Avoid empty phrases such as "认真负责", "学习能力强", or "沟通能力优秀" unless tied to evidence.
- Prefer measurable outcomes and role-specific keywords.
- Keep section titles simple: 个人信息, 求职目标, 教育经历, 工作经历, 项目经历, 技能, 证书与奖项.
- Use Chinese punctuation naturally.
- Translate company, school, and product names only when the user provides official translations or they are widely recognized.

## English Resume

- Use natural professional English, not literal translation.
- Start bullets with strong action verbs.
- Prefer past tense for completed roles and present tense for current roles.
- Use standard section titles: Summary, Skills, Experience, Projects, Education, Certifications, Awards, Publications.
- Keep contact labels minimal.
- Avoid first-person pronouns.

## Bilingual Resume

Ask whether the user wants:

- Two separate resumes, one Chinese and one English.
- One bilingual resume with paired section titles.
- A Chinese resume with English role/company names preserved.

Default to two separate resumes because it is usually cleaner and easier for recruiters.

## Translation Rules

- Preserve factual content across languages.
- Localize phrasing, not facts.
- Keep technical terms in the common industry language when appropriate.
- Ask before translating names of people, schools, companies, certificates, or product brands.
- Re-check length after translation because English and Chinese density differ.

## Template Labels

Populate localized label placeholders instead of hard-coding headings in template HTML:

| Placeholder | Chinese | English |
| --- | --- | --- |
| `labels.contact` | 联系方式 | Contact |
| `labels.education` | 教育背景 | Education |
| `labels.skills` | 技能 | Skills |
| `labels.languages_certs` | 语言与证书 | Languages & Certifications |

For other languages, translate these labels professionally and keep them short enough for compact sidebars.
