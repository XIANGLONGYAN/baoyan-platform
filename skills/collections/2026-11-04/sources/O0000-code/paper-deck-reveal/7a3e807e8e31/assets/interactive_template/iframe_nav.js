/* ============================================================================
 * iframe_nav.js  —  keyboard stepping + boundary paging for an interaction iframe
 *
 * WHAT  : factors out the universal "arrow keys step the interaction, and at the
 *         boundary forward {revealNav} to the parent deck" contract, plus the
 *         space-on-control guard. Paper-independent; identical across interactions.
 * INPUT : initBoundaryNav({ atStart, atEnd, stepNext, stepPrev }) — the interaction
 *         declares whether it's on its first/last step and how to step; the boundary
 *         forwarding and key handling come free.
 * OUTPUT : installs a keydown listener; nothing returned. Call once at setup.
 * WHY   : this is the seam-eraser between "slide paging" and "in-interaction stepping"
 *         so the whole deck flows under one arrow-key gesture (one shot start→finish).
 *         The protocol field {revealNav:'next'|'prev'} is a pure contract with the
 *         reveal parent window — zero paper coupling. The parent side is handled by
 *         assets/reveal_focus_patch.js. See references/speaker_dual_screen.md §3.
 * ============================================================================ */
(function (global) {
  "use strict";

  /* is the event target a real control? then Space is its business, not a page turn —
     otherwise pressing Space on a scale button would page the deck. */
  function isControlTarget(target) {
    return !!(target && target.closest &&
      target.closest("button,input,select,textarea,a,[role],[tabindex]"));
  }

  /**
   * @param {object} opts
   * @param {function():boolean} opts.atStart  true if the interaction is on its first step.
   * @param {function():boolean} opts.atEnd    true if the interaction is on its last step.
   * @param {function():void}    opts.stepNext advance one step within the interaction.
   * @param {function():void}    opts.stepPrev go back one step within the interaction.
   * @param {Window} [opts.win=window]  window to bind the listener on (override for testing).
   */
  function initBoundaryNav(opts) {
    var atStart = opts.atStart;
    var atEnd = opts.atEnd;
    var stepNext = opts.stepNext;
    var stepPrev = opts.stepPrev;
    var win = opts.win || global;

    function pageParent(dir) {
      try { global.parent.postMessage({ revealNav: dir }, "*"); } catch (e) {}
    }

    function advance(dir) {
      if (dir > 0) {
        if (atEnd()) pageParent("next");   // last step + next → page the deck forward
        else stepNext();
      } else {
        if (atStart()) pageParent("prev"); // first step + prev → page the deck back
        else stepPrev();
      }
    }

    win.addEventListener("keydown", function (ev) {
      // Space on a control belongs to the control, never to paging
      if (ev.key === " " && isControlTarget(ev.target)) return;
      if (ev.key === "ArrowRight" || ev.key === "ArrowDown" || ev.key === "PageDown" || ev.key === " ") {
        ev.preventDefault(); advance(1);
      } else if (ev.key === "ArrowLeft" || ev.key === "ArrowUp" || ev.key === "PageUp") {
        ev.preventDefault(); advance(-1);
      }
    }, false);

    // exposed so an interaction's own nav buttons can route through the same logic
    return { advance: advance, isControlTarget: isControlTarget };
  }

  global.initBoundaryNav = initBoundaryNav;
  global.isControlTarget = isControlTarget;
})(typeof window !== "undefined" ? window : this);
