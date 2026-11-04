import { profileIssues, sections } from './profile-contract.mjs';

// Product layer. Questionnaire values remain the same across older drafts.
const accessibleField=field;
field=function(parent,o,key,label,type='text',options=[],rerender=false){const input=accessibleField(parent,o,key,label,type,options,rerender);input.setAttribute('aria-label',displayLabels[label]||label);return input;};
function aiConsent(parent){return collectionCheck(parent,'使用智能辅助（可选）：同意由 DeepSeek 处理相关回答，完成后自动生成申请建议',state.ai_consent===true,value=>{state.ai_consent=value;save();render();});}
const intakeRequest=requestAPI;
requestAPI=async function(url,body){if(!state.ai_consent)throw Error('使用智能辅助前，请先同意相关资料由 DeepSeek 处理。你也可以直接手动填写。');return intakeRequest(url,body);};
Object.assign(labels,{languages:'外语能力',self_assessed_abilities:'能力自评',cross_scope:'跨专业意向',target_discipline:'目标学科',selection_source:'学科选择依据',group:'学科门类',future_goal:'未来目标',custom_topic:'具体方向',accepted_topics:'可接受方向',direction_strength:'方向接受范围',preferred_regions:'优先地区',excluded_regions:'希望避开的地区',other_regions:'其他地区态度',confirmed_fields:'已确认材料信息',additional_activities:'其他探索活动'});
const intakeClean=clean;
clean=function(key){const c=intakeClean(key);if(key==='constraints'&&c.mode==='有必须满足的条件')for(const name of Object.keys(c.hard_constraints))if(c.hard_constraints[name]===true)c.hard_constraints[name]={description:d(key).requirements?.[name]||null};return c;};
const intakeQuestion=renderQuestion;
renderQuestion=function(root,key){
  intakeQuestion(root,key);const o=d(key);
  if(['transition','interests','experience'].includes(key)&&apiReady===true){const consent=el('details',root);el('summary',consent,'智能辅助与资料处理');aiConsent(consent);}
  if(key==='experience'&&o.status==='有相关经历或成果'&&!o.projects?.length){
    if(state.resume.uploaded)field(root,o,'manual_story','用自己的话说明：做了什么、自己负责什么、有何结果','textarea');
    note(root,'不使用材料识别也可以直接保存这段原话。请至少写 10 个字，说明自己的工作与结果。');
  }
  if(key==='constraints'&&o.mode==='有必须满足的条件'){
    o.requirements??={};for(const name of o.selected||[])if(['必须支持专业实践或实习','必须有明确资助','其他条件稍后补充'].includes(name)){field(root,o.requirements,name,name==='其他条件稍后补充'?'其他必须满足的条件':name+' · 具体要求','textarea');}
  }
  if(key==='english')extra(root,'补充或更正考试记录（选填）',panel=>{
    o.exams??={};field(panel,o,'exam_to_add','添加考试类型','select',['四级','六级','雅思','托福','GRE','其他考试']);
    btn(panel,'添加考试记录',()=>{if(!o.exam_to_add){$('#error').textContent='请先选择考试类型。';return;}o.exams[o.exam_to_add]??={status:'成绩待出'};if(o.exam_to_add!=='其他考试')o.selected=[...new Set([...(o.selected||[]).filter(x=>x!=='暂无可补充信息'),'英语'])];save();render();});
    for(const [type,exam] of Object.entries(o.exams)){const item=box(panel,type);if(type==='其他考试')field(item,exam,'name','考试名称');field(item,exam,'status','成绩状态','select',['已出成绩','成绩待出','记不清，稍后补充'],true);if(exam.status==='已出成绩'){if(type==='GRE'){field(item,exam,'verbal','Verbal','number');field(item,exam,'quantitative','Quantitative','number');field(item,exam,'writing','Analytical Writing','number');}else{field(item,exam,'score',type+'总成绩','number');if(type==='托福')field(item,exam,'scale','托福计分制','select',['120分制','6分制','不清楚']);if(type==='其他考试')field(item,exam,'scale','考试计分制');}}field(item,exam,'date','考试日期（选填）','date');btn(item,'删除'+type+'记录',()=>{delete o.exams[type];save();render();},'link');}
  });
};
const beforeIntakeValidation=validate;
validate=function(key){
  if(key==='experience'&&d(key).status==='有相关经历或成果'&&!d(key).projects?.length&&typeof d(key).manual_story==='string'&&d(key).manual_story.trim().length>=10)return '';
  const previous=beforeIntakeValidation(key);if(previous)return previous;
  const raw=Object.fromEntries(questions.map(([k])=>[k,clean(k)]));
  return profileIssues(raw).find(x=>x.field===key)?.message||'';
};

