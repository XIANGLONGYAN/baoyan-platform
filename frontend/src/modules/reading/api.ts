import {ApiError,request} from '../../shared/http';
import type {components} from './api.generated';
export type Job=components['schemas']['Job'];
export type Unit=components['schemas']['Unit'];
export type Start=components['schemas']['Start'];
export const capabilities=()=>request<components['schemas']['Capabilities']>('/reading/capabilities');
export const jobs=()=>request<Job[]>('/reading/jobs');
export const job=(id:string)=>request<Job>(`/reading/jobs/${id}`);
export const fileInfo=(id:string)=>request<components['schemas']['FileInfo']>(`/reading/files/${id}/info`);
export const xhsInfo=(task:string,note:string)=>request<components['schemas']['XhsInfo']>(`/reading/xhs/${encodeURIComponent(task)}/${encodeURIComponent(note)}`);
export const create=(body:Start)=>request<Job>('/reading/jobs',{method:'POST',body:JSON.stringify(body)});
export const action=(id:string,name:'cancel'|'resume'|'retry-units')=>request<Job>(`/reading/jobs/${id}/${name}`,{method:'POST'});
export const review=(id:string,body:components['schemas']['Review'])=>request<Unit>(`/reading/units/${id}`,{method:'PATCH',body:JSON.stringify(body)});
export const summarize=(id:string,body:components['schemas']['Summarize'])=>request<Job>(`/reading/jobs/${id}/summary`,{method:'POST',body:JSON.stringify(body)});
export const exportFile=(id:string,body:components['schemas']['Export'])=>request<components['schemas']['FileRead']>(`/reading/jobs/${id}/text-file`,{method:'POST',body:JSON.stringify(body)});
export const remove=(id:string)=>request<void>(`/reading/jobs/${id}`,{method:'DELETE'});
export const image=(id:string)=>request<Blob>(`/reading/units/${id}/image`,{responseType:'blob'});
export const active=(j?:Job)=>j?.status==='queued'||j?.status==='running';
export const states:Record<Job['status'],string>={queued:'排队中',running:'正在读取',succeeded:'本次处理完成',partial:'部分页图已完成',failed:'本次未完成',interrupted:'已中断',cancelled:'已取消'};
export const unitStates:Record<Unit['status'],string>={pending:'未读取',reading:'正在识别',succeeded:'模型已识别',failed:'未完成'};
export function indices(value:string){
 const result:number[]=[];
 for(const token of value.split(/[,，、\s]+/).filter(Boolean)){
  const match=/^(\d+)(?:-(\d+))?$/.exec(token);if(!match)throw new Error('READING_PAGE_RANGE');
  const first=Number(match[1]),last=Number(match[2]||match[1]);if(first<1||last<first||last>80||last-first>=8)throw new Error('READING_PAGE_RANGE');
  for(let n=first;n<=last;n++)if(!result.includes(n))result.push(n);
 }
 if(!result.length||result.length>8)throw new Error('READING_PAGE_RANGE');return result;
}
export function message(error:unknown){
 const code=error instanceof ApiError?error.code:error instanceof Error?error.message:typeof error==='string'?error:'';
 const labels:Record<string,string>={READING_PAGE_RANGE:'请选择有效页图编号，例如1-3、5；每次最多8项，编号在1至80且不超出实际范围。',READING_FORMAT_UNSUPPORTED:'当前仅支持PDF、PNG、JPEG、WebP和GIF。Office文档可先使用已有文字解析，或转成PDF。',READING_SOURCE_REMOVED:'原文件已删除，未完成页无法继续，请重新上传后新建任务。',READING_SOURCE_CHANGED:'来源与本次固定版本不符，请重新选择原文件。',READING_REVISION_CONFLICT:'这份记录已更新，当前编辑仍保留，请先复制备份，再读取最新进度。',READING_BUSY:'已有步骤正在进行，请等待完成后再修改或导出。',READING_LIMIT_REACHED:'正在处理的任务已达上限，请稍后再开始。',READING_HISTORY_LIMIT:'已达到100份识别记录上限，可先删除不再需要的记录。',READING_NOT_RESUMABLE:'没有可继续的步骤，或本项已达到尝试上限。',READING_ATTEMPT_LIMIT:'已达到本步尝试上限，原文和已有文字仍保留。',READING_NO_TEXT:'还没有可整理或导出的文字，可先识别或对照预览手工修订。',READING_PARTIAL:'部分页图未完成，可逐项检查并重试。',READING_INTERRUPTED:'后台重启中断了处理，已完成结果保留，可手动继续。',READING_TIME_LIMIT:'达到本次时间上限，已完成结果保留，可手动继续。',READING_CACHE_LIMIT:'本次图片缓存达到20MB上限，请减少页图数量后另开任务。',IMAGE_DOMAIN_UNSUPPORTED:'图片域名不在小红书静态图片范围内。可打开原笔记核对后自行上传。',IMAGE_DOWNLOAD_FAILED:'图片可能已失效或无法下载，可重新采集原笔记或自行上传图片。',READING_IMAGE_FAILED:'本页图无法解码或渲染，原始来源保留。请核对文件或换成普通图片/PDF。',MODEL_NOT_CONFIGURED:'识别模型尚未配置，请联系管理员。',MODEL_UNAVAILABLE:'模型暂时无法完成本项，可以保留已有结果并稍后重试。',MODEL_QUOTA:'模型额度或频率受限，请联系管理员。',MODEL_INVALID_RESULT:'模型输出未通过格式检查，没有用不完整文字冒充成功。',READING_CITATION_INVALID:'整理的引文与输入文字不符，本次整理未发布。',READING_EXPORT_REMOVED:'上次导出的识别稿已删除，请用新请求重新导出。',QUEUE_UNAVAILABLE:'记录已保存，后台暂时无法开始，可稍后继续。'};
 if(code==='FILE_STORAGE_LIMIT')return'文件库空间已满，请删除不再使用的原文件后再导出。';if(labels[code])return labels[code];if(error instanceof ApiError){if(error.status===401)return'登录已过期，请重新登录。';if(error.status===404)return'未找到来源或识别记录，请核对当前账号。';if(error.status===422)return'请检查文件格式、页图编号或字段长度。';}
 return'暂时无法完成请求。已有记录和编辑仍保留，请稍后再试。';
}
