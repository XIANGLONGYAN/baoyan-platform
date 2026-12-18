import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type PointerEvent,
  type KeyboardEvent,
} from "react";
import { animate, m, useMotionValue, type AnimationPlaybackControls } from "motion/react";
import { Link, useLocation } from "react-router";
import { ArrowRight, EyeOff, Minus, X } from "lucide-react";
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
const width = 60;
const height = 60;
const idleAfter = 120_000;
const mapDuration = 2_600;
const jumpDuration = 800;
type Position = { x: number; y: number };
type Pose = "idle" | "walk" | "jump" | "map" | "sleep";
type Facing = "left" | "right";
type Gaze = { pose: "up" | "ahead" | "down"; facing: Facing };

// Small buffers keep a stationary cursor from repeatedly restarting an ear flick.
function lookAt(dx: number, dy: number, facing: Facing, last: Gaze | null): Gaze | null {
  if (Math.hypot(dx, dy) > (last ? 168 : 148)) return null;
  const direction = dx < -22 ? "left" : dx > 22 ? "right" : last?.facing ?? facing;
  const high = last?.pose === "up" ? -17 : -22;
  const low = last?.pose === "down" ? -1 : 4;
  const pose = dy < high ? "up" : dy > low ? "down" : "ahead";
  if (last?.pose === pose && last.facing === direction) return last;
  return { pose, facing: direction };
}