const materialIntro=intro;
intro=function(root){
  const hero=el('section',root,undefined,'welcome');
  el('p',hero,'RESEARCH PROFILE','eyebrow');
  el('h1',hero,'研究画像');
  el('p',hero,'整理你的经历与研究志向，建立一份属于你的申请画像。方向还不明确，也可以从这里开始。','welcome-copy');
  const stats=el('div',hero,undefined,'welcome-stats');
  for(const [n,t] of [['18','个核心问题'],['全学科','支持跨专业探索'],['由你确认','每一项申请偏好']]){const item=el('div',stats);el('strong',item,n);el('span',item,t);}
  if(apiReady===true)aiConsent(hero);
  const actions=el('div',hero,undefined,'toolbar');
  btn(actions,'开始建立申请画像  →',()=>{page=0;save();render();window.scrollTo({top:0,behavior:'smooth'});},'primary');
  btn(actions,'用已有材料辅助填写',()=>{upload.open=true;upload.scrollIntoView({behavior:'smooth',block:'start'});});
  const route=el('div',hero,undefined,'journey');
  for(const [n,title,copy] of [['01','梳理背景','经历、能力与申请进展'],['02','表达偏好','方向、方法与个人底线'],['03','确认画像','核对后保存，随时查看']]){const item=el('div',route);el('small',item,n);el('h3',item,title);el('p',item,copy);}
  const upload=el('details',root,undefined,'material-entry');
  upload.open=!!resumeCandidate||!!resumeNotice||!!state.resume?.manual;
  el('summary',upload,'已有简历或作品材料？减少重复填写');
  const material=el('div',upload);materialIntro(material);
  const materialConsent=material.querySelector('.save input');if(materialConsent)materialConsent.addEventListener('change',()=>{state.ai_consent=materialConsent.checked;save();});
  material.querySelector('h2')?.remove();
  for(const button of material.querySelectorAll('button'))if(button.textContent==='识别材料')button.disabled=apiReady!==true;
  if(apiReady!==true)note(material,'材料识别暂不可用，你仍可直接填写完整问卷。');
  note(root,'你可以跳过选填题。不确定的信息会保留为未知，只有你明确确认的底线才会作为硬性条件。');
};

function goQuestion(key){page=questions.findIndex(([k])=>k===key);save();render();window.scrollTo({top:0,behavior:'smooth'});}
function reviewCard(root,title,text,keys){const card=el('article',root,undefined,'portrait-card');el('h3',card,title);el('p',card,text||'暂未补充');const links=el('div',card,undefined,'card-links');for(const key of keys)btn(links,'修改'+(sections.find(x=>x[0]===key)?.[1]||''),()=>goQuestion(key),'link');return card;}
function join(v,fallback='暂未确定'){return Array.isArray(v)&&v.length?v.join('、'):fallback;}

