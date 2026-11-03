import { createHash, timingSafeEqual } from 'node:crypto';

export class HttpError extends Error { constructor(status,message) { super(message); this.status=status; } }
export const digest = value => createHash('sha256').update(value).digest('hex');
function canonical(value) {return value&&typeof value==='object'?(Array.isArray(value)?value.map(canonical):Object.fromEntries(Object.keys(value).sort().filter(k=>value[k]!==undefined).map(k=>[k,canonical(value[k])]))):value;}
export const stable = value => JSON.stringify(canonical(value));
export function equal(a,b) { if(typeof a!=='string'||typeof b!=='string')return false; const x=Buffer.from(a),y=Buffer.from(b);return x.length===y.length&&timingSafeEqual(x,y); }
export function bearer(request) { return request.headers.get('authorization')?.replace(/^Bearer /,'') || ''; }
export function ownerHash(token) { if(!/^[a-f0-9]{64}$/.test(token))throw new HttpError(401,'缺少有效的专属访问凭证。');return digest(token); }
export function identifier(v) { if(typeof v!=='string'||!/^[a-f0-9-]{36}$/.test(v))throw new HttpError(400,'记录编号无效。'); return v; }
const keys=['application','path','goal','background','english','experience','skills','transition','interests','methods','career','priorities','guidance','location','strategy','constraints','materials','supplement'];
export function normalizeProfile(input) {
  if(!input || !['baoyan_student_profile.v0.10','baoyan_student_profile.v0.11','baoyan_student_profile.v1.0'].includes(input.schema_version))throw new HttpError(400,'不支持此画像版本，请使用当前问卷重新提交。');
  if(!input.student_profile||typeof input.student_profile!=='object'||Array.isArray(input.student_profile))throw new HttpError(400,'缺少结构化画像。');
  if(JSON.stringify(input).length>180000)throw new HttpError(413,'画像过大，请减少长文本。');
  const student_profile=structuredClone(Object.fromEntries(keys.map(k=>[k,input.student_profile[k]||{}])));
  if(Object.values(student_profile).some(x=>typeof x!=='object'||x===null||Array.isArray(x)))throw new HttpError(400,'画像各部分应为对象。');
  const b=student_profile.background;
  if(typeof b.school!=='string'||typeof b.major!=='string'||!b.school.trim()||!b.major.trim())throw new HttpError(400,'请补充本科院校与专业。');
  const year=Number(b.entry_year);
  if(!input.schema_version.endsWith('v0.10')&&(!Number.isInteger(year)||year<2000||year>2100||!b.qualification))throw new HttpError(400,'请补充申请入学年份与推免资格状态。');
  for(const k of ['rank','cohort'])if(b[k]!=null&&b[k]!==''&&(!Number.isInteger(Number(b[k]))||Number(b[k])<=0))throw new HttpError(400,'排名及总人数应为正整数。');
  if(b.rank&&b.cohort&&+b.rank>+b.cohort)throw new HttpError(400,'排名不得大于总人数。');
  if(!Array.isArray(student_profile.path.accepted_paths)||!student_profile.path.accepted_paths.length)throw new HttpError(400,'请至少选择一项升学路径。');
  const report={schema_version:input.schema_version==='baoyan_student_profile.v1.0'?input.schema_version:'baoyan_student_profile.v0.11',imported_from:input.schema_version,questionnaire_version:'intake.v1.0',student_profile,
    matching_policy:input.matching_policy||{},portrait_edits:input.portrait_edits||{},portrait_review:input.portrait_review||null,
    intelligent_portrait:input.intelligent_portrait?.status==='current'?input.intelligent_portrait:null,
    answers:keys.map(field=>({field,answer:student_profile[field]})),test_feedback:input.test_feedback||{},
    resume_input:input.resume_input?{uploaded:input.resume_input.uploaded===true,confirmed_fields:Array.isArray(input.resume_input.confirmed_fields)?input.resume_input.confirmed_fields:[]}:null,
    raw_answers:input.raw_answers&&typeof input.raw_answers==='object'&&!Array.isArray(input.raw_answers)?structuredClone(Object.fromEntries(keys.map(k=>[k,input.raw_answers[k]||{}]))):null,
    processing_preferences:{ai_assistance:input.processing_preferences?.ai_assistance===true},
    completion:{is_complete:input.completion?.is_complete===true,portrait_confirmed:input.completion?.portrait_confirmed===true},
    evidence_gaps:[...new Set([...(Array.isArray(input.evidence_gaps)?input.evidence_gaps:[]),...(!year?['申请入学年份未提供']:[]),...(!b.qualification?['推免资格待核实']:[]),...(b.rank&&!b.rank_basis?['排名口径待核实']:[])])],
    semantics:{empty:'未知，不等于否定',hard_constraints:'仅用户明确确认的限制',future_goal:'不以本科经历替代未来意愿'}};
  return report;
}
export function validateContact(value={}) {
  if(!value.notify)return {notify:false,email:null};
  if(typeof value.email!=='string'||value.email.length>254||!/^[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+$/.test(value.email))throw new HttpError(400,'请填写有效的通知邮箱，或关闭邮件通知。');
  return {notify:true,email:value.email.trim()};
}
export function searchContext(profile) {
  const p=profile.student_profile,i=p.interests||{};
  return {domains:(i.future_goal?.priority_domains||i.accepted_topics||[]).filter(x=>typeof x==='string').slice(0,3),specific:i.custom_topic||'',discipline:p.transition?.target_discipline?.name||'',methods:p.methods,year:p.background.entry_year,paths:p.path.accepted_paths,location:p.location,hard_constraints:p.constraints};
}
export function demoProfile() {
  return {schema_version:'baoyan_student_profile.v0.11',completion:{is_complete:true,portrait_confirmed:true},matching_policy:{mode:'未来目标优先'},student_profile:{
    background:{school:'演示大学（虚构）',major:'计算机科学与技术',entry_year:2027,qualification:'尚未确认，较有把握',rank:8,cohort:100,rank_basis:'专业成绩排名',grade_value:'88',grade_scale:'100分制'},
    application:{progress:['正在了解学校和导师']},path:{accepted_paths:['学术型硕士'],preferred_path:'学术型硕士'},
    interests:{clarity:'已有明确想法',future_goal:{priority_domains:['计算机与软件 / 机器学习'],domain_ranking:['计算机与软件 / 机器学习']},custom_topic:'希望研究可信机器学习'},
    goal:{goals:['找到方向契合的导师']},english:{languages:['暂无可补充信息']},
    transition:{cross_scope:'本专业及相近领域'},career:{routes:['尚未确定，希望保留选择']},strategy:{strategy:'暂不确定，希望系统建议'},
    methods:{accepted_methods:['计算模拟与算法研究']},constraints:{mode:'暂无硬性条件'},location:{mode:'全国均可'},priorities:{selected:['研究方向与问题契合'],ranking:['研究方向与问题契合']},experience:{status:'有相关经历或成果',projects:[{name:'课程机器学习项目',role:'参与者',contribution:'实现基线并比较实验结果'}]}
  }};
}
