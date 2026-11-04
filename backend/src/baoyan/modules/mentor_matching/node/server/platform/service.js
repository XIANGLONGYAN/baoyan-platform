import { createHmac, randomUUID } from 'node:crypto';
import { getStore, storageReady } from './store.js';
import { bearer, demoProfile, digest, equal, HttpError, identifier, ownerHash, stable, validateContact } from './profile.js';
import { recommend } from './recommend.js';
import { acquireProfile } from '../agents/data-acquisition.mjs';

const terminal=new Set(['complete','failed','blocked']);
const now=()=>new Date().toISOString();
function limit(name,fallback) { const n=Number(process.env[name]);return Number.isInteger(n)&&n>0?Math.min(n,10000):fallback; }
function day(){return new Date(Date.now()+8*3600000).toISOString().slice(0,10);}
export function platformStatus() {
  const demo=process.env.DEMO_MODE==='true';
  return {collection_ready:storageReady(),mode:demo?'demo':'live',recommendation_ready:demo||!!(process.env.DEEPSEEK_API_KEY&&process.env.AI_ENABLED!=='false'&&process.env.TAVILY_API_KEY),email_ready:!!(process.env.RESEND_API_KEY&&process.env.MAIL_FROM&&process.env.PUBLIC_BASE_URL&&process.env.REPORT_LINK_SECRET),xhs_enabled:false};
}
function reportToken(id) { return process.env.REPORT_LINK_SECRET?'r1.'+createHmac('sha256',process.env.REPORT_LINK_SECRET).update(id).digest('hex'):''; }
export async function authorizedRecord(store,id,token,write=false) {
  identifier(id);
  const record=await store.get('submission:'+id);
  if(!record||!(equal(record.owner_hash,digest(token))||(!write&&token&&equal(token,reportToken(id)))))throw new HttpError(404,'记录不存在或访问凭证无效。');
  return record;
}
export async function ensureJob(store,record,entry) {
  const job={id:entry.job_id,submission_id:record.id,revision:entry.revision,status:'queued',message:'资料已收集，等待推荐',created_at:entry.created_at,updated_at:now(),notification:{status:entry.contact.notify?'pending':'not_requested'}};
  await store.create('job:'+job.id,job);
  const existing=await store.get('job:'+job.id);
  if(!terminal.has(existing.status))await store.add('queue',job.id,Date.parse(job.created_at));
  await store.add('submissions',record.id,Date.parse(entry.created_at));
  return existing;
}
export async function submit(body,token,{store=getStore()}={}) {
  const id=identifier(body.id),hash=ownerHash(token),requestId=identifier(body.request_id);
  if(body.consent?.data_processing!==true||body.consent?.profile_confirmed!==true)throw new HttpError(400,'请核对画像，并同意资料保存与模型处理后提交。');
  const acquisition=acquireProfile(body.profile),profile=acquisition.data.profile,contact=validateContact(body.contact);
  if(!profile.completion.is_complete||!profile.completion.portrait_confirmed)throw new HttpError(400,'请完成必填问题并确认当前画像。');
  if(contact.notify&&!platformStatus().email_ready)throw new HttpError(400,'邮件通知尚未启用，请关闭邮件选项后提交。');
  const contentHash=digest(stable({profile,contact}));
  for(let attempt=0;attempt<12;attempt++) {
    const previous=await store.get('submission:'+id);
    if(previous&&!equal(previous.owner_hash,hash))throw new HttpError(404,'记录不存在或访问凭证无效。');
    const duplicate=previous?.entries.find(e=>e.request_id===requestId);
    if(duplicate) {
      if(duplicate.content_hash!==contentHash)throw new HttpError(409,'该提交编号已用于另一份回答，请重新提交。');
      return {submission_id:id,revision:duplicate.revision,job:await ensureJob(store,previous,duplicate),duplicate:true};
    }
    const latest=previous?.entries.at(-1);
    if(!previous&&!await store.consume('budget:submissions:'+day(),limit('DAILY_SUBMISSION_LIMIT',100)))throw new HttpError(429,'今日收集上限已达到，请稍后重试。');
    if(latest&&latest.content_hash===contentHash&&!body.regenerate)return {submission_id:id,revision:latest.revision,job:await ensureJob(store,previous,latest),duplicate:true};
    if((previous?.entries.length||0)>=30)throw new HttpError(429,'此申请档案已达到30次修订上限，请稍后重试。');
    const entry={revision:(latest?.revision||0)+1,job_id:randomUUID(),request_id:requestId,content_hash:contentHash,profile,contact,consent:{version:'collection.v1',data_processing:true,profile_confirmed:true,at:now()},created_at:now()};
    entry.acquisition={...acquisition,submission_id:id,profile_revision:entry.revision,created_at:entry.created_at};
    const record={id,owner_hash:hash,created_at:previous?.created_at||now(),entries:[...(previous?.entries||[]),entry]};
    await store.add('submissions',id,Date.parse(entry.created_at));
    if(await store.cas('submission:'+id,previous,record))return {submission_id:id,revision:entry.revision,job:await ensureJob(store,record,entry),duplicate:false};
  }
  throw new HttpError(409,'同时提交较多，请稍后重试。');
}

