// A failed follow-up can start a *new* search after the user chooses the
// full query. Leave ambiguous subjects and unsupported restrictions intact.
const enrollment = /^(只看官网[，,\s]*)?([\u3400-\u9fff]{2,16}大学)\s*([\u3400-\u9fff]{1,20}学院)\s*(20\d\d)\s*[年届级]?\s*(外校)?(推免|推荐免试)(?:研究生)?(预?报名时间|预?报名通知|报名条件|报名截止时间|申请条件|申请材料|考核流程|考核内容|考核通知|通知)?[？?。]?$/;
const changeSchool = /^(?:改成|改为|换成|换到)([\u3400-\u9fff]{2,16}大学)(?:的呢|呢|的)?[？?。]?$/;
const previousIntake = /^(?:去年|上一年|上一届|上届)的?(报名条件|报名时间|申请条件|申请材料|考核流程|考核内容|报名截止时间|报名通知)(?:是什么|有哪些|呢)?[？?。]?$/;

export function suggestedSearch(original: string, follow: string, reason?: string): string | undefined {
  if (reason !== 'restart_school' && reason !== 'specify_intake') return;
  const parts = enrollment.exec(original);
  if (!parts || /大学.*大学|学院.*学院|除了|对比|比较|排除|不要|不看|不查|只查|另外|不是|不含/.test(original)) return;
  const [, source = '', school, unit, year, external = '', track, subject = ''] = parts;
  if (reason === 'restart_school') {
    const next = changeSchool.exec(follow)?.[1];
    if (!next || next === school || /大学.*大学|学院|或者|不要|不含|排除/.test(next)) return;
    return source + next + unit + year + '年' + external + track + subject;
  }
  const topic = previousIntake.exec(follow)?.[1];
  if (!topic || Number(year) <= 2000) return;
  return source + school + unit + (Number(year) - 1) + '年' + external + track + topic;
}
