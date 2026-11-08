import bumiluImage from '../assets/bumilu.png';
import {
  useEffect,
  useRef,
  useState,
  type PointerEvent,
  type KeyboardEvent,
} from "react";
import { Link, useLocation } from "react-router";
import { ArrowRight, EyeOff, GripHorizontal, Minus, X } from "lucide-react";
import {
  isActive,
  statusLabels,
  taskTitle,
  useTasks,
} from "../modules/xiaohongshu/api";
import { currentFeature, homeHelp } from "./navigation";
import "./bumilu.css";

const positionKey = "yanlu.bumilu.position";
const preferenceKey = "yanlu.bumilu.hidden";
const width = 94;
const height = 122;
type Position = { x: number; y: number };
function clamp(position: Position): Position {
  return {
    x: Math.max(8, Math.min(position.x, window.innerWidth - width - 8)),
    y: Math.max(8, Math.min(position.y, window.innerHeight - height - 8)),
  };
}
function initialPosition(): Position {
  try {
    const value = JSON.parse(localStorage.getItem(positionKey) || "null");
    if (value && Number.isFinite(value.x) && Number.isFinite(value.y))
      return clamp(value);
  } catch {
    /* Position storage is optional. */
  }
  return clamp({
    x: window.innerWidth - width - 24,
    y: window.innerHeight - height - 24,
  });
}
export function initialPetHidden() {
  try {
    return localStorage.getItem(preferenceKey) === "true";
  } catch {
    return false;
  }
}