export async function setJob(store,id,patch) {
  for(let i=0;i<12;i++) {const previous=await store.get('job:'+id);if(!previous)throw Error('任务不存在。');const next={...previous,...patch,updated_at:now()};if(await store.cas('job:'+id,previous,next))return next;}
  throw Error('任务状态更新冲突。');
}

async function notify(store,job,entry) {
  if(!entry.contact.notify)return;
  try {
    if(!platformStatus().email_ready)throw Error('邮件服务尚未配置。');
    const base=new URL(process.env.PUBLIC_BASE_URL);
    if(base.protocol!=='https:')throw Error('报告邮件需要 HTTPS 网站地址。');
    const link=new URL('/report.html',base);link.hash=new URLSearchParams({id:job.submission_id,key:reportToken(job.submission_id),job:job.id}).toString();
    const res=await fetch('https://api.resend.com/emails',{method:'POST',headers:{Authorization:`Bearer ${process.env.RESEND_API_KEY}`,'Content-Type':'application/json','Idempotency-Key':'baoyan-'+job.id},body:JSON.stringify({from:process.env.MAIL_FROM,to:[entry.contact.email],subject:'你的保研推荐报告已生成',text:`你的报告已生成。请使用专属链接查看，勿公开转发：\n${link.href}\n\n报告比较研究契合与能力准备，招生安排由你联系导师了解。`}),signal:AbortSignal.timeout(15000)});
    if(!res.ok)throw Error('通知发送失败，可继续在网站查看报告。');
    await setJob(store,job.id,{notification:{status:'sent',sent_at:now()}});
  }catch {await setJob(store,job.id,{notification:{status:'failed',message:'邮件未送达，报告仍可在网站查看；可稍后重试通知。'}});}
}

export async function runJob(id,{store=getStore(),recommender=recommend}={}) {
  identifier(id);
  const existing=await store.get('job:'+id);
  if(!existing||terminal.has(existing.status)){await store.remove('queue',id);return existing;}
  const lease={acquired_at:now(),nonce:randomUUID()};
  if(!await store.create('lease:'+id,lease,20*60000))return existing;
  try {
    const record=await store.get('submission:'+existing.submission_id),entry=record?.entries.find(e=>e.job_id===id);
    if(!entry)throw Error('找不到此任务对应的画像版本。');
    const demo=process.env.DEMO_MODE==='true';
    if(!demo&&!platformStatus().recommendation_ready){return await setJob(store,id,{status:'blocked',message:'资料已保存。导师推荐服务暂不可用，你的申请档案已安全保存，可稍后重试。'});}
    if(!await store.consume('budget:reports:'+day(),limit('DAILY_REPORT_LIMIT',20)))throw Error('今日报告生成上限已达到，请明日重试。');
    const report=await recommender(entry.profile,{demo,progress:(status,message)=>setJob(store,id,{status,message}),reserve:kind=>store.consume('budget:'+kind+':'+day(),limit(kind==='search'?'DAILY_SEARCH_LIMIT':'DAILY_RECOMMEND_MODEL_LIMIT',kind==='search'?80:20))});
    const job=await setJob(store,id,{status:'complete',message:report.candidates.length?'报告已生成，请查看并反馈':'检索已完成，暂缺充分候选，请查看待补充项',report:{...report,profile_revision:entry.revision,application_year:entry.profile.student_profile.background.entry_year||null,generated_at:now()}});
    await notify(store,job,entry);
    return await store.get('job:'+id);
  }catch(e){return await setJob(store,id,{status:'failed',message:e instanceof Error?e.message:'推荐失败，请重试。'});}
  finally{await store.remove('queue',id);await store.release('lease:'+id,lease);}
}

