import {ApiError,request} from '../../shared/http';
import {materialError} from '../materials/api';
import type {components} from './api.generated';
export type Job=components['schemas']['Job'];
export type Suggestion=components['schemas']['Suggestion'];
export const jobs=()=>request<components['schemas']['History'][]>('/resume-review/jobs');
export const job=(id:string)=>request<Job>(`/resume-review/jobs/${id}`);
export const source=(id:string,revision:number)=>request<components['schemas']['SourceInfo']>(`/resume-review/sources/${id}?revision=${revision}`);
export const create=(body:components['schemas']['Start'])=>request<Job>('/resume-review/jobs',{method:'POST',body:JSON.stringify(body)});
export const action=(id:string,name:'cancel'|'resume')=>request<Job>(`/resume-review/jobs/${id}/${name}`,{method:'POST'});
export const choice=(id:string,suggestion:string,body:components['schemas']['Choice'])=>request<Job>(`/resume-review/jobs/${id}/suggestions/${suggestion}`,{method:'PATCH',body:JSON.stringify(body)});
export const preview=(id:string)=>request<components['schemas']['Preview']>(`/resume-review/jobs/${id}/preview`);
export const apply=(id:string,body:components['schemas']['Apply'])=>request<components['schemas']['DocumentRead']>(`/resume-review/jobs/${id}/apply`,{method:'POST',body:JSON.stringify(body)});
export const importFile=(body:components['schemas']['Import'])=>request<components['schemas']['DocumentRead']>('/resume-review/import',{method:'POST',body:JSON.stringify(body)});
export const remove=(id:string)=>request<void>(`/resume-review/jobs/${id}`,{method:'DELETE'});
export const active=(job?:Job)=>job?.status==='queued'||job?.status==='running';
export const statuses:Record<string,string>={queued:'排队中',running:'正在逐条分析',succeeded:'建议已保存',partial:'本次没有可直接采纳的建议',failed:'本次未完成',interrupted:'已中断',cancelled:'已取消'};
export const decisions={pending:'尚未选择',accepted:'已选用',rejected:'不采用'};
export function message(error:unknown){
 const code=error instanceof ApiError?error.code:typeof error==='string'?error:'';
 const labels:Record<string,string>={REVISION_NOT_FOUND:'没有找到这份修改记录，请从历史中重新选择。',REVISION_VERSION_CONFLICT:'本记录已经更新。当前文字仍保留，请复制备份后读取最新记录。',REVISION_REQUEST_CONFLICT:'请求编号已用于其他内容，请调整条件后重新发起。',REVISION_FACTS_CONFIRM_REQUIRED:'请先核对本条替换文字的事实。',REVISION_NOTHING_ACCEPTED:'还没有选用任何建议。',REVISION_RESUME_REQUIRED:'请选择材料库中的学术简历，其他材料可用原编辑功能。',REVISION_SOURCE_TOO_LARGE:'需要1至160条可读原文，导入文本不超过40000字；可先整理原文后再分析。',REVISION_BLOCK_RANGE:'请检查所选条目编号。',REVISION_RESULT_TOO_LARGE:'汇总正文超过40000字，请减少本次选用内容。',REVISION_BUSY:'分析仍在进行，结束后再选择、保存或删除。',REVISION_NOT_RESUMABLE:'本次无法继续或已达到2次分析上限，请保留结果后新建分析。',REVISION_LIMIT_REACHED:'正在处理的任务达到上限，请稍后再试。',REVISION_HISTORY_LIMIT:'已达到100份修改记录，可先删除不再需要的记录。',REVISION_INTERRUPTED:'后台重启使分析中断，原文已保存，可手动继续。',REVISION_TIME_LIMIT:'本次达到4分钟上限，原文仍保留，可手动继续。',REVISION_COMMIT_REMOVED:'原保存结果已被删除，这个请求不能重新创建。',DOCUMENT_REVISION_CONFLICT:'原简历已在其他页面更新，未覆盖。可以另存目标版，或重新分析最新版本。',QUEUE_UNAVAILABLE:'记录已保存，队列暂不可用，可稍后手动继续。'};
 return labels[code]||materialError(error);
}
