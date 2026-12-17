import { useEffect, useRef } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router';
import { ApiError, request } from '../../shared/http';
import { useZhihuReader } from './ZhihuLogin';
import ReaderGuide from '../../shared/ReaderGuide';
import * as library from '../information-library/api';
import { queueArticle, resumeArticle, stopArticle, useReaderState } from '../information-library/articleReader';
import type { components } from './api.generated';

type Reading = components['schemas']['ReadingSupplement'];
type Selection = components['schemas']['ReadingSelection'];
type Target = {owner:string; task:string; turn:string};
type Article = Target & {url:string; title:string; kind:'zhihu'|'wechat'; savedId?:string; onSaved:(id:string)=>void};
const zhihuQuestion = /^https:\/\/(?:www\.)?zhihu\.com\/question\/\d+\/?(?:[?#]|$)/;

// A paused mutation can resume after the user has left the selected turn.
// Check connectivity immediately and never enqueue a deferred submission.
const offline = new Error('reader-offline');
const offlineMessage = '提交时未联网，内容未发送。联网后请重新提交。';

function Supplement({owner,task,turn,item}: Target & {item:library.Item}) {
  const supplement=useMutation({
    networkMode:'always',
    mutationFn:()=> {
      if(!navigator.onLine)throw offline;
      const selection:Selection={item_id:item.id,expected_revision:item.revision,snapshot_sha256:item.snapshot_sha256};
      return request<Reading>('/information-search/workflow/tasks/'+task+'/turns/'+turn+'/reading',{
        method:'POST',expectedUser:owner,body:JSON.stringify(selection),signal:AbortSignal.timeout(45000),
      });
    },
    retry:false,
    gcTime:0,
  });
  const changed=supplement.error instanceof ApiError && [404,409].includes(supplement.error.status);
  if (supplement.isSuccess) {
    const {text,quotes}=supplement.data;
    if (!text) return <span role="status">这篇收藏没有补充到相关内容。</span>;
    return <div className="experience-reading-result" role="status">
      <strong>我的收藏 · 补充回答</strong>
      <p>{text}</p>
      {!!quotes?.length && <details><summary>查看收藏摘录</summary>
        {quotes.map(quote=><blockquote key={quote}>{quote}</blockquote>)}
      </details>}
    </div>;
  }
  return <>
    <button type="button" className="text-link" disabled={supplement.isPending || changed}
      onClick={()=>supplement.mutate()}>
      {supplement.isPending?'正在整理这篇收藏…':'用模型补充回答'}
    </button>
    {!supplement.isPending&&!changed&&<small>将发送本篇正文、本轮问题和已有结论</small>}
    {supplement.isError&&<span role="alert">{supplement.error===offline?offlineMessage:changed?'收藏或搜索已更新，请刷新页面。':'暂时未能补充，请重试。'}</span>}
  </>;
}

function SavedReading({owner,task,turn,savedId,kind}:Target & {savedId:string;kind:Article['kind']}) {
  const progress=useReaderState(savedId);
  const reading=progress?.message;
  const {data:item,isError}=useQuery({
    queryKey:[...library.key,'item',savedId],
    queryFn:({signal})=>request<library.Item>('/information-library/items/'+encodeURIComponent(savedId),{signal,expectedUser:owner}),
    retry:false,
  });
  const entry='/research/library?item='+encodeURIComponent(savedId);
  const action=progress?.action;
  const eligible=item?.snapshot.text.trim()&&(!item.snapshot.warnings?.length||
    item.snapshot.warnings.length===1&&item.snapshot.warnings[0]==='个人浏览器读取的正文');
  const paired = useZhihuReader(owner, kind==='zhihu' && !!item && !item.snapshot.text);
  const questionOnly=kind==='zhihu'&&item&&zhihuQuestion.test(item.url);
  if(isError||item&&!item.active)return <span role="status">这篇收藏已不可用。</span>;
  return <>
    <Link to={entry}>打开收藏</Link>
    {item?.kind===kind&&!questionOnly&&(item.snapshot.text
      ? eligible?<Supplement key={item.snapshot_sha256+':'+item.revision}
          owner={owner} task={task} turn={turn} item={item}/>:<span>手动填写的正文可在收藏中整理。</span>
      : (kind==='wechat'||paired||action==='confirm')&&<>
          {action==='confirm'&&<button type="button" className="text-link" onClick={()=>resumeArticle(savedId)}>确认原文可读，继续补读</button>}
          {action==='confirm'||action==='verify'
            ?<button type="button" className="text-link" onClick={()=>stopArticle(savedId)}>停止本次补读</button>
            :<button type="button" className="text-link" disabled={action==='busy'} onClick={()=>queueArticle(item,true)}>用本机补读</button>}
          {reading&&<span role="status">{reading}</span>}
          {kind==='wechat'&&action==='pair'&&<ReaderGuide/>}
        </>)}
  </>;
}

export default function CandidateReading({owner,task,turn,url,title,kind,savedId,onSaved}:Article) {
  const cache=useQueryClient();
  const mounted=useRef(true);
  useEffect(()=>{mounted.current=true;return()=>{mounted.current=false;};},[]);
  const save=useMutation({
    networkMode:'always',
    mutationFn:(_readAfterSave:boolean)=>{
      if(!navigator.onLine)throw offline;
      return request<library.Item>('/information-library/links',{
        method:'POST',expectedUser:owner,body:JSON.stringify({url,title:Array.from(title).slice(0,500).join('')}),
      });
    },
    onSuccess:(item,readAfterSave)=>{
      if(!mounted.current||item.kind!==kind)return;
      cache.setQueryData([...library.key,'item',item.id],item);
      void cache.invalidateQueries({queryKey:library.key});
      onSaved(item.id);
      if(readAfterSave && kind==='wechat')queueArticle(item);
    },
    retry:false,
  });
  return <div className="information-actions result-bookmark experience-reading">
    {savedId?<SavedReading key={savedId} owner={owner} task={task} turn={turn} kind={kind} savedId={savedId}/>:
      save.isPending?<span role="status">正在保存…</span>:<>
        {kind==='wechat'&&
          <button type="button" className="text-link" onClick={()=>save.mutate(true)}>收藏并用本机补读</button>}
        {kind==='zhihu'&&<button type="button" className="text-link" onClick={()=>save.mutate(false)}>收藏链接</button>}
      </>}
    {save.isError&&<span role="alert">{save.error===offline?offlineMessage:library.message(save.error)}</span>}
  </div>;
}
