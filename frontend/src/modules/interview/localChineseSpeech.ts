// Microphone PCM stays in this tab. Only transcript text leaves the browser.
import type { Recognition } from './speechInput';
import { Transcript } from './speechTranscript';
import type { Model, KaldiRecognizer } from 'vosk-browser/dist/model';
let cached: Promise<Model> | undefined;

export function loadChineseModel() {
  if (!cached) cached = import('vosk-browser').then(({Model}) => new Promise<Model>((resolve,reject) => {
    const model = new Model(new URL('/assets/speech/cn-0.22.tar.gz', location.origin).href,-1);
    const fail = () => { clearTimeout(timer); model.terminate(); reject(new Error('model-load')); };
    const timer = window.setTimeout(fail, 90000);
    model.on('error', fail);
    model.on('load', m => { clearTimeout(timer); if ('result' in m && m.result) resolve(model); else fail(); });
  })).catch(error => { cached = undefined; throw error; });
  return cached;
}

export const FLUSH_TIMEOUT = 6000;
type SpeechFactory = (status:(message:string)=>void) => Recognition;
export function localChineseSpeech(status:(message:string)=>void): Recognition {
  // Browser tests inject a deterministic local recognizer; production uses vosk-browser only.
  const override = (window as Window & { __interviewLocalSpeech?: SpeechFactory }).__interviewLocalSpeech;
  if (override) return override(status);
  let stream: MediaStream | null = null, context: AudioContext | null = null;
  let node: ScriptProcessorNode | null = null, decoder: KaldiRecognizer | null = null;
  let stopped = false, flushing = false;
  const transcript = new Transcript();
  let timer: number | undefined;
  function disconnect() {
    if (node) { node.onaudioprocess = null; node.disconnect(); node = null; }
    stream?.getTracks().forEach(t=>t.stop()); stream=null;
    if (context) { void context.close().catch(()=>{}); context=null; }
  }
  function end() {
    if (stopped) return;
    stopped = true; clearTimeout(timer); disconnect();
    decoder?.remove(); decoder=null;
    rec.onend?.();
  }
  // Only the decoder's flushed final result is marked final; partials, queued segments and timeouts never are.
  function publish(words: string, final: boolean) {
    rec.onresult?.({results:[{isFinal:final,0:{transcript:words}}]});
  }
  async function begin() {
    try {
      status('正在准备本地中文识别，首次加载约 42 MB…');
      const model = await loadChineseModel();
      if (stopped) return;
      status('请允许使用麦克风。');
      const media = await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:true,noiseSuppression:true}});
      if (stopped) { media.getTracks().forEach(t=>t.stop()); return; }
      stream = media;
      context = new AudioContext({sampleRate:16000});
      const sound = context;
      await sound.resume();
      if (stopped) return;
      decoder = new model.KaldiRecognizer(sound.sampleRate);
      status('麦克风已开启 · 请开始回答');
      decoder.on('partialresult', m => { if ('result' in m && 'partial' in m.result) { const u = transcript.receive({kind:'partial',text:m.result.partial}); publish(u.text,false); } });
      decoder.on('result', m => {
        if ('result' in m && 'text' in m.result) {
          const u = transcript.receive({kind:'result',text:m.result.text});
          if (u.incomplete) { rec.onerror?.({error:'incomplete'}); end(); return; }
          publish(u.text,u.final);
          if (u.final) end();
        }
      });
      decoder.on('error', () => { rec.onerror?.({error:'decoder'}); end(); });
      node = sound.createScriptProcessor(4096,1,1);
      const source = sound.createMediaStreamSource(media);
      let lastStatus = -1;
      node.onaudioprocess = e => {
        if (!decoder) return;
        decoder.acceptWaveform(e.inputBuffer); transcript.chunk();
        const second = Math.floor(sound.currentTime);
        if (second !== lastStatus) {
          lastStatus = second;
          const samples = e.inputBuffer.getChannelData(0);
          let energy = 0;
          for (const v of samples) energy += v*v;
          status(energy/samples.length > 0.000012 ? '正在收音 · 本地中文转写' : '麦克风已开启 · 等待声音');
        }
      };
      source.connect(node); node.connect(sound.destination);
    } catch (error) {
      if (!stopped) rec.onerror?.({error:error instanceof DOMException && error.name==='NotAllowedError' ? 'not-allowed' : 'decoder'});
      end();
    }
  }
  const rec: Recognition = {
    lang:'zh-CN',continuous:true,interimResults:true,onresult:null,onend:null,onerror:null,
    start:()=>{if(flushing||stopped)return;void begin();},abort:end,
    stop:()=>{if(flushing||stopped)return; flushing=true; disconnect(); if(!decoder){end();return;}
      // The worker finishes queued audio before the final result; slower machines need several seconds.
      transcript.flush(); decoder.retrieveFinalResult();timer=window.setTimeout(()=>{rec.onerror?.({error:'timeout'});end();},FLUSH_TIMEOUT);},
  };
  return rec;
}
