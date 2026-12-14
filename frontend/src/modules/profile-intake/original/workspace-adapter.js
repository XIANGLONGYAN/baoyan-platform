'use strict';
// Workspace presentation and persistence. Question options, cleaning and validation stay upstream.
let workspaceSnapshotTimer=null,workspaceRenderedStep=null,workspaceRestoring=true;
let workspaceCurrentResume=window.__workspace.currentResume,workspaceReplacing=false,workspaceParsing=false;
const workspaceBaseRender=render;
const workspaceRequest=requestAPI;
requestAPI=async function(url,body){
  const source=state,result=await workspaceRequest(url,body);
  if(state!==source)throw Error('答案已清空，本次处理已取消。');
  return result;
};
function workspaceSnapshot(){
  const snapshot=structuredClone(state);
  for(const key of ['collection','notification','collection_confirmation','collection_consent','collection_error'])delete snapshot[key];
  return {questionnaire:snapshot,page,completion:{is_complete:payload().completion.is_complete}};
}
function workspacePost(type,snapshot=workspaceSnapshot()){parent.postMessage({type,channel:window.__workspace.channel,state:snapshot},window.__workspace.origin);}
function workspaceEmit(){clearTimeout(workspaceSnapshotTimer);workspaceSnapshotTimer=setTimeout(()=>workspacePost('yanlu-original-snapshot'),100);}
save=function(){
  if(state.review?.signature!==profileSignature())state.review=undefined;
  if(d('interests').ai?.source!==sourceSignature()&&d('interests').ai)d('interests').ai.confirmed=false;
  workspaceEmit();
};
function workspaceRestore(snapshot){
  const value=snapshot?.questionnaire||snapshot;
  if(!value||typeof value!=='object'||!value.data)return;
  state={v:6,data:{},feedback:{},resume:{},...structuredClone(value)};
  for(const key of ['collection','notification','collection_confirmation','collection_consent','collection_error'])delete state[key];
  page=Number.isInteger(snapshot.page)?Math.min(17,Math.max(-1,snapshot.page)):-1;
  pendingDraft=null;portraitAttempt=state.analysis?.source===profileSignature()?profileSignature():null;
  render();workspaceEmit();
}
// Keep instructions that affect the answer's meaning and live feedback.
const workspaceNotes=new Map([
  ['你未把导师身份作为初筛依据，本题可直接跳过。','可直接跳过'],
  ['严格限制会排除相关但未选出的方向。探索线索和未确认的 AI 建议不算允许方向。','未选方向将被排除，请确认'],
  ['相关回答已更改，摘要需要重新核对；对话原文仍会保留在导出文件中。','回答已更新，请重新确认摘要'],
  ['摘要尚待核对。即使稍后再确认，你已经说过的目标也会保留在导出对话中。','请确认或修改摘要'],
  ['不使用材料识别也可以直接保存这段原话。请至少写 10 个字，说明自己的工作与结果。','至少 10 字：自己的工作与结果'],
  ['请选择与你想了解的领域相符的一项：','选择一个领域'],
  ['请选择一个想了解的学科。','选择一个学科'],
]);
note=function(parent,text){
  if(text.startsWith('已确认：')){el('p',parent,'已填入所选内容。','service-status');return;}
  const short=workspaceNotes.get(text);
  if(short)el('p',parent,short,'note');
  else if(text===resumeNotice||text===d('transition').catalog_error||/^(正在|已填入|已确认：|已整理|本次提取|没有新增|解析失败|处理超时|回答已变化)/.test(text))el('p',parent,text,'service-status');
};
renderModelUsage=function(){};
const workspaceHints={application:'可多选',path:'可多选',goal:'可多选',english:'可多选',experience:'',skills:'选填',
  interests:'',methods:'可多选',transition:'本专业与相近领域不算跨专业',career:'可多选',priorities:'可多选并排序',
  guidance:'选填，可多选并排序',location:'',strategy:'',constraints:'',materials:'选填',supplement:'选填',background:''};
