import { Loading } from '../../shared/Loading';
import { PageHead } from '../../shared/PageHead';
import { useEffect, useRef, useState } from 'react';
import {useNavigate} from 'react-router';
import {answer as submitSessionAnswer, type Session} from './api';
import { Camera, Mic, Volume2 } from 'lucide-react';
import { useQuery } from '@tanstack/react-query';
import { capabilities, videoReceipt, videoFollowUp, message, tracks, type Track } from './api';
import { FLUSH_TIMEOUT, localChineseSpeech, loadChineseModel } from './localChineseSpeech';
import type { Recognition } from './speechInput';
import idleImage from './media/teacher-idle.webp';
import talkingVideo from './media/teacher-speaking.mp4';
import './videoInterview.css';

const openings: Record<Track,string> = {
  comprehensive: '请简单介绍一下你的研究兴趣，以及让你决定继续深造的一段经历。',
  research: '请介绍一个你参与的科研项目。你们想解决什么问题，你本人负责了哪一部分？',
  foundations: '请选择你熟悉的一个专业概念，用一个具体例子解释它是怎样起作用的。',
  english: 'Could you introduce a project you worked on and explain your own contribution?',
};
type Turn = {question:string; answer:string};
type Phase = 'setup' | 'asking' | 'answering' | 'submitting' | 'done';

const practiceQuestions: Record<Track, [string,string]> = {
  research: ['请选一个你亲自做过的方法选择，说说另一个备选方案，以及你取舍的依据。','如果再做一次，你会怎样检验结果是否可靠？'],
  comprehensive: ['请举一个你解决困难的例子，说明你本人采取了哪些行动。','如果给你更多时间，你最想改进哪一步？为什么？'],
  foundations: ['请举出刚才这个概念的一个适用条件，并说明它为什么重要。','能否给出一个反例，说明超出这个条件会怎样？'],
  english: ['Could you explain one decision you made and an alternative you considered?', 'What would you change if you could repeat the project, and how would you test it?'],
};

