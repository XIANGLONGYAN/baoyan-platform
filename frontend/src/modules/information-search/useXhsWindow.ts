import { useLayoutEffect, useRef, useState } from 'react';
import { useMutation } from '@tanstack/react-query';
import { request } from '../../shared/http';

export const localXhsLogin = '/web-api/local-preview/diandian/authorize';
const waitLimit = 120_000;
// Allow for an actual browser launch and navigation before offering manual recovery.
const openLimit = 35_000;

// This marker only restores a short status check. It is never proof of login
// or permission to submit a query after reloading the page.
export function useXhsWindow(owner:string, path:string|null|undefined, onConfirmed:()=>void, turnKey?:string) {
  const key = 'baoyan.xhs-pending.' + owner + '.' + (turnKey || 'panel');
  const generation = useRef(0);
  const [attempt, setAttempt] = useState<{until:number; restored:boolean; ticket:number}>();
  const [notice, setNotice] = useState('');
  const callback = useRef(onConfirmed);
  callback.current = onConfirmed;
  function finish(message='') {
    try { sessionStorage.removeItem(key); } catch { /* Optional storage. */ }
    setAttempt(undefined);
    setNotice(message);
  }
  useLayoutEffect(()=>{
    // A delayed open or poll must not take ownership of a new account or turn.
    const ticket = ++generation.current;
    setAttempt(undefined);
    setNotice('');
    if(path !== localXhsLogin) return;
    try {
      const until = Number(sessionStorage.getItem(key));
      const remaining = until - Date.now();
      if(remaining > 0 && remaining <= waitLimit) setAttempt({until, restored:true, ticket});
      else sessionStorage.removeItem(key);
    } catch { /* A fresh check still works without persistence. */ }
    return ()=>{generation.current++;};
  },[key,path]);
  const authorize = useMutation({
    // A paused mutation can otherwise open a window on reconnection after
    // the user closed the panel or moved on to another search.
    networkMode:'always',
    mutationFn:()=>{
      if(!navigator.onLine)throw new Error('offline');
      return request(path!.slice('/web-api'.length),{
        method:'POST',expectedUser:owner,signal:AbortSignal.timeout(openLimit),
      });
    },
    retry:false,
    onMutate:()=>{setNotice('');return generation.current;},
    onSuccess:(_,__,ticket)=>{
      if(path !== localXhsLogin || ticket !== generation.current) return;
      const until = Date.now() + waitLimit;
      try { sessionStorage.setItem(key,String(until)); } catch { /* Optional storage. */ }
      setAttempt({until,restored:false,ticket});
    },
  });
  useLayoutEffect(()=>{
    if(!attempt || attempt.ticket !== generation.current || path !== localXhsLogin) return;
    const {until,restored} = attempt;
    const controller = new AbortController();
    let timer:number;
    const expire = ()=>{
      controller.abort();
      finish('尚未确认登录，请重新检查。');
    };
    const deadline = window.setTimeout(expire, Math.max(0,until-Date.now()));
    async function poll() {
      if(controller.signal.aborted) return;
      if(Date.now()>=until) return expire();
      if(document.hidden) {
        timer = window.setTimeout(poll, 2500);
        return;
      }
      try {
        const state = await request<{xhs_window_confirmed?:boolean; xhs_local_login?:boolean; xhs_window_open?:boolean}>(
          '/information-search/platform-capabilities', {signal:controller.signal, expectedUser:owner});
        if(controller.signal.aborted) return;
        if(Date.now()>=until) return expire();
        if(!state.xhs_local_login) {
          finish('暂时无法确认登录状态。');
          return;
        }
        // The login tab can close between the server's confirmation and window checks.
        if(state.xhs_window_confirmed) {
          if(document.hidden || (restored && turnKey)) finish('已确认登录，点击继续搜索。');
          else {
            finish();
            callback.current();
          }
          return;
        }
        if(state.xhs_window_open === false) {
          finish('窗口已关闭，尚未确认登录。');
          return;
        }
      } catch { /* Manual continue remains available. */ }
      if(!controller.signal.aborted) timer = window.setTimeout(poll, 2500);
    }
    timer = window.setTimeout(poll, 1000);
    return ()=>{controller.abort(); window.clearTimeout(timer); window.clearTimeout(deadline);};
  },[attempt,owner,path,key,turnKey]);
  return {authorize, waiting:!!attempt, restored:attempt?.restored, notice, stop:()=>finish()};
}