export default function Bumilu({
  hidden,
  onHide,
}: {
  hidden: boolean;
  onHide: () => void;
}) {
  const [position, setPosition] = useState(initialPosition);
  const [open, setOpen] = useState(false);
  const [message, setMessage] = useState("");
  const [view, setView] = useState<"help" | "tasks">("help");
  const location = useLocation();
  const feature = currentFeature(location.pathname) || homeHelp;
  const tasks = useTasks(10);
  const previous = useRef<Map<string, string> | null>(null);
  const drag = useRef<{
    id: number;
    startX: number;
    startY: number;
    origin: Position;
  } | null>(null);
  const moved = useRef(false);
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const close = () => {
    setOpen(false);
    trigger.current?.focus();
  };

  useEffect(() => {
    try {
      localStorage.setItem(preferenceKey, String(hidden));
    } catch {
      /* Optional preference. */
    }
    if (hidden) setOpen(false);
  }, [hidden]);
  useEffect(() => {
    try {
      localStorage.setItem(positionKey, JSON.stringify(position));
    } catch {
      /* Optional preference. */
    }
  }, [position]);
  useEffect(() => {
    const resize = () => setPosition((value) => clamp(value));
    window.addEventListener("resize", resize);
    return () => window.removeEventListener("resize", resize);
  }, []);
  useEffect(() => {
    setView("help");
    setOpen(false);
  }, [location.pathname]);
  useEffect(() => {
    if (!open) return;
    panel.current?.focus();
    const outside = (event: globalThis.PointerEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, [open]);
  useEffect(() => {
    if (!tasks.data) return;
    const before = previous.current;
    previous.current = new Map(
      tasks.data.map((task) => [task.id, task.status]),
    );
    if (!before) return;
    const completed = tasks.data.find(
      (task) =>
        ["queued", "running"].includes(before.get(task.id) || "") &&
        !isActive(task),
    );
    if (completed)
      setMessage(
        `“${taskTitle(completed)}”${statusLabels[completed.status]}，可以查看结果了。`,
      );
  }, [tasks.data]);
  useEffect(() => {
    const saved = () =>
      setMessage("材料已经保存好了。需要的时候，可以从材料工作台继续。");
    window.addEventListener("yanlu:material-saved", saved);
    return () => window.removeEventListener("yanlu:material-saved", saved);
  }, []);
  useEffect(() => {
    if (!message) return;
    const timer = window.setTimeout(() => setMessage(""), 8000);
    return () => window.clearTimeout(timer);
  }, [message]);

  function startDrag(event: PointerEvent<HTMLButtonElement>) {
    if (event.button !== 0) return;
    moved.current = false;
    drag.current = {
      id: event.pointerId,
      startX: event.clientX,
      startY: event.clientY,
      origin: position,
    };
    event.currentTarget.setPointerCapture(event.pointerId);
  }
  function move(event: PointerEvent<HTMLButtonElement>) {
    const gesture = drag.current;
    if (!gesture || gesture.id !== event.pointerId) return;
    const dx = event.clientX - gesture.startX;
    const dy = event.clientY - gesture.startY;
    if (Math.hypot(dx, dy) > 5) moved.current = true;
    if (moved.current)
      setPosition(
        clamp({ x: gesture.origin.x + dx, y: gesture.origin.y + dy }),
      );
  }
  function endDrag(event: PointerEvent<HTMLButtonElement>) {
    if (drag.current?.id !== event.pointerId) return;
    drag.current = null;
    if (event.currentTarget.hasPointerCapture(event.pointerId))
      event.currentTarget.releasePointerCapture(event.pointerId);
  }
  function keyboard(event: KeyboardEvent<HTMLButtonElement>) {
    if (event.key === "Enter" || event.key === " ") moved.current = false;
    const directions: Record<string, Position> = {
      ArrowLeft: { x: -16, y: 0 },
      ArrowRight: { x: 16, y: 0 },
      ArrowUp: { x: 0, y: -16 },
      ArrowDown: { x: 0, y: 16 },
    };
    const direction = directions[event.key];
    if (!direction) return;
    event.preventDefault();
    setPosition((value) =>
      clamp({ x: value.x + direction.x, y: value.y + direction.y }),
    );
  }
  if (hidden) return null;
  const panelWidth = Math.min(310, window.innerWidth - 24);
  const panelLeft = Math.max(
    -position.x + 12,
    Math.min(
      width - panelWidth,
      window.innerWidth - position.x - panelWidth - 12,
    ),
  );
  const spaceAbove = position.y - 12;
  const spaceBelow = window.innerHeight - position.y - height - 12;
  const below = spaceBelow > spaceAbove;
  const panelMaxHeight = Math.max(60, (below ? spaceBelow : spaceAbove) - 8);
  return (
    <div
      ref={root}
      className="bumilu"
      style={{ left: position.x, top: position.y }}
    >
      {message && !open && (
        <div
          className="bumilu-bubble"
          role="status"
          style={{
            left: panelLeft,
            width: panelWidth,
            maxHeight: panelMaxHeight,
            overflowY: "auto",
            ...(below ? { top: height + 8 } : { bottom: height + 8 }),
          }}
        >
          {message}
          <button aria-label="关闭提示" onClick={() => setMessage("")}>
            <X size={14} />
          </button>
        </div>
      )}
      {open && (
        <div
          ref={panel}
          id="bumilu-panel"
          className="bumilu-panel"
          role="dialog"
          aria-label="不迷鹿的帮助"
          tabIndex={-1}
          style={{
            left: panelLeft,
            width: panelWidth,
            maxHeight: panelMaxHeight,
            overflowY: "auto",
            ...(below ? { top: height + 8 } : { bottom: height + 8 }),
          }}
          onKeyDown={(event) => {
            if (event.key === "Escape") close();
          }}
        >
          <header>
            <div>
              <strong>不迷鹿</strong>
              <span>陪你走好每一步</span>
            </div>
            <button
              className="icon-button"
              onClick={close}
              aria-label="收起不迷鹿的帮助"
            >
              <Minus size={18} />
            </button>
          </header>
          <div className="bumilu-tabs" aria-label="帮助内容">
            <button
              aria-pressed={view === "help"}
              onClick={() => setView("help")}
            >
              这页怎么用
            </button>
            <button
              aria-pressed={view === "tasks"}
              onClick={() => setView("tasks")}
            >
              调研进度
            </button>
          </div>
          {view === "help" ? (
            <div className="bumilu-copy">
              <h2>{feature.title}</h2>
              <p>{feature.help}</p>
              <Link to="/application-profile" onClick={close}>
                整理我的研究画像
                <ArrowRight size={14} />
              </Link>
            </div>
          ) : (
            <div className="bumilu-copy">
              <h2>最近的调研</h2>
              {tasks.isPending ? (
                <p role="status">正在读取…</p>
              ) : tasks.isError ? (
                <>
                  <p role="alert">暂时无法读取调研记录。</p>
                  <button
                    className="text-button"
                    onClick={() => void tasks.refetch()}
                  >
                    重新读取
                  </button>
                </>
              ) : tasks.data?.length ? (
                <ul>
                  {tasks.data.slice(0, 3).map((task) => (
                    <li key={task.id}>
                      <Link to={`/research/${task.id}`} onClick={close}>
                        <span>{taskTitle(task)}</span>
                        <small>{statusLabels[task.status]}</small>
                      </Link>
                    </li>
                  ))}
                </ul>
              ) : (
                <p>
                  还没有调研任务。可以从小红书调研开始，查找你关心的保研经验。
                </p>
              )}
            </div>
          )}
          <footer>
            <span>
              <GripHorizontal size={14} />
              拖动小鹿可以换个位置
            </span>
            <button onClick={onHide}>
              <EyeOff size={14} />
              隐藏
            </button>
          </footer>
        </div>
      )}
      <button
        ref={trigger}
        className="bumilu-character"
        aria-label="不迷鹿，点击获取帮助，可用方向键移动"
        aria-expanded={open}
        aria-controls={open ? "bumilu-panel" : undefined}
        onPointerDown={startDrag}
        onPointerMove={move}
        onPointerUp={endDrag}
        onPointerCancel={endDrag}
        onKeyDown={keyboard}
        onClick={() => {
          if (!moved.current) setOpen((value) => !value);
        }}
      >
        <img src={bumiluImage} alt="" draggable={false} />
        <span>不迷鹿</span>
      </button>
    </div>
  );
}