review=function(root){
  const p=payload(),s=p.student_profile,b=s.background,i=s.interests;
  el('p',root,'YOUR APPLICATION PROFILE','eyebrow');el('h2',root,'画像核对');
  note(root,'下面是你亲自填写和确认的信息。核对后保存，后续推荐会以这份画像为依据。');
  if(!p.completion.is_complete){const gaps=el('section',root,undefined,'attention');el('h3',gaps,'还有 '+p.completion.needs_review.length+' 项需要核对');for(const gap of p.completion.needs_review)btn(gaps,gap.question+' · '+gap.reason,()=>goQuestion(gap.field),'link');}
  const grid=el('div',root,undefined,'portrait-grid');
  reviewCard(grid,'学习与申请背景',[b.school,b.major,b.entry_year?b.entry_year+' 年入学':null,b.qualification,b.rank&&b.cohort?'排名 '+b.rank+' / '+b.cohort:null,b.grade_value?'成绩 '+b.grade_value+'（'+b.grade_scale+'）':null].filter(Boolean).join(' · '),['background','path']);
  reviewCard(grid,'想研究的方向',[join(i.future_goal?.priority_domains,'方向尚在探索'),i.custom_topic,p.matching_policy?.mode].filter(Boolean).join('；'),['interests','methods']);
  reviewCard(grid,'选择导师时',[join(s.priorities.selected),s.location.mode==='全国均可'?'地区不限':join(s.location.preferred_regions,s.location.mode),s.strategy.strategy].filter(Boolean).join('；'),['priorities','location']);
  reviewCard(grid,'个人底线',s.constraints.mode==='暂无硬性条件'?'暂无硬性条件。其他选择均按偏好理解。':readable(s.constraints),['constraints']);
  const raw=el('details',root);el('summary',raw,'逐题核对全部回答');
  for(const answer of p.answers){const item=el('div',raw,undefined,'summary');el('strong',item,answer.question);el('pre',item,readable(answer.answer));btn(item,'修改回答',()=>goQuestion(answer.field),'link');}
  const ai=el('section',root,undefined,'analysis-panel');el('h3',ai,'能力准备');
  const a=currentAnalysis();
  if(apiReady===true)aiConsent(ai);
  if(a){note(ai,'以下由 AI 根据本次回答整理，可修改。申请范围仍需核实当年招生要求。');for(const[key,title]of analysisSections){const item=el('details',ai);item.open=key==='goals';el('summary',item,title);const input=field(item,a.sections[key],'analysis','分析内容（可修改）','textarea');input.rows=5;input.addEventListener('input',()=>{a.edited_sections=[...new Set([...a.edited_sections,key])];state.collection_confirmation=null;});}const regen=btn(ai,portraitBusy?'正在更新…':'重新分析',generatePortrait);regen.disabled=portraitBusy;}
  else if(apiReady===true){note(ai,portraitBusy?'正在根据你的回答整理申请建议…':'经你同意后，由 DeepSeek 根据本次问卷生成申请建议。原始回答始终保留。');const generate=btn(ai,portraitBusy?'正在分析…':'生成申请建议',generatePortrait);generate.disabled=portraitBusy||!p.completion.is_complete||!state.ai_consent;if(state.ai_consent&&!portraitBusy&&portraitAttempt!==profileSignature()&&p.completion.is_complete)queueMicrotask(()=>{if(page===18&&state.ai_consent)generatePortrait();});}
  else note(ai,'智能分析暂不可用。你可以核对并保存完整的原始画像，后续继续补充。');
  if(portraitError)el('p',ai,portraitError,'service-status');
  if(p.evidence_gaps?.length){const gaps=el('details',root);el('summary',gaps,'保留未知与待核实项 · '+p.evidence_gaps.length);for(const gap of p.evidence_gaps)el('p',gaps,gap,'note');}
  const panel=el('section',root,undefined,'submit-panel');panel.id='collection-panel';el('h3',panel,'确认与保存');
  if(state.collection?.return_to==='mentor')note(panel,'点击“确认保存并更新推荐”即确认本次修改，沿用已授权的资料处理方式，由 DeepSeek 基于新画像生成推荐并自动返回导师匹配。');
  else {
    collectionCheck(panel,'我已核对当前画像，未知和待核实信息已保留',p.completion.portrait_confirmed,checked=>{state.collection_confirmation=checked?collectionSignature():null;save();render();});
    collectionCheck(panel,'同意保存本次问卷与画像；使用智能功能时由 DeepSeek 处理相关资料',state.collection_consent===true,checked=>{state.collection_consent=checked;save();render();});
  }
  note(panel,'草稿由你决定是否保存在浏览器。提交后问卷、确认记录与画像版本将保存在本站；联网检索仅使用研究条件。专属档案链接包含访问凭证，请妥善保存。');
  state.notification??={notify:false,email:''};
  if(collectionPlatform.email_ready){collectionCheck(panel,'报告完成后邮件通知我（选填）',state.notification.notify,checked=>{state.notification.notify=checked;save();render();});if(state.notification.notify)field(panel,state.notification,'email','通知邮箱','email');}
  const send=btn(panel,collectionBusy?'正在保存…':state.collection?.return_to==='mentor'?'确认保存并更新推荐':state.collection?.job_id?'保存修订画像':'保存我的申请画像',submitCollection,'primary');send.disabled=collectionBusy||portraitBusy||!collectionPlatform.collection_ready;
  if(!collectionPlatform.collection_ready)note(panel,'保存服务暂不可用，请先下载备份，稍后重试。');
  if(state.collection?.job_id){const link=el('a',panel,'查看已保存的申请档案');link.href='profile.html#'+new URLSearchParams({id:state.collection.id,key:state.collection.token});if(state.collection.submitted_signature!==collectionSignature())note(panel,'当前回答有更新，保存后会建立新的画像版本。');}
  if(state.collection_error)el('p',panel,state.collection_error,'attention');
  const exports=el('details',root);el('summary',exports,'下载与备份');const tools=el('div',exports,undefined,'toolbar');btn(tools,'下载可读画像',()=>download('txt'));btn(tools,'下载结构化画像',()=>download('json'));
  extra(root,'填写过程中遇到困难？（选填）',panel=>{field(panel,state.feedback,'experience','填写体验','select',['很顺畅','基本顺畅','有些困难','难以完成']);field(panel,state.feedback,'comments','希望我们改进的地方','textarea');});
};

