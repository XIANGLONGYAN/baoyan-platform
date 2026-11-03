'use strict';
// Keep the questionnaire at 18 steps; ask about substantial cross-discipline study first.
const transitionIndex=questions.findIndex(x=>x[0]==='transition');
questions.splice(questions.findIndex(x=>x[0]==='interests'),0,questions.splice(transitionIndex,1)[0]);
questions.find(x=>x[0]==='transition')[1]='你考虑跨专业保研吗？';questions.find(x=>x[0]==='transition')[2]='本专业与相近领域不算明显跨专业';
const FLOW_VERSION='major-aware.v1';
if(pendingDraft&&pendingDraft.state.flow_version!==FLOW_VERSION){const old=pendingDraft.page;pendingDraft.page=old===7?8:old===8?9:old===9?7:old;pendingDraft.state.flow_version=FLOW_VERSION;}
const majorRules=[
[/网络空间|信息安全|网络安全/,'网络空间安全'],[/生物医学工程|医学工程/,'生物医学工程'],[/生物工程|生物技术|生物科学|生命科学|生态/,'生物与生态'],[/化学工程|化工|制药工程/,'化学工程与技术'],[/材料|高分子/,'材料科学与工程'],[/应用化学|化学/,'化学'],[/计算机|软件|人工智能|数据科学|大数据|信息与计算科学/,'计算机与软件'],
[/金融|保险|精算/,'金融与保险'],[/会计|财务|审计/,'会计与财务'],[/经济|国际贸易|国际商务/,'经济学'],[/工商|市场营销|人力资源|管理科学|信息管理|电子商务|物流管理|供应链/,'管理科学与工商管理'],[/公共管理|行政管理|社会保障|土地管理/,'公共与农林管理'],
[/微电子|集成电路|电子科学|电子信息/,'电子与集成电路'],[/通信|自动化|控制/,'通信与控制'],[/电气|能源|热能|动力/,'能源与电气'],[/机械|机器人工程|力学/,'机械与力学'],[/光电|光学|仪器|测控/,'仪器与光学'],[/环境|安全工程/,'环境与安全'],[/食品|轻工|纺织/,'食品轻工与纺织'],[/土木|建筑|城乡规划|水利/,'建筑土木水利'],[/交通|测绘|遥感/,'测绘与交通'],[/航空|航天|船舶|海洋工程/,'航空航天与船舶'],[/冶金|矿|石油|核工程/,'资源冶金与核技术'],
[/数学|统计/,'数学与统计'],[/物理|天文/,'物理与天文'],[/地理|地质|海洋|大气/,'地球与空间科学'],[/临床|基础医学|法医/,'基础与临床医学'],[/口腔/,'口腔医学'],[/预防医学|公共卫生/,'公共卫生'],[/药学|中医|中药/,'药学与中医药'],[/护理|医学检验|康复治疗/,'护理与医学技术'],[/农学|园艺|植物保护|种子/,'作物园艺与植保'],[/动物|兽医|水产/,'畜牧兽医与水产'],[/林学|草业|水土保持/,'林草与水土保持'],
[/心理/,'心理学'],[/教育/,'教育学'],[/体育/,'体育'],[/法学|法律/,'法律研究'],[/政治|社会学|社会工作/,'政治与社会'],[/中文|汉语|中国语言/,'中国语言文学'],[/英语|日语|德语|法语|俄语|翻译|外国语/,'外语与翻译'],[/新闻|传播|广告|出版/,'新闻传播出版'],[/历史|考古|文物/,'历史与考古'],[/哲学/,'哲学'],[/设计|艺术/,'艺术史论与设计'],[/音乐|舞蹈|戏剧|影视/,'音乐舞蹈与戏剧影视'],[/美术|书法/,'美术与书法']
];
function inferredField(major){const exact=FIELD_CATALOG.find(x=>x.name===(major||'').trim());if(exact)return exact;const match=majorRules.find(([pattern])=>pattern.test(major||''));return match?FIELD_CATALOG.find(x=>x.name===match[1]):null;}
function chosenField(){const t=d('transition');if(t.catalog_field)return FIELD_CATALOG.find(x=>x.id===t.catalog_field)||null;if(t.cross_scope==='本专业及相近领域')return inferredField(d('background').major);return null;}
function scopeContext(){const t=d('transition');return JSON.stringify([d('background').major,t.cross_scope,t.catalog_field,t.target_name]);}
let fieldAIBusy=false;
function chooseCatalogField(id){const f=FIELD_CATALOG.find(x=>x.id===id);if(!f)return;d('transition').catalog_field=id;save();render();}
function catalogPicker(root){const t=d('transition');const group=field(root,t,'catalog_group','目标学科门类','select',[...new Set(FIELD_CATALOG.map(x=>x.group))],true);if(t.catalog_group){const options=FIELD_CATALOG.filter(x=>x.group===t.catalog_group);const selected=field(root,t,'catalog_field','目标学科','select',options.map(x=>x.id));for(const option of selected.options){const f=FIELD_CATALOG.find(x=>x.id===option.value);if(f)option.textContent=f.name;}selected.addEventListener('change',()=>render());}}
function fieldAIControls(root){const t=d('transition');extra(root,'让 AI 帮我识别学科（选填）',b=>{field(b,t,'target_name',t.cross_scope==='想跨到其他学科'?'想转向的专业或领域':'专业名称或想了解的领域');note(b,'根据专业名称提供建议，确认后再选择方向。');const button=btn(b,fieldAIBusy?'识别中…':'识别学科',async()=>{const source=scopeContext(),major=(t.target_name||'').trim()||(t.cross_scope==='想跨到其他学科'?'':d('background').major||'');if(!major){$('#error').textContent='请先填写要识别的专业或领域。';return;}delete t.catalog_error;fieldAIBusy=true;render();try{const result=await requestAPI('/api/suggest-fields',{major,mode:t.cross_scope});if(scopeContext()!==source)return;t.catalog_ai={source,field_ids:result.field_ids,model_usage:result.model_usage};save();}catch(e){$('#error').textContent=e.message;t.catalog_error=e.message;}finally{fieldAIBusy=false;render();}},'primary');button.disabled=fieldAIBusy;
if(t.catalog_ai?.source===scopeContext()){note(b,'请选择与你想了解的领域相符的一项：');for(const id of t.catalog_ai.field_ids){const f=FIELD_CATALOG.find(x=>x.id===id);if(f)btn(b,f.name,()=>chooseCatalogField(id));}renderModelUsage(b,t.catalog_ai.model_usage);}if(t.catalog_error)note(b,t.catalog_error);});}
const majorRenderQuestion=renderQuestion;
renderQuestion=function(root,key){const o=d(key);
if(key==='transition'){
choices(root,o,'cross_scope',['本专业及相近领域','想跨到其他学科','还不确定，先看看'],{single:true});if(!o.cross_scope)return;
const f=chosenField();if(o.cross_scope==='本专业及相近领域'&&f){note(root,'先展示：'+f.name);extra(root,'换一个学科',catalogPicker);}else catalogPicker(root);
fieldAIControls(root);extra(root,'转方向时，你更希望？（选填）',b=>choices(b,o,'attitude',['希望延续已有方向，尽快发挥积累','接受相近方向，愿意补充必要基础','愿意跨到新领域，但希望保留已有技能优势','只要方向合适，愿意系统学习新基础','暂不确定，需要看具体课题'],{single:true}));return;
}
if(key!=='interests'){majorRenderQuestion(root,key);return;}
choices(root,o,'clarity',['已有明确想法','有大致方向，尚不具体','还没有想法'],{single:true});if(!o.clarity)return;
if(o.clarity==='还没有想法'){
const b=box(root,'先看看你喜欢什么（选填）');o.explore??={};el('p',b,'你更喜欢哪些学习经历？','subquestion');choices(b,o.explore,'enjoy',['喜欢的课程或理论问题','做过的实验或测量','数据、编程或工程项目','阅读、写作或社会观察','暂时没有线索'],{exclusive:['暂时没有线索']});el('p',b,'你愿意做哪些研究活动？','subquestion');choices(b,o.explore,'activities',['推导与思考','阅读与写作','实验与测量','编程与分析','设计与实践','先了解后判断'],{exclusive:['先了解后判断']});el('p',b,'哪些应用场景更吸引你？','subquestion');choices(b,o.explore,'scenarios',['技术与产业应用','自然规律与基础问题','社会、人文与公共问题','健康、教育与服务','不限应用场景','尚不确定'],{exclusive:['尚不确定']});
extra(root,'先浏览几个研究方向',renderTopicChoices);
}else renderTopicChoices(root);
field(root,o,'matching_mode','推荐时，优先考虑什么？','select',['未来目标优先','已有优势优先，方向不限','未来目标与已有优势兼顾','尚未确定'],true);
extra(root,'方向与方法的接受范围（选填）',b=>{field(b,o,'strength','方向范围','select',['仅考虑明确选出的方向','相关方向也可以','先看匹配程度，可以调整','尚未确定']);field(b,o,'domain_method','研究方法可以调整吗？','select',['领域优先，可以学习新方法','方法优先，领域仍按上述目标排序','两者都重要','尚不确定']);});
choices(root,o,'ai_enabled',['使用 AI 帮我进一步想清楚','暂不使用 AI'],{single:true});if(o.ai_enabled==='使用 AI 帮我进一步想清楚')renderConversation(root,o);
};
function renderTopicChoices(root){const o=d('interests'),f=chosenField();if(f){el('h3',root,f.name);const topics=f.topics.map(x=>f.name+' / '+x);choices(root,o,'target_domains',topics.slice(0,8));if(topics.length>8)extra(root,'更多相关方向',b=>choices(b,o,'target_domains',topics.slice(8)));}else{note(root,'请选择一个想了解的学科。');catalogPicker(root);fieldAIControls(root);}
const picked=o.target_domains||[];if(picked.length){const b=box(root,'已选方向');for(const v of picked){const row=el('div',b,undefined,'rank-row');el('span',row,v);btn(row,'移除',()=>{o.target_domains=o.target_domains.filter(x=>x!==v);save();render();},'link');}if(picked.length>1){field(b,o,'target_order','需要排序吗？','select',['按下面顺序','并列，尚无先后'],true);if(o.target_order==='按下面顺序')picked.forEach((v,i)=>{const row=el('div',b,undefined,'rank-row');el('span',row,`${i+1}. ${v}`);for(const[delta,label]of[[-1,'上移'],[1,'下移']]){const button=btn(row,label,()=>{const j=i+delta;[picked[i],picked[j]]=[picked[j],picked[i]];save();render();});button.disabled=i+delta<0||i+delta>=picked.length;}});}}
extra(root,'查看其他学科方向',b=>{catalogPicker(b);note(b,'切换学科后，已选方向会保留。');});extra(root,'查找更多细分方向',b=>interestPicker(b,o,false));field(root,o,'custom','具体方向（选填）','textarea');}
// Limit new choices to three while retaining older drafts with more selections.
const majorChoices=choices;
choices=function(parent,o,key,opts,options){majorChoices(parent,o,key,opts,options);if(key==='cross_scope'){const list=parent.lastElementChild;for(const row of list.children){const input=row.querySelector('input');if(!input)continue;const onchange=input.onchange;input.onchange=()=>{delete o.catalog_field;delete o.catalog_group;delete o.catalog_ai;delete o.catalog_error;delete o.target_name;onchange();};}return;}if(key!=='target_domains')return;const list=parent.lastElementChild;for(let i=0;i<opts.length;i++){const input=list.children[i]?.querySelector('input');if(!input)continue;const span=list.children[i]?.querySelector('span');if(span&&opts[i].includes(' / '))span.textContent=opts[i].split(' / ').slice(1).join(' / ');const onchange=input.onchange;input.onchange=()=>{if(input.checked&&!(o[key]||[]).includes(opts[i])&&(o[key]||[]).length>=3){input.checked=false;$('#error').textContent='最多选择 3 个方向，可以先移除已选项。';return;}onchange();};}}
const majorClean=clean;
clean=function(key){const c=majorClean(key);if(key==='transition'){const t=d(key),f=chosenField();return {...c,cross_scope:t.cross_scope||null,target_discipline:f?{id:f.id,name:f.name,group:f.group,selection_source:t.catalog_field?'user_selected':'major_suggestion'}:null,unconfirmed_ai_suggestions:t.catalog_ai?.source===scopeContext()?t.catalog_ai.field_ids:null};}return c;};
const majorValidate=validate;
validate=function(key){if(key==='transition'){const t=d(key);if(!t.cross_scope)return '请选择是否考虑跨专业。';if(t.cross_scope==='想跨到其他学科'&&!chosenField())return '请选择想转向的学科，或让 AI 识别后确认。';return '';}return majorValidate(key);};
const majorSourceSignature=sourceSignature;
sourceSignature=function(){return JSON.stringify([majorSourceSignature(),scopeContext()]);};
const majorSave=save;
save=function(){state.flow_version=FLOW_VERSION;majorSave();};
const majorPayload=payload;
payload=function(){const p=majorPayload();p.schema_version='baoyan_student_profile.v0.10';p.questionnaire_version='18-question-major-aware';p.direction_catalog_version='fields.v1';return p;};
const majorPromptReport=promptReport;
promptReport=function(){return majorPromptReport()+'\n学科分支规则：cross_scope表示用户是否考虑明显跨学科，不是招生资格判断。本科学科推测、目标学科浏览和未确认AI建议仅决定选项展示，不代表研究意愿；只有用户主动选择的target_domains/accepted_topics、填写的具体方向和用户对话原话是目标证据。方向名称中斜杠前是学科、后是研究领域；研究方法另看methods。跨学科时仍以用户未来目标排序，不自动回退到本科专业。';};
render();
