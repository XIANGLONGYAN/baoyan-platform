import { normalizeProfile, digest, stable, HttpError } from '../platform/profile.js';
import { profileIssues, sections } from '../../site/profile-contract.mjs';

export const AGENT_ID='data-acquisition';
export function acquireProfile(input,{submission_id=null,profile_revision=null,at=new Date().toISOString()}={}) {
  if(!input||typeof input!=='object'||Array.isArray(input))throw new HttpError(400,'缺少问卷资料。');
  const profile=normalizeProfile(input);
  const issues=profileIssues(profile.student_profile);
  if(issues.length)throw new HttpError(400,issues.map(x=>x.message).join('\n'));
  const p=profile.student_profile,b=p.background,i=p.interests;
  const gaps=[...new Set([...profile.evidence_gaps,
    ...(!b.rank?['排名信息未提供']:[]),...(!b.grade_value?['成绩信息未提供']:[]),
    ...(i?.clarity==='还没有想法'?['未来研究目标待探索']:[]),
    ...(Object.keys(profile.portrait_edits||{}).length||profile.intelligent_portrait?.user_edited_sections?.length?['用户修订与结构化回答需结合阅读；存在冲突时先澄清']:[])
  ])];
  const confirmed=profile.completion.is_complete&&profile.completion.portrait_confirmed;
  return {
    contract_version:'agent-result.v1',agent:AGENT_ID,agent_version:'1.0.0',
    status:confirmed?'complete':'awaiting_confirmation',submission_id,profile_revision,created_at:at,
    data:{profile,completion:profile.completion,readiness:gaps.length?'ready_with_gaps':'ready',
      handoff:{student_profile_schema:profile.schema_version,confirmation_required:true,authorized:confirmed,may_infer_missing_facts:false,may_overwrite_confirmed_profile:false}},
    evidence:sections.map(([field])=>({path:'student_profile.'+field,source:'user_confirmed_self_report',independently_verified:false})),
    gaps,usage:{model_requests:0,search_requests:0},
    integrity:{algorithm:'sha256',profile_hash:digest(stable(profile))}
  };
}