function useMedia(query: string) {
  const [matches, setMatches] = useState(() => window.matchMedia(query).matches);
  useEffect(() => {
    const media = window.matchMedia(query);
    const update = () => setMatches(media.matches);
    update();
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, [query]);
  return matches;
}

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
function isTypingTarget(): boolean {
  const target = document.activeElement;
  return (
    target instanceof HTMLElement &&
    (target.tagName === "INPUT" ||
      target.tagName === "TEXTAREA" ||
      target.isContentEditable)
  );
}

export default function Bumilu({
  hidden,
  onHide,
}: {
  hidden: boolean;
  onHide: () => void;
}) {
  const [position, setPosition] = useState(initialPosition);
  const positionRef = useRef(position);
  const [open, setOpen] = useState(false);
  const [message, setMessage] = useState("");
  const [view, setView] = useState<"help" | "tasks">("help");
  const [pose, setPose] = useState<Pose>("idle");
  const [gaze, setGaze] = useState<Gaze | null>(null);
  const [dragging, setDragging] = useState(false);
  const [facing, setFacing] = useState<Facing>("left");
  const narrow = useMedia("(max-width: 720px)");
  const reduced = useMedia("(prefers-reduced-motion: reduce)");
  const [tabHidden, setTabHidden] = useState(
    () => document.visibilityState === "hidden",
  );
  const [outOfView, setOutOfView] = useState(false);
  const [typing, setTyping] = useState(isTypingTarget);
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
  const walkX = useMotionValue(0);
  const walking = useRef(false);
  const walkControls = useRef<AnimationPlaybackControls | null>(null);
  const lastActivity = useRef(Date.now());
  const jumpTimer = useRef<number | undefined>(undefined);
  const canLook =
    !hidden &&
    !open &&
    !reduced &&
    !narrow &&
    !typing &&
    !tabHidden &&
    !outOfView &&
    pose === "idle";
  const canWander = canLook && !gaze && !dragging;
  const canWanderRef = useRef(canWander);
  canWanderRef.current = canWander;

  const moveTo = useCallback((next: Position) => {
    const placed = clamp(next);
    positionRef.current = placed;
    setPosition(placed);
  }, []);

  const finishWalk = useCallback(
    (commit = true) => {
      if (!walking.current) return;
      walking.current = false;
      const controls = walkControls.current;
      walkControls.current = null;
      controls?.stop();
      const travelled = walkX.get();
      walkX.set(0);
      if (commit && Math.abs(travelled) > 0.5) {
        moveTo({
          x: positionRef.current.x + travelled,
          y: positionRef.current.y,
        });
      }
      setPose((value) => (value === "walk" ? "idle" : value));
    },
    [moveTo, walkX],
  );

  const startWalk = useCallback(() => {
    if (walking.current || !canWanderRef.current) return;
    const spaceRight = window.innerWidth - 8 - positionRef.current.x - width;
    const spaceLeft = positionRef.current.x - 8;
    let direction: 1 | -1 = Math.random() < 0.5 ? -1 : 1;
    if (direction === 1 && spaceRight < 40) direction = -1;
    if (direction === -1 && spaceLeft < 40) direction = 1;
    const available = direction === 1 ? spaceRight : spaceLeft;
    if (available < 40) return;
    const distance = Math.min(available, 40 + Math.random() * 100) * direction;
    const speed = 38 * (0.7 + Math.random() * 0.6);
    setFacing(direction === 1 ? "right" : "left");
    setPose("walk");
    walking.current = true;
    walkX.set(0);
    walkControls.current = animate(walkX, distance, {
      duration: Math.abs(distance) / speed,
      ease: "linear",
      onComplete: () => finishWalk(true),
    });
  }, [finishWalk, walkX]);
  const startWalkRef = useRef(startWalk);
  startWalkRef.current = startWalk;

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
    if (hidden) {
      finishWalk(false);
      // The hidden sprite unmounts, so a held pointer can never deliver the
      // matching pointerup; clear drag state before it can be recalled.
      drag.current = null;
      setDragging(false);
      setOpen(false);
    }
  }, [hidden, finishWalk]);
  useEffect(() => {
    try {
      localStorage.setItem(positionKey, JSON.stringify(position));
    } catch {
      /* Optional preference. */
    }
  }, [position]);
  useEffect(() => {
    const resize = () => moveTo(positionRef.current);
    window.addEventListener("resize", resize);
    return () => window.removeEventListener("resize", resize);
  }, [moveTo]);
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
    const saved = () => setMessage("材料已保存。");
    window.addEventListener("yanlu:material-saved", saved);
    return () => window.removeEventListener("yanlu:material-saved", saved);
  }, []);
  useEffect(() => {
    if (!message) return;
    const timer = window.setTimeout(() => setMessage(""), 8000);
    const escape = (event: globalThis.KeyboardEvent) => {
      if (event.key === "Escape") setMessage("");
    };
    document.addEventListener("keydown", escape);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener("keydown", escape);
    };
  }, [message]);

  useEffect(() => {
    if (!canLook) {
      setGaze(null);
      return;
    }
    const reset = () => setGaze(null);
    const look = (event: globalThis.PointerEvent) => {
      if (event.pointerType !== "mouse" || event.buttons || drag.current) return;
      const dx = event.clientX - positionRef.current.x - width / 2;
      const dy = event.clientY - positionRef.current.y - height / 2;
      setGaze((last) => lookAt(dx, dy, facing, last));
    };
    window.addEventListener("pointermove", look, { passive: true });
    document.addEventListener("pointerleave", reset);
    window.addEventListener("blur", reset);
    return () => {
      window.removeEventListener("pointermove", look);
      document.removeEventListener("pointerleave", reset);
      window.removeEventListener("blur", reset);
    };
  }, [canLook, facing]);
  useEffect(() => {
    const update = () => {
      setTabHidden(document.visibilityState === "hidden");
      lastActivity.current = Date.now();
    };
    document.addEventListener("visibilitychange", update);
    return () => document.removeEventListener("visibilitychange", update);
  }, []);
  useEffect(() => {
    if (hidden) return;
    const node = root.current;
    if (!node) return;
    const observer = new IntersectionObserver(
      (entries) => {
        const entry = entries[0];
        if (entry) setOutOfView(!entry.isIntersecting);
      },
      { threshold: 0.15 },
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, [hidden]);
  useEffect(() => {
    const wake = () => {
      lastActivity.current = Date.now();
      setPose((value) => (value === "sleep" ? "idle" : value));
    };
    window.addEventListener("pointerdown", wake, { passive: true });
    window.addEventListener("pointermove", wake, { passive: true });
    window.addEventListener("keydown", wake, { passive: true });
    window.addEventListener("wheel", wake, { passive: true });
    window.addEventListener("focusin", wake, { passive: true });
    return () => {
      window.removeEventListener("pointerdown", wake);
      window.removeEventListener("pointermove", wake);
      window.removeEventListener("keydown", wake);
      window.removeEventListener("wheel", wake);
      window.removeEventListener("focusin", wake);
    };
  }, []);
  useEffect(() => {
    const update = () => setTyping(isTypingTarget());
    document.addEventListener("focusin", update);
    document.addEventListener("focusout", update);
    return () => {
      document.removeEventListener("focusin", update);
      document.removeEventListener("focusout", update);
    };
  }, []);

  useEffect(() => {
    if (!canWander) return;
    const timer = window.setTimeout(() => {
      if (!canWanderRef.current || drag.current) return;
      if (Math.random() < 0.28) setPose("map");
      else startWalkRef.current();
    }, 9_000 + Math.random() * 15_000);
    return () => window.clearTimeout(timer);
  }, [canWander]);
  useEffect(() => {
    if (pose !== "map") return;
    const timer = window.setTimeout(
      () => setPose((value) => (value === "map" ? "idle" : value)),
      mapDuration,
    );
    return () => window.clearTimeout(timer);
  }, [pose]);
  useEffect(() => {
    // A hidden tab or an off-screen pet keeps whatever pose it has; waking up
    // is driven by the visibility and pointer listeners above.
    if (hidden || tabHidden || outOfView) return;
    const timer = window.setInterval(() => {
      if (Date.now() - lastActivity.current < idleAfter) return;
      if (open || walking.current) return;
      setPose((value) => (value === "idle" ? "sleep" : value));
    }, 5_000);
    return () => window.clearInterval(timer);
  }, [hidden, open, tabHidden, outOfView]);
  useEffect(() => {
    if (!(open || typing || tabHidden || narrow || reduced || outOfView || hidden))
      return;
    finishWalk();
    setPose((value) => (value === "map" ? "idle" : value));
  }, [open, typing, tabHidden, narrow, reduced, outOfView, hidden, finishWalk]);
  useEffect(
    () => () => {
      finishWalk(false);
      window.clearTimeout(jumpTimer.current);
    },
    [finishWalk],
  );

  function startDrag(event: PointerEvent<HTMLButtonElement>) {
    if (event.button !== 0) return;
    finishWalk();
    setGaze(null);
    window.clearTimeout(jumpTimer.current);
    setPose((value) => (value === "jump" || value === "sleep" ? "idle" : value));
    lastActivity.current = Date.now();
    moved.current = false;
    setDragging(true);
    drag.current = {
      id: event.pointerId,
      startX: event.clientX,
      startY: event.clientY,
      origin: positionRef.current,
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
      moveTo({ x: gesture.origin.x + dx, y: gesture.origin.y + dy });
  }
  function endDrag(event: PointerEvent<HTMLButtonElement>) {
    if (drag.current?.id !== event.pointerId) return;
    drag.current = null;
    setDragging(false);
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
    finishWalk();
    setGaze(null);
    moveTo({
      x: positionRef.current.x + direction.x,
      y: positionRef.current.y + direction.y,
    });
  }
  function toggle() {
    finishWalk();
    setPose("jump");
    window.clearTimeout(jumpTimer.current);
    jumpTimer.current = window.setTimeout(
      () => setPose((value) => (value === "jump" ? "idle" : value)),
      jumpDuration,
    );
    setOpen((value) => !value);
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
    <m.div
      ref={root}
      className="bumilu"
      data-narrow={narrow ? "true" : undefined}
      style={{ left: position.x, top: position.y, x: walkX }}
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
              <Link to="/profile" onClick={close}>
                整理我的个人画像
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
          if (!moved.current) toggle();
        }}
      >
        <span
          className="bumilu-pixel"
          aria-hidden="true"
          data-pose={canLook && gaze ? gaze.pose : pose}
          data-facing={canLook && gaze ? gaze.facing : facing}
          data-paused={tabHidden || outOfView || undefined}
        />
      </button>
    </m.div>
  );
}
