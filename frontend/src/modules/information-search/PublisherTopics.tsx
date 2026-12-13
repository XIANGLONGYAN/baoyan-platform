import { useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { errorMessage, request } from '../../shared/http';

export default function PublisherTopics({id,topics}:{id:string;topics:string[]}) {
  const cache=useQueryClient();
  const [editing,setEditing]=useState<string|null>(null);
  const terms=(editing??topics.join('，')).split(/[,，、\n]/).map(s=>s.trim()).filter(Boolean);
  const valid=terms.length<=6&&terms.every(t=>t.length<=32);
  const save=useMutation({
    mutationFn:()=>request('/information-search/follows/'+id+'/topics',{method:'PUT',body:JSON.stringify({topics:terms})}),
    onSuccess:async()=>{await cache.invalidateQueries({queryKey:['information-follows']});setEditing(null);},
  });
  return <details><summary>推送主题{topics.length?' · '+topics.join('、'):' · 全部文章'}</summary>
    <label>文章需同时包含的关键词（用逗号分开，留空接收全部）
      <input value={editing??topics.join('，')} onChange={e=>setEditing(e.target.value)} />
    </label>
    {!valid&&<p role="alert">最多填写6个关键词，每个不超过32字。</p>}
    <button type="button" className="button button--secondary" disabled={editing===null||!valid||save.isPending} onClick={()=>save.mutate()}>保存主题</button>
    {save.isError&&<p role="alert">{errorMessage(save.error)}</p>}
  </details>;
}
