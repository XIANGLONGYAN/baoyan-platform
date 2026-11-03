import { lookup } from 'node:dns/promises';
import { isIP } from 'node:net';
import https from 'node:https';

export const compact = value => String(value||'').replace(/\s+/g,' ').trim();
export function publicAddress(address) {
  if(isIP(address)===6) return /^2[0-9a-f]{3}:/i.test(address)&&!/^2001:(db8|0|10|20):/i.test(address);
  if(isIP(address)!==4)return false;
  const [a,b,c]=address.split('.').map(Number);
  return !(a===0||a===10||a===127||a>=224||(a===169&&b===254)||(a===172&&b>=16&&b<=31)||(a===192&&(b===168||b===0||b===2))||(a===100&&b>=64&&b<=127)||(a===198&&(b===18||b===19||(b===51&&c===100)))||(a===203&&b===0&&c===113));
}
export function officialURL(raw) {
  const u=new URL(raw),host=u.hostname.toLowerCase();
  const extra=(process.env.OFFICIAL_DOMAINS||'').split(',').map(s=>s.trim().toLowerCase()).filter(Boolean);
  if(u.protocol!=='https:'||u.username||u.password||(u.port&&u.port!=='443')||isIP(host)||!['edu.cn','ac.cn','edu.hk','edu.mo','edu.tw',...extra].some(d=>host===d||host.endsWith('.'+d)))throw Error('仅抓取允许的院校与研究机构 HTTPS 页面。');
  u.hash='';return u;
}
// Pin the checked DNS address to the actual TLS request, including every redirect.
export async function readOfficialPage(raw, redirects=0) {
  if(redirects>3)throw Error('页面重定向过多。');
  const url=officialURL(raw),addresses=await lookup(url.hostname,{all:true});
  if(!addresses.length||addresses.some(x=>!publicAddress(x.address)))throw Error('拒绝非公网地址。');
  const selected=addresses[0];
  const result=await new Promise((resolve,reject)=>{
    const req=https.get(url,{headers:{'User-Agent':'YanluAIResearch/1.0','Accept':'text/html,text/plain'},lookup:(host,opts,cb)=>{if(opts?.all)cb(null,[selected]);else cb(null,selected.address,selected.family);}},res=>{
      if([301,302,303,307,308].includes(res.statusCode)){res.resume();resolve({redirect:new URL(res.headers.location,url).href});return;}
      if(res.statusCode!==200){res.resume();reject(Error('官网页面未成功返回。'));return;}
      if(!/text\/(html|plain)|application\/xhtml\+xml/i.test(res.headers['content-type']||'')){res.resume();reject(Error('此版本仅读取网页文字，暂不解析该文件类型。'));return;}
      const chunks=[];let bytes=0;res.on('data',chunk=>{bytes+=chunk.length;if(bytes>1500000){req.destroy(Error('页面内容过大。'));return;}chunks.push(chunk);});res.on('error',reject);res.on('end',()=>{
        try {const charset=/charset\s*=\s*["']?([^;\s"']+)/i.exec(res.headers['content-type']||'')?.[1]||'utf-8';resolve({html:new TextDecoder(charset).decode(Buffer.concat(chunks))});}catch{reject(Error('页面编码暂不支持。'));}
      });
    });req.setTimeout(12000,()=>req.destroy(Error('官网页面读取超时。')));req.on('error',reject);
  });
  if(result.redirect)return readOfficialPage(result.redirect,redirects+1);
  const title=compact(result.html.match(/<title[^>]*>([\s\S]*?)<\/title>/i)?.[1]||url.hostname);
  const text=compact(result.html.replace(/<(script|style|nav|footer)\b[^>]*>[\s\S]*?<\/\1>/gi,' ').replace(/<[^>]+>/g,' ').replace(/&nbsp;|&#160;/g,' ').replace(/&amp;/g,'&').replace(/&lt;/g,'<').replace(/&gt;/g,'>').replace(/&#(\d+);/g,(_,n)=>Number(n)<=0x10ffff?String.fromCodePoint(Number(n)):' '));
  if(text.length<80)throw Error('页面可读文字不足。');
  return {url:url.href,title,text:text.slice(0,18000),text_truncated:text.length>18000,checked_at:new Date().toISOString(),source_type:'official'};
}
export async function webSearch(query) {
  const key=process.env.TAVILY_API_KEY;if(!key)throw Error('真实推荐需要配置 TAVILY_API_KEY。');
  const res=await fetch('https://api.tavily.com/search',{method:'POST',headers:{Authorization:`Bearer ${key}`,'Content-Type':'application/json'},body:JSON.stringify({query,search_depth:'basic',max_results:6,include_answer:false,include_raw_content:false}),signal:AbortSignal.timeout(20000)});
  if(!res.ok)throw Error('联网搜索暂不可用，请稍后重试。');
  const data=await res.json();return (data.results||[]).map(x=>({url:x.url,title:x.title}));
}
export function buildQueries(profile) {
  const p=profile.student_profile,i=p.interests||{},domains=i.future_goal?.priority_domains||i.accepted_topics||[];
  const targets=[...domains,...(i.custom_topic?[i.custom_topic]:[])].filter(x=>typeof x==='string'&&x.trim()).slice(0,3);
  if(!targets.length)return [];
  return targets.flatMap(topic=>[`${topic.slice(0,120)} 导师 研究方向 site:edu.cn`,`${topic.slice(0,120)} 研究组 研究方法 论文 site:edu.cn`]).slice(0,4);
}