export async function retryJob(record,jobId,{store=getStore(),notificationOnly=false}={}) {
  const job=await store.get('job:'+identifier(jobId));
  if(!job||job.submission_id!==record.id)throw new HttpError(404,'任务不存在。');
  const entry=record.entries.find(e=>e.job_id===jobId);
  if(notificationOnly){if(job.status!=='complete')throw new HttpError(409,'报告尚未完成。');await notify(store,job,entry);return await store.get('job:'+jobId);}
  if(!terminal.has(job.status)||job.status==='complete')throw new HttpError(409,'仅失败或待配置任务可重试。');
  const lease=await store.get('lease:'+jobId);
  if(lease&&Date.now()-Date.parse(lease.acquired_at)<20*60000)throw new HttpError(409,'请稍后重试，后台任务正在结束。');
  await setJob(store,jobId,{status:'queued',message:'已重新排队'});await store.add('queue',jobId);return await store.get('job:'+jobId);
}

export async function addFeedback(record,body,{store=getStore()}={}) {
  const job=await store.get('job:'+identifier(body.job_id));
  if(!job||job.submission_id!==record.id||job.status!=='complete')throw new HttpError(400,'请对已完成的报告提交反馈。');
  if(!Number.isInteger(body.rating)||body.rating<1||body.rating>5)throw new HttpError(400,'请选择1到5分。');
  if(body.comment!=null&&(typeof body.comment!=='string'||body.comment.length>3000))throw new HttpError(400,'反馈请控制在3000字以内。');
  const id=identifier(body.feedback_id),feedback={id,submission_id:record.id,job_id:job.id,profile_revision:job.revision,rating:body.rating,comment:body.comment||'',created_at:now()};
  const previous=await store.get('feedback:'+id);
  if(previous&&(previous.submission_id!==record.id||previous.job_id!==job.id))throw new HttpError(409,'请刷新页面后重新反馈。');
  await store.create('feedback:'+id,feedback);await store.add('feedback',id);return {saved:true};
}

export async function dispatchJob(id,origin) {
  if(process.env.LOCAL_DEV==='true'&&!process.env.NETLIFY){setImmediate(()=>runJob(id).catch(()=>{}));return true;}
  if(!process.env.WORKER_SECRET||!process.env.PUBLIC_BASE_URL)return false;
  const base=new URL(process.env.PUBLIC_BASE_URL);
  if(base.protocol!=='https:')return false;
  try {const r=await fetch(new URL('/.netlify/functions/recommend-background',base),{method:'POST',headers:{Authorization:`Bearer ${process.env.WORKER_SECRET}`,'Content-Type':'application/json'},body:JSON.stringify({job_id:id}),signal:AbortSignal.timeout(8000)});return r.ok;}catch{return false;}
}

