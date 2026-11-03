'use strict';
// Presentation only: option values and matching data remain unchanged.
const conciseQuestions={
application:['你目前的申请进展是？','可多选'],path:['你考虑哪些升学路径？','可多选'],goal:['你希望获得哪些帮助？','可多选'],background:['学习背景','不清楚的信息可以留空'],english:['你的外语能力如何？','可多选'],experience:['你有哪些代表经历？',''],skills:['还有哪些技能？','选填'],interests:['你想研究什么？',''],methods:['你愿意做哪些研究活动？','可多选'],transition:['你愿意转向新领域吗？',''],career:['毕业后，你更倾向于？','可多选'],priorities:['联系导师时，你优先看什么？','可多选，也可以排序'],guidance:['你偏好哪些导师背景？','选填，可多选并排序'],location:['你考虑哪些地区？',''],strategy:['你希望怎样安排申请？',''],constraints:['哪些条件必须满足？',''],materials:['还可以补充哪些材料？','选填'],supplement:['还有其他补充吗？','选填']};
for(const q of questions){const v=conciseQuestions[q[0]];if(v){q[1]=v[0];q[2]=v[1];}}
const quietNotes=new Map([
['目前只选择了一项，无需再次选择首选。',''],
['已有明确目标时先找目标方向的老师；本科项目用于说明优势和学习差距，不限制你转向。',''],
['可多选。例如选择电化学、半导体，并在研究活动中选择计算与算法，即可表达 AI＋电化学、AI＋半导体。',''],
['不知道准确排名可以留空，不影响下一步。',''],
['只提供浏览入口，不自动作为未来目标。',''],
['这些是探索线索，暂不作为确定的研究方向或排除条件。',''],
['仅用于初次联系的筛选，不替代联系后对指导方式、资源和毕业去向的了解。',''],
['同一位老师可同时具备多个背景。身份不直接推断指导强度、工作节奏或国际交流机会。',''],
['你未把导师身份作为初筛依据，本题可直接跳过。','可直接跳过。'],
['你的回答与AI提问会保留在提示词中；摘要另行确认。',''],
['点击后会将已确认背景、代表经历与当前兴趣发送至所选 API，使用你的 API 额度。每轮只问一个问题，可随时结束。','最多三轮，可随时结束。'],
['相关回答已更改，摘要需要重新核对；对话原文仍会保留在导出文件中。','回答已更新，请重新确认摘要。'],
['摘要尚待核对。即使稍后再确认，你已经说过的目标也会保留在导出对话中。','请确认或修改摘要。'],
['不使用 AI 也能继续填写。服务失败时保留当前答案，可以稍后重试。',''],
['严格限制会排除相关但未选出的方向。探索线索和未确认的 AI 建议不算允许方向。','未选方向将被排除，请确认。'],
['考试记录来自材料；能力选项是自评，不转换成考试成绩。',''],
['只需选一项代表经历并核对本人贡献，其他经历保留摘要。',''],
['可以上传课程论文、作品集、研究计划或实践说明。没有材料时，只写一段最具代表性的经历即可。',''],
['这里只确认个人底线。招生项目资格需由后续推荐服务另行核查。',''],
['开头已提取的材料无需重复填写。补充材料仍可从问卷入口上传。','已上传的材料无需重复选择。'],
['可选择宽泛领域或具体问题，不需要知道专业术语；跨学科选择始终开放。',''],
['原有方向已保留在学科目录中。请核对未来应用领域；系统不会从本科项目替你填写。','原有方向已保留，可在学科目录中查看。'],
['未补充不代表没有技能；大模型应结合上题经历判断。','']
]);
const detailedNote=note;
note=function(parent,text){if(/^本科专业：/.test(text))return;if(quietNotes.has(text)){const v=quietNotes.get(text);if(v)detailedNote(parent,v);return;}detailedNote(parent,text);};
const displayLabels={
'使用 AI 帮我进一步想清楚':'和 AI 聊一聊','暂不使用 AI':'暂不需要',
'尚不明确，希望了解选择范围':'还不明确，先了解选项',
'找到方向契合的导师':'找到方向合适的导师','判断我的经历适合哪些老师':'了解适合我的导师','确定优先联系的导师范围':'确定联系顺序','了解联系前需要补足的信息':'了解需要补足的准备',
'未来目标优先':'优先看未来方向','已有优势优先，方向不限':'优先发挥已有优势','未来目标与已有优势兼顾':'两者兼顾',
'资深教授或已有代表性学术荣誉':'资深教授 / 有代表性学术荣誉','中生代教授或稳定研究积累':'中生代教授 / 研究积累稳定','年轻独立 PI、青年教授或研究员':'青年教授 / 独立研究员',
'领域优先，可以学习新方法':'领域优先，愿意学习新方法','方法优先，领域仍按上述目标排序':'方法优先，兼顾目标领域',
'希望延续已有方向，尽快发挥积累':'延续已有方向','接受相近方向，愿意补充必要基础':'接受相近方向','愿意跨到新领域，但希望保留已有技能优势':'愿意跨领域，发挥已有技能','只要方向合适，愿意系统学习新基础':'方向合适就愿意重新学习','暂不确定，需要看具体课题':'看具体课题再决定',
'以挑战性目标为主':'以冲刺为主','挑战与较匹配目标兼顾':'冲刺与匹配目标兼顾','以较匹配、机会相对稳妥的目标为主':'以匹配、较稳妥的目标为主','暂不确定，希望系统建议':'还不确定，需要建议',
'分析准确，已充分了解我':'准确，确认画像','我已修订，可以继续':'已修改，确认画像','仍有理解偏差，稍后完善':'还需要修改',
'可编辑的方向摘要':'方向摘要','领域 / 研究问题':'研究领域','方法与研究活动':'研究方法','已有优势（依据经历）':'已有优势','可接受范围 / 不接受内容':'接受范围','仍需了解的内容':'待了解内容',
'具体研究问题或其他方向（选填）':'具体方向（选填）','未来优先想研究的领域':'感兴趣的领域','推荐时，优先依据什么？':'推荐时，优先考虑什么？','这些领域是否有先后顺序？':'需要排序吗？','在目标领域内，研究方法是否可以调整？（选填）':'研究方法可以调整吗？（选填）',
'按本科专业浏览（选填）':'浏览本专业方向','更细的学科与方向（选填）':'查看细分方向','补充说明（完全选填）':'补充说明（选填）','逐项核对工作标签和论文状态（选填）':'补充经历细节（选填）',
'结束对话并整理摘要':'结束并整理','重新开始（清空此段对话）':'重新开始','开始 AI 对话':'开始对话','生成智能画像':'生成申请画像','重新生成分析':'重新生成','确认这段摘要':'确认摘要','保存填写进度':'保存填写进度'
};
const labelElement=el;
el=function(tag,parent,text,cls){return labelElement(tag,parent,typeof text==='string'?(displayLabels[text]||text):text,cls);};
const fullField=field;
field=function(parent,o,key,label,type='text',options=[],rerender=false){const c=fullField(parent,o,key,displayLabels[label]||label,type,options,rerender);if(type==='select')for(const option of c.options)option.textContent=displayLabels[option.value]||option.textContent;return c;};
const originalRenderQuestion=renderQuestion;
renderQuestion=function(root,key){if(key==='background'){const o=d(key),school=el('div',root,undefined,'inline');field(school,o,'school','本科院校');field(school,o,'major','本科专业');const grades=el('div',root,undefined,'inline');field(grades,o,'grade_value','均分 / 绩点');field(grades,o,'grade_scale','计分制').placeholder='例如 100 分制、4.0 分制';const ranks=el('div',root,undefined,'inline');field(ranks,o,'rank','本人排名','number');field(ranks,o,'cohort','排名总人数','number');o.discipline??={};extra(root,'学科评估（选填）',b=>{field(b,o.discipline,'name','评估学科');field(b,o.discipline,'grade','评估等级').placeholder='例如 A、A-、B+';});return;}originalRenderQuestion(root,key);};
const detailedRender=render;
render=function(){detailedRender();document.body.dataset.step=String(page);for(const hint of document.querySelectorAll('.hint'))if(!hint.textContent.trim())hint.remove();for(const skip of document.querySelectorAll('.skip'))skip.remove();for(const badge of document.querySelectorAll('#question>.badge'))badge.remove();$('#position').textContent=page===-1?'开始':page===18?'完成':`${page+1} / 18`;$('#percent').textContent=page<0?'':`${Math.round((page+1)/19*100)}%`;if(page===-1)$('#next').textContent='开始问卷';if(page===17)$('#next').textContent='查看画像';if(page===18)$('#next').textContent='返回检查';
if(page===9){const examples=[...document.querySelectorAll('#question .detail')].find(x=>x.querySelector('h3')?.textContent==='这些研究活动可能包含');if(examples){const help=el('details',examples);el('summary',help,'查看方法说明');for(const p of [...examples.children].filter(x=>x.tagName==='P'))help.append(p);examples.querySelector('h3')?.remove();}}
};
render();
const stepNext=$('#next').onclick;
$('#next').onclick=()=>{if(page===18){page=0;render();save();window.scrollTo({top:0,behavior:'smooth'});return;}stepNext();};
const compactRender=render;
render=function(){compactRender();for(const b of $('#stages').children)b.textContent=b.textContent.replace(/^\d{2}\s+/,'').replace('简历辅助填写','开始').replace('画像分析与导出','申请画像');if(page===18)$('#next').textContent='返回问卷';};
render();
