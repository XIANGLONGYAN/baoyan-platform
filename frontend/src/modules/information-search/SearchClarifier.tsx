import {useEffect,useRef,useState} from 'react';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {request,errorMessage} from '../../shared/http';
import type {components} from './api.generated';
import {searchClarifications,type SearchQuestion} from './search-clarifications';

type Memory=components['schemas']['SearchMemory'];
type Confirmation=components['schemas']['SearchMemoryConfirmation'];
type Preparation=components['schemas']['SearchPreparation'];

export default function SearchClarifier({question,model,onReady,onCancel}:{question:string;model:string;onReady:(question:string)=>void;onCancel:()=>void}) {
  const cache=useQueryClient();
  const [preparedQuestion,setPreparedQuestion]=useState(question);
  const [clarificationText,setClarificationText]=useState(question);
  const memory=useQuery({queryKey:['experience-search-preparation',preparedQuestion,model],queryFn:({signal})=>request<Preparation>('/information-search/experience-prepare',{method:'POST',signal,body:JSON.stringify({question:preparedQuestion,model_choice:model})}),retry:false,refetchOnWindowFocus:false,staleTime:0,gcTime:0});
  const initialized=useRef(false);
  const dialog=useRef<HTMLDialogElement>(null);
  const [questions,setQuestions]=useState<SearchQuestion[]>([]);
  const [index,setIndex]=useState(0);
  const [value,setValue]=useState('');
  useEffect(()=>{
    if(!memory.data || memory.isFetching || initialized.current)return;
    if(memory.data.lookup_error || memory.data.clarification)return;
    initialized.current=true;
    const pending=searchClarifications(preparedQuestion,memory.data.memory);
    const candidate=memory.data.institution;
    if(candidate)pending.unshift({kind:'institution',key:candidate.key,value:candidate.school+' '+candidate.department,source_url:candidate.source_url});
    if(!pending.length){onReady(preparedQuestion);return;}
    setQuestions(pending);setValue(defaultValue(pending[0]));
  },[memory.data,memory.isFetching,question,onReady]);
  useEffect(()=>{if((questions.length || memory.data?.clarification) && dialog.current && !dialog.current.open)dialog.current.showModal();},[questions,memory.data?.clarification]);
  const save=useMutation({mutationFn:(body:Confirmation)=>request<Memory>('/information-search/experience-search-memory',{method:'POST',body:JSON.stringify(body)}),onSuccess:(data,body)=>{
    cache.setQueryData(['experience-search-memory'],data);
    const next=index+1;
    cache.removeQueries({queryKey:['experience-search-preparation'],exact:false,type:'inactive'});
    if(next>=questions.length){onReady(preparedQuestion);return;}
    setIndex(next);setValue(defaultValue(questions[next]));
  }});
  function defaultValue(item:SearchQuestion){return item.kind==='institution'?item.value??'':item.kind==='term'?(item.key==='bg'?'申请背景':'面试经验'):'近两年';}
  const current=questions[index];
  if(memory.data?.clarification && !memory.isFetching)return <dialog ref={dialog} className="experience-clarifier" aria-label="先确认你的意思" onCancel={event=>{event.preventDefault();onCancel();}}>
    <form onSubmit={event=>{event.preventDefault();if(clarificationText.trim()){initialized.current=false;setPreparedQuestion(clarificationText.trim());}}}>
      <h2>先确认你的意思</h2><p>{memory.data.clarification}</p>
      <p>请补充或改写完整问题。确认目标后，再核对官网名称。</p>
      <label htmlFor="institution-intent">补充后的问题</label><textarea id="institution-intent" maxLength={1000} value={clarificationText} onChange={event=>setClarificationText(event.target.value)}/>
      <button type="button" className="button button--secondary" onClick={onCancel}>取消</button><button className="button button--primary" disabled={!clarificationText.trim()}>确认并继续核对</button>
    </form></dialog>;
  if(memory.isError)return <div role="alert"><p>{errorMessage(memory.error)}</p><button className="button button--secondary" onClick={()=>memory.refetch()}>重试</button><button className="button button--secondary" onClick={onCancel}>返回修改</button></div>;
  if(memory.data?.lookup_error)return <div role="alert"><p>暂未完成问题理解或官网名称核实，还没有开始跨平台搜索。</p><button className="button button--secondary" onClick={()=>memory.refetch()}>重新核实官网</button><button className="button button--secondary" onClick={onCancel}>返回修改问题</button></div>;
  if(!current)return <div><p role="status">正在理解问题并核实院系名称，随后请你确认搜索范围…</p><button type="button" className="button button--secondary" onClick={onCancel}>取消本次搜索</button></div>;
  return <dialog className="experience-clarifier" ref={dialog} aria-labelledby="experience-clarifier-title" onCancel={event=>{event.preventDefault();if(!save.isPending)onCancel();}}>
    <form onSubmit={event=>{event.preventDefault();if(value.trim())save.mutate({kind:current.kind,key:current.key,value:value.trim()});}}>
      <div className="experience-clarifier-top"><span>确认后开始搜索</span><button type="button" className="text-link" aria-label="取消本次搜索确认" disabled={save.isPending} onClick={onCancel}>关闭</button></div>
      <h2 id="experience-clarifier-title">{current.kind==='institution'?'你想查的是官网中的这个院系吗？':current.kind==='term'?(current.key==='bg'?'你说的“BG”，是指申请者背景吗？':'你说的“面经”，是指面试经验吗？'):'这次预推免面试经验，想看多长时间范围？'}</h2>
      {current.kind==='institution'?<>
        <p>你填写的是“{current.key}”。官网查到的全称为：</p><p><strong>{current.value}</strong></p>
        <a href={current.source_url} target="_blank" rel="noreferrer">查看官方依据</a>
        <p>确认后记住本次表述对应的院系。若不符合，请返回修改问题。</p>
      </>:current.kind==='term'?<>
        <p>{current.key==='bg'?'这里的背景包括本科院校、专业、成绩排名、英语水平和科研经历。官方报名条件与往届入营者背景会分别核对。':'包括面试过程、被问到的问题，以及准备和复盘经验。'}</p>
        <label className="experience-confirm-option"><input type="radio" name="meaning" checked={value===defaultValue(current)} onChange={()=>setValue(defaultValue(current))} disabled={save.isPending}/><span>是，指{defaultValue(current)}</span></label>
        <label htmlFor="experience-confirm-value">如果含义不同，请填写你指的内容</label>
        <input id="experience-confirm-value" maxLength={100} value={value===defaultValue(current)?'':value} onChange={event=>setValue(event.target.value)} placeholder={'输入你对“'+(current.key==='bg'?'BG':current.key)+'”的理解'} disabled={save.isPending}/>
        <p className="muted">确认后记住你的用词含义，之后使用相同表达时不再重复询问。</p>
      </>:<>
        <p>选择本次范围，之后搜索同类经验时默认沿用；你也可以在问题中指定其他时间。</p>
        {['近两年','近五年','不限年份'].map(option=><label className="experience-confirm-option" key={option}><input type="radio" name="time-range" value={option} checked={value===option} onChange={()=>setValue(option)} disabled={save.isPending}/><span>{option}</span></label>)}
      </>}
      {save.isError && <p role="alert">{errorMessage(save.error)}</p>}
      <div className="experience-clarifier-footer"><span>{index+1} / {questions.length}</span><button className="button button--primary" disabled={!value.trim() || save.isPending}>{save.isPending?'正在保存…':index+1<questions.length?'确认并继续':'确认并搜索'}</button></div>
    </form>
  </dialog>;
}
