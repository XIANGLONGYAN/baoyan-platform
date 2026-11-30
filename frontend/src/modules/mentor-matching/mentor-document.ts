import html from './original/agent-demo.html?raw';
import css from './original/agent-demo.css?raw';
import encouragementCss from './original/encouragement.css?raw';
import main from './original/agent-demo.js?raw';
import layout from './original/workspace-layout.mjs?raw';
import explore from './original/direction-explore.mjs?raw';
import consultation from './original/consultation-view.mjs?raw';
import match from './original/match-view.mjs?raw';
import encouragement from './original/encouragement.mjs?raw';
import zhouPhoto from './original/mentors/zhouzh.jpg?url';
import qianPhoto from './original/mentors/qianc.jpg?url';

function json(value: unknown) { return JSON.stringify(value).replace(/</g, '\\u003c'); }
function script(source: string) { return `<script>${source.replace(/<\/script/gi, '<\\/script')}</script>`; }
function moduleSource(source: string, exports: string[]) { return `const {${exports.join(',')}}=(()=>{${source.replace(/\bexport /g, '')};return {${exports.join(',')}};})();`; }
// Visible copy only: the student's confirmed profile is called 个人画像 and its revision numbers stay hidden.
const wording: [string, string][] = [
  ['01 / 研究画像', '01 / 个人画像'], ['<h2>研究画像</h2>', '<h2>个人画像</h2>'], ['承接问卷中的确认画像，推荐依据与本版本保持一致。', '推荐依据来自你的个人画像。'],
  ['尚未接入确认画像', '尚未接入个人画像'], ['完成研究画像后，从档案页一键生成导师推荐。', '完善个人画像后，可生成导师推荐。'], ['修改画像 ↗', '修改个人画像 ↗'],
  ['完善研究画像 ↗', '完善个人画像 ↗'], ['下方仍是上次确认画像的报告', '下方仍是上次个人画像的报告'], ['基于已确认画像', '基于个人画像'],
  ["'已确认版本'", "'已确认'"], ["'报告绑定版本'", "'已确认'"], ['本版本尚未补充相关经历。', '尚未补充相关经历。'], ['本版本未补充相关经历。', '尚未补充相关经历。'],
  ['查看研究画像 ↗', '查看个人画像 ↗'], ["'<strong>已导入确认画像 · 版本 ' + escape(preview.source.profile_revision) + '</strong><p>来源：问卷 Agent。调整研究方向请返回原画像；", "'<strong>已导入个人画像</strong><p>来源：问卷 Agent。调整研究方向请返回个人画像；"],
  ['画像版本 ${report.profile.revision} · ', ''], ['同一份研究画像，逐项比较导师。', '同一份个人画像，逐项比较导师。'],
  ['反馈已保存在本机，已关联本次画像与报告。', '反馈已保存到当前账号，已关联本次个人画像与报告。'],
  ["'<h3>画像待完善</h3><p>请返回研究画像确认研究目标，再从新版本生成推荐。</p>'", "'<h3>个人画像待完善</h3><p>请返回个人画像确认研究目标，再重新生成推荐。</p>'"],
  ['暂时无法读取服务或画像：', '暂时无法读取服务或个人画像：'], ['从研究档案一键进入后自动生成推荐。', '从个人画像一键进入后自动生成推荐。'],
  ['结合已确认画像和', '结合我的个人画像和'], ['结合我的画像讨论就业准备', '结合我的个人画像讨论就业准备'], ['请结合我的确认画像与', '请结合我的个人画像与'],
  ['请结合已确认画像，不推断', '请结合我的个人画像，不推断'],
];
const reword = (source: string) => wording.reduce((text, [from, to]) => text.replaceAll(from, to), source);

