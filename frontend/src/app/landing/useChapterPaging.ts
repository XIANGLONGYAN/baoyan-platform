import { useEffect, useRef } from "react";

const editable = 'textarea, input, select, [contenteditable]:not([contenteditable="false"]), [role="dialog"]';
// Chapter padding can extend slightly past a mobile viewport as its toolbar collapses.
const edgeTolerance = 24;
const swipeDistance = 9;

function handlesPointerScroll(target: Element) {
  const control = target.closest(editable);
  // In its resting state the sample résumé is part of the sheet. Keep taps and active editing native.
  return !!control && (!(control instanceof HTMLTextAreaElement) || control === document.activeElement ||
    control.scrollHeight > control.clientHeight + 1);
}

/** Page only this landing. Long sheets, text inputs, zoom and horizontal gestures keep their native behavior. */
export function useChapterPaging() {
  const root = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const home = root.current;
    if (!home) return;
    const chapters = Array.from(home.querySelectorAll<HTMLElement>(".campus-feature"));
    const footer = home.querySelector<HTMLElement>(".campus-footer");
    if (!chapters.length || !footer) return;
    const firstFocus = home.querySelector<HTMLElement>("main");
    const doc = document.scrollingElement!;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)");
    type Stop = { index: number; top: number };
    let destination: Stop | null = null;
    let expireTarget: number | undefined;

    function settled() {
      window.clearTimeout(expireTarget);
      destination = null;
    }

    function position() {
      const y = doc.scrollTop;
      const max = Math.max(0, doc.scrollHeight - doc.clientHeight);
      const tops = [0, ...chapters.map(el => el.getBoundingClientRect().top + y), max];
      let index = tops.length - 1;
      while (index > 0 && tops[index] > y + edgeTolerance) index--;
      if (destination && Math.abs(y - destination.top) <= edgeTolerance) settled();
      return { y, tops, index: destination?.index ?? index };
    }

    function targetFor({ y, tops, index }: ReturnType<typeof position>, direction: number) {
      const next = index + direction;
      if (next < 0 || next >= tops.length) return null;
      const height = index === 0 ? tops[1] : chapters[index - 1]?.offsetHeight ?? 0;
      const overflow = height - doc.clientHeight;
      if (!destination && overflow > edgeTolerance) {
        if (direction > 0 && y < tops[index] + overflow - edgeTolerance) return null;
        if (direction < 0 && y > tops[index] + edgeTolerance) return null;
      }
      return { index: next, top: tops[next] };
    }
    function settle(target: Stop) {
      settled();
      destination = target;
      // A cancelled smooth scroll may never hit its target, or emit scrollend on older browsers.
      expireTarget = window.setTimeout(settled, 900);
      window.scrollTo({ top: target.top, behavior: reduced.matches ? "instant" : "smooth" });
    }
    function turn(direction: number, keyboard = false) {
      const pos = position();
      const target = targetFor(pos, direction);
      if (!target) return false;
      settle(target);
      if (keyboard) (target.index === 0 ? firstFocus : chapters[target.index - 1] ?? footer)?.focus({ preventScroll: true });
      return true;
    }

    let lastWheel = -Infinity, accumulated = 0, used = false, lastDirection = 0;
    let previousDelta = 0, lastTurn = -Infinity;
    function wheel(event: WheelEvent) {
      if (!event.cancelable || event.ctrlKey || event.metaKey || event.shiftKey ||
        Math.abs(event.deltaX) >= Math.abs(event.deltaY) || !(event.target instanceof Element) || handlesPointerScroll(event.target)) return;
      const direction = Math.sign(event.deltaY);
      const now = performance.now();
      const factor = event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? innerHeight : 1;
      const delta = Math.abs(event.deltaY) * factor;
      // A fresh push can start while the previous trackpad gesture is still tailing off.
      const freshPush = now - lastTurn > 190 && previousDelta < 8 && delta >= Math.max(5, previousDelta * 2);
      if (now - lastWheel > 120 || direction !== lastDirection || freshPush) {
        used = false;
        accumulated = 0;
      }
      lastWheel = now;
      lastDirection = direction;
      previousDelta = delta;
      if (used) { event.preventDefault(); return; }
      accumulated += delta;
      if (accumulated < 5) { event.preventDefault(); return; }
      if (turn(direction)) { event.preventDefault(); used = true; lastTurn = now; }
    }

    let contact: { id: number; x: number; y: number; start: ReturnType<typeof position>; dragging: boolean } | null = null;
    function start(event: TouchEvent) {
      const touch = event.touches[0];
      contact = event.touches.length === 1 && event.target instanceof Element && !handlesPointerScroll(event.target)
        ? { id: touch.identifier, x: touch.clientX, y: touch.clientY, start: position(), dragging: false } : null;
    }
    function move(event: TouchEvent) {
      if (!contact || event.touches.length !== 1 || !event.cancelable) { contact = null; return; }
      const dx = event.touches[0].clientX - contact.x, dy = contact.y - event.touches[0].clientY;
      if (!contact.dragging) {
        if (Math.abs(dx) > Math.abs(dy) * 1.4 && Math.abs(dx) > 8) { contact = null; return; }
        if (Math.abs(dy) < 5) return;
        if (!targetFor(contact.start, Math.sign(dy))) { contact = null; return; }
        contact.dragging = true;
        settled();
      }
      event.preventDefault();
      const { tops, index, y } = contact.start;
      const offset = Math.max(tops[Math.max(index - 1, 0)], Math.min(y + dy, tops[Math.min(index + 1, tops.length - 1)]));
      window.scrollTo({ top: offset, behavior: "instant" });
    }
    function end(event: TouchEvent) {
      const gesture = contact;
      contact = null;
      if (!gesture || event.touches.length) return;
      const touch = Array.from(event.changedTouches).find(t => t.identifier === gesture.id);
      if (!touch) return;
      const dy = gesture.y - touch.clientY, dx = touch.clientX - gesture.x;
      const verticalSwipe = Math.abs(dy) >= swipeDistance && Math.abs(dy) > Math.abs(dx);
      if (!gesture.dragging && (!verticalSwipe || !event.cancelable)) return;
      const target = verticalSwipe ? targetFor(gesture.start, Math.sign(dy)) : null;
      if (!gesture.dragging && !target) return;
      if (event.cancelable) event.preventDefault();
      settle(target ?? { index: gesture.start.index, top: gesture.start.tops[gesture.start.index] });
    }
    function reset() {
      contact = null;
      lastWheel = -Infinity;
      settled();
    }
    let width = window.innerWidth;
    function resize() {
      // Mobile browser chrome changes the viewport height during a vertical swipe.
      if (width !== window.innerWidth) { width = window.innerWidth; reset(); }
    }

    function key(event: KeyboardEvent) {
      if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey ||
        !(event.target instanceof Element) || event.target.closest(editable)) return;
      const isSpace = event.key === " ";
      if (isSpace && event.target.closest("button, a, summary")) return;
      const direction = isSpace ? (event.shiftKey ? -1 : 1)
        : ["ArrowDown","PageDown"].includes(event.key) ? 1 : ["ArrowUp","PageUp"].includes(event.key) ? -1 : 0;
      if (direction && turn(direction, true)) event.preventDefault();
    }
    home.addEventListener("wheel", wheel, { passive: false });
    home.addEventListener("touchstart", start, { passive: true });
    home.addEventListener("touchmove", move, { passive: false });
    home.addEventListener("touchend", end, { passive: false });
    home.addEventListener("touchcancel", reset);
    home.addEventListener("click", reset);
    document.addEventListener("scrollend", settled);
    window.addEventListener("resize", resize);
    window.addEventListener("keydown", key);
    return () => {
      settled();
      document.removeEventListener("scrollend", settled);
      home.removeEventListener("wheel", wheel);
      home.removeEventListener("touchstart", start);
      home.removeEventListener("touchmove", move);
      home.removeEventListener("touchend", end);
      home.removeEventListener("touchcancel", reset);
      home.removeEventListener("click", reset);
      window.removeEventListener("resize", resize);
      window.removeEventListener("keydown", key);
    };
  }, []);
  return root;
}
