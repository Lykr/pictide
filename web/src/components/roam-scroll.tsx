import { useLayoutEffect, useMemo, useRef, useState } from 'react';
import { Heart, LoaderCircle } from 'lucide-react';
import { t } from '../i18n/index.mjs';
import { useApplication, useUiFact } from '../shared/application-context';
import { createRoamScroll } from '../controllers/roam-scroll.mjs';
import { ScrollPrivacyImage } from './scroll-privacy';
import { createScrollAnimation } from './scroll-animation.mjs';
import './roam-scroll.css';

type Picture = { id: string; width?: number; height?: number; feedback?: number | null };
type Loaded = { width: number; height: number };

/** React owns the pictures; refs only measure and animate the strip between model updates. */
export function RoamScroll({ artifacts, currentId, active, speed, busy, blurred }: {
  artifacts: Picture[]; currentId: string; active: boolean; speed: string; busy: boolean; blurred: boolean;
}) {
  const app = useApplication();
  const playback = useUiFact('playback', { playing: false });
  const [size, setSize] = useState({ width: 0, height: 0 });
  const [loadVersion, setLoadVersion] = useState(0);
  const viewport = useRef<HTMLDivElement>(null), track = useRef<HTMLDivElement>(null);
  const motion = useMemo(() => createRoamScroll(), []);
  const loaded = useRef(new Map<string, Loaded>());
  const failed = useRef(new Set<string>());
  const geometry = useRef(new Map<string, Loaded>());
  const anchor = useRef<{ id: string; left: number } | null>(null);
  const markers = useRef<{ marker: HTMLElement; left: number; width: number }[]>([]);
  const reported = useRef('');
  const requested = useRef('');
  const measured = useRef(false);
  const clock = useRef(0);
  const animation = useRef<ReturnType<typeof createScrollAnimation> | null>(null);
  const trackHeight = Math.max(1, size.height - 24);
  const maxPictureWidth = Math.max(1, size.width - 24);
  const { pictures, origin, nextAnchor } = useMemo(() => {
    const chronological = [...artifacts].reverse();
    const index = Math.max(0, chronological.findIndex(item => item.id === currentId));
    const fitted = (item: Picture) => {
      const pixels = geometry.current.get(item.id) ?? item;
      const aspect = (pixels.width || 3) / (pixels.height || 4);
      const displayWidth = Math.min(maxPictureWidth, trackHeight * aspect);
      const displayHeight = displayWidth / aspect;
      return { displayWidth, displayHeight, displayTop: (trackHeight - displayHeight) / 2 };
    };
    // Cover the viewport plus preload space on each side, with a bounded DOM window.
    let first = index, last = index, left = 0, right = 0;
    while (first > 0 && index - first < 15 && (index - first < 3 || left < size.width)) left += fitted(chronological[--first]).displayWidth + 12;
    while (last < chronological.length - 1 && last - index < 15 && (last - index < 3 || right < size.width)) right += fitted(chronological[++last]).displayWidth + 12;
    const before = (end: number) => chronological.slice(0, end).reduce((sum, item) => sum + fitted(item).displayWidth + 12, 0);
    const previous = chronological.findIndex(item => item.id === anchor.current?.id);
    const base = previous >= 0 ? anchor.current!.left - before(previous) : 0;
    const origin = base + before(first);
    let position = origin;
    return {
      pictures: chronological.slice(first, last + 1).map(item => {
        const result = { ...item, ...fitted(item), displayLeft: position };
        position += result.displayWidth + 12;
        return result;
      }),
      origin,
      nextAnchor: { id: currentId, left: base + before(index) },
    };
  }, [artifacts, currentId, trackHeight, maxPictureWidth, size.width, loadVersion]);
  const latest = useRef({ active, busy, speed, playback, artifacts });
  latest.current = { active, busy, speed, playback, artifacts };

  function paint(snapshot = motion.snapshot()) {
    if (!measured.current) return;
    const strip = track.current;
    if (strip) {
      animation.current ??= createScrollAnimation(strip);
      animation.current.paint(snapshot, clock.current || performance.now(), latest.current.busy || document.hidden);
    }
    if (viewport.current) {
      const focus = snapshot.focus ?? '';
      const moving = String(snapshot.moving);
      const offset = String(snapshot.offset);
      if (viewport.current.dataset.focus !== focus) viewport.current.dataset.focus = focus;
      if (viewport.current.dataset.moving !== moving) viewport.current.dataset.moving = moving;
      if (viewport.current.dataset.offset !== offset) viewport.current.dataset.offset = offset;
      for (const { marker, left: displayLeft, width: displayWidth } of markers.current) {
        const tileLeft = displayLeft + snapshot.offset;
        const maxLeft = Math.max(12, displayWidth - 40);
        const left = tileLeft + displayWidth <= 0 ? 12 : Math.round(Math.max(12, Math.min(maxLeft, 12 - tileLeft)));
        const next = `${left}px`;
        if (marker.style.left !== next) marker.style.left = next;
      }
    }
    const pixels = loaded.current.get(snapshot.focus ?? '');
    const signature = `${snapshot.focus}:${pixels?.width}:${pixels?.height}`;
    if (latest.current.active && signature !== reported.current) {
      reported.current = signature;
      app.scrollFrame({ ...snapshot, ready: !!pixels, ...pixels });
    }
  }
  function advance(time: number) {
    const now = Math.max(time, clock.current);
    const elapsed = clock.current ? (now - clock.current) / 1000 : 0;
    clock.current = now;
    const current = latest.current;
    return measured.current && !document.hidden && !current.busy
      ? motion.tick(elapsed, current.playback.playing, current.speed) : motion.snapshot();
  }
  function more(direction: string) {
    const current = latest.current.artifacts;
    const signature = `${direction}:${motion.snapshot().focus}:${current[0]?.id}:${current.at(-1)?.id}`;
    if (requested.current === signature) return;
    requested.current = signature;
    void app.scrollMore(direction).then((available: boolean) => {
      if (!available && motion.snapshot().pending) paint(motion.freeze());
    });
  }
  useLayoutEffect(() => {
    const node = viewport.current!;
    const measure = (width: number, height: number) => {
      if (width && height) setSize(current => current.width === width && current.height === height ? current : { width, height });
    };
    const rect = node.getBoundingClientRect();
    measure(rect.width, rect.height);
    const observer = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect;
      measure(width, height);
    });
    observer.observe(node);
    return () => observer.disconnect();
  }, []);
  useLayoutEffect(() => {
    measured.current = active && size.width > 0 && size.height > 0;
    if (!measured.current) return;
    anchor.current = nextAnchor;
    const ids = new Set(pictures.map(item => item.id));
    const retained = new Set(artifacts.map(item => item.id));
    for (const id of geometry.current.keys()) if (!retained.has(id)) geometry.current.delete(id);
    for (const id of loaded.current.keys()) if (!ids.has(id)) loaded.current.delete(id);
    for (const id of failed.current) if (!ids.has(id)) failed.current.delete(id);
    const byId = new Map(pictures.map(item => [item.id, item]));
    markers.current = viewport.current
      ? Array.from(viewport.current.querySelectorAll<HTMLElement>('[data-liked-marker]'), marker => {
          const item = byId.get(marker.parentElement?.dataset.artifactId ?? '');
          return item ? { marker, left: item.displayLeft, width: item.displayWidth } : null;
        }).filter((entry): entry is { marker: HTMLElement; left: number; width: number } => entry !== null)
      : [];
    paint(motion.layout(pictures.map(item => ({ id: item.id, width: item.displayWidth, ready: loaded.current.has(item.id) })), size.width, currentId, 12, origin));
  }, [pictures, origin, size.width, size.height, active]);
  useLayoutEffect(() => app.bindScroll({
    navigate(direction: string) {
      advance(performance.now());
      requested.current = '';
      const found = motion.navigate(direction);
      paint();
      if (!found) more(direction);
    },
    freeze() { advance(performance.now()); paint(motion.freeze()); },
  }), [app, motion]);
  useLayoutEffect(() => {
    if (!active) {
      animation.current?.dispose(); animation.current = null;
      motion.freeze(); reported.current = ''; clock.current = 0; return;
    }
    let frame = 0;
    const animate = (time: number) => {
      if (measured.current) {
        const snapshot = advance(time);
        paint(snapshot);
        if ('waiting' in snapshot && snapshot.waiting && snapshot.focus === latest.current.artifacts[0]?.id) more('newer');
      }
      frame = requestAnimationFrame(animate);
    };
    frame = requestAnimationFrame(animate);
    return () => { cancelAnimationFrame(frame); animation.current?.dispose(); animation.current = null; clock.current = 0; };
  }, [active, app, motion]);

  return <div ref={viewport} className="roam-scroll" data-testid="roam-scroll" aria-label={t('画轴')}>
    <div ref={track} className="roam-scroll-track">
      {pictures.map(item => <button key={item.id} type="button" className="roam-scroll-picture" data-artifact-id={item.id} data-touch-navigation
        data-selected={item.id === currentId && !playback.playing} data-liked={item.feedback === 1}
        style={{ left: item.displayLeft, top: item.displayTop, width: item.displayWidth, height: item.displayHeight }} aria-label={t('查看这张图片')} aria-current={item.id === currentId ? 'true' : undefined}
        onClick={() => { advance(performance.now()); app.pauseScroll(); motion.select(item.id); paint(); }}>
        <ScrollPrivacyImage src={`/api/artifacts/${encodeURIComponent(item.id)}/image`} height={item.displayHeight} blurred={blurred}
          onLoad={image => {
            failed.current.delete(item.id);
            loaded.current.set(item.id, { width: image.naturalWidth, height: image.naturalHeight });
            geometry.current.set(item.id, { width: image.naturalWidth, height: image.naturalHeight });
            setLoadVersion(version => version + 1);
          }} onError={() => { failed.current.add(item.id); setLoadVersion(version => version + 1); app.scrollImageFailed(item.id); }} />
        {!loaded.current.has(item.id) && !failed.current.has(item.id) && <span className="roam-scroll-loading" aria-label={t('正在读取图片…')}><LoaderCircle aria-hidden="true" /></span>}
        {item.feedback === 1 && <span className="roam-scroll-liked" data-liked-marker aria-label={t('已喜欢')}><Heart aria-hidden="true" /></span>}
      </button>)}
    </div>
  </div>;
}
