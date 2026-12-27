import { emitSignal, onSignal, offSignal } from '../shared/signals.mjs';
import { useUiFact } from '../shared/application-context';
import { useVocabularySearch } from '../shared/use-vocabulary-search';
import { runUiCommand } from '../shared/ui-state.mjs';
import { useErrorNotice } from "./notifications";
import { getUiState, publishUiState, subscribeUiState } from "../shared/ui-state.mjs";
import { uiTarget } from "../shared/ui-targets";
import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore, type ReactElement, type ReactNode } from "react";
import { Anchor, Layers, LoaderCircle, LockKeyhole, Plus, Shuffle, Trash2, X } from "lucide-react";
import { t, tr } from "../i18n/index.mjs";
import { compareTagText, tagTypeCategory, tagTypeLabel, tagTypeTone, useResolvedTagTypes, useTagTypes, type TagTypeRef } from "../shared/tag-types";
import { TagTypeMark } from "./tag-type-mark";
import { Button } from "./ui/button";
import { Badge } from "./ui/badge";
import { Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from "./ui/command";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "./ui/collapsible";
import { Popover, PopoverAnchor, PopoverContent, PopoverTrigger } from "./ui/popover";
import { ImageToolbarPopover } from "./image-toolbar-popover";
import { HelpTip } from "./actions";
import { RoamCanvas } from "./roam-canvas";
import { anchorKey, anchorTerms } from "../controllers/roam-anchors.mjs";

type AnchorSettings = { pinned_positive: string[]; excluded_positive: string[]; pinned_types: string[]; preset_base_positive: string[]; prompt_mode: string };
const normalize = (text: string) => text.trim().replaceAll("_", " ");

export function RoamAnchors({ children }: { children: (trigger: ReactNode, panel: ReactNode) => ReactElement }) {
  const facts = useSyncExternalStore(subscribeUiState, getUiState) as Record<string, unknown>;
  const immersive = facts.roamImmersive === true;
  const value = useUiFact("roamOptions");
  const settings: AnchorSettings = {
    pinned_positive: value?.pinned_positive ?? [], excluded_positive: value?.excluded_positive ?? [],
    pinned_types: value?.pinned_types ?? [],
    preset_base_positive: value?.preset_base_positive ?? [], prompt_mode: value?.prompt_mode ?? "random",
  };
  const positive = useUiFact("imageInfo")?.sourcePositive ?? "";
  const [query, setQuery] = useState("");
  const ready = !!value;
  const [open, setOpen] = useState(false);
  const [typeView, setTypeView] = useState(() => {
    try { return localStorage.getItem("pictide:anchor-type-view") !== "0"; } catch { return true; }
  });
  const toggleTypeView = () => setTypeView(value => {
    const next = !value;
    try { localStorage.setItem("pictide:anchor-type-view", next ? "1" : "0"); } catch {}
    return next;
  });
  const [adding, setAdding] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  const [selectedValue, setSelectedValue] = useState("");
  const rightButtonTerm = useRef<string | null>(null);
  const [pending, setPending] = useState<string | null>(null);
  const [error, setError] = useState("");
  useErrorNotice(error, { id: "roam-anchors" });
  const triggerRef = useRef<HTMLButtonElement>(null);
  const targets = useMemo(() => ({ trigger: uiTarget("anchors.trigger"), terms: uiTarget("anchors.terms"), clear: uiTarget("anchors.clear"), mobileClear: uiTarget("anchors.clear") }), []);
  const triggerTarget = useCallback((element: HTMLButtonElement | null) => { triggerRef.current = element; targets.trigger(element); }, [targets]);
  const previousPins = useRef<string | null>(null);
  const anchorRevision = useRef(0);
  const inputRef = useRef<HTMLInputElement>(null);
  useEffect(() => { if (adding && open) inputRef.current?.focus(); }, [adding, open]);
  const fixed = new Set(settings.preset_base_positive.map(anchorKey));
  const exclusions = settings.excluded_positive;
  const excluded = new Set(exclusions.map(anchorKey));
  const pins = settings.pinned_positive.map(normalize).filter(text => !fixed.has(anchorKey(text)) && !excluded.has(anchorKey(text)));
  const pinned = new Set(pins.map(anchorKey));
  const pinnedTypes = settings.pinned_types;
  const pinnedTypeSet = new Set(pinnedTypes);
  const terms: string[] = anchorTerms(positive, pins, settings.preset_base_positive, exclusions);
  const count = pins.length + exclusions.length + pinnedTypes.length;
  const disabled = !ready || pending !== null;
  const suggestionsOpen = searchOpen && open && !disabled && facts.route === "feed";
  const { matches, error: searchError, loading } = useVocabularySearch(query, suggestionsOpen);
  const { tagTypes } = useTagTypes(open);
  const resolvedTypes = useResolvedTagTypes(terms, open);
  const typeById = useMemo(() => new Map(tagTypes.map(item => [item.id, item])), [tagTypes]);
  const matchedTypes = useMemo(() => {
    if (!suggestionsOpen || !tagTypes.length) return [];
    const needle = query.trim().toLowerCase().replaceAll("_", " ");
    return tagTypes
      .filter(item => !pinnedTypeSet.has(item.id)
        && (!needle || item.name.toLowerCase().replaceAll("_", " ").replaceAll(":", " ").includes(needle)))
      .slice(0, 6);
  }, [suggestionsOpen, tagTypes, query, pinnedTypes]);
  useErrorNotice(searchError ? `${t("词库暂不可用，仍可输入提示词并回车添加")} · ${searchError}` : "", { id: "anchor-tag-search", visible: suggestionsOpen });
  const occupied = new Set([...fixed, ...pinned, ...excluded]);
  const options = matches.filter(tag => !occupied.has(anchorKey(tag.name)));
  const custom = anchorKey(query) && !occupied.has(anchorKey(query)) && !matches.some(tag => anchorKey(tag.name) === anchorKey(query));
  const hasSuggestions = suggestionsOpen && (matchedTypes.length > 0 || options.length > 0);
  const firstSuggestionValue = matchedTypes[0]
    ? `type:${matchedTypes[0].id}`
    : options[0]
      ? String(options[0].id)
      : custom
        ? "__custom"
        : "";
  useEffect(() => { setSearchOpen(false); setSelectedValue(""); }, [open, immersive]);
  useEffect(() => {
    setSelectedValue(suggestionsOpen ? firstSuggestionValue : "");
  }, [suggestionsOpen, query, firstSuggestionValue]);
  useEffect(() => {
    const toggle = () => setOpen(value => { if (!value) emitSignal("close-image-info"); return !value; });
    onSignal("toggle-roam-anchors", toggle);
    return () => offSignal("toggle-roam-anchors", toggle);
  }, []);
  const signature = JSON.stringify([pins, pinnedTypes]);
  useEffect(() => {
    if (ready && previousPins.current !== signature) {
      if (previousPins.current !== null) anchorRevision.current++;
      previousPins.current = signature;
    }
    publishUiState({ anchorOpen: open, anchorCount: pins.length + pinnedTypes.length, anchorsEditable: ready && pending === null, anchorRevision: anchorRevision.current });
  }, [open, ready, pending, signature]);
  const save = async (text: string | null, exclude = false) => {
    if (!ready || pending !== null) return false;
    const key = text === null ? "" : anchorKey(text);
    const nextPins = text === null ? [] : pins.filter(value => anchorKey(value) !== key);
    const nextExclusions = text === null ? [] : exclusions.filter(value => anchorKey(value) !== key);
    const nextTypes = text === null ? [] : pinnedTypes;
    if (text !== null && exclude && !excluded.has(key)) nextExclusions.push(text);
    if (text !== null && !exclude && !pinned.has(key) && !fixed.has(key)) nextPins.push(text);
    setPending(text ?? ""); setError("");
    try {
      await runUiCommand('roam-settings-save', { pinned_positive: nextPins, excluded_positive: nextExclusions, pinned_types: nextTypes });
      return true;
    } catch (failure) { setError(failure instanceof Error ? failure.message : String(failure)); return false; }
    finally { setPending(null); }
  };
  const toggleType = async (typeId: string) => {
    if (!ready || pending !== null) return false;
    const nextTypes = pinnedTypeSet.has(typeId)
      ? pinnedTypes.filter(id => id !== typeId)
      : [...pinnedTypes, typeId];
    setPending("type:" + typeId); setError("");
    try {
      await runUiCommand('roam-settings-save', { pinned_positive: pins, excluded_positive: exclusions, pinned_types: nextTypes });
      return true;
    } catch (failure) { setError(failure instanceof Error ? failure.message : String(failure)); return false; }
    finally { setPending(null); }
  };
  const add = async (value = query) => {
    const text = normalize(value);
    if (anchorKey(text) && (occupied.has(anchorKey(text)) || await save(text))) { setQuery(""); setAdding(false); setSearchOpen(false); setSelectedValue(""); }
  };
  const addType = async (typeId: string) => {
    if (await toggleType(typeId)) { setQuery(""); setAdding(false); setSearchOpen(false); setSelectedValue(""); }
  };
  const hasTyped = pinnedTypes.length > 0 || terms.some(text => (resolvedTypes[text]?.length ?? 0) > 0);
  const showTypeToggle = hasTyped || tagTypes.length > 0;
  const groupedView = typeView && hasTyped;
  const triggerButton = <Button ref={triggerTarget} variant={open ? "secondary" : "ghost"} size="icon-sm" className="roam-anchor-trigger" aria-label={t("锚点")} aria-pressed={open} data-tooltip={t("锚点")} onClick={() => { if (!open) emitSignal("close-image-info"); }}>
      <Anchor aria-hidden="true" />{count > 0 && <span className="roam-anchor-count">{count}</span>}
    </Button>;
  const trigger = immersive ? <PopoverTrigger asChild>{triggerButton}</PopoverTrigger> : <CollapsibleTrigger asChild>{triggerButton}</CollapsibleTrigger>;
  const content = <>
    <div className="roam-anchor-heading">
      <span className="font-medium">{t("锚点")}</span><Badge variant="secondary">{count}</Badge>
      <HelpTip text={t("点击固定标签，右键排除标签。修改后清空旧预取。")} />
      <div className="ml-auto flex items-center gap-1">
        {showTypeToggle && <Button variant={typeView ? "secondary" : "ghost"} size="icon-sm"
          aria-label={typeView ? t("隐藏类型视图") : t("显示类型视图")} aria-pressed={typeView}
          data-tooltip={typeView ? t("隐藏类型视图") : t("显示类型视图")} onClick={toggleTypeView}>
          <Layers className="size-4" aria-hidden="true" />
        </Button>}
        {count > 0 && <Button variant="ghost" size="icon-sm" ref={targets.clear} aria-label={t("清空锚点")} data-tooltip={t("清空锚点")} disabled={disabled} onClick={() => save(null)}>
          {pending === "" ? <LoaderCircle className="size-4 animate-spin" /> : <Trash2 className="size-4" />}
        </Button>}
        <Button variant="ghost" size="icon-sm" aria-label={t("收起锚点")} data-tooltip={t("收起锚点")} onClick={() => { setOpen(false); triggerRef.current?.focus({ preventScroll: true }); }}><X aria-hidden="true" /></Button>
      </div>
    </div>
    <Command shouldFilter={false} loop value={selectedValue} onValueChange={setSelectedValue} className="roam-anchor-add h-auto w-auto overflow-visible bg-transparent p-0" data-open={adding}>
      <Popover open={suggestionsOpen} onOpenChange={setSearchOpen}>
        <PopoverAnchor asChild><div className="roam-anchor-entry">
          <div className="roam-anchor-query min-w-0 flex-1"><CommandInput ref={inputRef} value={query}
            onValueChange={text => { setQuery(text); setSearchOpen(true); }}
            onFocus={() => setSearchOpen(true)} onClick={() => setSearchOpen(true)} aria-expanded={suggestionsOpen}
            aria-label={t("添加锚点")} placeholder={t("输入提示词，回车添加")}
            data-tooltip={t("输入完整提示词并回车添加，也可选择词库标签或标签类型。")} data-tooltip-hover-only=""
            disabled={disabled} onKeyDown={event => {
              if (event.nativeEvent.isComposing || event.nativeEvent.keyCode === 229) {
                if (event.key === "Enter") { event.preventDefault(); event.stopPropagation(); }
                return;
              }
              if (event.key === "ArrowDown" || event.key === "ArrowUp") setSearchOpen(true);
              if (event.key === "Enter" && query.trim() && !hasSuggestions) {
                event.preventDefault(); event.stopPropagation(); void add();
              }
            }} /></div>
          <Button variant="ghost" size="icon-sm" aria-label={t("添加锚点")} data-tooltip={t("添加锚点")}
            disabled={disabled} onClick={() => { if (query.trim()) void add(); else { setAdding(true); inputRef.current?.focus(); } }}>
            {pending !== null && pending === normalize(query) ? <LoaderCircle className="size-4 animate-spin" /> : <Plus className="size-4" />}
          </Button>
          {showTypeToggle && <Button className="roam-anchor-mobile-type-toggle" variant={typeView ? "secondary" : "ghost"} size="icon-sm"
            aria-label={typeView ? t("隐藏类型视图") : t("显示类型视图")} aria-pressed={typeView}
            data-tooltip={typeView ? t("隐藏类型视图") : t("显示类型视图")} onClick={toggleTypeView}>
            <Layers className="size-4" aria-hidden="true" />
          </Button>}
          {count > 0 && <Button ref={targets.mobileClear} className="roam-anchor-mobile-clear" variant="ghost" size="icon-sm" aria-label={t("清空锚点")} data-tooltip={t("清空锚点")} disabled={disabled} onClick={() => save(null)}>
            {pending === "" ? <LoaderCircle className="size-4 animate-spin" /> : <Trash2 className="size-4" />}
          </Button>}
        </div></PopoverAnchor>
        <PopoverContent className="roam-anchor-suggestions gap-0 p-0" align="start"
          side={immersive || (typeof window !== "undefined" && (window.matchMedia("(display-mode: standalone)").matches || (() => {
            const page = inputRef.current?.closest<HTMLElement>(".feed-page");
            return !!page && getComputedStyle(page).getPropertyValue("--pwa-roam-glass").trim() === "1";
          })())) ? "top" : "bottom"} collisionPadding={12}
          container={immersive ? inputRef.current?.closest<HTMLElement>(".image-card") : undefined}
          onOpenAutoFocus={event => event.preventDefault()} onCloseAutoFocus={event => event.preventDefault()}
          onInteractOutside={event => { if (event.target instanceof Element && event.target.closest(".roam-anchor-entry")) event.preventDefault(); }}
          onEscapeKeyDown={event => { event.preventDefault(); event.stopPropagation(); setSearchOpen(false); }}
          onMouseDown={event => event.preventDefault()}>
          <CommandList label={t("锚点匹配项")}>
            {loading && !matchedTypes.length ? <div role="status" className="px-3 py-2 text-sm text-muted-foreground">{t("搜索中…")}</div> : <CommandEmpty>{t("没有匹配标签")}</CommandEmpty>}
            {matchedTypes.length > 0 && <CommandGroup heading={t("标签类型")}>
              {matchedTypes.map(item => {
                const category = tagTypeCategory(item.name, item.source);
                const tone = tagTypeTone(item.name, item.source);
                return <CommandItem key={item.id} value={`type:${item.id}`} onSelect={() => void addType(item.id)}>
                  <TagTypeMark category={category} tone={tone} />
                  <Shuffle className="size-3.5 shrink-0 opacity-65" aria-hidden="true" />
                  <span className="min-w-0 flex-1 break-words">{tagTypeLabel(item.name)}</span>
                  <span className="text-xs text-muted-foreground">{item.count}</span>
                </CommandItem>;
              })}
            </CommandGroup>}
            <CommandGroup heading={matchedTypes.length > 0 ? t("标签") : undefined}>
              {options.map(tag => <CommandItem key={tag.id} value={String(tag.id)} onSelect={() => void add(tag.name)}><span className="min-w-0 flex-1 break-words">{tag.name}</span></CommandItem>)}
              {custom && <CommandItem value="__custom" onSelect={() => void add()}><span className="min-w-0 flex-1 break-words">{tr`添加：${query}`}</span></CommandItem>}
            </CommandGroup>
          </CommandList>
        </PopoverContent>
      </Popover>
    </Command>
    <div ref={targets.terms} className="roam-anchor-terms" data-grouped={groupedView ? "true" : undefined}>
      {(() => {
        const renderChip = (text: string) => {
          const key = anchorKey(text);
          const isExcluded = excluded.has(key), fromPreset = fixed.has(key), selected = pinned.has(key);
          const label = isExcluded ? t("已排除，右键撤销") : fromPreset ? t("来自预设") : selected ? t("取消锚点") : t("设为锚点");
          const types = resolvedTypes[text] ?? [];
          const tooltip = types.length ? `${label} · ${types.map(item => tagTypeLabel(item.name)).join(", ")}` : label;
          return <Button key={key} variant="outline" size="sm" className="roam-anchor-term"
            data-pinned={selected} data-excluded={isExcluded} data-pending={pending === text}
            aria-label={text + " · " + label} aria-pressed={selected} data-tooltip={tooltip} disabled={disabled} aria-disabled={fromPreset && !isExcluded || undefined}
            onKeyDown={event => { if (event.key === " " || event.key === "Enter") event.stopPropagation(); }}
            onClick={() => { if (!fromPreset || isExcluded) void save(text); }}
            onPointerDown={event => { rightButtonTerm.current = event.pointerType === "mouse" && event.button === 2 ? key : null; }}
            onContextMenu={event => {
              if (event.button !== 2 || rightButtonTerm.current !== key) return;
              rightButtonTerm.current = null;
              event.preventDefault();
              void save(text, true);
            }}>
            {fromPreset && <LockKeyhole className="size-3" aria-hidden="true" />}
            <span className={isExcluded ? "line-through" : undefined}>{text}</span>
            {pending === text && <span className="roam-anchor-pending" aria-hidden="true"><LoaderCircle className="size-3 animate-spin" /></span>}
          </Button>;
        };
        const typeNameFor = (id: string) => typeById.get(id)?.name ?? id.replace(/^(builtin|custom):/, "");
        const renderPinnedTypePill = (typeId: string) => {
          const meta = typeById.get(typeId);
          const name = meta?.name ?? typeId.replace(/^(builtin|custom):/, "");
          const source = meta?.source ?? (typeId.startsWith("custom:") ? "custom" : "builtin");
          const category = tagTypeCategory(name, source);
          const tone = tagTypeTone(name, source);
          const actionLabel = t("取消类型锚点");
          return <button key={typeId} type="button" className="roam-anchor-type-pill" data-category={tone} data-pinned="true"
            data-pending={pending === "type:" + typeId} disabled={disabled}
            aria-label={`${tagTypeLabel(name)} · ${actionLabel}`} aria-pressed="true" data-tooltip={actionLabel}
            onClick={() => void toggleType(typeId)}>
            <TagTypeMark category={category} tone={tone} />
            {pending === "type:" + typeId ? <LoaderCircle className="size-3 animate-spin" aria-hidden="true" /> : <Shuffle className="size-3" aria-hidden="true" />}
            <span>{tagTypeLabel(name)}</span>
          </button>;
        };
        if (!groupedView) {
          const sortedPinnedTypes = [...pinnedTypes].sort((a, b) => compareTagText(typeNameFor(a), typeNameFor(b)));
          return <>
            {sortedPinnedTypes.length > 0 && <div className="roam-anchor-pinned-types">{sortedPinnedTypes.map(renderPinnedTypePill)}</div>}
            {terms.map(renderChip)}
          </>;
        }
        const groups = new Map<string, { type: TagTypeRef | null; items: string[] }>();
        for (const text of terms) {
          const primary = resolvedTypes[text]?.[0] ?? null;
          const groupKey = primary ? primary.id : "__other__";
          let group = groups.get(groupKey);
          if (!group) { group = { type: primary, items: [] }; groups.set(groupKey, group); }
          group.items.push(text);
        }
        const standaloneTypes = pinnedTypes
          .filter(id => !groups.has(id))
          .sort((a, b) => compareTagText(typeNameFor(a), typeNameFor(b)));
        const orderedGroups = [...groups.values()]
          .map(group => ({ ...group, items: [...group.items].sort(compareTagText) }))
          .sort((a, b) => {
            if (!a.type && !b.type) return 0;
            if (!a.type) return 1;
            if (!b.type) return -1;
            return compareTagText(a.type.name, b.type.name);
          });
        return <>
          {standaloneTypes.length > 0 && <div className="roam-anchor-pinned-types">
            {standaloneTypes.map(renderPinnedTypePill)}
          </div>}
          {orderedGroups.map(group => {
            const type = group.type;
            const category = type ? tagTypeCategory(type.name, type.source) : "untyped";
            const tone = type ? tagTypeTone(type.name, type.source) : "untyped";
            const isPinnedType = type ? pinnedTypeSet.has(type.id) : false;
            const typeAction = isPinnedType ? t("取消类型锚点") : t("固定该类型：每次随机抽取一个标签");
            return <div key={type ? type.id : "__other__"} className="roam-anchor-group" data-category={tone} data-type-pinned={isPinnedType}>
              {type ? <button type="button" className="roam-anchor-group-head" data-pinned={isPinnedType}
                data-pending={pending === "type:" + type.id} disabled={disabled}
                aria-label={`${tagTypeLabel(type.name)} · ${typeAction}`} aria-pressed={isPinnedType} data-tooltip={typeAction}
                onClick={() => void toggleType(type.id)}>
                <TagTypeMark category={category} tone={tone} />
                <span>{tagTypeLabel(type.name)}</span>
                {pending === "type:" + type.id ? <LoaderCircle className="size-3 animate-spin" aria-hidden="true" /> : <Shuffle className="size-3" aria-hidden="true" />}
              </button> : <span className="roam-anchor-group-label">{t("其他")}</span>}
              <div className="roam-anchor-group-chips">{group.items.map(renderChip)}</div>
            </div>;
          })}
        </>;
      })()}
    </div>
    <RoamCanvas />
  </>;
  const panel = immersive ? <ImageToolbarPopover immersive triggerRef={triggerRef}
    className="roam-anchors roam-anchor-popover" aria-label={t("锚点")}
    onOpenAutoFocus={event => {
      event.preventDefault();
      (event.currentTarget as HTMLElement).focus({ preventScroll: true });
    }}
    onInteractOutside={event => {
      const target = event.target instanceof Element ? event.target : null;
      // Keep editing while navigating/rating images from the same toolbar.
      if (target?.closest(".roam-anchor-suggestions, .roam-canvas-options") || (target?.closest(".image-toolbar") && !target.closest(".image-info"))) event.preventDefault();
    }}>{content}</ImageToolbarPopover> : <>
    {open && <AnchorDivider />}
    <CollapsibleContent className="roam-anchors" role="region" aria-label={t("锚点")}>{content}</CollapsibleContent>
  </>;
  return <Popover open={immersive && open} onOpenChange={next => { if (immersive) setOpen(next); }}>
    <Collapsible open={!immersive && open} onOpenChange={setOpen} asChild>{children(trigger, panel)}</Collapsible>
  </Popover>;
}

function AnchorDivider() {
  const ref = useRef<HTMLDivElement>(null);
  const [ratio, setRatio] = useState(30);
  const apply = (value: number, persist = false) => {
    const next = Math.max(20, Math.min(50, value));
    ref.current?.closest<HTMLElement>(".roam-image-card")?.style.setProperty("--anchor-panel-ratio", `${next}%`);
    setRatio(next);
    if (persist) { try { localStorage.setItem("pictide:anchor-panel-ratio", String(next)); } catch {} }
  };
  useEffect(() => {
    try { const saved = Number(localStorage.getItem("pictide:anchor-panel-ratio")); if (saved >= 20 && saved <= 50) apply(saved); } catch {}
  }, []);
  return <div ref={ref} className="roam-anchor-divider" role="separator" tabIndex={0} aria-label={t("调整锚点区域宽度")} aria-orientation="vertical" aria-valuemin={20} aria-valuemax={50} aria-valuenow={Math.round(ratio)}
    onPointerDown={event => { if (event.button === 0) { event.preventDefault(); event.currentTarget.setPointerCapture(event.pointerId); } }}
    onPointerMove={event => {
      if (!event.currentTarget.hasPointerCapture(event.pointerId)) return;
      const bounds = event.currentTarget.closest(".roam-image-card")!.getBoundingClientRect();
      apply((bounds.right - event.clientX) / bounds.width * 100);
    }}
    onPointerUp={event => { if (event.currentTarget.hasPointerCapture(event.pointerId)) { event.currentTarget.releasePointerCapture(event.pointerId); apply(ratio, true); } }}
    onKeyDown={event => {
      if (["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) {
        event.preventDefault(); event.stopPropagation();
        apply(event.key === "Home" ? 20 : event.key === "End" ? 50 : ratio + (event.key === "ArrowLeft" ? 2 : -2), true);
      }
    }} />;
}
