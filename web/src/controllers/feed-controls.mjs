/** Navigation uses newest-first artifact order. */
export function destinationIndex(index, length, direction) {
  if (!Number.isInteger(index) || index < 0 || index >= length) return null;
  const destination = index + (direction === 'newer' ? -1 : direction === 'older' ? 1 : 0);
  if (!['newer', 'older'].includes(direction) || destination < 0 || destination >= length) return null;
  return destination;
}

const EDITING_SELECTOR = 'input,textarea,select,[role=listbox],[role=option],[role=dialog]:not([data-slot=popover-content]),[data-slot=select-content],[role=combobox][aria-expanded="true"],[contenteditable]:not([contenteditable="false"])';
const SPACE_CONTROL_SELECTOR = '[data-help],[role=checkbox],[role=switch],[role=radio],[role=tab],[role=combobox]';
const ARROW_CONTROL_SELECTOR = '[role=radio],[role=tab]';
const VERTICAL_ARROW_CONTROL_SELECTOR = '[role=combobox]';

export function keyboardTargetContext(target) {
  const closest = typeof target?.closest === 'function' ? selector => !!target.closest(selector) : () => false;
  return {
    editing: closest(EDITING_SELECTOR),
    blockSpace: closest(SPACE_CONTROL_SELECTOR),
    blockArrows: closest(ARROW_CONTROL_SELECTOR),
    blockVerticalArrows: closest(VERTICAL_ARROW_CONTROL_SELECTOR),
  };
}

export function keyboardAction(event, context) {
  if (event.repeat || event.ctrlKey || event.altKey || event.metaKey || context.editing || context.dialogOpen) return null;
  if (event.key === '?') return 'shortcuts';
  if (event.shiftKey || !['feed', 'liked', 'generate'].includes(context.view) || context.feedbackPending) return null;
  if (['feed', 'generate', 'liked'].includes(context.view) && (event.key === ' ' || event.key === 'Spacebar')) {
    return context.blockSpace ? null : 'privacy';
  }
  if (['generate', 'liked'].includes(context.view)) return null;
  const key = event.key.length === 1 ? event.key.toLowerCase() : event.key;
  if (context.blockArrows && ['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(key)) return null;
  if (context.blockVerticalArrows && ['ArrowUp', 'ArrowDown'].includes(key)) return null;
  return { ArrowLeft: 'older', ArrowRight: 'newer', ArrowUp: 'increase', ArrowDown: 'decrease', p: 'playback', a: 'anchors', r: 'regenerate', i: 'info', f: 'immersive' }[key] || null;
}

export function feedbackValue(current, target, toggle = true) {
  if (target !== 1 && target !== -1) throw new TypeError('Feedback must be 1 or -1');
  return toggle && current === target ? null : target;
}

/** Move one level through disliked (-1), unrated (null), liked (1). */
export function steppedFeedbackValue(current, direction) {
  const next = Math.max(-1, Math.min(1, (current ?? 0) + direction));
  return next === 0 ? null : next;
}

export function mergeArtifacts(existing, incoming, append = false) {
  const seen = new Set();
  return (append ? [...existing, ...incoming] : [...incoming, ...existing]).filter((item) => {
    if (seen.has(item.id)) return false;
    seen.add(item.id);
    return true;
  });
}

export function requestKey(payload) {
  return JSON.stringify([payload.backend_id, payload.positive, payload.negative, payload.seed, payload.count ?? 1, payload.repetitions ?? 1, payload.width ?? null, payload.height ?? null, payload.candidate ?? null, payload.preparation_id ?? null]);
}

export function requestIdentity(payload, pending, createId) {
  const key = requestKey(payload);
  return pending.get(key) || { key, payload: { ...payload, request_id: createId() } };
}

export function configuredWorkflowMode(config = {}) {
  if (config.workflow_mode === 'default' || config.workflow_mode === 'custom') return config.workflow_mode;
  return config.workflow && typeof config.workflow === 'object' && Object.keys(config.workflow).length ? 'custom' : 'default';
}

export function effectiveWorkflowMode(selected, source = '') {
  return selected === 'custom' && source.trim() ? 'custom' : 'default';
}
