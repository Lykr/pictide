import { createAutoHideControls } from './immersive-controls.mjs';

/** Full-bleed standalone PWA Roam chrome auto-hide and tap-to-toggle coordinator. */
export function createPwaRoamChrome({
  root,
  stage,
  chromeNodes,
  active,
  held,
  isScrollPlaying = () => false,
  isScrollFocused = /** @type {(target: Element) => boolean} */ (() => true),
  delay = 3200,
  changed = () => {},
  document: doc = document,
  window: win = window,
  schedule = setTimeout,
  cancel = clearTimeout,
}) {
  let running = false;
  let visibleState = true;
  let hovered = false;
  let keyboard = false;
  let shortcutInput = false;
  let touchGesture = null;
  let prevHeld = false;

  const nodes = () => chromeNodes().filter(Boolean);
  const inChrome = target => target instanceof Element && nodes().some(node => node.contains(target));
  const isHeld = () => hovered || held() || (keyboard && inChrome(doc.activeElement));

  const applyVisibility = show => {
    if (visibleState === show && running) return;
    visibleState = show;
    root.classList.toggle('pwa-chrome-hidden', running && !show);
    for (const node of nodes()) {
      node.setAttribute('aria-hidden', String(running && !show));
    }
    changed(running && !show);
  };

  const controls = createAutoHideControls({
    delay,
    schedule,
    cancel,
    held: isHeld,
    visible: applyVisibility,
  });

  const onPointerDown = event => {
    if (!running) return;
    keyboard = false;
    if (inChrome(event.target)) {
      shortcutInput = false;
      controls.wake();
      return;
    }
    if (event.pointerType === 'touch') {
      hovered = false;
      if (event.isPrimary === false) { touchGesture = null; return; }
      if (stage && event.target instanceof Element && stage.contains(event.target)) {
        shortcutInput = true;
        touchGesture = {
          id: event.pointerId,
          x: event.clientX,
          y: event.clientY,
          started: event.timeStamp,
          moved: false,
          wasVisible: visibleState,
          wasPlaying: isScrollPlaying(),
          onFocused: isScrollFocused(event.target),
        };
        return;
      }
    }
    if (event.pointerType !== 'touch' && stage && event.target instanceof Element && stage.contains(event.target)) {
      shortcutInput = false;
      controls.wake();
    }
  };

  const onPointerMove = event => {
    if (!running) return;
    if (event.pointerType === 'touch') {
      if (touchGesture?.id === event.pointerId
        && Math.hypot(event.clientX - touchGesture.x, event.clientY - touchGesture.y) >= 12) {
        touchGesture.moved = true;
      }
      return;
    }
    if (inChrome(event.target)) {
      if (!hovered) { hovered = true; shortcutInput = false; controls.wake(); }
    } else if (hovered) {
      hovered = false;
      if (!shortcutInput) controls.wake();
    }
  };

  const onPointerUp = event => {
    if (!running || event.pointerType !== 'touch' || touchGesture?.id !== event.pointerId) return;
    const gesture = touchGesture;
    touchGesture = null;
    if (gesture.moved || event.timeStamp - gesture.started > 500
      || Math.hypot(event.clientX - gesture.x, event.clientY - gesture.y) >= 12) return;
    // Tapping a playing Scroll strip pauses & reveals controls; tapping an unfocused neighbor focuses & reveals.
    if (gesture.wasPlaying || !gesture.onFocused) {
      shortcutInput = false;
      controls.wake();
      return;
    }
    if (gesture.wasVisible && !isHeld()) {
      shortcutInput = true;
      controls.hide();
    } else {
      shortcutInput = false;
      controls.wake();
    }
  };

  const onPointerCancel = () => { touchGesture = null; };

  const onFocusIn = event => {
    if (!running) return;
    if (inChrome(event.target)) {
      shortcutInput = false;
      controls.wake();
    }
  };

  const onFocusOut = () => {
    if (!running) return;
    if (!shortcutInput && visibleState) controls.wake();
  };

  const onKeyDown = event => {
    if (!running) return;
    keyboard = true;
    if (event.target instanceof Element
      && event.target.closest('input,textarea,select,[contenteditable]:not([contenteditable="false"])')) return;
    if (event.key === 'Tab') {
      shortcutInput = false;
      controls.wake();
    } else if (['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', ' ', 'Spacebar'].includes(event.key)) {
      if (!held()) {
        shortcutInput = true;
        hovered = false;
        controls.hide();
      }
    }
  };

  let observer = null;
  const checkHeld = () => {
    if (!running) return;
    const nextHeld = isHeld();
    if (nextHeld === prevHeld) return;
    prevHeld = nextHeld;
    if (nextHeld || visibleState) controls.wake();
  };
  if (typeof MutationObserver !== 'undefined') {
    observer = new MutationObserver(checkHeld);
  }

  function start() {
    if (running) return;
    running = true;
    hovered = false;
    keyboard = false;
    shortcutInput = false;
    touchGesture = null;
    prevHeld = isHeld();
    root.addEventListener('pointerdown', onPointerDown, true);
    root.addEventListener('pointermove', onPointerMove, true);
    root.addEventListener('pointerup', onPointerUp, true);
    root.addEventListener('pointercancel', onPointerCancel, true);
    root.addEventListener('focusin', onFocusIn);
    root.addEventListener('focusout', onFocusOut);
    doc.addEventListener('keydown', onKeyDown, true);
    observer?.observe(doc.body, { subtree: true, childList: true, attributes: true, attributeFilter: ['data-state'] });
    controls.start();
  }

  function stop() {
    if (!running) return;
    running = false;
    hovered = false;
    keyboard = false;
    shortcutInput = false;
    touchGesture = null;
    prevHeld = false;
    root.removeEventListener('pointerdown', onPointerDown, true);
    root.removeEventListener('pointermove', onPointerMove, true);
    root.removeEventListener('pointerup', onPointerUp, true);
    root.removeEventListener('pointercancel', onPointerCancel, true);
    root.removeEventListener('focusin', onFocusIn);
    root.removeEventListener('focusout', onFocusOut);
    doc.removeEventListener('keydown', onKeyDown, true);
    observer?.disconnect();
    controls.stop();
    root.classList.remove('pwa-chrome-hidden');
    for (const node of nodes()) node.removeAttribute('aria-hidden');
    changed(false);
  }

  function sync() {
    if (active()) {
      if (!running) start();
      else checkHeld();
    } else {
      stop();
    }
  }

  const onVisibility = () => {
    if (doc.hidden && running) controls.wake();
  };
  doc.addEventListener('visibilitychange', onVisibility);
  const media = win.matchMedia?.('(display-mode: standalone)');
  const onMedia = () => sync();
  media?.addEventListener?.('change', onMedia);

  sync();

  return {
    sync,
    wake: () => { if (running) { shortcutInput = false; controls.wake(); } },
    hide: () => { if (running && !isHeld()) { shortcutInput = true; controls.hide(); } },
    get hidden() { return running && !visibleState; },
    dispose() {
      stop();
      doc.removeEventListener('visibilitychange', onVisibility);
      media?.removeEventListener?.('change', onMedia);
    },
  };
}