for(const q of questions)q[2]=workspaceHints[q[0]]||'';
async function workspaceParseCurrent(){
  if(workspaceParsing)return;
  state.ai_consent=true;
  const source=state;
  workspaceParsing=true;render();
  try{
    const file=await window.__workspaceCall('current-resume',{file_id:workspaceCurrentResume.id}),ext=file.name.split('.').pop().toLowerCase();
    let text='';
    if(ext==='txt')text=await file.text();
    else if(ext==='pdf')text=await readPDFText(file);
    else if(ext==='docx'){
      const zip=await JSZip.loadAsync(file),xml=await zip.file('word/document.xml')?.async('string');
      if(!xml)throw Error('Word 文件无法读取，请换一份简历。');
      const doc=new DOMParser().parseFromString(xml,'application/xml');
      text=[...doc.getElementsByTagName('w:p')].map(x=>x.textContent).join('\n');
    }else throw Error('请使用 PDF、Word 或 TXT 简历。');
    if(state!==source)throw Error('答案已清空，本次提取已取消。');
    const result=await requestAPI('/api/parse-resume',{files:[{filename:file.name,text:text.slice(0,45000)}]});
    if(state!==source)return;
    resumeCandidate=result.facts;resumePicked=new Set();state.resume??={};
    Object.assign(state.resume,{uploaded:true,parsed:true,file_name:file.name,pending_files:[file.name]});
    resumeNotice='提取完成，勾选的才会填入。';save();
  }catch(error){resumeNotice=error.message||'提取失败，请重试。';}
  finally{workspaceParsing=false;render();}
}
let workspaceIntroMode='upload';
async function workspaceParseInput(file,text){
  if(workspaceParsing)return;
  const source=state;workspaceParsing=true;state.ai_consent=true;render();
  try{
    let body;
    if(file){
      if(file.size>5*1024*1024)throw Error('请选择一份不超过 5 MB 的简历。');
      const ext=file.name.split('.').pop().toLowerCase();
      if(ext==='txt')text=await file.text();
      else if(ext==='pdf')text=await readPDFText(file);
      else if(ext==='docx'){
        const zip=await JSZip.loadAsync(file),xml=await zip.file('word/document.xml')?.async('string');
        if(!xml)throw Error('Word 文件无法读取，请换一份简历。');
        const doc=new DOMParser().parseFromString(xml,'application/xml');
        text=[...doc.getElementsByTagName('w:p')].map(x=>x.textContent).join('\n');
      }else throw Error('请使用 PDF、Word 或 TXT 简历。');
      body={files:[{filename:file.name,text:text.slice(0,45000)}]};
    }else{
      if(!text?.trim())throw Error('请先粘贴文字介绍。');
      body={text};
    }
    if(state!==source)return;
    const result=await requestAPI('/api/parse-resume',body);
    if(state!==source)return;
    resumeCandidate=result.facts;resumePicked=new Set();state.resume??={};
    Object.assign(state.resume,{uploaded:!!file,parsed:true,pending_files:file?[file.name]:[]});
    resumeNotice='提取完成，勾选的才会填入。';save();
  }catch(error){if(state===source)resumeNotice=error.message||'提取失败，请重试。';}
  finally{workspaceParsing=false;render();}
}
// One hidden file input serves every upload entry, so the page shows a single 上传简历 button.
function workspaceFileInput(){
  let input=document.getElementById('workspace-resume-file');
  if(!input){
    input=document.createElement('input');input.id='workspace-resume-file';input.type='file';input.accept='.pdf,.docx,.txt';
    input.setAttribute('aria-label','上传个人材料');input.style.cssText='position:fixed;top:0;left:0;width:1px;height:1px;opacity:0;pointer-events:none';
    input.onchange=()=>{const file=input.files?.[0];if(file){workspaceIntroMode='upload';workspaceReplacing=true;void workspaceParseInput(file);}setTimeout(()=>{input.value='';},0);};
    document.body.append(input);
  }
  input.disabled=workspaceParsing;
  return input;
}
intro=function(root){
  el('h2',root,'从哪里开始？');
  const picker=workspaceFileInput();
  const tabs=el('div',root,undefined,'toolbar intro-options');
  const upload=btn(tabs,workspaceParsing&&workspaceIntroMode==='upload'?'正在提取…':'上传简历',()=>{
    workspaceIntroMode='upload';
    if(workspaceCurrentResume&&!workspaceReplacing)render();else picker.click();
  });
  upload.setAttribute('aria-pressed',String(workspaceIntroMode==='upload'));upload.disabled=workspaceParsing;
  const text=btn(tabs,'粘贴文字介绍',()=>{workspaceIntroMode='text';render();});
  text.setAttribute('aria-pressed',String(workspaceIntroMode==='text'));text.disabled=workspaceParsing;
  btn(tabs,'跳过，开始填写',()=>{page=0;render();}).disabled=workspaceParsing;
  if(workspaceIntroMode==='text'){
    state.resume??={};field(root,state.resume,'manual_text','文字介绍','textarea');
    btn(root,workspaceParsing?'正在提取…':'识别文字',()=>workspaceParseInput(null,state.resume.manual_text),'primary').disabled=workspaceParsing;
  }else if(workspaceCurrentResume&&!workspaceReplacing){
    el('p',root,workspaceCurrentResume.filename);
    const actions=el('div',root,undefined,'toolbar');
    btn(actions,workspaceParsing?'正在提取…':'用当前简历',workspaceParseCurrent,'primary').disabled=workspaceParsing;
    btn(actions,'替换',()=>picker.click()).disabled=workspaceParsing;
  }
  if(resumeNotice)el('p',root,resumeNotice,'service-status');
  if(resumeCandidate){el('p',root,'勾选的才会填入','note');previewResume(root);}
};
submitCollection=async function(){
  if(collectionBusy)return;
  collectionBusy=true;state.collection_error='';render();
  try{await window.__workspaceCall('confirm',{profile:payload(),state:workspaceSnapshot()});}
  catch(error){state.collection_error=error.message||'保存失败，请重试。';}
  finally{collectionBusy=false;render();}
};
Object.assign(labels,{direction_conversation:'方向对话',messages:'对话',role:'发言者',pending_user_answer:'待发送回答',pending_ai_summary:'待确认摘要',confirmed_direction_summary:'已确认方向摘要'});
render=function(){
  const changed=workspaceRenderedStep!==null&&workspaceRenderedStep!==page;
  workspaceBaseRender();document.body.dataset.step=String(page);
  const progress=page===-1?'开始':`${[...groups].reverse().find(([,start])=>page>=start)?.[0]||'问卷'} · 第 ${page+1}/18 题`;
  $('#chapter-toggle').textContent=progress;$('#position').textContent=progress;
  [...$('#stages').children].forEach((button,index)=>{button.dataset.number=String(index).padStart(2,'0');});
  if(changed)$('#question').scrollTop=0;
  if(window.innerWidth>820)$('#chapters').open=true;else if(changed)$('#chapters').open=false;
  $('#stages').lastElementChild.remove();
  $('#actions').hidden=false;
  $('#next').textContent=page===-1?'开始填写':page===17?'保存':'下一步';
  document.getElementById('review-profile')?.remove();
  if(page===17){
    const review=btn($('#actions'),'和研路核对',()=>{
      if(!collectionBusy)workspacePost('yanlu-review-profile',{profile:payload(),state:workspaceSnapshot()});
    });
    review.id='review-profile';
    $('#next').before(review);
  }
  $('#next').onclick=()=>{
    if(page===17){void submitCollection();return;}
    // A question may be skipped: its answers stay as they are and the next page opens.
    page++;render();
  };
  // Secondary questions keep their original fields and branch conditions, collapsed by default.
  if(page>=0&&!['background','experience'].includes(questions[page][0])){
    const first=$('#question').querySelector(':scope > .options');
    if(first?.nextElementSibling){
      const key=questions[page][0]+':followup',wrapper=document.createElement('details'),summary=document.createElement('summary');
      summary.textContent='进一步填写';
      // Once an answer above is chosen, its follow-up questions open by themselves; the user's own toggle wins afterwards.
      if(!(key in view.expanded)&&first.querySelector('input:checked'))view.expanded[key]=true;
      wrapper.open=!!view.expanded[key];
      wrapper.ontoggle=()=>{view.expanded[key]=wrapper.open;};
      while(first.nextSibling)wrapper.append(first.nextSibling);
      first.after(wrapper);wrapper.prepend(summary);
    }
  }
  if(state.collection_error)$('#error').textContent=state.collection_error;
  for(const small of document.querySelectorAll('.small'))if(small.textContent==='目前只选择了一项，无需再次选择首选。')small.remove();
  workspaceRenderedStep=page;
  if(changed&&!workspaceRestoring)workspacePost('yanlu-original-autosave');
  workspaceEmit();
};
window.__workspaceGetSnapshot=workspaceSnapshot;
window.__workspaceGetPayload=()=>payload();
addEventListener('message',event=>{
  if(event.source!==parent||event.origin!==window.__workspace.origin||event.data?.channel!==window.__workspace.channel||event.data?.type!=='yanlu-original-command')return;
  const message=event.data;
  if(message.action==='restore')workspaceRestore(message.state);
  if(message.action==='snapshot')workspaceEmit();
  if(message.action==='download')workspacePost('yanlu-original-download');
  if(message.action==='save')void submitCollection();
  if(message.action==='clear'){
    state={v:6,data:{},feedback:{},resume:{}};pendingDraft=null;page=-1;resumeCandidate=null;resumePicked=new Set();resumeNotice='';
    workspaceReplacing=false;workspaceIntroMode='upload';view.expanded={};render();workspacePost('yanlu-original-autosave');
  }
  if(message.action==='current-resume')workspaceCurrentResume=message.resume;
});
apiReady=window.__workspace.ai?.ready===true;runtimeAPI.model=window.__workspace.ai?.requested_model||runtimeAPI.model;
collectionPlatform={collection_ready:true,email_ready:false,mode:'live'};
if(window.__workspace.state)workspaceRestore(window.__workspace.state);else{page=-1;render();}
workspaceRestoring=false;
document.addEventListener('change',event=>{
  const input=event.target;if(!(input instanceof HTMLInputElement)||input.type!=='file')return;
  const file=[...(input.files||[])].find(f=>/\.(pdf|docx|txt)$/i.test(f.name));
  if(file)parent.postMessage({type:'yanlu-original-resume',channel:window.__workspace.channel,file},window.__workspace.origin);
});
document.addEventListener('click',event=>{const anchor=event.target.closest?.('a');if(anchor?.getAttribute('href')==='./')event.preventDefault();});
