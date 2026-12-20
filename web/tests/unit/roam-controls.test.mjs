import test from 'node:test';
import assert from 'node:assert/strict';
import { prefetchCount, maxHistoryImages, relaxMinAnchors, relaxPoolTarget, maxTagsLimit, createRefillCoordinator, isTemporaryRefillError, mergeRoamDraft, likedTagsWait, roamGenerationChanged } from '../../src/controllers/roam-controls.mjs';

test('prefetch counts accept disabled or bounded integer targets', () => {
  for (const value of [0, '0', 3, '20']) assert.equal(prefetchCount(value), Number(value));
  for (const value of ['', ' ', -1, 21, 1.5, 'no', Infinity, null, true, []]) assert.throws(() => prefetchCount(value));
});
test('roam history limit accepts disabled, minimum and maximum retention counts', () => {
  for (const value of [0, '0', 1, '1', 100, 100000, '100000']) assert.equal(maxHistoryImages(value), Number(value));
});
test('roam history limit rejects values outside its bounds and invalid numeric inputs', () => {
  for (const value of [-1, '-1', 100001, '100001', 1.5, '1.5', '', ' ', 'no', NaN, Infinity, null, undefined, true, false, [], {}]) {
    assert.throws(() => maxHistoryImages(value), /历史图片数量上限/);
  }
});
test('overlapping refill events coalesce and follow the latest anchor', async () => {
  let cursor = 'a', release;
  const calls = [], results = [];
  const refill = createRefillCoordinator({ active: () => true, anchor: () => cursor,
    request: anchor => { calls.push(anchor); return calls.length === 1 ? new Promise(resolve => { release = resolve; }) : Promise.resolve('latest'); },
    result: value => results.push(value), error: error => { throw error; } });
  const first = refill(); cursor = 'b'; await refill(); await refill();
  release('stale'); await first;
  assert.deepEqual(calls, ['a', 'b']); assert.deepEqual(results, ['latest']);
});
test('leaving roam stops queued refill events and ignores the in-flight response', async () => {
  let active = true, release, calls = 0;
  const results = [];
  const refill = createRefillCoordinator({ active: () => active, anchor: () => 'a',
    request: () => { calls++; return new Promise(resolve => { release = resolve; }); },
    result: value => results.push(value), error: () => assert.fail() });
  const first = refill(); await refill(); active = false; release('done'); await first; await refill();
  assert.equal(calls, 1); assert.deepEqual(results, []);
});
test('settings changes invalidate old results, and failures do not self-retry', async () => {
  let revision = 0, release;
  const results = [], errors = [];
  const refill = createRefillCoordinator({ active: () => true, anchor: () => 'a', version: () => revision,
    request: () => new Promise(resolve => { release = resolve; }), result: value => results.push(value), error: error => errors.push(error) });
  const pending = refill(); revision++; release('old settings'); await pending;
  assert.deepEqual(results, []);
  let calls = 0;
  const failure = new Error('offline');
  const failing = createRefillCoordinator({ active: () => true, anchor: () => 'a', request: async () => { calls++; throw failure; }, result: () => assert.fail(), error: error => errors.push(error) });
  await failing(); assert.equal(calls, 1); assert.deepEqual(errors, [failure]);
});

test('temporary refill failure resumes on a later event without self-retry', async () => {
  let blocked = false, calls = 0;
  const results = [];
  const refill = createRefillCoordinator({ active: () => !blocked, anchor: () => 'a',
    request: async () => { if (++calls === 1) throw Object.assign(new Error('restarting'), { status: 503 }); return { ready: 2 }; },
    result: response => results.push(response), error: failure => { blocked = !isTemporaryRefillError(failure); } });
  await refill();
  assert.equal(calls, 1); assert.equal(blocked, false);
  await refill(); // A subsequent healthy page refresh / SSE event.
  assert.equal(calls, 2); assert.deepEqual(results, [{ ready: 2 }]);
  assert.equal(isTemporaryRefillError(new TypeError('Failed to fetch')), true);
  assert.equal(isTemporaryRefillError({ status: 429 }), true);
  assert.equal(isTemporaryRefillError({ status: 400 }), false);
});

test('explicit server pause continues to block automatic refill', async () => {
  let blocked = false, calls = 0;
  const refill = createRefillCoordinator({ active: () => !blocked, anchor: () => 'a',
    request: async () => { calls++; return { paused: true }; },
    result: response => { blocked = response.paused; }, error: () => assert.fail() });
  await refill(); await refill();
  assert.equal(calls, 1); assert.equal(blocked, true);
});