export function mentorDocument(options: { channel: string; runId: string; revision: number; submissionId: string; origin: string }) {
  const fragment = new URLSearchParams({ id: options.runId, token: 'workspace', submission_id: options.submissionId, profile_revision: String(options.revision), profile_key: 'workspace' }).toString();
  const bootstrap = `window.__mentor=${json({ ...options, fragment, photos: { 'assets/mentors/zhouzh.jpg': new URL(zhouPhoto, options.origin).href, 'assets/mentors/qianc.jpg': new URL(qianPhoto, options.origin).href } })};
  (()=>{const pending=new Map();window.fetch=async(input,options={})=>{const inputURL=typeof input==='string'?input:input.url;if(!inputURL.startsWith('/api/mentor-agent/'))throw Error('不支持的工作台请求。');const url=new URL(inputURL,window.__mentor.origin),action=url.pathname.split('/').pop(),body=options.body?JSON.parse(options.body):null;const id=crypto.randomUUID();return new Promise(resolve=>{pending.set(id,resolve);parent.postMessage({type:'yanlu-mentor-request',channel:window.__mentor.channel,id,action,body,query:Object.fromEntries(url.searchParams)},window.__mentor.origin);});};addEventListener('message',event=>{if(event.source!==parent||event.origin!==window.__mentor.origin||event.data?.channel!==window.__mentor.channel||event.data?.type!=='yanlu-mentor-response')return;const resolve=pending.get(event.data.id);if(!resolve)return;pending.delete(event.data.id);resolve(new Response(JSON.stringify(event.data.data),{status:event.data.status}));});})();`;
  const mainSource = reword(main).replace(/^import .*?;\s*/gm, '').replaceAll('new URLSearchParams(location.hash.slice(1))', 'new URLSearchParams(window.__mentor.fragment)');
  const adapter = `const mentorBaseRender=render;render=function(){mentorBaseRender();if(run?.report){document.querySelector('#profile-status').textContent='已确认';document.querySelector('#imported-target').textContent=run.report.profile.target;document.querySelector('#experience').textContent=run.report.profile.experience||'尚未补充相关经历。';}for(const image of document.querySelectorAll('img')){const path=image.getAttribute('src');if(window.__mentor.photos[path]){image.src=window.__mentor.photos[path];image.hidden=false;}}};
  document.querySelector('.scope-note p').textContent='当前仅覆盖南京大学两位导师，尚非完整导师库。报告与反馈保存在当前账号；不据此推断招生名额或录取概率。';
  document.addEventListener('click',event=>{const link=event.target.closest?.('a');if(link&&(link.id==='profile-edit'||link.id==='profile-back'||link.id==='nav-profile'||link.getAttribute('href')==='./')){event.preventDefault();parent.postMessage({type:'yanlu-mentor-profile',channel:window.__mentor.channel},window.__mentor.origin);}});
  document.addEventListener('click',event=>{const button=event.target.closest?.('button[data-research-candidate]');if(event.isTrusted&&button){parent.postMessage({type:'yanlu-mentor-research',channel:window.__mentor.channel,candidateId:button.dataset.researchCandidate},window.__mentor.origin);}});
  const resize=new ResizeObserver(()=>parent.postMessage({type:'yanlu-mentor-resize',channel:window.__mentor.channel,height:Math.max(900,document.body.scrollHeight,document.body.offsetHeight)},window.__mentor.origin));resize.observe(document.body);render();`;
  // Main's await-based module startup stays in an async scope; helpers keep their
  // own original lexical bindings to avoid colliding escape/layout variables.
  const sources = [bootstrap, `(()=>{${layout}})();`, moduleSource(reword(explore), ['paperHTML', 'exploreHTML', 'bindExplorers']), moduleSource(consultation, ['createConsultationView']), moduleSource(match, ['dimensions', 'evidenceState']), `(async()=>{${mainSource}\n${adapter}})();`, `(()=>{${encouragement}})();`];
  return reword(html).replace(/<link rel="stylesheet"[^>]*>/g, '').replace(/<script[^>]*>[\s\S]*?<\/script>/g, '').replace('</head>', `<style>${css}\n${encouragementCss}\nbody{min-height:0}.result-panel{min-height:650px}body>.topbar{display:none}main{max-width:none;padding:0}.hero{margin-top:10px}html{overflow-x:hidden}</style></head>`).replace('</body>', sources.map(script).join('\n') + '</body>');
}
