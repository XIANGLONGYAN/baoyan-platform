import type { components } from './api.generated';

type Schema = components['schemas'];
type Card = Schema['Card'];
type Answer = Schema['AnswerBlock'];
type Lead = Schema['UnreadCandidate'];
type Turn = Schema['TurnView'];
type Inputs = Pick<Turn,'diandian_reports'|'zhihu_candidates'|'wechat_candidates'|'xiaohongshu_candidates'> & {
  cards:Card[];
  answer_blocks:Answer[];
};

const order = ['official','xiaohongshu','wechat','zhihu','other'] as const;
type Platform = typeof order[number];
type Original = {url:string;title:string};
type Section = {
  platform:Platform;
  bullets:Answer[];
  cards:Card[];
  originals:Original[];
  leads:Lead[];
};
export const safeZhihuUrl = /^https:\/\/(?:www\.zhihu\.com\/question\/\d+(?:\/answer\/\d+)?|zhuanlan\.zhihu\.com\/p\/\d+)$/;
export const safeWechatArticle = /^https:\/\/mp\.weixin\.qq\.com\/s(?:\/[a-zA-Z0-9_-]+)?(?:\?[^\s#]*)?$/;

function address(value:string) {
  if(!/^https?:\/\//i.test(value)||/[\s\\]/.test(value)) return;
  try {
    const url=new URL(value);
    if(!url.username&&!url.password) return url;
  } catch { return; }
}

// References in an upstream answer can lead to several different sites.
// A forwarded university notice does not turn into a personal experience.
function origin(url:URL):Platform {
  const host=url.hostname;
  if (host==='mp.weixin.qq.com') return 'wechat';
  if (/^(?:www\.|zhuanlan\.)?zhihu\.com$/.test(host)) return 'zhihu';
  if (/^(?:www\.)?(?:xiaohongshu\.com|xhslink\.com|xhslink\.cn)$/.test(host)) return 'xiaohongshu';
  if (/\.(?:edu\.cn|edu\.hk|edu|ac\.cn)$/.test(host)) return 'official';
  return 'other';
}

export function linkPlatform(value:string):Platform {
  const url=address(value);
  return url?origin(url):'other';
}

function identity(url:URL) {
  const note=/^\/(?:explore|search_result|discovery\/item)\/([0-9a-f]{24})\/?$/i.exec(url.pathname);
  if (origin(url)==='xiaohongshu'&&note) return 'note:'+note[1].toLowerCase();
  // Preserve the original URL including signed parameters for navigation.
  return url.href;
}

export function organizeResults(view:Inputs) {
  const groups=new Map<Platform,Section>();
  function group(platform:Platform):Section {
    const section=groups.get(platform)??{platform,bullets:[],cards:[],originals:[],leads:[]};
    groups.set(platform,section);
    return section;
  }
  const seen=new Map<string,Platform>();
  const summary:Answer[]=[];
  const cited=new Set<string>();
  const answers:Answer[]=[];
  for(const card of view.cards) {
    const url=address(card.url);
    if (!url) continue;
    seen.set(identity(url),card.platform);
    group(card.platform).cards.push(card);
  }
  function addLink(item:Original,lead?:Lead) {
    const url=address(item.url);
    if (!url) return;
    const key=identity(url);
    const existing=seen.get(key);
    if (existing) return existing;
    const platform=origin(url);
    seen.set(key,platform);
    if(lead) group(platform).leads.push(lead);
    else group(platform).originals.push(item);
    return platform;
  }
  for(const item of view.zhihu_candidates??[]) if(safeZhihuUrl.test(item.url)) addLink(item,item);
  for(const item of view.wechat_candidates??[]) if(safeWechatArticle.test(item.url)) addLink(item,item);
  for(const item of view.xiaohongshu_candidates??[]) {
    const url=address(item.url);
    if(url&&origin(url)==='xiaohongshu') addLink(item,item);
  }
  // Only assessed statements can become bullets. A link-only fallback remains a link.
  for(const block of view.answer_blocks) {
    const citations=block.citations.filter(c=>address(c.url));
    const platforms=new Set(citations.map(c=>addLink({url:c.url,title:c.label})));
    if (!citations.length||block.text.trim()==='小红书原文链接，暂未纳入总结。') continue;
    const point={...block,citations};
    answers.push(point);
    for(const citation of citations) cited.add(citation.doc_id);
    const [platform]=platforms;
    if (!summary.length||platforms.size!==1||!platform||block.text.includes('\n研究方向：')) summary.push(point);
    else group(platform).bullets.push(point);
  }
  for(const report of view.diandian_reports??[]) {
    if (report.status==='ready') for(const ref of report.references??[]) addLink(ref);
  }
  const sections=order.flatMap(key=>groups.get(key)??[]);
  // An unclassified citation alone is not a second independent search channel.
  const grouped=sections.filter(s=>s.platform!=='other').length>1;
  return {summary:grouped?summary:answers,sections,grouped,cited};
}

/** Cards in the order the grouped page shows them, for ordinal follow-ups like “第一篇”. */
export function displayedCardIds(view: Inputs) {
  return organizeResults(view).sections.flatMap(section => section.cards.map(card => card.doc_id));
}
