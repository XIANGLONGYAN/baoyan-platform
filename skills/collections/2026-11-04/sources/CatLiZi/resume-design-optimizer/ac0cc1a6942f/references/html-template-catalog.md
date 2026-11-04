# HTML Resume Template Catalog

Use this catalog only for resume layout selection and HTML generation. All bundled files are immutable master assets; copy the selected template before filling it.

All five masters use the `compact-a4` profile. Their preview language is only sample content; translate headings, set the correct `lang`, and validate target-script fonts in the copied output.

| Template | File | Best fit | Layout | Preview language | Parser risk |
|---|---|---|---|---|---|
| Classic Professional | `assets/html-templates/classic-professional.html` | General professional and technical resumes | Single column | Simplified Chinese / English placeholders | Lowest |
| Academic Minimal | `assets/html-templates/academic-minimal.html` | PhD, research institute, research engineering | Research-first single column | English | Lowest |
| Signal Tech | `assets/html-templates/signal-tech.html` | AI, software, agent, product engineering | Modern single column | English | Low |
| Quiet Rail | `assets/html-templates/quiet-rail.html` | Candidates wanting stronger visual separation | Light sidebar plus main column | English | Medium |
| Civic Slate | `assets/html-templates/civic-slate.html` | Formal employers, public service, regulated sectors | Formal single column with qualification strip | Simplified Chinese / English placeholders | Low |

## Selection rules

- Default to **Classic Professional** when no visual preference is given.
- Use **Academic Minimal** when research identity, manuscripts, and methods should dominate.
- Use **Signal Tech** when engineering systems, metrics, and modern AI work should be the first visual anchors.
- Use **Quiet Rail** only when the user knowingly accepts a two-region layout; keep long experience in the main column.
- Use **Civic Slate** for formal employers where education, reliability, qualifications, and institutional fit matter.
- For mainland China campus and early-career technical derivatives of **Classic Professional** or **Signal Tech**, keep the education block immediately below the header or impact strip. Do not retain the source order from an experienced-hire layout when degree eligibility is a first-pass screen.

## Preview privacy

Template previews must contain only fictional placeholders such as `[Candidate Name]`, `candidate@example.invalid`, `University Name`, `Organization Alpha`, and `Project Atlas`. Never copy a user’s name, phone, email, school, employer, project title, metrics, photo, or location into a preview.

## Adaptation workflow

1. Copy the selected HTML file to the user’s output directory.
2. Replace placeholders only in the copied file.
3. Preserve the master geometry, typography scale, and print CSS when retaining `compact-a4`. Preserve source order unless the target profile requires a deliberate order change; China campus/early-career derivatives must apply education-first ordering. For Letter, multi-page, right-to-left, or official-form output, record the derivative profile and revalidate it.
4. Remove unused sections instead of leaving empty gaps.
5. Keep meaningful visible content in the final populated copy between 92% and 97% of page height when retaining `compact-a4`; below 92% is an underfilled draft and below 85% is a hard failure. An explicit user or official-format override may use a recorded `custom-compact` range, but it must not alter the bundled master or become a universal default. Do not use decorative or unsupported filler to reach any threshold.
6. Replace `PHOTO` with an authorized image or remove the photo slot before delivery.
7. Set the copied document's actual `lang`, render to PDF, confirm the declared page contract, inspect every page image, and validate extracted text and representative target-language glyphs.

All templates use local system fonts and no external network resources. They contain no logos, QR codes, tracking scripts, analytics, remote fonts, or personal data.