export async function platformRoute(request,name,{storeFactory=getStore,dispatch=dispatchJob}={}) {
  if(name==='platform-status'){if(request.method!=='GET')throw new HttpError(405,'仅支持读取。');return Response.json(platformStatus());}
  if(name==='demo-profile') {if(request.method!=='GET')throw new HttpError(405,'仅支持读取。');if(process.env.DEMO_MODE!=='true')throw new HttpError(404,'演示模式未启用。');return Response.json({profile:demoProfile()});}
  const store=storeFactory(),url=new URL(request.url),token=bearer(request);
  if(name==='admin') {
    if(!process.env.ADMIN_TOKEN||!equal(token,process.env.ADMIN_TOKEN))throw new HttpError(401,'管理员凭证无效。');
    if(request.method!=='GET')throw new HttpError(405,'仅支持读取。');
    const ids=await store.list('submissions',100,true),records=[];
    for(const id of ids){const r=await store.get('submission:'+id);if(!r)continue;const {owner_hash,...safe}=r;const entries=[];for(const entry of safe.entries){const job=await ensureJob(store,r,entry);entries.push({...entry,job});}records.push({...safe,entries});}
    const feedback=[];for(const id of await store.list('feedback',500,true)){const f=await store.get('feedback:'+id);if(f)feedback.push(f);}
    return Response.json({records,feedback,limits:{reports:limit('DAILY_REPORT_LIMIT',20),search:limit('DAILY_SEARCH_LIMIT',80),recommend_model:limit('DAILY_RECOMMEND_MODEL_LIMIT',20),all_ai:limit('DAILY_AI_CALL_LIMIT',200)},usage:{reports:await store.get('budget:reports:'+day())||0,search:await store.get('budget:search:'+day())||0,recommend_model:await store.get('budget:model:'+day())||0,all_ai:await store.get('budget:all_ai:'+day())||0}});
  }
  if(name==='submissions'&&request.method==='POST') {
    const body=await readJSON(request),result=await submit(body,token,{store});
    const dispatched=!terminal.has(result.job.status)&&await dispatch(result.job.id,url.origin);
    return Response.json({...result,dispatched},{status:result.duplicate?200:201});
  }
  const record=await authorizedRecord(store,url.searchParams.get('id'),token,request.method!=='GET'&&name!=='feedback');
  if(name==='agent-profile'&&request.method==='GET') {
    const requested=url.searchParams.get('revision');
    const entry=requested?record.entries.find(e=>e.revision===Number(requested)):record.entries.at(-1);
    if(!entry)throw new HttpError(404,'画像版本不存在。');
    const result=entry.acquisition||acquireProfile(entry.profile,{submission_id:record.id,profile_revision:entry.revision,at:entry.created_at});
    return Response.json({...result,latest_revision:record.entries.at(-1).revision,job_id:entry.job_id});
  }
  if(name==='submissions'&&request.method==='GET') {
    const entries=[];for(const e of record.entries)entries.push({revision:e.revision,created_at:e.created_at,job:await ensureJob(store,record,e)});
    return Response.json({id:record.id,latest_revision:record.entries.at(-1).revision,entries});
  }
  if(name==='feedback'&&request.method==='POST')return Response.json(await addFeedback(record,await readJSON(request),{store}));
  if(name==='retry'&&request.method==='POST') {
    const body=await readJSON(request),job=await retryJob(record,body.job_id,{store,notificationOnly:body.notification_only===true});
    if(body.notification_only!==true)await dispatch(job.id,url.origin);
    return Response.json({job});
  }
  throw new HttpError(405,'请求方法不支持。');
}
async function readJSON(request) {
  if(!request.headers.get('content-type')?.startsWith('application/json'))throw new HttpError(415,'请使用 JSON 提交。');
  const origin=request.headers.get('origin');if(origin&&origin!==new URL(request.url).origin)throw new HttpError(403,'请求来源不匹配。');
  const text=await request.text();if(text.length>220000)throw new HttpError(413,'提交内容过大。');
  let parsed;try{parsed=JSON.parse(text);}catch{throw new HttpError(400,'JSON 格式无效。');}
  if(!parsed||typeof parsed!=='object'||Array.isArray(parsed))throw new HttpError(400,'提交内容必须为 JSON 对象。');
  return parsed;
}
