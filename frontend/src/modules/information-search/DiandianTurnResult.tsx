import { useEffect, useRef, useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { request } from '../../shared/http';
import { useXhsWindow } from './useXhsWindow';
import type { components } from './api.generated';

type Report = components['schemas']['DiandianReport'] & Pick<components['schemas']['Result'],'authorization_url'>;

const reasons: Record<string,string> = {
  DIANDIAN_NOT_CONFIGURED: '当前工作台尚未启用小红书连接。',
  DIANDIAN_BROWSER_UNAVAILABLE: '小红书连接暂时不可用，本轮未取得回答。',
  DIANDIAN_COMPOSER_UNAVAILABLE: '小红书检索暂时不可用，本轮问题未发送。',
  DIANDIAN_SUBMIT_FAILED: '本轮问题未能发送到小红书。',
  DIANDIAN_NO_MATCH: '小红书暂无符合本轮条件的原文。',
  DIANDIAN_TURN_CHANGED: '小红书对话已变化，请重试本轮。',
  DIANDIAN_REFERENCES_MISSING: '小红书结果缺少可核对的原文链接。',
  DIANDIAN_LOGIN_REQUIRED: '请登录小红书后继续搜索。',
  DIANDIAN_ACCOUNT_RESTRICTED: '小红书账号暂时受限。请稍后重试本轮。',
  DIANDIAN_AUTHORIZATION_ERROR: '小红书授权失败，本轮未取得回答。',
  DIANDIAN_AUTH_WINDOW_OPEN: '请在已打开的小红书窗口完成登录。',
  DIANDIAN_BUSY: '小红书会话正在使用中。如已完成登录，请关闭登录窗口后重试本轮。',
  DIANDIAN_NETWORK_RESTRICTED: '小红书限制了当前网络，请稍后重试。',
  DIANDIAN_VERIFICATION_REQUIRED: '请在小红书完成本人验证。',
  DIANDIAN_ANSWER_TIMEOUT: '小红书检索超时。',
  DIANDIAN_TIMEOUT: '小红书检索超时。',
};

const loginReasons = ['DIANDIAN_LOGIN_REQUIRED','DIANDIAN_AUTH_WINDOW_OPEN','DIANDIAN_BUSY','DIANDIAN_VERIFICATION_REQUIRED'];
const retryReasons = ['DIANDIAN_NETWORK_RESTRICTED','DIANDIAN_ACCOUNT_RESTRICTED','DIANDIAN_BROWSER_UNAVAILABLE','DIANDIAN_ANSWER_TIMEOUT','DIANDIAN_TIMEOUT',
  'DIANDIAN_REFERENCES_MISSING','DIANDIAN_TURN_CHANGED','DIANDIAN_COMPOSER_UNAVAILABLE','DIANDIAN_SUBMIT_FAILED','DIANDIAN_AUTHORIZATION_ERROR'];

export function DiandianRecovery({owner,task,turn,reports,completed,onRetry}:{
  owner:string;task:string;turn:string;reports:Report[];completed:boolean;onRetry:()=>Promise<void>
}) {
  const [queued,setQueued]=useState(false);
  const requested=useRef(false);
  const path=`/information-search/workflow/tasks/${task}/turns/${turn}/diandian`;
  const login=reports.find(report=>loginReasons.includes(report.reason||''));
  const retryable=reports.find(report=>retryReasons.includes(report.reason||''));
  const supplied=login?.authorization_url?.startsWith('/web-api/')?login.authorization_url:undefined;
  const recover=useQuery({
    queryKey:['diandian-login',owner,task,turn],enabled:!!login&&!supplied,
    queryFn:({signal})=>request<Pick<Report,'authorization_url'>>(path,{
      expectedUser:owner,signal:AbortSignal.any([signal,AbortSignal.timeout(10000)]),
    }),retry:false,networkMode:'always',
  });
  const loginPath=login && (supplied||recover.data?.authorization_url);
  const usableEntry=loginPath?.startsWith('/web-api/');
  const lookupFailed=!!login&&!usableEntry&&recover.isError;
  const lacksLoginEntry=!!login&&!usableEntry&&recover.isSuccess;
  const retry=useMutation({mutationFn:onRetry,retry:false});
  const {authorize,waiting,restored,notice,stop}=useXhsWindow(owner,loginPath,resume,task+':'+turn);
  useEffect(()=>{
    if(queued&&completed&&requested.current){
      requested.current=false;
      setQueued(false);
      if(login||retryable)retry.mutate();
    }
  },[queued,completed,login,retryable,retry.mutate]);
  if(!login&&!retryable)return null;
  function resume(){
    if(requested.current||retry.isPending||!login&&!retryable)return;
    stop();
    if(completed)retry.mutate();
    else{requested.current=true;setQueued(true);}
  }
  return <section className="experience-dian-recovery" aria-label="小红书连接">
    <strong>小红书</strong>{!waiting&&!notice&&<p role="status">{login?.reason==='DIANDIAN_LOGIN_REQUIRED'?'需要登录':
      login?.reason==='DIANDIAN_VERIFICATION_REQUIRED'?'需要验证':reasons[(login||retryable)?.reason||'']}</p>}
    {login&&usableEntry&&<button type="button" className="button" disabled={authorize.isPending||waiting||queued||retry.isPending} onClick={()=>authorize.mutate()}>{authorize.isPending?'正在打开窗口…':login.reason==='DIANDIAN_VERIFICATION_REQUIRED'?'去小红书验证':'登录小红书'}</button>}
    {login&&!usableEntry&&recover.isPending&&<span role="status">正在获取入口…</span>}
    {lookupFailed&&<button type="button" className="button" disabled={recover.isFetching}
      onClick={()=>void recover.refetch()}>{recover.isFetching?'正在获取入口…':login.reason==='DIANDIAN_VERIFICATION_REQUIRED'?'重新获取验证入口':'重新获取登录入口'}</button>}
    {waiting&&<p role="status">{restored?'正在检查本人登录状态…':'确认后将自动继续本轮搜索。'}</p>}
    {notice&&<p role="status">{notice}</p>}
    {lacksLoginEntry&&<p>请先在「平台连接」中确认小红书状态。</p>}
    {(!login||usableEntry||lacksLoginEntry)&&<button type="button" className="button" disabled={authorize.isPending||retry.isPending||queued} onClick={resume}
      aria-label={login&&!lacksLoginEntry&&!queued&&!retry.isPending?'已登录，继续搜索':undefined}>
      {queued?'已记录，将在本轮继续':retry.isPending?'正在更新综合结果…':login&&!lacksLoginEntry
        ?<><span className="workflow-retry-prefix">已登录，</span>继续搜索</>:'重试本轮'}
    </button>}
    {authorize.isError&&<p role="alert">请检查小红书窗口。已登录可继续搜索，未打开请重试。</p>}
    {retry.isError&&<p role="alert">本轮更新失败，请重试。</p>}
  </section>;
}

export default function DiandianTurnResult({reports,hasAnswer}:{reports:Report[];hasAnswer:boolean}) {
  const results=reports.filter(r=>![...loginReasons,...retryReasons].includes(r.reason||''));
  const shown=new Set<string>();
  return <>
    {results.map(report=>{
      if(report.status==='ready'||report.status==='running'||hasAnswer)return null;
      const text=reasons[report.reason||'']||'本轮未取得小红书原文。';
      if(shown.has(text))return null;
      shown.add(text);
      return <p key={report.goal_id} role="status">{text}</p>;
    })}
  </>;
}
