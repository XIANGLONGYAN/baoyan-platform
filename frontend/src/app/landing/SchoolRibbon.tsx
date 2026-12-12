import { useState } from "react";
import { Pause, Play } from "lucide-react";

const schools = ["北京大学", "清华大学", "复旦大学", "上海交通大学", "浙江大学", "中国科学技术大学", "南京大学", "武汉大学", "中山大学", "同济大学", "南开大学", "厦门大学"];

export function SchoolRibbon({ reducedMotion }: { reducedMotion: boolean }) {
  const [paused, setPaused] = useState(false);
  return <div className="school-ribbon">
    <div className="school-window" aria-hidden="true">
      <div className="school-belt" style={{ animationPlayState: paused ? "paused" : "running" }}>
        {[0, 1].map(copy => <div key={copy}>{schools.map(name => <span key={name}>{name}</span>)}</div>)}
      </div>
    </div>
    {!reducedMotion && <button type="button" onClick={() => setPaused(value => !value)}
      aria-label={paused ? "播放校名流动" : "暂停校名流动"} title={paused ? "播放校名流动" : "暂停校名流动"}>
      {paused ? <Play size={14} /> : <Pause size={14} />}</button>}
  </div>;
}
