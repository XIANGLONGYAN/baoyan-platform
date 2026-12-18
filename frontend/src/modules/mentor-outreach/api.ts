import {ApiError,request} from '../../shared/http';
import {materialError} from '../materials/api';
import type {components} from './api.generated';
export type Job=components['schemas']['Job'];
export type Paper=components['schemas']['Paper'];
export type Source=components['schemas']['Source'];
export type Start=components['schemas']['Start'];
export const capabilities=()=>request<components['schemas']['Capabilities']>('/mentor-outreach/capabilities');
export const jobs=()=>request<components['schemas']['History'][]>('/mentor-outreach/jobs');
export const job=(id:string)=>request<Job>(`/mentor-outreach/jobs/${id}`);
export const create=(body:Start)=>request<Job>('/mentor-outreach/jobs',{method:'POST',body:JSON.stringify(body)});
export const action=(id:string,name:'cancel'|'resume')=>request<Job>(`/mentor-outreach/jobs/${id}/${name}`,{method:'POST'});
export const source=(id:string,ref:string)=>request<components['schemas']['SourceSnapshot']>(`/mentor-outreach/jobs/${id}/sources/${encodeURIComponent(ref)}`);
export const drafts=(id:string)=>request<components['schemas']['DocumentSummary'][]>(`/mentor-outreach/jobs/${id}/drafts`);
export const generate=(id:string,body:components['schemas']['Generate'])=>request<components['schemas']['DocumentRead']>(`/mentor-outreach/jobs/${id}/drafts`,{method:'POST',body:JSON.stringify(body)});
export const adopt=(id:string,body:components['schemas']['Adopt'])=>request<components['schemas']['ProjectRead']>(`/mentor-outreach/jobs/${id}/application`,{method:'POST',body:JSON.stringify(body)});
export const remove=(id:string)=>request<void>(`/mentor-outreach/jobs/${id}`,{method:'DELETE'});
export const active=(job?:Job)=>job?.status==='queued'||job?.status==='running';
export const states:Record<string,string>={queued:'排队中',running:'正在准备',succeeded:'论文线索已保存',partial:'暂缺可用论文依据',failed:'本次未完成',interrupted:'已中断',cancelled:'已取消'};
export const stages:Record<string,string>={queued:'等待开始',searching:'检索公开论文信息',reading:'读取网页',analyzing:'对照论文与个人画像',complete:'本次记录已保存',stopped:'已停止',interrupted:'等待手动恢复',failed:'本次未完成',cancelled:'已取消'};
// content_level is the model's own classification; the backend only checks that the excerpt exists in a source.
export const levels={metadata:'公开元数据',abstract:'模型标为摘要，待核对',excerpt:'模型标为正文节选，待核对'};
export function message(error:unknown){
 const code=error instanceof ApiError?error.code:typeof error==='string'?error:'';
 if(code==='OUTREACH_SELECTION_INVALID')return '所选依据与这次准备记录不符，请重新选择。';
 if(code==='MODEL_INVALID_RESULT')return '模型返回的内容未通过校验，已保存的研究依据仍可使用。';
 if(code==='MODEL_UNSUPPORTED_CAPABILITY')return '草稿把方法意向写成了已有能力，修正后仍未通过检查，未保存。请核对个人画像后重新生成，或使用材料库手工编辑。';
 if(error instanceof ApiError&&error.status===422)return '输入未通过检查。请确认论文链接来自院校或学术网站且不超过3条，所选版本及必填项完整。';
 const errors:Record<string,string>={READING_REVISION_CONFLICT:'阅读笔记已更新，请刷新版本后重试。',READING_SUMMARY_IN_PROGRESS:'这份文件总结正在生成，请稍后刷新。',READING_FILE_EMPTY:'文件未提取到文字，请上传含文本的PDF、DOCX或TXT。',READING_NOTE_EMPTY:'请先保存阅读体会或生成总结。',MODEL_INSUFFICIENT_BALANCE:'DeepSeek 账户余额不足，论文检索暂不可用。充值后可继续未完成的准备。',OUTREACH_PROFILE_REQUIRED:'论文已保留。生成邮件前，请先完善并确认个人资料。',OUTREACH_NOT_FOUND:'没有找到这份导师准备记录，请从历史中重新选择。',OUTREACH_TARGET_UNAVAILABLE:'请先等待导师查找完成，并选择其中有身份依据的候选。',OUTREACH_NO_SOURCE:'尚未取得可用网页原文，请先补充导师的官网依据。',OUTREACH_LIMIT_REACHED:'正在处理的任务达到上限，请等已有任务完成后继续。',OUTREACH_HISTORY_LIMIT:'已达到100份准备记录上限，可删除不再需要的记录。',OUTREACH_NOT_RESUMABLE:'没有可继续的步骤，或已经达到两次分析上限。',OUTREACH_INTERRUPTED:'后台重启中断了准备，已经读到的网页仍保留，可手动继续。',OUTREACH_TIME_LIMIT:'本次达到15分钟上限，已保存的网页保留，可手动继续。',OUTREACH_REQUEST_CONFLICT:'请求编号已用于其他内容，请调整条件后重新发起。',OUTREACH_BUSY:'准备仍在进行，请结束后再操作。',OUTREACH_PAPER_REQUIRED:'请选择这份记录中的1至3条论文线索。',OUTREACH_AUTHOR_EVIDENCE_REQUIRED:'所选论文缺少作者摘录，暂不能用于生成。请补充包含作者的公开来源后重新准备。',OUTREACH_DRAFT_MISMATCH:'该材料没有关联这份导师记录，请重新选择对应的草稿版本。',OUTREACH_SCHOOL_MISMATCH:'申请项目与目标导师的院校不一致，请选择同一院校的项目。',OUTREACH_PROJECTS_CHANGED:'项目线索已更新，请刷新后重新核对并勾选项目。',OUTREACH_APPLICATION_LIMIT:'项目的联系或材料条目达到上限，请先整理项目。',APPLICATION_REVISION_CONFLICT:'申请项目已更新或归档，请刷新项目，重新核对本次记录。',MODEL_QUOTA_OR_AUTH:'联网额度、认证或频率受限，请联系管理员检查。',WEB_PAGE_UNAVAILABLE:'页面暂时无法读取，可以查看已保存来源或稍后继续。',QUEUE_UNAVAILABLE:'记录已保存，队列暂不可用，可稍后手动继续。'};
 return errors[code]||materialError(error);
}

export type ReadingNote=components['schemas']['ReadingNote'];
export const reading=(job:string,paper:string)=>request<ReadingNote>(`/mentor-outreach/jobs/${job}/papers/${paper}/reading`);
export const saveReading=(job:string,paper:string,body:components['schemas']['ReadingWrite'])=>request<ReadingNote>(`/mentor-outreach/jobs/${job}/papers/${paper}/reading`,{method:'PUT',body:JSON.stringify(body)});
export const summarizeReading=(job:string,paper:string,body:components['schemas']['ReadingSummary'])=>request<ReadingNote>(`/mentor-outreach/jobs/${job}/papers/${paper}/reading/summary`,{method:'POST',body:JSON.stringify(body)});
export const searchPapers=(job:string)=>request<Job>(`/mentor-outreach/jobs/${job}/paper-search`,{method:'POST'});
