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

export function mentorDocument(options: { channel: string; runId: string; revision: number; submissionId: string; origin: string }) {
  const fragment = new URLSearchParams({ id: options.runId, token: 'workspace', submission_id: options.submissionId, profile_revision: String(options.revision), profile_key: 'workspace' }).toString();
  const bootstrap = `window.__mentor=${json({ ...options, fragment, photos: { 'assets/mentors/zhouzh.jpg': new URL(zhouPhoto, options.origin).href, 'assets/mentors/qianc.jpg': new URL(qianPhoto, options.origin).href } })};
  (()=>{const pending=new Map();window.fetch=async(input,options={})=>{const inputURL=typeof input==='string'?input:input.url;if(!inputURL.startsWith('/api/mentor-agent/'))throw Error('不支持的工作台请求。');const url=new URL(inputURL,window.__mentor.origin),action=url.pathname.split('/').pop(),body=options.body?JSON.parse(options.body):null;const id=crypto.randomUUID();return new Promise(resolve=>{pending.set(id,resolve);parent.postMessage({type:'yanlu-mentor-request',channel:window.__mentor.channel,id,action,body,query:Object.fromEntries(url.searchParams)},window.__mentor.origin);});};addEventListener('message',event=>{if(event.source!==parent||event.origin!==window.__mentor.origin||event.data?.channel!==window.__mentor.channel||event.data?.type!=='yanlu-mentor-response')return;const resolve=pending.get(event.data.id);if(!resolve)return;pending.delete(event.data.id);resolve(new Response(JSON.stringify(event.data.data),{status:event.data.status}));});})();`;
  const mainSource = main.replaceAll('反馈已保存在本机，已关联本次画像与报告。', '反馈已保存到当前账号，已关联本次画像与报告。').replace(/^import .*?;\s*/gm, '').replaceAll('new URLSearchParams(location.hash.slice(1))', 'new URLSearchParams(window.__mentor.fragment)');
  const adapter = `const mentorBaseRender=render;render=function(){mentorBaseRender();if(run?.report){document.querySelector('#profile-status').textContent='报告绑定版本';document.querySelector('#imported-target').textContent=run.report.profile.target;document.querySelector('#experience').textContent=run.report.profile.experience||'本版本未补充相关经历。';}for(const image of document.querySelectorAll('img')){const path=image.getAttribute('src');if(window.__mentor.photos[path]){image.src=window.__mentor.photos[path];image.hidden=false;}}};
  document.querySelector('.scope-note p').textContent='当前仅覆盖南京大学两位导师，尚非完整导师库。报告与反馈保存在当前账号；不据此推断招生名额或录取概率。';
  document.addEventListener('click',event=>{const link=event.target.closest?.('a');if(link&&(link.id==='profile-edit'||link.id==='profile-back'||link.id==='nav-profile'||link.getAttribute('href')==='./')){event.preventDefault();parent.postMessage({type:'yanlu-mentor-profile',channel:window.__mentor.channel},window.__mentor.origin);}});
  document.addEventListener('click',event=>{const button=event.target.closest?.('button[data-research-candidate]');if(event.isTrusted&&button){parent.postMessage({type:'yanlu-mentor-research',channel:window.__mentor.channel,candidateId:button.dataset.researchCandidate},window.__mentor.origin);}});
  const resize=new ResizeObserver(()=>parent.postMessage({type:'yanlu-mentor-resize',channel:window.__mentor.channel,height:Math.max(900,document.body.scrollHeight,document.body.offsetHeight)},window.__mentor.origin));resize.observe(document.body);render();`;
  // Main's await-based module startup stays in an async scope; helpers keep their
  // own original lexical bindings to avoid colliding escape/layout variables.
  const sources = [bootstrap, `(()=>{${layout}})();`, moduleSource(explore, ['paperHTML', 'exploreHTML', 'bindExplorers']), moduleSource(consultation, ['createConsultationView']), moduleSource(match, ['dimensions', 'evidenceState']), `(async()=>{${mainSource}\n${adapter}})();`, `(()=>{${encouragement}})();`];
  return html.replace(/<link rel="stylesheet"[^>]*>/g, '').replace(/<script[^>]*>[\s\S]*?<\/script>/g, '').replace('</head>', `<style>${css}\n${encouragementCss}\nbody{min-height:0}.result-panel{min-height:650px}body>.topbar{display:none}main{max-width:none;padding:0}.hero{margin-top:10px}html{overflow-x:hidden}</style></head>`).replace('</body>', sources.map(script).join('\n') + '</body>');
}
