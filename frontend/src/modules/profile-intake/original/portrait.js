'use strict';
const analysisSections=[['background','背景竞争力',['background','english','experience']],['strengths','能力与优势',['experience','skills']],['goals','方向与目标',['interests','methods','path','career','priorities','guidance']],['application_range','建议申请范围',['background','application','constraints']],['contact_strategy','联系建议',['strategy','location','transition']],['uncertainties','待核实信息',['supplement','materials']]];
let portraitBusy=false,portraitAttempt=null,portraitError='';
function currentAnalysis(){return state.analysis?.source===profileSignature()&&state.analysis?.framework_version==='admissions-portrait.v1.1'&&state.analysis?.model_usage?.requested_model===runtimeAPI.model?state.analysis:null;}
async function generatePortrait(){
 if(portraitBusy)return;const signature=profileSignature();portraitBusy=true;portraitAttempt=signature;portraitError='';state.review=undefined;render();
 try{const p=payload();const result=await requestAPI('/api/analyze-profile',{student_profile:p.student_profile,matching_policy:p.matching_policy,completion:p.completion,evidence_gaps:p.evidence_gaps});
 if(signature!==profileSignature()){portraitError='回答已更新，请按当前内容重新分析。';return;}
 state.analysis={model_usage:result.model_usage,source:signature,original:structuredClone(result.analysis),sections:result.analysis,framework_version:result.framework_version,generated_at:result.generated_at,admissions_data_verified:false,edited_sections:[]};save();
 }catch(e){portraitError=e.message;}finally{portraitBusy=false;if(page===18)render();}
}
review=function(root){
 const panel=box(root,'你的申请画像');note(panel,'生成后可以修改，也可以返回调整相关回答。');
 const a=currentAnalysis(),ready=apiReady===true;
 if(a){
 renderModelUsage(panel,a.model_usage);note(panel,'申请范围仅供参考，需核实当年招生要求。');
 for(const[key,title,keys]of analysisSections){const b=box(panel,title),section=a.sections[key];const f=field(b,section,'analysis','内容（可修改）','textarea');f.rows=6;f.addEventListener('input',()=>{a.edited_sections=[...new Set([...a.edited_sections,key])];state.review=undefined;save();});extra(b,'查看判断依据',z=>section.evidence.forEach(x=>note(z,x)));extra(b,'修改相关回答',z=>keys.forEach(k=>btn(z,questions.find(x=>x[0]===k)[1],()=>{page=questions.findIndex(x=>x[0]===k);render();},'link')));}
 const regen=btn(panel,portraitBusy?'正在重新分析…':'重新生成分析',generatePortrait);regen.disabled=portraitBusy;
 }else{
 note(panel,portraitBusy?'正在整合你的背景、方向目标与申请范围…':state.analysis?'回答已变化，旧分析已失效，需要重新分析。':'填写完成，生成画像后可查看申请建议。');if(portraitError)el('p',panel,portraitError,'service-status');
 if(!ready){note(panel,'智能服务暂不可用，可以先下载答案或稍后重试。');btn(panel,'重试连接',async()=>{try{const res=await fetch('/api/status');const result=await res.json();apiReady=res.ok&&result.ready===true;}catch{apiReady=false;}render();});}
 else{const retry=btn(panel,portraitBusy?'正在分析…':'生成智能画像',generatePortrait,'primary');retry.disabled=portraitBusy;if(!portraitBusy&&portraitAttempt!==profileSignature()&&payload().completion.is_complete)queueMicrotask(()=>{if(page===18)generatePortrait();});}
 }
 if(a){for(const v of ['分析准确，已充分了解我','我已修订，可以继续','仍有理解偏差，稍后完善'])btn(panel,v,()=>{state.review={decision:v,signature:profileSignature(),at:new Date().toISOString()};save();render();},v==='分析准确，已充分了解我'?'primary':'');if(state.review)note(panel,'当前确认：'+state.review.decision);}
 baseReview(root);
};
const previousPayload=payload;
payload=function(){const p=previousPayload(),a=currentAnalysis();p.schema_version='baoyan_student_profile.v0.9.1';p.questionnaire_version='18-question-intelligent-portrait';p.intelligent_portrait=a?{status:'current',model_usage:a.model_usage,framework_version:a.framework_version,generated_at:a.generated_at,admissions_data_verified:false,sections:a.sections,original_analysis:a.original,user_edited_sections:a.edited_sections}:{status:state.analysis?'stale':'not_generated',sections:null};p.completion.portrait_confirmed=!!a&&!!p.portrait_review&&['分析准确，已充分了解我','我已修订，可以继续'].includes(p.portrait_review.decision);return p;};
const feasibilityInstructions=`
推荐必须兼顾目标契合度和申请可达性。结合本科背景、排名口径、成绩、具体科研贡献及成果状态评估竞争力，再核查目标院系资格、项目类型、跨专业要求、名额和可靠往年录取数据。未知条件不默认满足。
主申名单以相对可达且目标吻合的候选为主体，高难度冲刺与备选分别标明。清北华五热门项目的竞争判断不得套用到所有985项目，不能用一个排名百分比决定学生的院校上限。例如211、排名约前20%-25%、有明确科研贡献或相关算法能力，中等985相关院系可以进入待核实的主申候选范围，不应仅因排名全部列为冲刺；不意味着已满足硬性要求或保证录取。科研角色、具体贡献、成果状态、英语、学科背景及目标课题适配共同判断；在投不是发表，参与不是主导。不断言绝无机会、所有985均不可达或备选保证录取。
难度评估单位是目标院校×院系/专业×项目类型×申请年度，必要时到课题组，依据对应项目资格、招生规模、可靠往年录取背景和用户已有接收结果校准。学校title、地域、综合全国排名及学科评估只作背景与偏好线索，不直接等同录取难度或重复计分；母校学科实力不等于目标项目招生门槛。不编造学校排名、学科评估或统一录取线。证据不足写初步判断/待核实。
在可达范围内仍按明确未来目标优先，不因跨方向而回退到本科课题。每位导师分别给出目标匹配、能力准备、申请可达性、证据及待核实事项。联系顺序可以从高难度导师开始或并行，但主申优先级不得与冲刺联系顺序混淆。不编造概率、精确评分或虚假保底。
intelligent_portrait是模型分析而非独立核验，只采用status=current的分析；用户修改与原始字段冲突须澄清。没有实时招生资料时申请范围仅为初步风险判断，不伪装成已验证门槛。不得从用户姓名、其他对话或旧画像引入当前问卷之外的个人背景。`;
const previousPromptReport=promptReport;
promptReport=function(){return previousPromptReport()+'\n申请可达性与推荐策略：\n'+feasibilityInstructions;};
const rawAnswerReport=textReport;
textReport=function(){const a=currentAnalysis();return(a?'保研智能画像 v0.9.1\n'+analysisSections.map(([k,t])=>t+'\n'+a.sections[k].analysis+'\n依据：'+a.sections[k].evidence.join('；')).join('\n\n')+'\n\n申请范围未核实当年招生数据；下附原始答案。\n\n':'尚未生成有效智能分析；以下为原始答案草稿。\n\n')+rawAnswerReport();};
