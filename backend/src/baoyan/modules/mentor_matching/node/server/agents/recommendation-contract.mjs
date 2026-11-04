import { digest, stable } from '../platform/profile.js';

export const REPORT_VERSION='mentor-research-report.v1';
export const RECOMMENDATION_SCOPE=Object.freeze({research_fit:true,preparation_fit:true,annual_admissions:false,training_experience:false});

export function reportMetadata(profile) {
  return {report_version:REPORT_VERSION,scope:{...RECOMMENDATION_SCOPE},profile_hash:digest(stable(profile)),admissions_verified:false};
}

// References point to scalar leaves of confirmed answers, never drafts or AI summaries.
// Matching an excerpt proves its presence, not the meaning of the model's conclusion.
export function verifyProfileReferences(items,profile,kind) {
  if(!profile?.completion?.is_complete||!profile.completion.portrait_confirmed)return [];
  const allowed=kind==='goal_match'?['interests','methods','transition']:['background','experience','skills','methods','english'];
  const checked=[];
  for(const item of Array.isArray(items)?items:[]) {
    if(typeof item?.path!=='string'||typeof item.quote!=='string')continue;
    const parts=item.path.split('.');
    if(parts[0]!=='student_profile'||!allowed.includes(parts[1])||parts.length<3)continue;
    if(parts[1]==='interests'&&!['future_goal','accepted_topics','custom_topic'].includes(parts[2]))continue;
    let value=profile;
    for(const part of parts){if(value===null||typeof value!=='object'||!Object.hasOwn(value,part)){value=undefined;break;}value=value[part];}
    const quote=item.quote.replace(/\s+/g,' ').trim();
    if(!['string','number'].includes(typeof value)||quote.length<2||!String(value).replace(/\s+/g,' ').includes(quote))continue;
    if(!checked.some(x=>x.path===item.path&&x.quote===item.quote))checked.push({path:item.path,quote:item.quote,source:'user_confirmed_self_report',independently_verified:false});
    if(checked.length===8)break;
  }
  return checked;
}
