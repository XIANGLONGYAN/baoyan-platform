import markup from './original/index.html?raw';
import style from './original/style.css?raw';
import product from './original/product.css?raw';
import workspaceStyle from './original/workspace.css?raw';
import catalog from './original/field-catalog.js?raw';
import fields from './original/fields.txt?raw';
import zip from './original/jszip.min.js?raw';
import docx from './original/resume-docx.js?raw';
import app from './original/app.js?raw';
import personalize from './original/personalize.js?raw';
import portrait from './original/portrait.js?raw';
import presentation from './original/presentation.js?raw';
import direction from './original/direction.js?raw';
import collection from './original/collection.js?raw';
import intake from './original/intake.mjs?raw';
import contract from './original/profile-contract.mjs?raw';
import adapter from './original/workspace-adapter.js?raw';

const pdfAssets = import.meta.glob<string>('./original/pdfjs/**/*', { eager: true, query: '?url', import: 'default' });
function json(value: unknown) { return JSON.stringify(value).replace(/</g, '\\u003c'); }
function script(source: string) { return `<script>${source.replace(/<\/script/gi, '<\\/script')}</script>`; }

/** Original questionnaire runs in its own document to preserve its CSS/global state.
 * This is a trusted UI module, not a security sandbox for untrusted code. */
export function originalDocument(options: { channel: string; owner: string; state: unknown; ai: unknown; currentResume: unknown; profileRevision: number; origin: string }) {
  const theme = getComputedStyle(document.documentElement);
  const tokenNames = Array.from(theme).filter(name => name.startsWith('--'));
  const tokens = `:root{${tokenNames.map(name => `${name}:${theme.getPropertyValue(name)}`).join(';')}}`;
  const assets = Object.fromEntries(Object.entries(pdfAssets).map(([name, url]) => [name.replace('./original/', ''), new URL(url, options.origin).href]));
  const bootstrap = `window.__workspace=${json({ ...options, assets })};window.SURVEY_FIELDS_TEXT=${json(fields)};
  (()=>{const channel=window.__workspace.channel,pending=new Map(),attempts=new Map();window.__workspaceCall=(action,body)=>new Promise((resolve,reject)=>{const id=crypto.randomUUID();pending.set(id,{resolve,reject});parent.postMessage({type:'yanlu-original-request',channel,id,action,body},window.__workspace.origin);});
  addEventListener('message',event=>{if(event.source!==parent||event.origin!==window.__workspace.origin||event.data?.channel!==channel||event.data?.type!=='yanlu-original-response')return;const item=pending.get(event.data.id);if(!item)return;pending.delete(event.data.id);event.data.ok?item.resolve(event.data.data):item.reject(Error(event.data.message||'操作暂未完成，请稍后重试。'));});
  const nativeFetch=window.fetch.bind(window);window.fetch=async(input,options={})=>{const url=typeof input==='string'?input:input.url;
  if(url==='/api/status')return new Response(JSON.stringify(window.__workspace.ai||{ready:false,provider:'deepseek'}),{status:200});
  if(url==='/api/platform-status')return new Response(JSON.stringify({collection_ready:true,email_ready:false,mode:'live'}),{status:200});
  if(url.startsWith('/api/')){const operation=url.slice(5),allowed=['parse-resume','suggest-fields','clarify-direction','analyze-profile','polish-resume'];if(!allowed.includes(operation))return new Response(JSON.stringify({error:'请从工作台读取这项功能。'}),{status:404});try{const body=typeof options.body==='string'?JSON.parse(options.body):{},signature=JSON.stringify([operation,body]);if(!attempts.has(signature))attempts.set(signature,crypto.randomUUID());const result=await window.__workspaceCall('assist',{operation,payload:body,request_id:attempts.get(signature)});return new Response(JSON.stringify(result),{status:200});}catch(error){return new Response(JSON.stringify({error:error.message}),{status:503});}}
  const marker='/original-pdf-assets/';if(url.includes(marker)){const name='pdfjs/'+url.split(marker)[1];const actual=window.__workspace.assets[name];if(actual)return nativeFetch(actual,options);}
  return nativeFetch(input,options);};})();`;
  const appSource = app.replace("await import('./pdfjs/pdf.mjs')", "await import(window.__workspace.assets['pdfjs/pdf.mjs'])")
    .replace("new URL('./pdfjs/pdf.worker.mjs',location.href).href", "window.__workspace.assets['pdfjs/pdf.worker.mjs']")
    .replace("new URL('./pdfjs/cmaps/',location.href).href", "window.__workspace.origin+'/original-pdf-assets/cmaps/'")
    .replace("new URL('./pdfjs/standard_fonts/',location.href).href", "window.__workspace.origin+'/original-pdf-assets/standard_fonts/'");
  // Account sessions replace the original Bearer-link restoration path.
  const intakeSource = intake.replace(/^import .*?;\s*/m, '').replace(/\/\/ Deep links restore[\s\S]*?(?=const intakePayload=payload;)/, '');
  const scripts = [bootstrap, catalog, zip, docx, appSource, personalize, portrait, presentation, direction, collection,
    contract.replace(/\bexport /g, ''), intakeSource, adapter];
  return markup.replace(/<link rel="stylesheet"[^>]*>/g, '').replace(/<script[^>]*>[\s\S]*?<\/script>/g, '')
    .replace('</head>', `<style>${style}\n${product}\n${tokens}\n${workspaceStyle}</style></head>`)
    .replace('</body>', scripts.map(script).join('\n') + '</body>');
}
