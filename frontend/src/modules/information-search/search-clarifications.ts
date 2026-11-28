import type {components} from './api.generated';

type Memory=components['schemas']['SearchMemory'];
type Confirmation=components['schemas']['SearchMemoryConfirmation'];
export type SearchQuestion={kind:Confirmation['kind'];key:string;value?:string;source_url?:string};

export function searchClarifications(question:string,memory:Memory):SearchQuestion[] {
  const pending:SearchQuestion[]=[];
  const meaning=memory.term_meanings?.['面经'];
  if(question.includes('面经') && !meaning)pending.push({kind:'term',key:'面经'});
  if(/(?:^|[^A-Za-z])bg(?:$|[^A-Za-z])/i.test(question) && !memory.term_meanings?.bg)pending.push({kind:'term',key:'bg'});
  const expanded=question.replaceAll('面经',meaning??'面试经验');
  const hasTime=/20\d{2}|(?:近|最近|过去).{0,5}年|今年|去年|前年|历年|往年|不限.{0,3}(?:时间|年份)/.test(question);
  if(expanded.includes('预推免') && expanded.includes('面试经验') && !hasTime && !memory.time_ranges?.['预推免:面试经验'])pending.push({kind:'time_range',key:'预推免:面试经验'});
  return pending;
}
