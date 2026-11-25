'use strict';
// Loaded after the original questionnaire layers; canonical answers stay in one payload.
let collectionPlatform={collection_ready:false,mode:'live',email_ready:false},collectionBusy=false;
const collectionBaseQuestion=renderQuestion,collectionBaseClean=clean,collectionBaseValidate=validate,collectionBasePayload=payload,collectionBaseRender=render;
renderQuestion=function(root,key){
  collectionBaseQuestion(root,key);
  if(key==='background'){
    const b=box(root,'申请信息');field(b,d(key),'entry_year','申请入学年份','number');
    field(b,d(key),'qualification','推免资格状态','select',['已确认获得','尚未确认，较有把握','处于边缘，需要争取','不了解规则','暂不具备，提前规划']);
    field(b,d(key),'rank_basis','排名口径（选填）','select',['专业成绩排名','专业综合排名','其他口径','口径待核实']);
  }
  if(key==='interests'&&d(key).clarity==='还没有想法'){
    note(root,'也可以从访谈、田野调查、作品创作或专业实践中探索研究兴趣。');
    extra(root,'补充人文社科与实践线索',b=>{d(key).explore??={};choices(b,d(key).explore,'additional_activities',['访谈与田野调查','设计、创作与表演','临床、教学或其他专业实践']);});
  }
};
clean=function(key){const c=collectionBaseClean(key);if(key==='background')Object.assign(c,pick(d(key),['entry_year','qualification','rank_basis']));return c;};
validate=function(key){
  if(key==='background'){
    const o=d(key);if(!o.school?.trim()||!o.major?.trim())return '请填写本科院校与专业。';
    if(!Number.isInteger(Number(o.entry_year))||Number(o.entry_year)<2000||Number(o.entry_year)>2100)return '请填写有效的申请入学年份，例如2027。';
    if(!o.qualification)return '请选择推免资格状态，不清楚也可以选择。';
    if(Boolean(o.grade_value)!==Boolean(o.grade_scale))return '请同时填写成绩和计分制，或均留空。';
  }
  return collectionBaseValidate(key);
};
function collectionSignature(){return JSON.stringify([questions.map(([k])=>clean(k)),state.portrait||{},currentAnalysis()?.sections||null]);}
payload=function(){const p=collectionBasePayload();p.schema_version='baoyan_student_profile.v1.0';p.questionnaire_version='intake.v1.0';p.completion.portrait_confirmed=state.collection_confirmation===collectionSignature();p.semantics.no_automatic_submission=true;p.semantics.submission='核对画像并同意后保存申请档案';return p;};
function collectionCredentials(){
  state.collection??={id:crypto.randomUUID(),token:Array.from(crypto.getRandomValues(new Uint8Array(32)),b=>b.toString(16).padStart(2,'0')).join('')};
  return state.collection;
}
function reportURL(credentials,jobId){return 'report.html#'+new URLSearchParams({id:credentials.id,key:credentials.token,...(jobId?{job:jobId}:{})});}
function collectionCheck(parent,text,checked,onchange){const label=el('label',parent,undefined,'option'),input=el('input',label);input.type='checkbox';input.checked=checked;input.onchange=()=>onchange(input.checked);el('span',label,text);return input;}
async function submitCollection(){
  if(collectionBusy)return;
  if(state.collection?.return_to==='mentor'&&state.collection_consent)state.collection_confirmation=collectionSignature();
  const p=payload();
  if(!p.completion.is_complete){state.collection_error='还有必填问题待补充，请查看上方待补充列表。';render();return;}
  if(!p.completion.portrait_confirmed||!state.collection_consent){state.collection_error='请先核对当前资料，并同意资料处理方式。';render();return;}
  const {exported_at,...submissionProfile}=p;
  const credentials=collectionCredentials(),signature=JSON.stringify([submissionProfile,collectionPlatform.email_ready?state.notification:null]);
  if(credentials.request_signature!==signature){credentials.request_id=crypto.randomUUID();credentials.request_signature=signature;}
  collectionBusy=true;state.collection_error='';save();render();
  try{
    const r=await fetch('/api/submissions',{method:'POST',signal:AbortSignal.timeout(25000),headers:{'Content-Type':'application/json',Authorization:'Bearer '+credentials.token},body:JSON.stringify({id:credentials.id,request_id:credentials.request_id,profile:p,contact:collectionPlatform.email_ready?state.notification:{notify:false},consent:{data_processing:true,profile_confirmed:true,ai_assistance:state.ai_consent===true}})});
    const result=await r.json();if(!r.ok)throw Error(result.error||'提交失败，请重试。');credentials.job_id=result.job.id;credentials.submitted_signature=collectionSignature();save();window.location.href=credentials.return_to==='mentor'
      ?'agent-demo.html#'+new URLSearchParams({submission_id:credentials.id,profile_key:credentials.token,profile_revision:result.revision})
      :'profile.html#'+new URLSearchParams({id:credentials.id,key:credentials.token,revision:result.revision});
  }catch(e){state.collection_error=e instanceof TypeError||['AbortError','TimeoutError','SyntaxError'].includes(e.name)?'网络暂不可用，当前页面的答案仍保留，请稍后重试或下载备份。':e.message||'提交暂未成功，请稍后重试。';}
  finally{collectionBusy=false;render();}
}
render=function(){collectionBaseRender();
  const privacy=document.querySelector('.privacy p');if(privacy)privacy.textContent='草稿仅在你选择保存时保存在当前浏览器。提交后将保存问卷和你确认的个人资料；使用智能功能时，相关内容交由 DeepSeek 处理。你可以不上传材料，也可以保留未知信息。';
};
Object.assign(labels,{entry_year:'申请入学年份',qualification:'推免资格状态',rank_basis:'排名口径'});
fetch('/api/platform-status').then(r=>r.json()).then(data=>{collectionPlatform=data;render();}).catch(()=>{});
render();
