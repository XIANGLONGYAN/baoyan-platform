/* ============================================================================
 * speaker_sync.js  —  cross-window state sync for an embedded interaction iframe
 *
 * WHAT  : factors out the universal BroadcastChannel sync layer (re-entrancy guard,
 *         hello/state late-join catch-up, end-of-script channel creation, graceful
 *         degradation). The interaction supplies only how to serialize/apply ITS OWN
 *         state — everything else is paper-independent and identical across interactions.
 * INPUT : initDeckSync({ id, serialize, apply, channel? }) — call ONCE, at the very END
 *         of the interaction script (after its own init), so initialization never
 *         broadcasts a "reset" over a peer that has already advanced.
 * OUTPUT : returns { broadcast } — call broadcast() after every user-change point
 *         (each step move, each manipulation flip, each answer). No-ops harmlessly if
 *         the channel is unavailable.
 * WHY   : the shipped deck hand-wrote ~50 lines of this in every interaction, drifting.
 *         reveal's presenter view syncs WHICH SLIDE, never the step/choice state inside
 *         an iframe — this layer mirrors that inner state so "I click here, it follows there."
 *         See references/speaker_dual_screen.md §1 for root-cause → fix → verification.
 * ============================================================================ */
(function (global) {
  "use strict";

  /**
   * @param {object} opts
   * @param {string} opts.id        unique id for THIS interaction (e.g. "exp1", "grisanzio-task").
   *                                 One channel carries many interactions; messages route by id.
   * @param {function():object} opts.serialize  return a plain snapshot of this interaction's full state.
   * @param {function(object):void} opts.apply  restore this interaction from a snapshot. MUST NOT
   *                                 re-broadcast while applying — the guard below handles that for you,
   *                                 but apply() itself should call your normal render path.
   * @param {string} [opts.channel="deck-sync"]  channel name shared by all interactions in one deck.
   * @returns {{ broadcast: function():void }}
   */
  function initDeckSync(opts) {
    var id = opts.id;
    var serialize = opts.serialize;
    var apply = opts.apply;
    var channelName = opts.channel || "deck-sync";

    var ch = null;
    var applyingRemote = false; // re-entrancy guard: true while applying a received state

    /* broadcast our state — but never while we're mid-apply (kills the A→B→A loop),
       and never if the channel failed to open (graceful degradation). */
    function broadcast() {
      if (!ch || applyingRemote) return;
      try {
        ch.postMessage({ id: id, type: "state", state: serialize() });
      } catch (e) { /* channel went away mid-session — stay silent, stay local */ }
    }

    /* wrap the caller's apply() so applying a remote state cannot echo back out */
    function applyRemote(state) {
      applyingRemote = true;
      try { apply(state); }
      finally { applyingRemote = false; }
    }

    /* Build the channel LAST. Caller is expected to invoke initDeckSync at the end of
       its script; we additionally announce 'hello' so a late-joining window (e.g. the
       projector, opened after the presenter already advanced) gets caught up. */
    try {
      ch = new global.BroadcastChannel(channelName);
      ch.onmessage = function (e) {
        var m = e.data;
        if (!m || m.id !== id) return;            // not for this interaction
        if (m.type === "hello") {
          // a peer just joined — reply with our current state so it can align
          try { ch.postMessage({ id: id, type: "state", state: serialize() }); } catch (_) {}
        } else if (m.type === "state") {
          applyRemote(m.state);
        }
      };
      ch.postMessage({ id: id, type: "hello" });   // ask peers to catch us up
    } catch (e) {
      ch = null;                                   // unavailable → pure local behavior, no error
    }

    return { broadcast: broadcast };
  }

  global.initDeckSync = initDeckSync;
})(typeof window !== "undefined" ? window : this);
