import type { Kind, MaterialSummary } from './api';

export type ReviewFilter = 'all' | 'reviewed' | 'pending';

export function filterMaterials(records: MaterialSummary[], name: string, kind: string, review: string) {
  const term = name.trim().toLocaleLowerCase();
  return records.filter(record => (!term || record.title.toLocaleLowerCase().includes(term))
    && (!kind || record.kind === kind)
    && (review === 'reviewed' ? record.reviewed : review === 'pending' ? !record.reviewed : true));
}

// Checklist item titles from 申请进度 → the material kind to start with. First match wins.
const itemKinds: [RegExp, Kind][] = [
  [/申请表|报名表|application\s*form/i, 'application_form'],
  [/推荐(?!免)/, 'recommender_brief'], [/简历|CV|résumé|resume/i, 'resume'], [/个人陈述|自述|陈述|statement|PS\b/i, 'statement'],
  [/研究计划|科研计划|研究设想|研究方案|research\s*plan|proposal/i, 'research_plan'], [/自我介绍|自我简介|introduction/i, 'introduction'],
  [/套磁|导师.*(邮件|联系)|联系导师|邮件|email/i, 'outreach'], [/答辩|演示|PPT|presentation/i, 'presentation'],
];

export function kindForItem(title: string | null | undefined): Kind | null {
  return itemKinds.find(([pattern]) => pattern.test(title ?? ''))?.[1] ?? null;
}

/** Local objective signals only. Never changes text or grades factual quality. */
export function diagnoseText(text: string) {
  const characters = Array.from(text.replace(/\s/gu, '')).length;
  const englishWords = (text.match(/[A-Za-z]+(?:['’-][A-Za-z]+)*/g) || []).length;
  const paragraphs = text.split(/\n\s*\n/).filter(value => value.trim()).length;
  const issues: { line: number; text: string; reason: string }[] = [];
  text.split('\n').forEach((line, index) => {
    if (/待补充|待填写|待核实|待确认|TODO|TBD|XXX|【[^】\n]{1,80}】|\[(?![^\]]*\]\()[^\]\n]{1,50}\]/i.test(line)) {
      issues.push({ line: index + 1, text: line, reason: '可能含占位内容，请检查是否需要补全' });
    }
    if (line.split(/[。！？!?；;]+/u).some(sentence => Array.from(sentence.replace(/\s/gu, '')).length > 80)) {
      issues.push({ line: index + 1, text: line, reason: '有超过80个非空白字符的句段，可考虑拆分' });
    }
  });
  return { characters, englishWords, paragraphs, issues };
}

/** The four services, shared by the hub's 制作 links and direct application links. */
export function serviceForItem(title: string): 'resume' | 'presentation' | 'application_form' | 'smart' {
  if (/简历|\bCV\b|résumé|resume/i.test(title)) return 'resume';
  if (/PPT|答辩|演示|presentation/i.test(title)) return 'presentation';
  if (/报名表|申请表|application\s*form/i.test(title)) return 'application_form';
  return 'smart';
}


/** Python edit ranges count Unicode code points, so emoji must occupy one position here too. */
export function composeTextEdits(base: string, changes: { id: string; start: number; end: number; after: string }[], decisions: Record<string, boolean>) {
  let value = Array.from(base);
  for (const change of [...changes].sort((a,b) => b.start-a.start)) {
    if (decisions[change.id]) value.splice(change.start, change.end-change.start, ...Array.from(change.after));
  }
  return value.join('');
}
