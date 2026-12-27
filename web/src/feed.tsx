import { ImageToolbar } from "./components/image-toolbar";
import { t, tr, snapshot as languageSnapshot, subscribe as subscribeLanguage } from './i18n/index.mjs';
import { Suspense, lazy, memo, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore, type ComponentType } from "react";
import { getUiState, publishUiState } from "./shared/ui-state.mjs";
import { createPwaRoamChrome } from "./controllers/pwa-roam-chrome.mjs";
import { uiTarget } from "./shared/ui-targets";
import { Tabs, TabsList, TabsTrigger } from './components/ui/tabs';
import { useApplication, useModel } from './shared/application-context';
import { emitSignal, onSignal, offSignal } from './shared/signals.mjs';
import { ImageInfo } from "./components/image-info";
import { RoamImmersiveLoading } from "./components/immersive-loading";
import { RoamAnchors } from "./components/roam-anchors";
import { RoamPlaybackButton, RoamOptions } from "./components/roam-playback";
import { RoamScroll } from './components/roam-scroll';
import { ArrowLeft, ArrowRight, Eye, EyeOff, Heart, Image, Keyboard, ListFilter, LoaderCircle, Lock, Maximize, Minimize, RefreshCw, Settings, Compass, Sparkles, CircleSlash, ThumbsDown } from "lucide-react";
import { getAccessLockState, lockAccess, subscribeAccessLock } from "./controllers/access-lock.mjs";
import { IconButton } from "./components/actions";
import { Card } from "./components/ui/card";
import { Button } from "./components/ui/button";
import { Toggle } from "./components/ui/toggle";
import "./styles/theme.css";
import "./styles/feed.css";

const GenerationForm = lazy(() => import('./features/generation-form').then(m => ({ default: m.GenerationForm })));
const GeneratedResults = lazy(() => import('./components/generated-results').then(m => ({ default: m.GeneratedResults })));
const EditorWorkspace = lazy(() => import('./editor').then(m => ({ default: m.EditorWorkspace })));
const SettingsSections = lazy(() => import('./components/settings-sections').then(m => ({ default: m.SettingsSections })));
const ShortcutsDialog = lazy(() => import('./components/shortcuts-dialog').then(m => ({ default: m.ShortcutsDialog })));

const MemoView = memo(function MemoView<P extends object>({ Component, lang: _lang, ...props }: { Component: ComponentType<P>; lang: string } & P) {
  return <Component {...(props as P)} />;
}) as <P extends object>(props: { Component: ComponentType<P>; lang: string } & P) => React.ReactElement;

