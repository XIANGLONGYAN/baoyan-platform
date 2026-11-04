# Speaker / Dual-Screen Mechanics

> Read this when the deck has embedded interaction iframes **and** you need the presenter view
> to work — i.e. whenever the symptom is "I press → in the speaker view and the projector
> doesn't move," "the interaction on the projector won't follow what I click in the speaker
> window," or "arrow keys stopped paging once I opened the presenter view."
>
> This layer is **zero-coupled to paper content** — pure front-end engineering that transplants
> to any "reveal + embedded-interaction-iframe" deck unchanged. Scripts:
> `assets/reveal_focus_patch.js` (deck window), `assets/interactive_template/speaker_sync.js` and
> `iframe_nav.js` (each interaction iframe).

reveal.js gives you a presenter view (press **S**) for free. It synchronizes *which slide* you're
on. It knows nothing about the state machine *inside* an embedded iframe, and its focus model never
anticipated "a slide containing an interaction that itself needs the keyboard." Those two gaps
produce three distinct breakages. Claude will not fix them by default — they're non-obvious and the
root causes are counter-intuitive (a preview iframe stealing focus; `file://` having a real origin).
Each section below is **root cause → fix → verification**, because the fix only makes sense once you
see why the obvious guess is wrong.

---

## 0. The load-bearing platform fact: `file://` origin is a real tuple, not opaque

Before any of the three mechanisms: the whole dual-screen layer depends on cross-window messaging
working under `file://` (the deck ships offline, double-clicked, zero CDN — no server, no `http://`).

The widespread assumption is that `file://` pages have an **opaque** origin, so cross-window
channels (BroadcastChannel, storage events) silently fail between them. **That is false, and it was
verified empirically, not reasoned about.** Under `file://`, the origin is the real tuple `"file://"`.
Playwright testing confirmed BroadcastChannel **and** localStorage `storage` events both deliver
across windows — including a real `window.open` popup (which is what the presenter view is). This is
why the sync layer is allowed to exist at all.

This is an *empirical* fact about the target environment; it outranks the theoretical worry that
"`file://` messaging is fragile." If a future environment proves otherwise, the sync layer degrades
gracefully (§1) rather than erroring — but in the tested environment, it works.

---

## 1. Cross-window state sync — BroadcastChannel

**Root cause.** The presenter view (opened with S) mirrors only **slide/fragment** state — "we're
on slide 12." It does **not** mirror the step/choice state *inside* an interaction iframe. So you
advance the interaction in the speaker window (next step, flip the framing, answer an item) and the
projector's copy of the same interaction sits frozen. reveal's sync model simply doesn't know the
iframe has its own state machine.

**Why BroadcastChannel (empirical choice).** The presenter-view nesting is *popup → deck iframe →
interaction iframe* — cross-window *and* cross-iframe. "Which channel actually delivers across this
nesting under `file://`" is make-or-break, so it was measured first (see §0). Both BroadcastChannel
and a localStorage `storage`-event bus delivered. BroadcastChannel won because it's ephemeral — no
stale cross-session residue, whereas localStorage leaves old state behind.

**Fix — a five-part sync layer per interaction.** The shape is universal; only `serialize`/`apply`
are interaction-specific (which is exactly the split `speaker_sync.js` factors out — you provide the
two functions, the layer provides the rest):

1. **`serializeState()` / `applyState(s)`** — snapshot/restore the interaction's *full* state. The
   shapes differ per interaction (`{pair,frame,step,liking,mc,ac}` vs.
   `{type,frame,step,liking,appro,mc,ac}` vs. `{cur}`) — proof that serialize/apply are the
   per-interaction part and everything else is universal.
2. **Broadcast on every user-change point** — call the sync after each mutation (each step move,
   each manipulation flip, each answer handler).
3. **`__applyingRemote` re-entrancy guard** — set true while applying a remote state, and have the
   broadcaster early-return if it's set. This kills the A→B→A feedback loop (receiving a state and
   re-applying it must not re-broadcast).
4. **hello/state late-join catch-up** — a newly loaded window posts `{type:'hello'}` on opening the
   channel; peers reply with their current `state`. This is why the projector window, opened *after*
   the presenter has already advanced, auto-aligns to the current step instead of resetting it.
5. **Graceful degradation** — wrap channel creation in try/catch; on failure set the channel to null
   and fall back to plain local behavior. **Never error** because a channel is unavailable.

**One critical ordering detail.** Build the channel **at the very end of the script**, *after* the
interaction's own initialization (`setPair(0)/goStep(0)/…`). Otherwise initialization broadcasts a
"reset" state and stomps a peer that has already advanced. End-of-script creation + hello/state
catch-up together are the correct init order. All interactions share one channel name and route by
an `id` in the message, so one channel serves many interactions.

**Verification.** Two real windows per interaction: step / pair(type) / framing(condition) / answer
selection / late-join catch-up all mirror **both ways, zero console errors**. Then end-to-end inside
the *real presenter-view nesting* (popup → deck iframe → interaction iframe): Next in the speaker
window → projector follows; flip a control on the projector → speaker follows. Both directions, zero
errors.

---

