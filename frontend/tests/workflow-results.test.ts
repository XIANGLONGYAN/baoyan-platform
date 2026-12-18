import assert from 'node:assert/strict';
import test from 'node:test';
import { displayedCardIds, organizeResults } from '../src/modules/information-search/workflowResults.ts';

const official='https://graduate.example.edu.cn/news/1001';
const wechat='https://mp.weixin.qq.com/s/article';
const zhihu='https://www.zhihu.com/question/12/answer/13';
const xhs='https://www.xiaohongshu.com/explore/'+'a'.repeat(24);
function point(text:string,...urls:string[]) {
  return {goal_id:'g',text,citations:urls.map(url=>({url,label:text,doc_id:url,evidence_id:'e'}))};
}
function lead(url:string) {
  return {url,title:'链接',read_status:'excerpt_only' as const};
}

test('a summary and independent statements keep citations, not input or retrieval order',()=>{
  const overview=point('综合',wechat,official);
  const v=organizeResults({cards:[],answer_blocks:[overview,point('问答',zhihu),
    point('通知',official),point('提醒',wechat),point('面试',xhs),point('共同点',wechat,zhihu)]});
  assert.equal(v.grouped,true);
  assert.deepEqual(v.sections.map(s=>s.platform),['official','xiaohongshu','wechat','zhihu']);
  assert.deepEqual(v.summary.map(s=>s.text),['综合','共同点']);
  assert.deepEqual(v.sections.map(s=>s.bullets[0].text),['通知','面试','提醒','问答']);
  assert.deepEqual(v.sections.map(s=>s.bullets[0].citations[0].url),[official,xhs,wechat,zhihu]);
});

test('links have no generated facts and duplicate signed notes keep a real link',()=>{
  const signed=xhs+'?xsec_token=sample';
  const v=organizeResults({cards:[],answer_blocks:[],zhihu_candidates:[lead(zhihu)],
    xiaohongshu_candidates:[lead(signed),lead(xhs.replace('explore','discovery/item'))],
    diandian_reports:[{status:'ready',goal_id:'g',question:'测试',answer:'不直接展示',
      references:[{title:'公告',url:official,read_status:'source_link'},{title:'经历',url:xhs,read_status:'source_link'}]}]});
  assert.deepEqual(v.sections.map(s=>s.platform),['official','xiaohongshu','zhihu']);
  assert.equal(v.summary.length,0);
  assert.ok(v.sections.every(s=>s.bullets.length===0));
  assert.equal(v.sections[1].originals.length,0);
  assert.deepEqual(v.sections[1].leads.map(r=>r.url),[signed]);
});

test('empty, unsafe or unrelated links do not create missing platform sections',()=>{
  const v=organizeResults({cards:[],answer_blocks:[point('通知',official),point('参考','https://example.com/a')],
    zhihu_candidates:[lead(zhihu+'.invalid')],xiaohongshu_candidates:[lead('javascript:noop'),lead('https://xiaohongshu.com.invalid/abc')]});
  assert.equal(v.grouped,false);
  assert.deepEqual(v.sections.map(g=>g.platform),['official','other']);
  assert.deepEqual(v.summary.map(b=>b.text),['通知','参考']);
});

test('a failed merge keeps the original, not a status sentence as an answer',()=>{
  const v=organizeResults({cards:[],answer_blocks:[point('小红书原文链接，暂未纳入总结。',xhs),point('准备要求',official)]});
  assert.deepEqual(v.summary.map(b=>b.text),['准备要求']);
  assert.equal(v.sections[1].originals[0].url,xhs);
  assert.equal(v.sections[1].bullets.length,0);
});

test('a WeChat title has its own section and is replaced by the same original after verification',()=>{
  const base={answer_blocks:[point('官方要求',official)],wechat_candidates:[
    lead(wechat),lead('https://mp.weixin.qq.com.invalid/s/wrong'),lead('https://mp.weixin.qq.com/mp/verify')
  ]};
  const pending=organizeResults({...base,cards:[]});
  assert.deepEqual(pending.sections.map(g=>g.platform),['official','wechat']);
  assert.deepEqual(pending.sections[1].leads.map(l=>l.url),[wechat]);
  assert.deepEqual(pending.sections[1].bullets,[]);
  const ready=organizeResults({...base,cards:[{platform:'wechat',url:wechat,title:'材料',doc_id:'w1',goal_id:'g',
    summary:'恢复后的摘要',read_text:'原文',text_truncated:false,publisher:'示例'}]});
  assert.equal(ready.sections[1].cards.length,1);
  assert.equal(ready.sections[1].leads.length,0);
});


test('ordinal follow-ups use the grouped page order, not the raw card order',()=>{
  const card=(platform:'official'|'wechat',doc_id:string,url:string)=>({platform,url,title:doc_id,doc_id,goal_id:'g',
    summary:'',read_text:'',text_truncated:false});
  const view={cards:[card('wechat','w1',wechat),card('official','o1',official),card('wechat','w2',wechat+'?b=2')],
    answer_blocks:[point('综合',wechat,official)]};
  const v=organizeResults(view);
  assert.deepEqual(v.sections.map(s=>s.platform),['official','wechat']);
  assert.deepEqual(displayedCardIds(view),['o1','w1','w2']);
});
