import type { components } from '../api.generated';

export type TemplateId = components['schemas']['TemplateRead']['id'];
export type SectionKind = components['schemas']['Section']['kind'];
export type Pair = { label: string; value: string };
export type Entry = { id: string; title: string; subtitle: string; meta: string; start: string; end: string; bullets: string[]; pairs: Pair[] };
export type Section = { id: string; kind: SectionKind; title: string; entries: Entry[] };
export type Basics = { name: string; phone: string; email: string; intent: string; extra_lines: string[] };
export type Content = { basics: Basics; sections: Section[] };

export { resumeNames as templateNames } from '../templateRegistry.ts';
import { resumeNames as templateNames } from '../templateRegistry.ts';
export const templateIds = Object.keys(templateNames) as TemplateId[];
export const sectionTitles: Record<SectionKind, string> = {
  education: '教育背景', research: '科研经历', projects: '项目与实践', publications: '论文与成果', awards: '获奖', skills: '技能', custom: '其他',
};
export const sectionKinds = Object.keys(sectionTitles) as SectionKind[];
/** One-line rows with a date (papers, awards); every other kind is a titled block with bullets. */
export const rowKinds = new Set<SectionKind>(['publications', 'awards']);
export const limits = { sections: 12, entries: 30, total: 80, bullets: 10, pairs: 12, extra: 3, text: 20000 };

export const isTemplate = (value: string | null | undefined): value is TemplateId => !!value && Object.hasOwn(templateNames, value);
export const newId = () => crypto.randomUUID().replace(/-/g, '').slice(0, 12);

type Raw = components['schemas']['ResumeContent'];
const text = (value: unknown) => typeof value === 'string' ? value : '';

/** Server content with every default filled in, so editors never meet a missing list. */
export function normalize(raw: Raw | null | undefined): Content {
  const basics = raw?.basics;
  return {
    basics: { name: text(basics?.name), phone: text(basics?.phone), email: text(basics?.email), intent: text(basics?.intent), extra_lines: [...(basics?.extra_lines ?? [])] },
    sections: (raw?.sections ?? []).map(section => ({
      id: section.id, kind: section.kind, title: text(section.title),
      entries: (section.entries ?? []).map(entry => ({
        id: entry.id, title: text(entry.title), subtitle: text(entry.subtitle), meta: text(entry.meta), start: text(entry.start), end: text(entry.end),
        bullets: [...(entry.bullets ?? [])], pairs: (entry.pairs ?? []).map(pair => ({ label: text(pair.label), value: text(pair.value) })),
      })),
    })),
  };
}

export const emptyEntry = (): Entry => ({ id: newId(), title: '', subtitle: '', meta: '', start: '', end: '', bullets: [], pairs: [] });
export const emptySection = (kind: SectionKind): Section => ({ id: newId(), kind, title: sectionTitles[kind], entries: [emptyEntry()] });
export const sectionTitle = (section: Section) => section.title || sectionTitles[section.kind];
export const dates = (entry: Entry) => [entry.start, entry.end].filter(Boolean).join(' – ');
export const pairText = (pair: Pair) => pair.label && pair.value ? `${pair.label}：${pair.value}` : pair.label || pair.value;

/** The one-line summary of an entry in the content list. */
export function entryLine(entry: Entry) {
  const head = [entry.title, entry.subtitle].filter(Boolean).join(' · ');
  return head || entry.pairs.map(pairText).filter(Boolean).join(' · ') || entry.meta || entry.bullets.find(Boolean) || '';
}

export function basicsLine(basics: Basics) {
  return [basics.name, basics.phone, basics.email].filter(Boolean).join(' · ');
}

export function textLength(content: Content) {
  const b = content.basics;
  let total = [b.name, b.phone, b.email, b.intent, ...b.extra_lines].join('').length;
  for (const section of content.sections) {
    total += section.title.length;
    for (const e of section.entries) total += [e.title, e.subtitle, e.meta, e.start, e.end, ...e.bullets, ...e.pairs.flatMap(p => [p.label, p.value])].join('').length;
  }
  return total;
}

export const entryCount = (content: Content) => content.sections.reduce((sum, section) => sum + section.entries.length, 0);

/** The server's limits on a whole resume (ResumeContent in resume/model.py). */
export const withinLimits = (content: Content) => content.sections.length <= limits.sections && entryCount(content) <= limits.total
  && content.sections.every(section => section.entries.length <= limits.entries) && textLength(content) <= limits.text;

/** Every field is one line on the server; strip line breaks as the user types. */
export const oneLine = (value: string) => value.replace(/[\r\n\u2028\u2029]+/g, ' ');

export function move<T>(items: T[], index: number, step: number) {
  const target = index + step;
  if (target < 0 || target >= items.length) return items;
  const next = [...items];
  [next[index], next[target]] = [next[target], next[index]];
  return next;
}

export const sameContent = (a: Content, b: Content) => JSON.stringify(a) === JSON.stringify(b);