const productRender=render;
render=function(){
  productRender();
  document.body.dataset.step=String(page);
  const count=questions.filter(([k])=>!validate(k)).length;
  $('#position').textContent=page===-1?'申请画像 · 从这里开始':page===18?'最后一步 · 核对与保存':(sections.find(x=>x[0]===questions[page][0])?.[1]||'')+' · '+String(page+1).padStart(2,'0')+' / 18';
  $('#percent').textContent=page===-1?'':`已完成 ${count} / 18`;
  $('#bar').max=18;$('#bar').value=page===-1?0:count;
  $('#actions').hidden=page===-1;
  if(page===18)$('#next').textContent='返回检查';
  let n=0;for(const button of $('#stages').children){button.dataset.number=String(n+1).padStart(2,'0');button.setAttribute('aria-label',button.textContent);if(button.classList.contains('active')){button.setAttribute('aria-current','step');if(innerWidth<=820)button.scrollIntoView({block:'nearest',inline:'nearest'});}else button.removeAttribute('aria-current');n++;}
  for(const input of document.querySelectorAll('input[type=number]')){input.min=input.closest('label')?.textContent.includes('年份')?'2000':'0';input.step=input.closest('label')?.textContent.includes('Writing')?'0.5':'any';}
  for(const input of document.querySelectorAll('input[type=text],textarea'))if(!input.maxLength||input.maxLength<0)input.maxLength=input.tagName==='TEXTAREA'?6000:300;
  $('#question').setAttribute('aria-busy',String(collectionBusy||portraitBusy));
};
// Deep links restore a saved profile for editing only after proving ownership.
const restore=new URLSearchParams(location.hash.slice(1));
if(restore.has('edit')){
  const id=restore.get('id'),token=restore.get('key');
  history.replaceState(null,'',location.pathname);
  try{const response=await fetch('/api/agent-profile?id='+encodeURIComponent(id),{headers:{Authorization:'Bearer '+token}});const result=await response.json();if(!response.ok)throw Error(result.error);restoreConfirmedProfile(result,token,restore.get('return_to')==='mentor');}
  catch(e){render();$('#error').textContent='无法恢复档案：'+e.message;}
}
function restoreConfirmedProfile(result,token,returnToMentor=false){
  const raw=result.data.profile.raw_answers;
  if(!raw){render();$('#error').textContent='此版本没有可恢复的填写草稿，请下载档案后重新填写。';return;}
  state={v:6,data:raw,feedback:{},resume:{},flow_version:FLOW_VERSION,collection_consent:returnToMentor,collection:{id:result.submission_id,token,job_id:result.job_id,...(returnToMentor?{return_to:'mentor'}:{})}};pendingDraft=null;page=18;save();render();
}
const intakePayload=payload;
payload=function(){const p=intakePayload();p.raw_answers=structuredClone(state.data);p.processing_preferences={ai_assistance:state.ai_consent===true};return p;};
$('#remember').onchange=event=>{remember=event.target.checked;if(!remember){pendingDraft=null;try{localStorage.removeItem(STORAGE);}catch{$('#error').textContent='无法清除本机草稿，请在浏览器设置中清除本站数据。';}}else save();render();};
render();
