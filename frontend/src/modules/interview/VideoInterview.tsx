import { useEffect, useRef, useState } from 'react';
import { Camera, Mic, Volume2 } from 'lucide-react';
import { videoFollowUp, message, tracks, type Track } from './api';
import { localChineseSpeech, loadChineseModel } from './localChineseSpeech';
import { speechInput } from './speechInput';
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

export default function VideoInterview() {
  const [phase,setPhase] = useState<Phase>('setup');
  const [track,setTrack] = useState<Track>('research');
  const [focus,setFocus] = useState('');
  const [question,setQuestion] = useState('');
  const [turns,setTurns] = useState<Turn[]>([]);
  const [text,setText] = useState('');
  const [listening,setListening] = useState(false);
  const [speaking,setSpeaking] = useState(false);
  const [camera,setCamera] = useState(false);
  const [cameraNote,setCameraNote] = useState('');
  const [voiceNote,setVoiceNote] = useState('');
  const [error,setError] = useState('');
  const self = useRef<HTMLVideoElement>(null);
  const teacher = useRef<HTMLVideoElement>(null);
  const stream = useRef<MediaStream | null>(null);
  const input = useRef<ReturnType<typeof speechInput>>(null);
  const voice = useRef<SpeechSynthesisUtterance | null>(null);
  const startupTimer = useRef<number | undefined>(undefined);
  const transcript = useRef('');
  const epoch = useRef(0);
  const request = useRef<AbortController | null>(null);
  const busy = useRef(false);
  const language = track === 'english' ? 'en-US' : 'zh-CN';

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
    request.current?.abort();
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
    const rec = language === 'zh-CN' ? localChineseSpeech(setVoiceNote) : speechInput();
    if (!rec) { setVoiceNote('当前浏览器缺少语音转写。可使用系统听写或输入回答。'); return; }
    input.current = rec;
    const prefix = transcript.current.trim();
    rec.lang = language; rec.continuous = true; rec.interimResults = true;
    rec.onresult = event => {
      if (input.current !== rec) return;
      const words = Array.from(event.results, r => r[0].transcript).join(language === 'en-US' ? ' ' : '');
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
  function start() {
    release(); busy.current = false; setError(''); setTurns([]); write(''); setCamera(false);
    if (language === 'zh-CN') void loadChineseModel().catch(()=>{});
    void enableCamera();
    const topic = focus.trim();
    const opening = topic ? (track === 'english' ? 'You chose “'+topic+'”. Could you explain a specific problem you have studied in this area?' :
      '你选择了“'+topic+'”。请结合一个具体例子，说明你对这个主题的理解。') : openings[track];
    ask(opening);
  }
  async function finishAnswer() {
    if (busy.current) return;
    busy.current = true;
    const generation = epoch.current;
    const rec = input.current;
    setPhase('submitting'); setError('');
    // stop() lets the recognizer deliver its final words before submission.
    if (rec) await new Promise<void>(resolve => {
      const timeout = window.setTimeout(resolve,1500);
      rec.onend = () => { window.clearTimeout(timeout); resolve(); };
      try { rec.stop(); } catch { window.clearTimeout(timeout); resolve(); }
    });
    if (generation !== epoch.current) return;
    stopInput(); setListening(false);
    const answer = transcript.current.trim();
    if (!answer) { busy.current = false; setPhase('answering'); setVoiceNote('还没有收到回答，请重新收音或输入文字。'); return; }
    const history = [...turns,{question,answer}];
    if (history.length === 3) {
      setTurns(history); release(); setCamera(false); setPhase('done'); busy.current = false; return;
    }
    const controller = new AbortController();
    request.current = controller;
    try {
      const next = await videoFollowUp({track,focus:focus.trim(),turns:history},controller.signal);
      if (generation === epoch.current) { setTurns(history); write(''); ask(next.question); }
    } catch (err) {
      if (generation === epoch.current) { setError(message(err)); setPhase('answering'); }
    } finally { if (generation === epoch.current) busy.current = false; }
  }

  return <section className="vi-page"><header className="vi-heading"><h1>视频面试</h1>
    {phase !== 'setup' && phase !== 'done' && <button className="text-link" onClick={()=>{
      if(window.confirm('退出本次练习并关闭摄像头和麦克风？')) { release(); setPhase('setup'); }
    }}>退出练习</button>}</header>
    {phase === 'setup' ? <div className="vi-setup"><img src={idleImage} alt="真人采访画面"/>
      <form onSubmit={e=>{e.preventDefault();start();}}><h2>准备三轮口语练习</h2>
      <label>面试方向<select value={track} onChange={e=>setTrack(e.target.value as Track)}>{Object.entries(tracks).map(([key,label])=><option value={key} key={key}>{label}</option>)}</select></label>
      <label>想重点练什么（选填）<input maxLength={300} value={focus} onChange={e=>setFocus(e.target.value)} placeholder="例如：科研项目中的数据处理"/></label>
      <p>摄像头画面仅在本机预览。中文回答在本机实时转写；英文使用浏览器的语音服务。点击「回答完毕」后，前两轮的问答文字会发给陪练模型生成追问。</p>
      <button className="button button--primary">开始面试</button></form></div>
    : phase === 'done' ? <div className="vi-summary"><h2>已完成三轮面试</h2><ol>{turns.map((t,i)=><li key={i}><h3>{t.question}</h3><p>{t.answer}</p></li>)}</ol>
      <button className="button button--primary" onClick={()=>setPhase('setup')}>再练一次</button></div>
    : <><div className="vi-round"><strong>{tracks[track]}</strong><span>第 {turns.length+1} / 3 轮</span></div>
      <div className="vi-stage"><figure><img src={idleImage} alt="真人出镜的面试画面"/><video className={speaking?'vi-speaking':''} ref={teacher} muted playsInline loop preload="auto" src={talkingVideo}/><figcaption>模拟面试 · {speaking?'正在提问':'倾听中'}</figcaption></figure>
      <figure><video ref={self} className="vi-self" autoPlay muted playsInline/>{!camera && <div className="vi-camera-note"><Camera/><span>{cameraNote || '摄像头未开启'}</span>{!cameraNote.startsWith('等待') && <button type="button" onClick={enableCamera}>开启摄像头</button>}</div>}<figcaption>我的画面</figcaption></figure></div>
      <div className="vi-question"><Volume2 aria-hidden="true"/><h2>{question}</h2></div>
      {phase==='asking' && <button className="button button--secondary" onClick={takeTurn}>跳过朗读，开始回答</button>}
      {phase!=='asking' && <div className="vi-answer"><label>我的回答<textarea maxLength={4000} rows={3} value={text} disabled={phase==='submitting'} onChange={e=>{stopInput();setListening(false);write(e.target.value);}} placeholder="回答会转写在这里，也可以直接输入。"/></label>
      <div className="vi-actions"><button className="button button--primary" disabled={phase==='submitting' || (!text.trim()&&!listening)} onClick={finishAnswer}>{phase==='submitting'?'正在处理回答…':'回答完毕'}</button>
      <button className="text-link" disabled={phase==='submitting'} onClick={()=>{if(listening){input.current?.stop();}else listen();}}><Mic size={16}/>{listening?'暂停收音':'继续收音'}</button>
      <button className="text-link" disabled={phase==='submitting'} onClick={()=>ask(question)}>重听题目</button></div></div>}
      {voiceNote&&<p role="status">{voiceNote}</p>}{error&&<p role="alert">{error} 可以再次提交本轮回答。</p>}
    </>}
    <small className="vi-credit">真人影像 · <a href="https://commons.wikimedia.org/wiki/File:WIKITONGUES-_Chengxi_speaking_Hanghzounese.webm" target="_blank" rel="noreferrer">Wikitongues / Anass Sedrati 拍摄 Chengxi</a> · <a href="https://creativecommons.org/licenses/by-sa/4.0/" target="_blank" rel="noreferrer">CC BY-SA 4.0</a> · 节选与静帧，题目由系统配音。</small>
  </section>;
}