## 2. Arrow-key focus guard — `window.self !== window.top`

**Root cause.** In Chrome's presenter view, pressing an arrow key pages the *upcoming-slide preview*
rather than the main show; clicking the main preview pages once, then focus drifts back to the
preview. The root-cause chain:

- The presenter view has two preview panels (current + upcoming), and **each runs its own copy of
  the deck's `index.html`.**
- That `index.html` has custom logic: on entering an interaction slide it calls
  `window.focus()/contentWindow.focus()` to push focus into the interaction iframe (so arrow keys
  drive the interaction first, then page at the boundary — a feature added precisely *because* the
  deck embeds keyboard-needing interactions, which native reveal never anticipated).
- **But that focus logic didn't distinguish "I'm the main show" from "I'm a preview instance."** So
  the preview panels (especially upcoming) grab the presenter window's focus on every slide change.
  Once focus falls into the upcoming preview's iframe, its own reveal eats the arrow keys, and they
  never reach the top-level handler that forwards keys to the main show.

**Fix — one guard line** at the top of the `slidechanged` handler:

```js
Reveal.on('slidechanged', function (event) {
  if (window.self !== window.top) return;   // preview iframe: do NOT touch focus
  …                                          // only the main show manages focus
});
```

`window.self !== window.top` means "I'm a nested instance (a preview iframe)." Only the top-level
window (the real show) manages focus; the preview instances **never touch focus**, so focus stays in
the presenter-view top document and arrow keys forward normally to the main show.

**This guard is the dual-screen layer's lifeline** — `reveal_focus_patch.js` carries it built-in.
Inject the patch without the guard and the presenter view *will* break.

**Verification (headless before/after).** Before: pressing → in the speaker window leaves the main
show stuck at 0/0/…, focus on an IFRAME. After: main show steps 0→1→2→3→4→5, every press lands,
focus stays on the top-level BODY. Regression check: a single main window still auto-focuses the
interaction iframe (arrow keys step the interaction, don't page), all slides, zero errors.

---

## 3. postMessage boundary paging — `{revealNav}`

**Mechanism.** Inside an interaction, arrow keys step the interaction's own `step`. At the
**boundary** (pressing "next" on the last step, or "prev" on the first), the iframe forwards
`parent.postMessage({revealNav:'next'|'prev'}, '*')` to the deck window. The deck window listens and
calls `Reveal.next()` / `Reveal.prev()`. This is the seam-eraser: slide paging and in-interaction
stepping become one continuous arrow-key gesture, "one shot from start to finish."

**Two companion details that make it not-annoying:**

- **Space on a control doesn't page.** An `isControlTarget()` check tests whether the event target
  is inside a button/input/`[role]`; if so, Space is left alone — otherwise pressing Space on a
  scale button would page the deck.
- **Entering an interaction slide auto-focuses its iframe.** On `slidechanged`, if the current slide
  is marked as an interaction slide (`data-state="iframe"`), `contentWindow.focus()` — so arrow keys
  drive the interaction first and page only at the boundary, with no manual click into the iframe.

**Why this is pure engineering.** The protocol field `{revealNav:'next'|'prev'}` has nothing to do
with paper content — it's the universal contract between "embedded iframe interaction" and "reveal
parent window." `iframe_nav.js` factors the iframe side into `initBoundaryNav({atStart, atEnd,
stepNext, stepPrev})`; the interaction only declares whether it's at the first/last step and how to
step — the boundary-forward + space-guard come free.

---

## 4. Usage discipline (the human operator part)

- **Open the presenter view with S on a normal slide**, not while sitting on an interaction slide.
  On an interaction slide the focus is inside the iframe, so the S keystroke gets eaten by the
  interaction and the presenter view won't open. Page to a plain slide, press S, then navigate back.
- The three mechanisms cooperate: focus guard (§2) keeps arrow keys in the right window, boundary
  paging (§3) moves between slides and steps seamlessly, sync (§1) keeps both screens' interaction
  state identical. Remove any one and the experience degrades in a different way.

---

## 5. Generalization: universal vs. per-deck filling

| Item | Universal guardrail | SadArt instance (parameterized) |
|---|---|---|
| BroadcastChannel layer (serialize/apply/guard/hello/degrade) | ✅ all universal, pure engineering | channel name `'sadart-deck-sync'`, each interaction's state shape → `initDeckSync({id, serialize, apply})` params |
| `window.self !== window.top` focus guard | ✅ universal, presenter-view required | no SadArt specificity — transplant as-is |
| postMessage boundary protocol `{revealNav}` | ✅ universal contract | none |
| `isControlTarget` space-guard | ✅ universal interaction hygiene | none |
| Auto-focus on entering interaction slide | ✅ universal (embedded interaction needs it) | recognizes the slide by `data-state="iframe"` — the marker name is parameterizable |
| `file://` origin is a real tuple | ✅ universal platform fact | none — it's an environment fact, recorded here |

The whole layer is pure gain, zero customization: any deck — SadArt, Grisanzio, anything future —
gets the same three scripts. The deck's "interactive capability" =
(fidelity core + declarative template, from `interactive_components.md`)
× (these three injection scripts). The second factor never changes per paper.
