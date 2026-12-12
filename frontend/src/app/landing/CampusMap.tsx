import { useEffect, useRef, useState } from "react";
import { Pause, Play } from "lucide-react";

const schools = [
  { name: "北京大学", x: .61, y: .23, mobileX: .73, mobileY: .16 },
  { name: "清华大学", x: .78, y: .14, mobileX: .94, mobileY: .09 },
  { name: "南京大学", x: .71, y: .48, mobileX: .88, mobileY: .38 },
  { name: "复旦大学", x: .90, y: .36, mobileX: 1.04, mobileY: .46 },
  { name: "上海交通大学", x: .84, y: .72, mobileX: .81, mobileY: .77 },
  { name: "浙江大学", x: .60, y: .81, mobileX: .62, mobileY: .87 },
  { name: "同济大学", x: .95, y: .83, mobileX: 1.10, mobileY: .95 },
];

function paintMap(canvas: HTMLCanvasElement, nodes: boolean) {
  const { width, height } = canvas.getBoundingClientRect();
  const ctx = canvas.getContext("2d");
  if (!width || !height || !ctx) return;
  const ratio = Math.min(window.devicePixelRatio || 1, 2);
  canvas.width = Math.round(width * ratio);
  canvas.height = Math.round(height * ratio);
  ctx.scale(ratio, ratio);
  const narrow = width < 680;

  if (nodes) {
    const points = schools.map(school => ({
      x: width * (narrow ? school.mobileX : school.x),
      y: height * (narrow ? school.mobileY : school.y),
    }));
    ctx.setLineDash([3, 6]);
    ctx.strokeStyle = "rgba(204,227,169,.48)";
    ctx.beginPath();
    [0, 2, 1, 3, 4, 2, 5, 4, 6].forEach((key, index) => {
      const { x, y } = points[key];
      if (index === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.font = (narrow ? "12px" : "15px") + ' "PingFang SC","Microsoft YaHei",sans-serif';
    ctx.textBaseline = "middle";
    points.forEach(({ x, y }, i) => {
      if (narrow && ![0, 2, 5].includes(i)) return;
      ctx.beginPath();
      ctx.arc(x, y, 8.5, 0, Math.PI * 2);
      ctx.strokeStyle = "rgba(213,232,185,.55)";
      ctx.lineWidth = 1;
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(x, y, 4, 0, Math.PI * 2);
      ctx.fillStyle = "#daeab2";
      ctx.fill();
      const name = schools[i].name;
      const labelWidth = ctx.measureText(name).width;
      const labelX = x + labelWidth + 20 < width ? x + 11 : x - labelWidth - 11;
      ctx.strokeStyle = "#174c3b";
      ctx.lineWidth = 4;
      ctx.strokeText(name, labelX, y - 11);
      ctx.fillStyle = "#e3edd6";
      ctx.fillText(name, labelX, y - 11);
    });
    return;
  }

  // Contour rings are static. Only the separate layer carrying the route drifts.
  ctx.save();
  ctx.translate(width * (narrow ? 1.12 : .79), height * .47);
  ctx.rotate(-.19);
  ctx.scale(1, .64);
  const unit = narrow ? 7.2 : 10.5;
  for (let ring = 2; ring < 60; ring++) {
    ctx.beginPath();
    for (let point = 0; point <= 160; point++) {
      const a = Math.PI * 2 * point / 160;
      const shape = 1 + .13 * Math.sin(3 * a) + .10 * Math.sin(5 * a + .8) + .055 * Math.cos(8 * a - .4);
      const r = ring * unit * shape + Math.sin(ring * .09 + 3 * a) * 9 + Math.cos(a * 2 - ring * .1) * 6;
      const x = Math.cos(a) * r * 1.15;
      const y = Math.sin(a) * r;
      if (point === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    ctx.strokeStyle = ring % 6 === 0 ? "rgba(193,216,151,.39)" : "rgba(159,199,151,.22)";
    ctx.lineWidth = ring % 6 === 0 ? 1.1 : .75;
    ctx.stroke();
  }
  ctx.restore();
  const fade = ctx.createLinearGradient(width * (narrow ? .20 : .26), 0, width * (narrow ? .82 : .59), 0);
  fade.addColorStop(0, "black");
  fade.addColorStop(1, "transparent");
  ctx.globalCompositeOperation = "destination-out";
  ctx.fillStyle = fade;
  ctx.fillRect(0, 0, width, height);
}

export function CampusMap({ reducedMotion }: { reducedMotion: boolean }) {
  const contours = useRef<HTMLCanvasElement>(null);
  const route = useRef<HTMLCanvasElement>(null);
  const [paused, setPaused] = useState(false);

  useEffect(() => {
    const first = contours.current;
    const second = route.current;
    if (!first || !second) return;
    const paint = () => { paintMap(first, false); paintMap(second, true); };
    paint();
    const observer = new ResizeObserver(paint);
    observer.observe(first);
    return () => observer.disconnect();
  }, []);

  return <>
    <div className="campus-map" aria-hidden="true">
      <canvas ref={contours} />
      <canvas ref={route} className="campus-route" style={{ animationPlayState: paused || reducedMotion ? "paused" : "running" }} />
    </div>
    <div className="campus-map-key">
      <span>校园地图 · 校名示意</span>
      {!reducedMotion && <button type="button" onClick={() => setPaused(value => !value)}
        title={paused ? "播放校名流动" : "暂停校名流动"} aria-label={paused ? "播放校名流动" : "暂停校名流动"}>
        {paused ? <Play size={15} /> : <Pause size={15} />}
      </button>}
    </div>
  </>;
}
