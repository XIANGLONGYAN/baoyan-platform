import { useRef, useEffect } from "react";
import dawn from "../../assets/brand/dawn.webp";
import forest from "../../assets/brand/forest.webp";
import mist from "../../assets/brand/fog.webp";
import deer from "../../assets/brand/qinglan.svg";

// Points on the bends in the 1440 × 660 canvas. Text stays at reading size as the art scales.
const landmarks = [
  { name: "夏令营", x: 554, y: 630 },
  { name: "预推免", x: 814, y: 570 },
  { name: "拟录取", x: 895, y: 471 },
];

export function Ridge({ paused }: { paused: boolean }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const elapsed = useRef(0);
  useEffect(() => {
    const node = canvas.current;
    const ctx = node?.getContext("2d");
    if (!node || !ctx) return;
    const trail = new Path2D("M 430 690 C 514 587 837 632 813 562 C 801 527 651 558 738 523 S 849 478 979 454");
    let previous = 0, frame = 0;
    function draw(now: number) {
      if (previous) elapsed.current += Math.min(64, now - previous);
      previous = now;
      const c = ctx!;
      const t = elapsed.current / 1000;
      c.clearRect(0, 0, 1440, 660);
      c.save();
      c.lineCap = "round";
      c.strokeStyle = "#efcf83";
      c.lineWidth = 2.5;
      c.stroke(trail);
      c.shadowColor = "#ffd978";
      c.shadowBlur = 16;
      c.lineWidth = 5;
      c.strokeStyle = "#fff6bc";
      c.setLineDash([65, 1060]);
      c.lineDashOffset = 20 - (t * 142 + 320) % 1125;
      c.stroke(trail);
      c.restore();
      for (let i = 0; i < 5; i++) {
        const x = 825 + 38 * i + 72 * Math.sin(t * .24);
        const y = 121 - 13 * i + 13 * Math.sin(t * .6 + i);
        const wing = 6 * Math.sin(t * 2.6 + i) - 2;
        c.beginPath();
        c.moveTo(x - 10, y + wing);
        c.quadraticCurveTo(x - 5, y - 2, x, y + 3);
        c.quadraticCurveTo(x + 3, y - 2, x + 9, y + wing - 1);
        c.strokeStyle = "#365e51";
        c.lineWidth = 1.7;
        c.stroke();
      }
    }
    function animate(now: number) {
      draw(now);
      frame = requestAnimationFrame(animate);
    }
    draw(0);
    if (paused) return;
    const observer = new IntersectionObserver(([entry]) => {
      cancelAnimationFrame(frame);
      previous = 0;
      if (entry.isIntersecting) frame = requestAnimationFrame(animate);
    });
    observer.observe(node);
    return () => { cancelAnimationFrame(frame); observer.disconnect(); };
  }, [paused]);
  return <div className="ridge" data-paused={paused} aria-hidden="true">
    <img src={dawn} className="ridge-dawn" alt="" fetchPriority="high" />
    <img src={mist} className="ridge-fog" alt="" />
    <img src={forest} className="ridge-forest" alt="" />
    <canvas ref={canvas} width="1440" height="660" />
    <img className="ridge-deer" src={deer} alt="" />
    {landmarks.map(({ name, x, y }) => (
      <span key={name} className="ridge-stop" style={{ left: `${x / 1440 * 100}%`, top: `${y / 660 * 100}%` }}>
        <span>{name}</span>
      </span>
    ))}
  </div>;
}
