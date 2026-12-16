import test from 'node:test';
import assert from 'node:assert/strict';
import { createPwaRoamChrome } from '../../src/controllers/pwa-roam-chrome.mjs';

function makeElement(tag = 'div') {
  const listeners = new Map();
  const classes = new Set();
  const attrs = new Map();
  const children = [];
  const el = {
    tagName: tag.toUpperCase(),
    classList: {
      toggle(name, force) {
        if (force === undefined) { if (classes.has(name)) { classes.delete(name); return false; } classes.add(name); return true; }
        if (force) classes.add(name); else classes.delete(name);
        return !!force;
      },
      contains: name => classes.has(name),
      remove: name => classes.delete(name),
    },
    setAttribute(name, value) { attrs.set(name, String(value)); },
    getAttribute(name) { return attrs.get(name) ?? null; },
    removeAttribute(name) { attrs.delete(name); },
    addEventListener(type, fn) { if (!listeners.has(type)) listeners.set(type, new Set()); listeners.get(type).add(fn); },
    removeEventListener(type, fn) { listeners.get(type)?.delete(fn); },
    dispatch(type, event = {}) { for (const fn of [...(listeners.get(type) ?? [])]) fn(event); },
    append(child) { children.push(child); },
    contains(target) { return target === el || children.some(c => c.contains(target)); },
    closest() { return null; },
  };
  return el;
}

function setup({ isActive = true, isHeld = false, scrollPlaying = false, scrollFocused = true } = {}) {
  globalThis.Element ??= Object;
  const root = makeElement('div');
  const stage = makeElement('div');
  const header = makeElement('div');
  const toolbar = makeElement('div');
  const nav = makeElement('nav');
  root.append(stage); root.append(header); root.append(toolbar); root.append(nav);
  const doc = makeElement('document');
  doc.body = root;
  doc.activeElement = null;
  doc.hidden = false;
  const timers = new Map();
  let nextId = 1, activeFlag = isActive, heldFlag = isHeld, playingFlag = scrollPlaying, focusedFlag = scrollFocused;
  const history = [];
  const controller = createPwaRoamChrome({
    root, stage,
    chromeNodes: () => [header, toolbar, nav],
    active: () => activeFlag,
    held: () => heldFlag,
    isScrollPlaying: () => playingFlag,
    isScrollFocused: () => focusedFlag,
    delay: 3000,
    changed: hidden => history.push(hidden),
    document: doc,
    window: { matchMedia: () => ({ matches: true }) },
    schedule(fn, ms) { const id = nextId++; timers.set(id, { fn, ms }); return id; },
    cancel(id) { timers.delete(id); },
  });
  const fireTimer = () => {
    const entries = [...timers.entries()];
    timers.clear();
    for (const [, entry] of entries) entry.fn();
  };
  const tap = (target, { dx = 0, dy = 0, duration = 60 } = {}) => {
    root.dispatch('pointerdown', { pointerType: 'touch', isPrimary: true, pointerId: 1, clientX: 100, clientY: 200, timeStamp: 10, target });
    if (dx || dy) root.dispatch('pointermove', { pointerType: 'touch', isPrimary: true, pointerId: 1, clientX: 100 + dx, clientY: 200 + dy, timeStamp: 10 + duration / 2, target });
    root.dispatch('pointerup', { pointerType: 'touch', isPrimary: true, pointerId: 1, clientX: 100 + dx, clientY: 200 + dy, timeStamp: 10 + duration, target });
  };
  return {
    root, stage, header, toolbar, nav, doc, controller, timers, fireTimer, tap, history,
    setActive(v) { activeFlag = v; controller.sync(); },
    setHeld(v) { heldFlag = v; controller.sync(); },
    setPlaying(v) { playingFlag = v; },
    setFocused(v) { focusedFlag = v; },
  };
}

test('PWA Roam chrome auto-hides after idle delay and wakes on tap or Tab', () => {
  const ctx = setup();
  assert.equal(ctx.controller.hidden, false);
  assert.equal(ctx.timers.size, 1);
  ctx.fireTimer();
  assert.equal(ctx.controller.hidden, true);
  assert.equal(ctx.root.classList.contains('pwa-chrome-hidden'), true);
  assert.equal(ctx.toolbar.getAttribute('aria-hidden'), 'true');
  ctx.tap(ctx.stage);
  assert.equal(ctx.controller.hidden, false);
  assert.equal(ctx.root.classList.contains('pwa-chrome-hidden'), false);
  ctx.tap(ctx.stage);
  assert.equal(ctx.controller.hidden, true);
  ctx.doc.dispatch('keydown', { key: 'Tab', target: ctx.root });
  assert.equal(ctx.controller.hidden, false);
  ctx.controller.dispose();
});

test('touch swipes do not toggle chrome while Scroll playing or unfocused taps reveal controls', () => {
  const ctx = setup();
  ctx.fireTimer();
  assert.equal(ctx.controller.hidden, true);
  ctx.tap(ctx.stage, { dx: -80 });
  assert.equal(ctx.controller.hidden, true, 'horizontal swipe must not wake hidden chrome');
  ctx.tap(ctx.stage);
  assert.equal(ctx.controller.hidden, false);
  ctx.tap(ctx.stage, { dy: -80 });
  assert.equal(ctx.controller.hidden, false, 'vertical feedback swipe must not hide visible chrome');
  ctx.setPlaying(true);
  ctx.tap(ctx.stage);
  assert.equal(ctx.controller.hidden, false, 'tapping a playing Scroll picture pauses and keeps controls visible');
  ctx.setPlaying(false);
  ctx.setFocused(false);
  ctx.tap(ctx.stage);
  assert.equal(ctx.controller.hidden, false, 'tapping an off-center Scroll picture focuses and keeps controls visible');
  ctx.controller.dispose();
});

test('open panels hold chrome visible and leaving Roam clears hidden state cleanly', () => {
  const ctx = setup({ isHeld: true });
  assert.equal(ctx.timers.size, 0);
  ctx.tap(ctx.stage);
  assert.equal(ctx.controller.hidden, false, 'tap must not hide chrome while a panel is open');
  ctx.setHeld(false);
  assert.equal(ctx.timers.size, 1, 'closing a panel resumes idle auto-hide');
  ctx.fireTimer();
  assert.equal(ctx.controller.hidden, true);
  ctx.setActive(false);
  assert.equal(ctx.controller.hidden, false);
  assert.equal(ctx.root.classList.contains('pwa-chrome-hidden'), false);
  assert.equal(ctx.nav.getAttribute('aria-hidden'), null);
  ctx.controller.dispose();
});
