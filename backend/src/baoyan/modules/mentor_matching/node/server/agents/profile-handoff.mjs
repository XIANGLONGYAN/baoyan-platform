import { acquireProfile } from './data-acquisition.mjs';
import { digest, stable, HttpError } from '../platform/profile.js';
import { verifyProfileReferences } from './recommendation-contract.mjs';

const meaningful = value => typeof value === 'string' && value.trim() && !/^(尚未确定.*|暂无.*|还没有想法|未提供|不确定)$/.test(value.trim());
function leaves(value, prefix, output = []) {
  if (typeof value === 'string' || typeof value === 'number') {
    if (String(value).trim()) output.push({ path: prefix, quote: String(value), source: 'user_confirmed_self_report', independently_verified: false });
  } else if (value && typeof value === 'object') {
    for (const [key, child] of Object.entries(value)) if (!['unconfirmed_ai_suggestions', 'model_usage', 'direction_conversation'].includes(key)) leaves(child, prefix + '.' + key, output);
  }
  return output;
}

// Only trusted server-side records are passed here. A browser cannot supply an Agent result.
export function adaptAcquisition(result) {
  if (result?.contract_version !== 'agent-result.v1' || result.agent !== 'data-acquisition') throw new HttpError(400, '不支持此问卷 Agent 契约。');
  if (!result.submission_id || !Number.isInteger(result.profile_revision) || result.profile_revision < 1) throw new HttpError(400, '缺少明确的画像版本。');
  const original = result.data?.profile;
  const validated = acquireProfile(original);
  if (result.status !== 'complete' || !result.data?.handoff?.authorized || validated.status !== 'complete') throw new HttpError(409, '问卷画像尚未完成确认。');
  if (result.integrity?.profile_hash !== digest(stable(original))) throw new HttpError(409, '画像摘要不一致，请重新读取档案。');
  const student = structuredClone(original.student_profile);
  const confirmed_profile = { student_profile: student, completion: { is_complete: true, portrait_confirmed: true } };
  const interestRefs = ['future_goal', 'accepted_topics', 'custom_topic'].flatMap(k => leaves(student.interests?.[k], 'student_profile.interests.' + k))
    .filter(r => meaningful(r.quote));
  const target_evidence = interestRefs.filter(r => verifyProfileReferences([r], confirmed_profile, 'goal_match').length);
  const preparation_evidence = ['experience', 'skills', 'methods', 'english'].flatMap(k => leaves(student[k], 'student_profile.' + k))
    .filter(r => meaningful(r.quote) && verifyProfileReferences([r], confirmed_profile, 'preparation').length);
  const target = [...new Set(target_evidence.map(r => r.quote))].join('；');
  const experience = [...new Set(preparation_evidence.filter(r => r.path.startsWith('student_profile.experience.') && !r.path.endsWith('.status')).map(r => r.quote))].join('；');
  const conflicts = Object.keys(original.portrait_edits || {}).length > 0 || (original.intelligent_portrait?.user_edited_sections?.length || 0) > 0;
  const clarification_reasons = [...(!target ? ['请在问卷中确认希望研究的方向；不会用本科专业或经历代替未来意愿。'] : []), ...(conflicts ? ['画像存在单独修订，请先将目标与经历同步到问卷结构化字段并重新确认。'] : [])];
  return {
    handoff_version: 'mentor-profile-handoff.v1', goal: 'imported', target, experience, confirmed: true, revision: result.profile_revision,
    source: { agent: result.agent, submission_id: result.submission_id, profile_revision: result.profile_revision, profile_hash: result.integrity.profile_hash, created_at: result.created_at },
    confirmed_profile, target_evidence, preparation_evidence,
    constraints: { location: student.location, research_methods: student.methods, priorities: student.priorities, explicit_constraints: student.constraints },
    gaps: [...new Set(result.gaps || [])], clarification_reasons,
    retrieval_targets: [...new Set(target_evidence.map(r => r.quote))],
    handling: { drafts: 'excluded', model_portrait: 'not_confirmed_evidence', non_research_preferences: 'retained_not_verified' }
  };
}

export function previewHandoff(handoff) {
  return {
    handoff_version: handoff.handoff_version, source: handoff.source, target: handoff.target, experience: handoff.experience,
    target_evidence: handoff.target_evidence, preparation_evidence: handoff.preparation_evidence, constraints: handoff.constraints,
    gaps: handoff.gaps, clarification_reasons: handoff.clarification_reasons, ready: handoff.clarification_reasons.length === 0,
    handling: handoff.handling
  };
}

export function importedTerms(profile) {
  const targets = profile.retrieval_targets || [], terms = targets.flatMap(x => x.split(/[；;、/，,\n]+/)).map(x => x.trim()).filter(x => x.length >= 2);
  const aliases = ['机器学习', '黑盒优化', '贝叶斯优化', '演化学习', '开放环境机器学习', '人工智能', '数据挖掘', 'AI4Science', 'AI4EDA', 'Bayesian optimization', 'machine learning'];
  for (const term of aliases) if (profile.target.toLowerCase().includes(term.toLowerCase())) terms.push(term);
  return [...new Set(terms)].slice(0, 16);
}
