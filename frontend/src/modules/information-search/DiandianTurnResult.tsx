import { useEffect, useRef, useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { request } from '../../shared/http';
import type { components } from './api.generated';

type Report = components['schemas']['DiandianReport'] & Pick<components['schemas']['Result'],'authorization_url'>;

const reasons: Record<string,string> = {
  DIANDIAN_NOT_CONFIGURED: '当前工作台尚未启用点点连接。',
  DIANDIAN_BROWSER_UNAVAILABLE: '点点浏览器暂时不可用，本轮未取得回答。',
  DIANDIAN_COMPOSER_UNAVAILABLE: '点点输入框暂时不可用，本轮问题未发送。',
  DIANDIAN_SUBMIT_FAILED: '本轮问题未能提交给点点。',
  DIANDIAN_REFERENCES_MISSING: '点点返回的回答缺少可核对的原文链接。',
  DIANDIAN_LOGIN_REQUIRED: '点点需要本人登录。',
  DIANDIAN_ACCOUNT_RESTRICTED: '点点提示当前账号受限（300011）。请稍后重试本轮。',
  DIANDIAN_AUTHORIZATION_ERROR: '点点官网返回授权错误，本轮未取得回答。',
  DIANDIAN_AUTH_WINDOW_OPEN: '点点登录窗口已打开。完成登录并关闭该窗口后，可以重试本轮。',
  DIANDIAN_BUSY: '点点会话正在使用中。如已完成登录，请关闭登录窗口后重试本轮。',
  DIANDIAN_NETWORK_RESTRICTED: '点点限制了当前网络。',
  DIANDIAN_VERIFICATION_REQUIRED: '点点要求本人完成平台验证。',
  DIANDIAN_ANSWER_TIMEOUT: '点点未在本轮返回回答。',
  DIANDIAN_TIMEOUT: '点点未在本轮返回回答。',
};

export function DiandianRecovery({owner,task,turn,reports,completed,onRetry}:{
  owner:string;task:string;turn:string;reports:Report[];completed:boolean;onRetry:()=>Promise<void>
}) {
  const [queued,setQueued]=useState(false);
  const requested=useRef(false);
  const path=`/information-search/workflow/tasks/${task}/turns/${turn}/diandian`;
  const login=reports.find(report=>['DIANDIAN_LOGIN_REQUIRED','DIANDIAN_AUTH_WINDOW_OPEN','DIANDIAN_BUSY'].includes(report.reason||''));
  const restricted=reports.some(report=>report.reason==='DIANDIAN_ACCOUNT_RESTRICTED');
  const recover=useQuery({
    queryKey:['diandian-login',owner,task,turn],enabled:!!login&&!login.authorization_url,
    queryFn:({signal})=>request<Pick<Report,'authorization_url'>>(path,{expectedUser:owner,signal}),retry:false,
  });
  const loginPath=login?.authorization_url||recover.data?.authorization_url;
  const lacksLoginEntry=login?.reason==='DIANDIAN_LOGIN_REQUIRED'&&recover.isSuccess&&!loginPath;
  const authorize=useMutation({
    mutationFn:()=>request(loginPath!.slice('/web-api'.length),{method:'POST',expectedUser:owner}),retry:false,
  });
  const retry=useMutation({mutationFn:onRetry,retry:false});
  useEffect(()=>{
    if(queued&&completed&&requested.current){
      requested.current=false;
      setQueued(false);
      if(login||restricted)retry.mutate();
    }
  },[queued,completed,login,restricted,retry.mutate]);
  if(!login&&!restricted)return null;
  function resume(){
    if(completed)retry.mutate();
    else{requested.current=true;setQueued(true);}
  }
  return <section className="experience-dian-recovery" aria-label="小红书点点连接">
    <strong>小红书点点</strong><p role="status">{reasons[(login||reports.find(r=>r.reason==='DIANDIAN_ACCOUNT_RESTRICTED'))?.reason||'']}</p>
    {login&&loginPath?.startsWith('/web-api/')&&<button type="button" className="button" disabled={authorize.isPending} onClick={()=>authorize.mutate()}>登录点点</button>}
    {lacksLoginEntry&&<p>当前工作台未提供点点登录入口。</p>}
    {(login||restricted)&&<button type="button" className="button" disabled={retry.isPending||queued} onClick={resume}>{queued?'已记录，将在本轮继续':retry.isPending?'正在更新综合结果…':login&&!lacksLoginEntry?'已登录，继续搜索':'重试本轮'}</button>}
    {authorize.isError&&<p role="alert">登录窗口未能打开。</p>}
    {retry.isError&&<p role="alert">本轮更新失败，请重试。</p>}
  </section>;
}

export default function DiandianTurnResult({reports,hasAnswer}:{reports:Report[];hasAnswer:boolean}) {
  const results=reports.filter(r=>!['DIANDIAN_LOGIN_REQUIRED','DIANDIAN_AUTH_WINDOW_OPEN','DIANDIAN_BUSY','DIANDIAN_ACCOUNT_RESTRICTED'].includes(r.reason||''));
  const shown=new Set<string>();
  return <>
    {results.map(report=>{
      const refs=(report.references||[]).filter(link=>/^https?:\/\//i.test(link.url));
      const answer=report.status==='ready'&&refs.length ? report.answer?.trim() : '';
      if(report.status==='running'||(hasAnswer&&report.reason!=='DIANDIAN_VERIFICATION_REQUIRED'))return null;
      const text=answer||reasons[report.reason||'']||'本轮未取得带原文来源的点点回答。';
      if(shown.has(text))return null;
      shown.add(text);
      return answer?<p key={report.goal_id} style={{whiteSpace:'pre-wrap'}}>{text}</p>:<p key={report.goal_id} role="status">{text}</p>;
    })}
  </>;
}