// Views stay mounted so navigation preserves local drafts and disclosure state.
export function FeedShell({ themeError = "" }: { themeError?: string }) {
  const lang = useSyncExternalStore(subscribeLanguage, languageSnapshot);
  const accessLock = useSyncExternalStore(subscribeAccessLock, getAccessLockState);
  const targets = useMemo(() => Object.fromEntries([
    "app.navigation", "nav.liked", "roam.pending", "roam.privacy", "roam.privacy.immersive", "roam.start", "roam.image", "roam.like", "roam.next",
  ].map(name => [name, uiTarget(name === "roam.privacy.immersive" ? "roam.privacy" : name)])), []);
  const app = useApplication();
  const state = useModel(app.model);
  const privacyBlur = state.privacy.feed;
  const setPrivacyBlur = (value: boolean) => app.setPrivacy("feed", value);
  useEffect(() => publishUiState({ roamPrivacy: privacyBlur }), [privacyBlur]);
  const pageRef = useRef<HTMLDivElement>(null);
  const headingRef = useRef<HTMLDivElement>(null);
  const pwaChrome = useRef<ReturnType<typeof createPwaRoamChrome> | null>(null);
  const refs = useRef<Record<string, any>>({});
  const [likedPrivacyHost, setLikedPrivacyHost] = useState<HTMLSpanElement | null>(null);
  const [composeTab, setComposeTab] = useState<"create" | "results">("create");
  const [shortcutsOpen, setShortcutsOpen] = useState(false);
  const visitedViews = useRef(new Set<string>());
  visitedViews.current.add(state.view);
  useEffect(() => {
    const toggle = () => setShortcutsOpen(open => !open);
    onSignal("toggle-shortcuts", toggle);
    return () => offSignal("toggle-shortcuts", toggle);
  }, []);
  const settingsNavigation = useRef<HTMLDivElement>(null);
  const settingsNavigationLabel = t('设置分类');
  const ref = useMemo(() => Object.fromEntries(['image', 'card', 'stage', 'toolbar', 'immersiveEntry', 'immersiveExit', 'options', 'privacy', 'immersivePrivacy', 'liked', 'likedPrivacy', 'feedback', 'nav'].map(key => [key, (node: HTMLElement | null) => {
    refs.current[key] = node;
    if (key === 'likedPrivacy') setLikedPrivacyHost(node as HTMLSpanElement | null);
  }])), []);
  const navRef = useCallback((node: HTMLElement | null) => { ref.nav(node); targets["app.navigation"](node); }, [ref, targets]);
  const privacyRef = useCallback((node: HTMLButtonElement | null) => { ref.privacy(node); targets["roam.privacy"](node); }, [ref, targets]);
  const immersivePrivacyRef = useCallback((node: HTMLButtonElement | null) => { ref.immersivePrivacy(node); targets["roam.privacy.immersive"](node); }, [ref, targets]);
  const stageRef = useCallback((node: HTMLDivElement | null) => { ref.stage(node); targets["roam.image"](node); }, [ref, targets]);
  const artifact = state.gallery.artifact, waiting = state.gallery.waiting;
  const pwaState = useRef({ view: state.view, hasImage: !!artifact, artifactId: artifact?.id ?? null, immersive: !!state.immersive, playbackStyle: state.roamDisplay.playback_style });
  pwaState.current = { view: state.view, hasImage: !!artifact, artifactId: artifact?.id ?? null, immersive: !!state.immersive, playbackStyle: state.roamDisplay.playback_style };
  useLayoutEffect(() => app.mount(refs.current), [app]);
  useLayoutEffect(() => {
    const root = pageRef.current;
    if (!root) return;
    const controller = createPwaRoamChrome({
      root,
      stage: refs.current.stage,
      chromeNodes: () => [headingRef.current, refs.current.toolbar, refs.current.nav],
      active: () => (window.matchMedia('(display-mode: standalone)').matches || getComputedStyle(root).getPropertyValue('--pwa-roam-glass').trim() === '1')
        && pwaState.current.view === 'feed' && pwaState.current.hasImage && !pwaState.current.immersive,
      held: () => !!refs.current.card?.matches?.('.roam-image-card[data-state=open]')
        || !!document.querySelector('[data-slot="popover-content"][data-state="open"],[data-slot="select-content"][data-state="open"],[role="dialog"][data-state="open"],[role="alertdialog"],.guide-layer'),
      isScrollPlaying: () => pwaState.current.playbackStyle === 'scroll' && !!(getUiState() as { playback?: { playing?: boolean } }).playback?.playing,
      isScrollFocused: (target: Element) => {
        const picture = target.closest?.<HTMLElement>('[data-artifact-id]');
        return !picture || picture.dataset.artifactId === pwaState.current.artifactId;
      },
    });
    pwaChrome.current = controller;
    return () => { controller.dispose(); pwaChrome.current = null; };
  }, []);
  useEffect(() => {
    pwaChrome.current?.sync();
  }, [state.view, artifact?.id, state.immersive]);
  useEffect(() => {
    const root = pageRef.current;
    const viewport = window.visualViewport;
    if (!root || !viewport) return;
    const syncKeyboard = () => {
      const standalone = window.matchMedia('(display-mode: standalone)').matches
        || getComputedStyle(root).getPropertyValue('--pwa-roam-glass').trim() === '1';
      const inset = standalone ? Math.max(0, Math.round(window.innerHeight - viewport.height - viewport.offsetTop)) : 0;
      const open = inset >= 120;
      root.classList.toggle('pwa-keyboard-open', open);
      if (open) root.style.setProperty('--pwa-keyboard-inset', `${inset}px`);
      else root.style.removeProperty('--pwa-keyboard-inset');
    };
    syncKeyboard();
    viewport.addEventListener('resize', syncKeyboard);
    viewport.addEventListener('scroll', syncKeyboard);
    return () => {
      viewport.removeEventListener('resize', syncKeyboard);
      viewport.removeEventListener('scroll', syncKeyboard);
      root.classList.remove('pwa-keyboard-open');
      root.style.removeProperty('--pwa-keyboard-inset');
    };
  }, []);
  useEffect(() => {
    const root = pageRef.current;
    if (!root) return;
    root.classList.remove('pwa-scroll-nav-hidden');
    if (state.view === 'feed') return;
    let lastTop = 0;
    let anchor = 0;
    let hidden = false;
    let target: HTMLElement | null = null;
    const setHidden = (next: boolean) => {
      if (hidden === next) return;
      hidden = next;
      root.classList.toggle('pwa-scroll-nav-hidden', next);
    };
    const onScroll = (event: Event) => {
      if (!(window.matchMedia('(display-mode: standalone)').matches || getComputedStyle(root).getPropertyValue('--pwa-roam-glass').trim() === '1')) {
        setHidden(false);
        return;
      }
      const node = event.target;
      if (!(node instanceof HTMLElement) || !node.matches('#compose,#liked-view,#settings-view,#prompts-view main')) return;
      const top = node.scrollTop;
      const remaining = node.scrollHeight - node.clientHeight - top;
      if (node !== target) { target = node; lastTop = top; anchor = top; }
      if (top <= 24 || remaining <= 24) { setHidden(false); anchor = top; lastTop = top; return; }
      if ((top > lastTop && anchor > top) || (top < lastTop && anchor < top)) anchor = lastTop;
      if (!hidden && top > 60 && top - anchor >= 36) setHidden(true);
      else if (hidden && anchor - top >= 14) setHidden(false);
      lastTop = top;
    };
    root.addEventListener('scroll', onScroll, true);
    return () => {
      root.removeEventListener('scroll', onScroll, true);
      root.classList.remove('pwa-scroll-nav-hidden');
    };
  }, [state.view]);
  useLayoutEffect(() => {
    const list = settingsNavigation.current;
    if (state.view !== 'settings' || !list) return;
    let active = true;
    const reveal = () => {
      if (!active) return;
      const selected = list.querySelector<HTMLElement>('[data-state=active]');
      if (!selected) return;
      const frame = list.getBoundingClientRect(), tab = selected.getBoundingClientRect();
      // Scroll only this row; changing sections must not move the page or steal focus.
      if (tab.left < frame.left + 4) list.scrollLeft -= frame.left + 4 - tab.left;
      else if (tab.right > frame.right - 4) list.scrollLeft += tab.right - frame.right + 4;
    };
    reveal();
    const frame = requestAnimationFrame(reveal);
    void document.fonts?.ready.then(reveal);
    const observer = new ResizeObserver(reveal);
    observer.observe(list);
    for (const tab of list.querySelectorAll<HTMLElement>('[role=tab]')) observer.observe(tab);
    return () => { active = false; cancelAnimationFrame(frame); observer.disconnect(); };
  }, [state.view, state.settingsSection, settingsNavigationLabel]);
  useEffect(() => {
    if (!state.feedbackNotice || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const animation = refs.current.feedback?.animate([
      { opacity: 0, transform: 'translateY(12px) scale(.86)', offset: 0 },
      { opacity: 1, transform: 'translateY(0) scale(1.06)', offset: .18 },
      { opacity: 1, transform: 'translateY(0) scale(1)', offset: .3 },
      { opacity: 1, transform: 'translateY(0) scale(1)', offset: .7 },
      { opacity: 0, transform: 'translateY(-8px) scale(.98)', offset: 1 },
    ], { duration: 900, easing: 'ease-out', fill: 'both' });
    return () => animation?.cancel();
  }, [state.feedbackNotice]);
  const titles: Record<string, string> = { feed: '漫游', generate: '生成', liked: '喜欢', prompts: '提示词', settings: '设置' };
  const availabilityLabel = state.availability === 'pending' ? t('检查中') : state.availability === 'available' ? t('可用') : state.backends.length ? t('不可用') : t('未配置');
  const privacyLabel = privacyBlur ? t("关闭毛玻璃 · 空格") : t("开启毛玻璃 · 空格");
  const privacyTooltip = privacyBlur ? t("关闭毛玻璃 · 空格。刷新页面后默认开启。") : t("开启毛玻璃 · 空格。刷新页面后默认开启。");
  return <div ref={pageRef} className={`feed-page${privacyBlur ? " privacy-blurred" : ""}`}>
{"\n  "}<header className="topbar">
<a className="brand" href="/" aria-label={t("Pictide 图片漫游")}>
<span className="brand-mark" aria-hidden="true"><img src={`${import.meta.env.BASE_URL}icons/pictide.svg?v=wave-v1`} alt="" /></span>
<div>
<strong>Pictide</strong>

</div>
</a>
<div className="top-actions">
{accessLock.enabled && <IconButton icon={Lock} size="icon-xs" label={t("锁定页面")} onClick={() => void lockAccess()} />}
<span id="backend-status" className={`status${state.availability === "available" ? " connected" : ""}`} data-availability={state.availability} role="status">{availabilityLabel}</span>
</div>
</header>
{"\n  "}<div id="app-workspace" className={`workspace compose-hidden${state.view === "prompts" ? " editor-active" : ""}${state.view === "feed" ? " roam-active" : ""}${state.view === "feed" && artifact ? " roam-has-image" : ""}`}>
{"\n    "}<nav ref={navRef} className="sidebar" aria-label={t("视图")}>
<a className="sidebar-brand" href="/" aria-label={t("Pictide 图片漫游")}>
<span className="brand-mark" aria-hidden="true"><img src={`${import.meta.env.BASE_URL}icons/pictide.svg?v=wave-v1`} alt="" /></span>
<strong>Pictide</strong>
</a>
<Button className={`nav${state.view === "feed" ? " active" : ""}`} data-view="feed" aria-current={state.view === "feed" ? "page" : undefined} onClick={() => app.setView("feed")} variant="ghost" type="button"><Compass aria-hidden="true" />{t("漫游")}</Button>
<Button className={`nav${state.view === "generate" ? " active" : ""}`} data-view="generate" aria-current={state.view === "generate" ? "page" : undefined} onClick={() => app.setView("generate")} variant="ghost" type="button"><Sparkles aria-hidden="true" />{t("生成")}</Button>
<Button className={`nav${state.view === "liked" ? " active" : ""}`} data-view="liked" aria-current={state.view === "liked" ? "page" : undefined} onClick={() => app.setView("liked")} ref={targets["nav.liked"]} variant="ghost" type="button"><Heart aria-hidden="true" />{t("喜欢")}</Button>
<Button className={`nav${state.view === "prompts" ? " active" : ""}`} data-view="prompts" aria-current={state.view === "prompts" ? "page" : undefined} onClick={() => app.setView("prompts")} variant="ghost" type="button"><ListFilter aria-hidden="true" />{t("提示词")}</Button>
<div className="sidebar-foot">
<div className="sidebar-status-row">
<span className={`status${state.availability === "available" ? " connected" : ""}`} data-availability={state.availability} role="status">{availabilityLabel}</span>
<div className="flex items-center gap-0.5">
{accessLock.enabled && <IconButton icon={Lock} className="sidebar-shortcuts-trigger" size="icon-xs" label={t("锁定页面")} onClick={() => void lockAccess()} />}
<IconButton icon={Keyboard} className="sidebar-shortcuts-trigger" size="icon-xs" label={t("快捷键 · ?")} onClick={() => setShortcutsOpen(true)} />
</div>
</div>
<Button className={`nav${state.view === "settings" ? " active" : ""}`} data-view="settings" aria-current={state.view === "settings" ? "page" : undefined} onClick={() => app.setView("settings")} variant="ghost" type="button"><Settings aria-hidden="true" />{t("设置")}</Button>
</div>
</nav>
{"\n    "}<main id="feed-main" className="main workspace-content" hidden={state.view === "prompts"}>
{"\n      "}<div ref={headingRef} className="section-heading">
<div className="view-heading">
<h1 id="view-title">{t(titles[state.view])}</h1>
<span id="roam-loading" ref={targets["roam.pending"]} className="roam-loading" role="status" hidden={state.view !== "feed" || !waiting}><LoaderCircle aria-hidden="true" /><span id="roam-loading-label" className="sr-only">{t(state.preparingPrompt ? "正在准备提示词…" : "正在生成漫游图片")}</span></span>
</div>
<div className="roam-heading-actions">
<span id="liked-privacy-controls" hidden={state.view !== "liked"} ref={ref.likedPrivacy} />
<span id="roam-options-controls" className="inline-flex items-center gap-1" hidden={state.view !== "feed"}><RoamPlaybackButton /><Toggle id="roam-privacy" ref={privacyRef} size="sm" className="size-8 p-0" pressed={privacyBlur} onPressedChange={setPrivacyBlur} aria-label={privacyLabel} aria-keyshortcuts="Space" aria-controls="image-card" data-tooltip={privacyTooltip}>
{privacyBlur ? <EyeOff aria-hidden="true" /> : <Eye aria-hidden="true" />}
</Toggle><IconButton id="roam-immersive" icon={Maximize} label={t("进入沉浸模式")} aria-controls="image-card" onClick={() => emitSignal("roam-options-close")} ref={ref.immersiveEntry} disabled={!artifact} aria-pressed={!!state.immersive} /><RoamOptions buttonRef={ref.options} /></span>
</div>
</div>
{"\n      "}<section id="gallery-view" className="gallery-view" hidden={state.view !== "feed"}>
{"\n        "}<div id="empty-state" className="empty" hidden={!!artifact}>
<div className="empty-mark"><Image aria-hidden="true" /></div>
<h2 id="empty-title" hidden={state.gallery.loading}>{t("从第一张图片开始")}</h2>
<p id="empty-description">{state.gallery.loading ? t("正在读取图片…") : waiting ? t("正在准备漫游图片…") : state.backends.length ? t("开始漫游，发现下一张图片。") : t("连接生图 API，开始生成。")}</p>
<Button id="empty-settings" className="primary" variant="default" type="button" hidden={state.gallery.loading || !!state.backends.length} onClick={app.openSettings}>{t("配置生图 API")}</Button>
<Button id="empty-generate" ref={targets["roam.start"]} variant="default" type="button" hidden={state.gallery.loading || !state.backends.length || waiting} onClick={app.requestNextRoamImage}>{t("开始漫游")}</Button>
</div>
{"\n        "}<RoamAnchors>{(anchorTrigger, anchorPanel) => <Card id="image-card" className={`image-card roam-image-card gap-0 py-0${state.immersive ? " immersive" : ""}`}  tabIndex={-1} aria-label={t("图片浏览")} ref={ref.card} hidden={!artifact} aria-busy={!!waiting}>
{artifact && !privacyBlur && <div className="pwa-ambient-backdrop" aria-hidden="true" style={{ backgroundImage: `url("/api/artifacts/${encodeURIComponent(artifact.id)}/image")` }} />}
<RoamImmersiveLoading />
<div className="immersive-actions" role="toolbar" aria-label={t("沉浸模式设置")}>
<RoamPlaybackButton immersive />
<Toggle id="roam-immersive-privacy" ref={immersivePrivacyRef} size="sm" className="size-8 p-0" pressed={privacyBlur} onPressedChange={setPrivacyBlur} aria-label={privacyLabel} aria-keyshortcuts="Space" aria-controls="image-card" data-tooltip={privacyLabel}>
{privacyBlur ? <EyeOff aria-hidden="true" /> : <Eye aria-hidden="true" />}
</Toggle>
<IconButton id="roam-immersive-exit" icon={Minimize} label={t("退出沉浸模式")} ref={ref.immersiveExit} hidden={!state.immersive} />
</div>
<div className="image-stage" ref={stageRef}>
{state.roamDisplay.playback_style === 'scroll' && artifact ? <RoamScroll key={state.roamSession || 0} artifacts={state.artifacts} currentId={artifact.id} active={state.view === 'feed'} speed={state.roamDisplay.scroll_speed} busy={state.feedbackPending || state.gallery.loading} blurred={privacyBlur} /> : <div className="roam-single-image">
  <img id="main-image" alt={t("生成的图片")} draggable={false} ref={ref.image} src={artifact ? `/api/artifacts/${encodeURIComponent(artifact.id)}/image` : undefined} onLoad={app.imageLoaded} onError={app.imageFailed} />
  {privacyBlur && <span className="roam-privacy-wash" aria-hidden="true" />}
</div>}

<div id="immersive-feedback" className="immersive-feedback" role="status" aria-live="polite" aria-atomic="true" hidden={!state.feedbackNotice || state.roamDisplay.playback_style === 'scroll'} data-value={state.feedbackNotice?.value === null ? "clear" : String(state.feedbackNotice?.value)}>
<div ref={ref.feedback} className="immersive-feedback-content">
<Heart data-feedback-icon="like" aria-hidden="true" />
<ThumbsDown data-feedback-icon="dislike" aria-hidden="true" />
<CircleSlash data-feedback-icon="clear" aria-hidden="true" />
<span id="immersive-feedback-label">{state.feedbackNotice?.value === 1 ? t("已喜欢") : state.feedbackNotice?.value === -1 ? t("已不喜欢") : state.feedbackNotice?.previous === 1 ? t("已取消喜欢") : t("已取消不喜欢")}</span>
</div>
</div>
</div>
<ImageToolbar ref={ref.toolbar} information={<ImageInfo />} trailing={<>
<IconButton id="roam-regenerate" icon={state.regenerating ? LoaderCircle : RefreshCw} className={state.regenerating ? "[&_svg]:animate-spin" : ""} label={state.regenerating ? t("正在基于当前提示词重新生成…") : t("基于当前提示词重新生成 · R")} variant="ghost" type="button" disabled={!artifact || state.regenerating || state.feedbackPending} aria-busy={!!state.regenerating} aria-keyshortcuts="R" onClick={() => void app.regenerateRoamImage()} />
{anchorTrigger}
</>} navigation={<>
<IconButton id="previous" icon={ArrowLeft} label={t("上一张 · ←")} variant="ghost" type="button" disabled={state.gallery.previousDisabled} onClick={() => app.moveImage("older")} />
<IconButton id="like" ref={targets["roam.like"]} icon={Heart} label={artifact?.feedback === 1 ? t("已喜欢，点击取消") : t("喜欢 · ↑")} variant="ghost" type="button" className="feedback image-like" disabled={state.feedbackPending} aria-pressed={artifact?.feedback === 1} onClick={() => app.feedback(1)} />
<IconButton id="dislike" icon={ThumbsDown} label={artifact?.feedback === -1 ? t("已不喜欢，点击取消") : t("不喜欢 · ↓")} variant="ghost" type="button" className="feedback" disabled={state.feedbackPending} aria-pressed={artifact?.feedback === -1} onClick={() => app.feedback(-1)} />
<IconButton id="next" ref={targets["roam.next"]} icon={ArrowRight} label={t("下一张 · →")} variant="ghost" type="button" disabled={state.gallery.nextDisabled} onClick={() => app.moveImage("newer")} />
</>} />
{anchorPanel}
</Card>}</RoamAnchors>

{"\n      "}</section>
{"\n      "}<section id="liked-view" hidden={state.view !== "liked"} ref={ref.liked}>{visitedViews.current.has("liked") && <Suspense fallback={null}><MemoView Component={GeneratedResults} lang={lang} collection="liked" privacyHost={likedPrivacyHost} /></Suspense>}</section>

{"\n    "}<section id="compose" className="compose" hidden={state.view !== "generate"} data-pwa-tab={composeTab}>
<Tabs className="pwa-compose-tabs" value={composeTab} onValueChange={value => setComposeTab(value as "create" | "results")}>
  <TabsList aria-label={t("生成")}>
    <TabsTrigger value="create">{t("生成")}</TabsTrigger>
    <TabsTrigger value="results">{t("生成结果")}</TabsTrigger>
  </TabsList>
</Tabs>
{visitedViews.current.has("generate") && <Suspense fallback={null}>
<MemoView Component={GenerationForm} lang={lang} />
<MemoView Component={GeneratedResults} lang={lang} />
</Suspense>}
{"\n    "}</section>
<section id="settings-view" className="settings-view" hidden={state.view !== "settings"}>
<Tabs value={state.settingsSection} onValueChange={app.setSettingsSection}><TabsList ref={settingsNavigation} className="settings-navigation" aria-label={settingsNavigationLabel}>{[['general', '通用'], ['roam', '漫游'], ['backend', '生图 API'], ['llm', 'LLM API'], ['canvas', '画幅池'], ['user-data', '用户数据'], ['history', '历史']].map(([key, label]) => <TabsTrigger key={key} value={key} data-settings-section={key}>{t(label)}</TabsTrigger>)}</TabsList></Tabs>
{visitedViews.current.has("settings") && <Suspense fallback={null}><SettingsSections section={state.settingsSection} lang={lang} themeError={themeError} /></Suspense>}
</section>
</main>
<div hidden={state.view !== "prompts"} className="contents">{visitedViews.current.has("prompts") && <Suspense fallback={null}><MemoView Component={EditorWorkspace} lang={lang} visible={state.view === "prompts"} /></Suspense>}</div>
</div>
{shortcutsOpen && <Suspense fallback={null}><ShortcutsDialog open={shortcutsOpen} onOpenChange={setShortcutsOpen} /></Suspense>}
</div>; }
