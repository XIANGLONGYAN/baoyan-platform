// Shared by the questionnaire and the collection agent. Unknown is a valid answer.
export const PROFILE_VERSION='baoyan_student_profile.v1.0';
export const QUESTIONNAIRE_VERSION='intake.v1.0';
export const sections=[['application','申请进展'],['path','升学路径'],['goal','服务目标'],['background','学习背景'],['english','外语能力'],['experience','代表经历'],['skills','补充技能'],['transition','跨专业意向'],['interests','研究兴趣'],['methods','研究方法'],['career','长期发展'],['priorities','导师偏好'],['guidance','导师背景'],['location','地区偏好'],['strategy','申请策略'],['constraints','硬性条件'],['materials','补充材料'],['supplement','其他补充']];
const filled=v=>typeof v==='string'?!!v.trim():v!==null&&v!==undefined&&v!=='';
const list=v=>Array.isArray(v)&&v.length>0&&v.every(x=>typeof x==='string'&&x.trim());
export function profileIssues(profile={}) {
  const p=profile||{},issues=[];
  const add=(field,message)=>issues.push({field,message});
  for(const [key] of sections)if(!p[key]||typeof p[key]!=='object'||Array.isArray(p[key]))add(key,'资料格式不完整，请重新核对本题。');
  const b=p.background||{},i=p.interests||{},c=p.constraints||{};
  if(typeof b.school!=='string'||!b.school.trim()||typeof b.major!=='string'||!b.major.trim())add('background','请填写本科院校与专业。');
  if(!Number.isInteger(+b.entry_year)||+b.entry_year<2000||+b.entry_year>2100||!filled(b.qualification))add('background','请填写申请入学年份并选择推免资格状态。');
  if(filled(b.rank)!==filled(b.cohort))add('background','请同时填写排名与总人数，或均留空。');
  for(const k of ['rank','cohort'])if(filled(b[k])&&(!Number.isInteger(+b[k])||+b[k]<=0))add('background','排名和总人数须为正整数。');
  if(filled(b.rank)&&filled(b.cohort)&&+b.rank>+b.cohort)add('background','本人排名不能大于排名总人数。');
  if(filled(b.grade_value)!==filled(b.grade_scale))add('background','请同时填写成绩与计分制，或均留空。');
  if(filled(b.grade_value)&&(!Number.isFinite(+b.grade_value)||+b.grade_value<0))add('background','成绩须为非负数值。');
  const maximum=String(b.grade_scale||'').match(/^\s*(\d+(?:\.\d+)?)\s*分制/);
  if(maximum&&+b.grade_value>+maximum[1])add('background','成绩不能超过所填计分制的满分。');
  if(!list(p.application?.progress))add('application','请选择当前申请进展。');
  if(!list(p.path?.accepted_paths))add('path','请选择升学路径，也可以选择尚不确定。');
  if(!list(p.goal?.goals))add('goal','请选择希望获得的帮助。');
  if(!list(p.english?.languages))add('english','请选择外语能力，也可以选择暂无可补充信息。');
  if(!p.experience?.status)add('experience','请选择代表经历的填写状态。');
  if(p.experience?.status==='有相关经历或成果'&&!p.experience.projects?.length&&!p.experience.independent_outcomes?.length&&!(typeof p.experience.manual_story==='string'&&p.experience.manual_story.trim().length>=10))add('experience','请用至少 10 个字说明代表经历，也可以选择暂无相关经历。');
  if(!p.transition?.cross_scope)add('transition','请选择跨专业意向。');
  if(p.transition?.cross_scope==='想跨到其他学科'&&!p.transition.target_discipline?.id)add('transition','请确认想转向的学科。');
  if(!i.clarity)add('interests','请选择研究方向的明确程度。');
  if(i.clarity&&i.clarity!=='还没有想法'&&!list(i.future_goal?.priority_domains)&&!list(i.accepted_topics)&&!filled(i.custom_topic)&&!(Array.isArray(i.direction_conversation?.messages)&&i.direction_conversation.messages.some(m=>m?.role==='user'&&filled(m.text))))add('interests','请选择方向、写下想法，或保留你的方向对话。');
  if(!list(p.methods?.accepted_methods))add('methods','请选择可接受的研究方法，也可以选择尚不确定。');
  if(!list(p.career?.routes))add('career','请选择长期发展意向。');
  if(!list(p.priorities?.selected))add('priorities','请选择导师筛选偏好。');
  if(!p.location?.mode)add('location','请选择地区偏好。');
  if(!p.strategy?.strategy)add('strategy','请选择申请策略。');
  if(!c.mode)add('constraints','请确认是否有硬性条件。');
  if(c.mode==='有必须满足的条件'&&!Object.keys(c.hard_constraints||{}).length)add('constraints','请明确必须满足的条件。');
  for(const [name,value] of Object.entries(c.hard_constraints||{}))if(!value||(!list(value.allowed)&&!list(value.preferred_regions)&&!filled(value.description)))add('constraints','请写清“'+name+'”的具体条件。');
  for(const [name,exam] of Object.entries(p.english?.exams||{})){
    if(!exam||typeof exam!=='object'||!exam.status){add('english','请确认“'+name+'”的成绩状态。');continue;}
    if(exam.status!=='已出成绩')continue;
    if(name==='GRE'){
      if(![exam.verbal,exam.quantitative].every(v=>filled(v)&&Number.isInteger(+v)&&+v>=130&&+v<=170)||!filled(exam.writing)||+exam.writing<0||+exam.writing>6||(+exam.writing*2)%1!==0)add('english','请核对 GRE 分项成绩。');
    }else{
      const max=name==='雅思'?9:name==='托福'?(exam.scale==='6分制'?6:120):['四级','六级'].includes(name)?710:Infinity;
      if(!filled(exam.score)||!Number.isFinite(+exam.score)||+exam.score<0||+exam.score>max)add('english','请核对“'+name+'”的分数范围。');
      if((name==='托福'||name==='其他考试')&&!filled(exam.scale))add('english','请填写“'+name+'”的计分制。');
    }
  }
  return issues;
}