export default function VideoInterview({guided,onSaved}: {guided?:Session; onSaved?:(s:Session)=>void} = {}) {
  const navigate = useNavigate();
  const guidedNumber = useRef(0);
  const guidedRequest = useRef({signature:'',id:''});
  const [phase,setPhase] = useState<Phase>(guided?'submitting':'setup');
  const [track,setTrack] = useState<Track>('research');
  const [focus,setFocus] = useState('');
  const [question,setQuestion] = useState('');
  const [turns,setTurns] = useState<Turn[]>([]);
  const [text,setText] = useState('');
  const [listening,setListening] = useState(false);
  const [speaking,setSpeaking] = useState(false);
  const model = useQuery({queryKey:['interview-capabilities'],queryFn:capabilities,staleTime:0,refetchOnWindowFocus:'always'});
  const [fixedPractice,setFixedPractice] = useState(false);
  const [pendingTurns,setPendingTurns] = useState<Turn[] | null>(null);
  const [offerSkip,setOfferSkip] = useState(false);
  const [fixedQuestion,setFixedQuestion] = useState(false);
  const [camera,setCamera] = useState(false);
  const [cameraNote,setCameraNote] = useState('');
  const [voiceNote,setVoiceNote] = useState('');
  const [error,setError] = useState('');
  const self = useRef<HTMLVideoElement>(null);
  const teacher = useRef<HTMLVideoElement>(null);
  const stream = useRef<MediaStream | null>(null);
  const input = useRef<Recognition | null>(null);
  const voice = useRef<SpeechSynthesisUtterance | null>(null);
  const startupTimer = useRef<number | undefined>(undefined);
  const transcript = useRef('');
  // Set only when the recognizer delivers its flushed final result.
  const finalReceived = useRef(false);
  const epoch = useRef(0);
  const request = useRef<AbortController | null>(null);
  const busy = useRef(false);
  const sessionId = useRef('');
  const stepRequest = useRef({id:'',attempt:1});
  const [exhausted,setExhausted] = useState(false);
  const language = (guided?.request.track || track) === 'english' ? 'en-US' : 'zh-CN';

  function write(value:string) {
    transcript.current = value.slice(0,4000);
    setText(transcript.current);
  }
  function stopInput() {
    const rec = input.current;
    input.current = null;
    if (rec) { rec.onend = null; rec.onerror = null; rec.onresult = null; rec.abort(); }
  }
  function silence() {
    window.clearTimeout(startupTimer.current);
    if (voice.current) {
      voice.current.onend = null; voice.current.onerror = null; voice.current.onstart = null;
      voice.current = null;
      window.speechSynthesis?.cancel();
    }
  }
  function release() {
    epoch.current++;
    request.current?.abort(); request.current = null;
    silence(); stopInput();
    stream.current?.getTracks().forEach(t => t.stop()); stream.current = null;
  }
  useEffect(() => () => release(), []);
  useEffect(() => { if (self.current && self.current.srcObject !== stream.current) self.current.srcObject = stream.current; }, [camera,phase]);
  useEffect(() => {
    if (speaking) void teacher.current?.play().catch(() => {});
    else teacher.current?.pause();
  }, [speaking]);

  async function enableCamera() {
    const generation = epoch.current;
    setCameraNote('等待摄像头授权…');
    try {
      const media = await navigator.mediaDevices.getUserMedia({video:{facingMode:'user'},audio:false});
      if (generation !== epoch.current) { media.getTracks().forEach(t=>t.stop()); return; }
      stream.current?.getTracks().forEach(t=>t.stop());
      stream.current = media;
      if (self.current) self.current.srcObject = media;
      setCamera(true); setCameraNote('');
    } catch {
      if (generation === epoch.current) setCameraNote('摄像头未开启。请检查浏览器权限，或继续语音练习。');
    }
  }
  function listen() {
    stopInput(); setListening(false);
    if (language !== 'zh-CN') {
      setVoiceNote('英文暂不支持本地语音转写，请直接输入回答或使用系统听写。');
      return;
    }
    const rec = localChineseSpeech(setVoiceNote);
    input.current = rec;
    const prefix = transcript.current.trim();
    rec.lang = language; rec.continuous = true; rec.interimResults = true;
    rec.onresult = event => {
      if (input.current !== rec) return;
      if (Array.from(event.results).some(r => r.isFinal)) finalReceived.current = true;
      const words = Array.from(event.results, r => r[0].transcript).join('');
      write([prefix,words].filter(Boolean).join(' '));
    };
    rec.onend = () => { if (input.current === rec) { input.current = null; setListening(false); } };
    rec.onerror = e => {
      if (input.current === rec) setVoiceNote(e.error === 'not-allowed' ? '麦克风未授权，可开启权限后继续，或输入回答。' : '语音转写暂停，可继续收音或编辑已有文字。');
    };
    try { setVoiceNote(''); rec.start(); setListening(true); }
    catch { stopInput(); setVoiceNote('收音未启动，可重试或输入回答。'); }
  }
  function takeTurn() {
    silence(); setSpeaking(false); setPhase('answering'); listen();
  }
  function ask(prompt:string) {
    stopInput(); silence(); setListening(false); setSpeaking(false); setQuestion(prompt); setPhase('asking'); setVoiceNote('');
    if (!window.speechSynthesis) { takeTurn(); setVoiceNote('当前浏览器无法朗读，请阅读题目。'); return; }
    const u = new SpeechSynthesisUtterance(prompt);
    voice.current = u; u.lang = language; u.rate = 0.98;
    const matched = speechSynthesis.getVoices().find(v => v.lang.toLowerCase().replace('_','-') === language.toLowerCase());
    if (matched) u.voice = matched;
    u.onstart = () => { window.clearTimeout(startupTimer.current); setSpeaking(true); };
    u.onend = () => { if (voice.current === u) takeTurn(); };
    u.onerror = () => { if (voice.current === u) { takeTurn(); setVoiceNote('未能播报，请阅读上方题目。'); } };
    startupTimer.current = window.setTimeout(() => { if (voice.current === u) { takeTurn(); setVoiceNote('朗读未启动，请阅读题目或重听。'); } },5000);
    speechSynthesis.speak(u);
  }
  const activeRound = guided?.rounds.at(-1);
  const promptNumber = useRef(0);
  useEffect(()=>{
    if (!guided) return;
    if (guided.status !== 'ready' || !activeRound || activeRound.answer != null) {
      stopInput(); silence(); setSpeaking(false); setListening(false); setPhase('submitting');
      if(guided.status==='paused') { release(); setCamera(false); }
      return;
    }
    if (guidedNumber.current===activeRound.number) return;
    if(!stream.current) void enableCamera();
    guidedNumber.current=activeRound.number; busy.current=false; setError('');
    if (promptNumber.current !== activeRound.number) write('');
    promptNumber.current = activeRound.number;
    ask(activeRound.question.prompt);
    return () => { guidedNumber.current=0; };
  },[guided?.id,guided?.status,activeRound?.number]);
  function start(fixed:boolean) {
    sessionId.current = crypto.randomUUID();
    stepRequest.current = {id:crypto.randomUUID(),attempt:1};
    setExhausted(false);
    setFixedPractice(fixed); setFixedQuestion(false); setPendingTurns(null); setOfferSkip(false);
    release(); busy.current = false; setError(''); setTurns([]); write(''); setCamera(false);
    if (language === 'zh-CN') void loadChineseModel().catch(()=>{});
    void enableCamera();
    const topic = focus.trim();
    const opening = topic ? (track === 'english' ? 'You chose “'+topic+'”. Could you explain a specific problem you have studied in this area?' :
      '你选择了“'+topic+'”。请结合一个具体例子，说明你对这个主题的理解。') : openings[track];
    ask(opening);
  }
  function advance(history:Turn[], prompt:string, fixed:boolean) {
    setPendingTurns(null); setOfferSkip(false); setError(''); setFixedQuestion(fixed);
    stepRequest.current = {id:crypto.randomUUID(),attempt:1};
    setExhausted(false);
    setTurns(history); write(''); busy.current = false; ask(prompt);
  }
  function usePracticeQuestion(history:Turn[]) {
    request.current?.abort(); request.current = null;
    advance(history,practiceQuestions[track][history.length-1],true);
  }
  async function requestNext(history:Turn[]) {
    const controller = new AbortController();
    request.current = controller;
    setPhase('submitting'); setError(''); setPendingTurns(history); setOfferSkip(false);
    const slow = window.setTimeout(()=>setOfferSkip(true),3500);
    const timeout = window.setTimeout(()=>controller.abort(),18000);
    try {
      let receipt = await videoFollowUp({track,focus:focus.trim(),turns:history,session_id:sessionId.current,
        request_id:stepRequest.current.id,attempt:stepRequest.current.attempt},controller.signal);
      while (receipt.status === 'queued' || receipt.status === 'running') {
        await new Promise(resolve=>window.setTimeout(resolve,500));
        controller.signal.throwIfAborted();
        receipt = await videoReceipt(receipt.id,controller.signal);
      }
      if (request.current !== controller || controller.signal.aborted) return;
      if (receipt.status === 'failed') {
        if (receipt.attempt < 3) stepRequest.current = {id:crypto.randomUUID(),attempt:receipt.attempt+1};
        else setExhausted(true);
        setError(receipt.attempt === 3 ? '本题的三次追问尝试已用完。' : message(receipt.error));
        setOfferSkip(true);
        busy.current = false;
      } else if (receipt.question) advance(history,receipt.question,false);

    } catch (err) {
      if (request.current === controller) {
        setError(controller.signal.aborted ? '等待追问超时。' : message(err));
        setOfferSkip(true); busy.current = false;
      }
    } finally {
      window.clearTimeout(slow); window.clearTimeout(timeout);
      if (request.current === controller) request.current = null;
    }
  }
  async function finishAnswer() {
    if (busy.current) return;
    busy.current = true;
    const generation = epoch.current;
    const rec = input.current;
    const beforeFlush = transcript.current.trim();
    setPhase('submitting'); setError('');
    // stop() lets the recognizer deliver its final words before submission.
    // A transcription error or timeout keeps the draft for the user to check instead of submitting it.
    let flushFailed = false;
    finalReceived.current = false;
    if (rec) await new Promise<void>(resolve => {
      const timeout = window.setTimeout(() => { flushFailed = true; resolve(); },FLUSH_TIMEOUT+1000);
      rec.onerror = () => { flushFailed = true; };
      rec.onend = () => { window.clearTimeout(timeout); resolve(); };
      try { rec.stop(); } catch { flushFailed = true; window.clearTimeout(timeout); resolve(); }
    });
    if (generation !== epoch.current) return;
    stopInput(); setListening(false);
    if (rec && !finalReceived.current) flushFailed = true;
    if (flushFailed) {
      busy.current = false; setPhase('answering');
      setVoiceNote('语音转写未完成，已保留现有文字，请核对后再点「回答完毕」。');
      return;
    }
    const answer = transcript.current.trim() || beforeFlush;
    if (!answer) { busy.current = false; setPhase('answering'); listen(); setVoiceNote('还没收到回答，已重新开始收音。也可以输入文字。'); return; }
    if (guided && activeRound && onSaved) {
      const signature=JSON.stringify([guided.id,guided.revision,activeRound.number,answer]);
      if(guidedRequest.current.signature!==signature) guidedRequest.current={signature,id:crypto.randomUUID()};
      try {
        const saved=await submitSessionAnswer(guided.id,{request_id:guidedRequest.current.id,expected_revision:guided.revision,question_number:activeRound.number,text:answer});
        if(epoch.current===generation) onSaved(saved);
      } catch(err) {
        if(epoch.current===generation){setError(message(err));setPhase('answering');}
      } finally {if(epoch.current===generation)busy.current=false;}
      return;
    }
    const history = [...turns,{question,answer}];
    if (history.length === 3) {
      setTurns(history); release(); setCamera(false); setPhase('done'); busy.current = false; return;
    }
    if (fixedPractice) usePracticeQuestion(history);
    else await requestNext(history);
  }

  return <section className="vi-page"><PageHead title="视频面试" actions={phase !== 'setup' && phase !== 'done' && <button className="text-link" onClick={()=>{
      if(window.confirm('退出本次练习并关闭摄像头和麦克风？')) { release(); if (guided) navigate('/interview'); else setPhase('setup'); }
    }}>退出练习</button>} /><Loading active={!guided && phase === 'submitting'} label={pendingTurns ? '老师正在根据你的回答组织追问。' : '正在收尾转写…'} />
    {phase === 'setup' ? <div className="vi-setup"><img src={idleImage} alt="女教授面试画面"/>
      <form onSubmit={e=>{e.preventDefault();if(model.data || model.isError) start(model.data?.ready === false);}}><h2>准备三轮口语练习</h2>
      <label>面试方向<select value={track} onChange={e=>setTrack(e.target.value as Track)}>{Object.entries(tracks).map(([key,label])=><option value={key} key={key}>{label}</option>)}</select></label>
      <label>想重点练什么（选填）<input maxLength={300} value={focus} onChange={e=>setFocus(e.target.value)} placeholder="例如：科研项目中的数据处理"/></label>
      <p>摄像头画面仅在本机预览。中文回答在本机实时转写；英文请直接输入回答或使用系统听写。点击「回答完毕」后，前两轮的问答文字会发给陪练模型生成追问。</p>
      {model.isError && <p role="alert">服务状态读取失败。<button className="text-link" type="button" onClick={() => model.refetch()}>重试</button></p>}
      {model.data?.ready === false && <p role="status">DeepSeek 尚未连接。可以先练固定题，或连接后使用回答追问。</p>}
      <button className="button button--primary" disabled={model.isPending}>{model.isPending?'正在检查面试服务…':model.data?.ready===false?'开始固定题练习':'开始面试'}</button></form></div>
    : phase === 'done' ? <div className="vi-summary"><h2>已完成三轮面试</h2><ol>{turns.map((t,i)=><li key={i}><h3>{t.question}</h3><p>{t.answer}</p></li>)}</ol>
      <button className="button button--primary" onClick={()=>setPhase('setup')}>再练一次</button></div>
    : <div className="vi-room"><div className="vi-round"><strong>{tracks[guided?.request.track || track]}</strong><span>第 {guided ? activeRound?.number || 1 : turns.length+1} / {guided?.request.max_questions || 3} 轮</span></div>
      <div className="vi-stage"><figure><video poster={idleImage} aria-label="面试官" ref={teacher} muted playsInline loop preload="auto" src={talkingVideo}/><figcaption>模拟面试 · {speaking?'正在提问':phase==='submitting'?'准备下一步':'倾听中'}</figcaption></figure>
      <figure><video ref={self} className="vi-self" autoPlay muted playsInline/>{!camera && <div className="vi-camera-note"><Camera aria-hidden="true"/><span>{cameraNote || '摄像头未开启'}</span>{!cameraNote.startsWith('等待') && <button type="button" onClick={enableCamera}>开启摄像头</button>}</div>}<figcaption>我的画面</figcaption></figure></div>
      {phase==='submitting' ? <section className="vi-answer vi-between" aria-live="polite">
        <h2>{pendingTurns ? (error ? '本轮回答已保留' : '正在准备第 '+(pendingTurns.length+1)+' 题…') : guided?.status === 'error' ? '本步未完成，请查看上方提示' : guided?.status === 'paused' ? '练习已暂停' : guided ? '正在准备面试环节…' : '正在收尾转写…'}</h2>
        {pendingTurns && <><p>{error || '老师正在根据你的回答组织追问。'}</p>
          {offerSkip && <div className="vi-actions">
            {error && !exhausted && <button className="button button--primary" onClick={()=>{if(!request.current) void requestNext(pendingTurns);}}>重试追问</button>}
            <button className="button button--secondary" onClick={()=>usePracticeQuestion(pendingTurns)}>用固定题继续</button></div>}</>}
      </section> : <div className="vi-question"><Volume2 aria-hidden="true"/><h2>{fixedQuestion && <small>固定练习题 · </small>}{question}</h2></div>}
      {phase==='asking' && <button className="button button--secondary" onClick={takeTurn}>跳过朗读，开始回答</button>}
      {phase==='answering' && <div className="vi-answer">{language !== 'zh-CN' && <p className="vi-input-mode">英文回答请直接输入，或使用系统听写；本页不转写英文语音。</p>}<label>我的回答<textarea maxLength={4000} rows={3} value={text} onChange={e=>{stopInput();setListening(false);write(e.target.value);}} placeholder="回答会转写在这里，也可以直接输入。"/></label>
      <div className="vi-actions"><button className="button button--primary" disabled={!text.trim()&&!listening} onClick={finishAnswer}>回答完毕</button>
      <button className="text-link" onClick={()=>{if(listening){input.current?.stop();}else listen();}}><Mic size={16} aria-hidden="true"/>{listening?'暂停收音':'继续收音'}</button>
      <button className="text-link" onClick={()=>ask(question)}>重听题目</button></div></div>}
      {guided && error && <p role="alert">{error}</p>}{phase==='answering' && voiceNote && <p role="status">{voiceNote}</p>}
    </div>}

  </section>;
}
