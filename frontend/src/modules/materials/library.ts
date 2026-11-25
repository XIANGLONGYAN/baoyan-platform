import type { MaterialSummary } from './api';

export type ReviewFilter = 'all' | 'reviewed' | 'pending';

export function filterMaterials(records: MaterialSummary[], name: string, kind: string, review: string) {
  const term = name.trim().toLocaleLowerCase();
  return records.filter(record => (!term || record.title.toLocaleLowerCase().includes(term))
    && (!kind || record.kind === kind)
    && (review === 'reviewed' ? record.reviewed : review === 'pending' ? !record.reviewed : true));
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
