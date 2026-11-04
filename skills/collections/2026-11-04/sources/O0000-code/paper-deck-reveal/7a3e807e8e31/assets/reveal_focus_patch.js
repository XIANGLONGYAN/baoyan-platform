/* ============================================================================
 * reveal_focus_patch.js  —  the deck-window half of the dual-screen layer
 *
 * WHAT  : the piece native reveal.js is missing for decks that embed keyboard-driven
 *         interaction iframes. Three responsibilities, all paper-independent:
 *           (1) focus management on slide change — push focus INTO an interaction
 *               iframe so arrow keys drive it; pull focus back out on plain slides;
 *           (2) the self!==top GUARD — preview iframes in the presenter view must NOT
 *               touch focus, or arrow keys get trapped in the "upcoming" preview and
 *               the main show won't page (the dual-screen lifeline);
 *           (3) {revealNav} → Reveal.next()/prev() — receive boundary-paging messages
 *               forwarded by interaction iframes (see assets/interactive_template/iframe_nav.js).
 * INPUT : none. Load AFTER reveal.js + Reveal.initialize(...). Mark interaction slides
 *         with data-state="iframe" (or pass a different marker via the global below).
 * OUTPUT : binds Reveal 'slidechanged' + window 'message' listeners. Idempotent-ish:
 *         load once per deck window.
 * WHY   : reveal's presenter view runs current+upcoming PREVIEW panels, each its own
 *         copy of index.html. Without the guard, those previews steal the presenter
 *         window's focus on every slide change and the arrow keys fall into the wrong
 *         iframe — the single hardest dual-screen bug. See references/speaker_dual_screen.md §2.
 * ============================================================================ */
(function () {
  "use strict";

  if (typeof Reveal === "undefined") {
    // Loaded too early — reveal must be initialized first. Fail loud-but-soft.
    if (typeof console !== "undefined") {
      console.warn("[reveal_focus_patch] Reveal not found — load this AFTER Reveal.initialize().");
    }
    return;
  }

  /* the attribute that marks a slide as containing a focus-needing interaction iframe.
     override before loading this script via window.__INTERACTION_SLIDE_MARKER if your
     deck uses a different marker (default matches the shipped deck's data-state="iframe"). */
  var MARKER_ATTR = "data-state";
  var MARKER_VALUE = (typeof window !== "undefined" && window.__INTERACTION_SLIDE_MARKER) || "iframe";

  Reveal.on("slidechanged", function (event) {
    // ★ THE GUARD: a preview iframe (presenter view's current/upcoming panels) is a
    // nested instance — it must never manage focus, or it traps the arrow keys.
    if (window.self !== window.top) return;

    var cur = event.currentSlide;
    if (cur && cur.getAttribute(MARKER_ATTR) === MARKER_VALUE) {
      // entering an interaction slide → focus its iframe so arrow keys drive the interaction
      var f = cur.querySelector("iframe");
      if (f) { try { f.contentWindow.focus(); } catch (err) {} }
    } else {
      // leaving onto a plain slide → return focus to the window so arrows page normally
      try { if (document.activeElement && document.activeElement.blur) document.activeElement.blur(); } catch (err) {}
      window.focus();
    }
  });

  // boundary paging forwarded from interaction iframes
  window.addEventListener("message", function (e) {
    var nav = e.data && e.data.revealNav;
    if (nav === "next") Reveal.next();
    else if (nav === "prev") Reveal.prev();
  });
})();
