'use strict';
// Workspace integration only. The preceding original scripts own all question logic.
let workspaceNotice='',workspaceSnapshotTimer=null,workspaceRenderedStep=null;
const workspaceBaseSave=save,workspaceBaseRender=render;
function workspaceSnapshot(){const snapshot=structuredClone(state);for(const key of ['collection','notification','collection_confirmation','collection_consent','collection_error'])delete snapshot[key];return {questionnaire:snapshot,page,remember};}
function workspaceEmit(){clearTimeout(workspaceSnapshotTimer);workspaceSnapshotTimer=setTimeout(()=>parent.postMessage({type:'yanlu-original-snapshot',channel:window.__workspace.channel,state:workspaceSnapshot()},window.__workspace.origin),150);}
save=function(){workspaceBaseSave();workspaceEmit();};
function workspaceRestore(snapshot){
  const value=snapshot?.questionnaire||snapshot;
  if(!value||typeof value!=='object'||!value.data)return;
  state={v:6,data:{},feedback:{},resume:{},...structuredClone(value)};delete state.collection;
  page=Number.isInteger(snapshot.page)?Math.min(18,Math.max(-1,snapshot.page)):-1;
  remember=snapshot.remember===true;$('#remember').checked=remember;
  pendingDraft=null;state.collection_confirmation=null;state.collection_consent=false;
  portraitAttempt=state.analysis?.source===profileSignature()?profileSignature():null;
  render();workspaceEmit();
}
submitCollection=async function(){
  if(collectionBusy)return;const p=payload();
  if(!p.completion.is_complete){state.collection_error='还有必填问题待补充，请查看上方待补充列表。';render();return;}
  if(!p.completion.portrait_confirmed||!state.collection_consent){state.collection_error='请先核对当前资料，并同意资料处理方式。';render();return;}
  collectionBusy=true;state.collection_error='';render();
  try{const result=await window.__workspaceCall('confirm',{profile:p,state:workspaceSnapshot()});window.__workspace.profileRevision=result.profile_revision;workspaceNotice='已保存到个人资料。';state.collection_confirmation=null;state.collection_consent=false;save();}
  catch(error){state.collection_error=error.message||'保存暂未成功，当前答案仍保留。';}
  finally{collectionBusy=false;render();}
};
render=function(){workspaceBaseRender();
  if(workspaceRenderedStep!==null&&workspaceRenderedStep!==page)parent.postMessage({type:'yanlu-original-scroll',channel:window.__workspace.channel},window.__workspace.origin);workspaceRenderedStep=page;
  const privacy=document.querySelector('.privacy p');if(privacy)privacy.textContent='本机草稿由你选择保存；也可从上方保存账号草稿。个人资料保存在当前登录账号下。使用智能功能前需同意由DeepSeek处理相关资料。';
  for(const paragraph of document.querySelectorAll('p'))if(paragraph.textContent.includes('专属档案链接包含访问凭证'))paragraph.textContent='确认后问卷、分析和个人资料保存在当前账号，只有本人能够读取。';
  const send=document.querySelector('#collection-panel button.primary');if(send&&!collectionBusy)send.textContent='保存到个人资料';
  if(workspaceNotice){const node=el('p',$('#question'),workspaceNotice,'service-status');node.setAttribute('role','status');}
  for(const anchor of document.querySelectorAll('a[href]'))if(anchor.getAttribute('href')?.startsWith('profile.html')){anchor.href='#';anchor.onclick=event=>{event.preventDefault();parent.postMessage({type:'yanlu-original-show-history',channel:window.__workspace.channel},window.__workspace.origin);};}
  workspaceEmit();
};
window.__workspaceGetSnapshot=workspaceSnapshot;
window.__workspaceGetPayload=()=>payload();
addEventListener('message',event=>{
  if(event.source!==parent||event.origin!==window.__workspace.origin||event.data?.channel!==window.__workspace.channel||event.data?.type!=='yanlu-original-command')return;
  if(event.data.action==='restore')workspaceRestore(event.data.state);
  if(event.data.action==='snapshot')workspaceEmit();
});
apiReady=window.__workspace.ai?.ready===true;runtimeAPI.model=window.__workspace.ai?.requested_model||runtimeAPI.model;
collectionPlatform={collection_ready:true,email_ready:false,mode:'live'};
if(window.__workspace.state)workspaceRestore(window.__workspace.state);else{page=-1;render();}
const workspaceResize=new ResizeObserver(()=>parent.postMessage({type:'yanlu-original-resize',channel:window.__workspace.channel,height:Math.max(600,document.body.scrollHeight,document.body.offsetHeight)},window.__workspace.origin));workspaceResize.observe(document.body);
const workspaceScroll=window.scrollTo.bind(window);window.scrollTo=function(options){if(options&&typeof options==='object'&&options.top===0)parent.postMessage({type:'yanlu-original-scroll',channel:window.__workspace.channel},window.__workspace.origin);workspaceScroll(options);};
// A resume chosen here is handed to the workspace, which also stores it as the current resume.
document.addEventListener('change',event=>{const input=event.target;if(!(input instanceof HTMLInputElement)||input.type!=='file')return;const file=[...(input.files||[])].find(f=>/\.(pdf|docx|txt)$/i.test(f.name));if(file)parent.postMessage({type:'yanlu-original-resume',channel:window.__workspace.channel,file},window.__workspace.origin);});
document.addEventListener('click',event=>{const anchor=event.target.closest?.('a');if(anchor?.getAttribute('href')==='./')event.preventDefault();});