test('menu saves and SSE retain unrelated drafts while synchronizing unchanged fields', () => {
  const previous = { prefetch_count: 2, playback_interval_seconds: 5, liked_tags_only: false, backend_id: 'a' };
  const saved = { prefetch_count: 2, playback_interval_seconds: 9, liked_tags_only: true, backend_id: 'a' };
  const draft = { prefetch_count: '7', playback_interval_seconds: '5', liked_tags_only: false, backend_id: 'draft' };
  assert.deepEqual(mergeRoamDraft(previous, saved, draft, ['liked_tags_only']), {
    prefetch_count: '7', playback_interval_seconds: 9, liked_tags_only: true, backend_id: 'draft',
  });
  assert.equal(mergeRoamDraft(previous, saved, { playback_interval_seconds: '11' }).playback_interval_seconds, '11');
  assert.equal(mergeRoamDraft(previous, saved, { playback_interval_seconds: '11' }, ['playback_interval_seconds']).playback_interval_seconds, 9);
});

test('empty liked pool only stops an actual next-image wait with no ready pictures', () => {
  assert.equal(likedTagsWait({ waiting_for_liked_tags: true, ready: 0 }, true), true);
  assert.equal(likedTagsWait({ waiting_for_liked_tags: true, ready: 0 }, false), false);
  assert.equal(likedTagsWait({ waiting_for_liked_tags: true, ready: 2 }, true), false);
  assert.equal(likedTagsWait({ ready: 0 }, true), false);
});


test('only prompt-affecting options invalidate the prefetched window', () => {
  const previous = { liked_tags_only: false, prompt_mode: 'random', backend_id: 'a', preset_id: 'one', playback_interval_seconds: 5, prefetch_count: 2 };
  for (const patch of [{ prompt_mode: 'along' }, { liked_tags_only: true }, { backend_id: 'b' }, { preset_id: 'two' }]) {
    assert.equal(roamGenerationChanged(previous, { ...previous, ...patch }), true);
  }
  assert.equal(roamGenerationChanged(previous, { ...previous, playback_interval_seconds: 10, prefetch_count: 4 }), false);
});

test('saved mode synchronizes without overwriting an unrelated scope draft', () => {
  const previous = { prompt_mode: 'random', liked_tags_only: false, prefetch_count: 0 };
  const saved = { prompt_mode: 'along', liked_tags_only: false, prefetch_count: 0 };
  const draft = { prompt_mode: 'random', liked_tags_only: true, prefetch_count: '3' };
  assert.deepEqual(mergeRoamDraft(previous, saved, draft, ['prompt_mode']), { prompt_mode: 'along', liked_tags_only: true, prefetch_count: '3' });
});

test('relaxation controls validate bounds and invalidate prefetched results', () => {
  for (const value of [2, '2', 4, '50']) assert.equal(relaxMinAnchors(value), Number(value));
  for (const value of ['', ' ', 1, 51, 2.5, 'no', Infinity, null, true, []]) assert.throws(() => relaxMinAnchors(value), /relaxation anchor threshold/i);
  for (const value of [10, '10', 60, '500']) assert.equal(relaxPoolTarget(value), Number(value));
  for (const value of ['', ' ', 9, 501, 10.5, 'no', Infinity, null, false, []]) assert.throws(() => relaxPoolTarget(value), /target candidate pool/i);
  for (const value of [0, '0', 45, '1000']) assert.equal(maxTagsLimit(value), Number(value));
  for (const value of ['', ' ', -1, 1001, 45.5, 'no', Infinity, null, true, []]) assert.throws(() => maxTagsLimit(value), /max tags limit/i);
  const previous = { liked_tags_only: false, prompt_mode: 'random', backend_id: 'a', preset_id: 'one', use_canvas_pool: true, relax_enabled: true, relax_min_anchors: 4, relax_pool_target: 60, max_tags_limit: 45 };
  for (const patch of [{ relax_enabled: false }, { relax_min_anchors: 6 }, { relax_pool_target: 100 }, { max_tags_limit: 30 }]) {
    assert.equal(roamGenerationChanged(previous, { ...previous, ...patch }), true);
  }
  assert.equal(roamGenerationChanged(previous, { ...previous, relax_enabled: true, relax_min_anchors: 4, relax_pool_target: 60, max_tags_limit: 45 }), false);
});
