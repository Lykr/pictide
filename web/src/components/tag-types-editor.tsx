import { useEffect, useMemo, useState } from "react";
import { Check, LoaderCircle, Plus, Save, Shuffle, Trash2, X } from "lucide-react";
import { t, tr } from "../i18n/index.mjs";
import { emitSignal } from "../shared/signals.mjs";
import { notifyError, notifySuccess } from "../shared/notifications.mjs";
import { useVocabularySearch } from "../shared/use-vocabulary-search";
import { tagTypeCategory, tagTypeLabel, tagTypeTone, useTagTypes, type TagTypeItem } from "../shared/tag-types";
import { TagTypeMark } from "./tag-type-mark";
import { confirmAction } from "./confirm-action";
import { HelpTip, IconButton } from "./actions";
import { Badge } from "./ui/badge";
import { Button } from "./ui/button";
import { Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from "./ui/command";
import { Input } from "./ui/input";
import { Label } from "./ui/label";
import { Popover, PopoverAnchor, PopoverContent } from "./ui/popover";

const cleanTag = (text: string) => text.replaceAll("_", " ").trim().replace(/^,+|,+$/g, "").trim();

export function TagTypesEditor({ visible }: { visible: boolean }) {
  const { tagTypes, loading, refresh } = useTagTypes(visible);
  const customTypes = useMemo(() => tagTypes.filter(item => item.source === "custom"), [tagTypes]);
  const builtinTypes = useMemo(() => tagTypes.filter(item => item.source === "builtin"), [tagTypes]);
  const [selectedId, setSelectedId] = useState<string>("");
  const [name, setName] = useState("");
  const [tags, setTags] = useState<string[]>([]);
  const [tagQuery, setTagQuery] = useState("");
  const [searchOpen, setSearchOpen] = useState(false);
  const [builtinFilter, setBuiltinFilter] = useState("");
  const [busy, setBusy] = useState<"" | "save" | "delete">("");
  const [saved, setSaved] = useState(false);
  const [selectedValue, setSelectedValue] = useState("");

  const suggestionsOpen = visible && searchOpen && !busy;
  const { matches, loading: searching } = useVocabularySearch(tagQuery, suggestionsOpen);
  const occupied = useMemo(() => new Set(tags.map(v => cleanTag(v).toLowerCase())), [tags]);
  const options = matches.filter(tag => !occupied.has(cleanTag(tag.name).toLowerCase()));
  const canAddCustom = !!cleanTag(tagQuery) && !occupied.has(cleanTag(tagQuery).toLowerCase())
    && !matches.some(tag => cleanTag(tag.name).toLowerCase() === cleanTag(tagQuery).toLowerCase());
  const hasSuggestions = suggestionsOpen && options.length > 0;
  const firstSuggestionValue = options[0] ? String(options[0].id) : canAddCustom ? "__custom" : "";
  useEffect(() => {
    setSelectedValue(suggestionsOpen ? firstSuggestionValue : "");
  }, [suggestionsOpen, tagQuery, firstSuggestionValue]);

  const loadItem = (item: TagTypeItem | null) => {
    setSelectedId(item?.id ?? "");
    setName(item?.name ?? "");
    setTags(item?.tags ? [...item.tags] : []);
    setTagQuery("");
    setSearchOpen(false);
    setSaved(false);
  };

  const addTag = (raw: string) => {
    const cleaned = cleanTag(raw);
    if (!cleaned || occupied.has(cleaned.toLowerCase())) return;
    setTags(current => [...current, cleaned]);
    setTagQuery("");
    setSearchOpen(false);
    setSaved(false);
    setSelectedValue("");
  };

  const removeTag = (target: string) => {
    setTags(current => current.filter(item => item !== target));
    setSaved(false);
  };

  const save = async () => {
    const trimmed = name.trim();
    if (!trimmed || !tags.length) {
      notifyError(t("请填写类型名称并至少添加一个标签。"), { id: "tag-type-save" });
      return;
    }
    setBusy("save");
    try {
      const endpoint = selectedId ? `/api/candidate/tag-types/${encodeURIComponent(selectedId)}` : "/api/candidate/tag-types";
      const response = await fetch(endpoint, {
        method: selectedId ? "PUT" : "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: trimmed, tags }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.error || tr`请求失败（${response.status}）`);
      setSelectedId(data.id);
      setName(data.name);
      setTags(data.tags ?? tags);
      setSaved(true);
      emitSignal("tag-types-changed");
      refresh();
      notifySuccess(t("已保存"), { id: "tag-type-save" });
    } catch (error) {
      notifyError(error instanceof Error ? error.message : String(error), { id: "tag-type-save" });
    } finally {
      setBusy("");
    }
  };

  const remove = async () => {
    if (!selectedId) return;
    if (!(await confirmAction(tr`删除标签类型「${name}」？此操作无法撤销。`))) return;
    setBusy("delete");
    try {
      const response = await fetch(`/api/candidate/tag-types/${encodeURIComponent(selectedId)}`, {
        method: "DELETE",
        headers: { "Content-Type": "application/json" },
        body: "{}",
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.error || tr`请求失败（${response.status}）`);
      loadItem(null);
      emitSignal("tag-types-changed");
      refresh();
    } catch (error) {
      notifyError(error instanceof Error ? error.message : String(error), { id: "tag-type-delete" });
    } finally {
      setBusy("");
    }
  };

  const filteredBuiltin = useMemo(() => {
    const needle = builtinFilter.trim().toLowerCase();
    if (!needle) return builtinTypes;
    return builtinTypes.filter(item => item.name.toLowerCase().includes(needle) || tagTypeLabel(item.name).toLowerCase().includes(needle));
  }, [builtinTypes, builtinFilter]);

  return <div className="cooc-types">
    <section className="cooc-types-custom" aria-label={t("自定义标签类型")}>
      <div className="cooc-section-heading">
        <h2>{t("自定义标签类型")}</h2>
        <HelpTip text={t("自定义一组标签；在漫游锚点中固定该类型时，每次生成会从中随机抽取一个标签。")} />
        <span className="spacer" />
        <Button type="button" variant="ghost" size="sm" onClick={() => loadItem(null)} disabled={!!busy}>
          <Plus className="size-4" aria-hidden="true" />{t("新建类型")}
        </Button>
      </div>
      {customTypes.length > 0 && <div className="cooc-type-list" role="list">
        {customTypes.map(item => {
          const tone = tagTypeTone(item.name, "custom");
          return <Button key={item.id} type="button" variant={selectedId === item.id ? "secondary" : "outline"} size="sm"
            className="cooc-type-chip" data-category={tone} onClick={() => loadItem(item)}>
            <TagTypeMark category="custom" tone={tone} />
            <span>{item.name}</span>
            <Badge variant="secondary" className="ml-1 px-1.5 text-[11px]">{item.count}</Badge>
          </Button>;
        })}
      </div>}
      <form className="cooc-type-form" onSubmit={event => { event.preventDefault(); void save(); }}>
        <div className="cooc-type-form-row">
          <div className="cooc-field flex-1">
            <div className="cooc-field-heading"><Label htmlFor="cooc-type-name">{t("类型名称")}</Label></div>
            <Input id="cooc-type-name" value={name} maxLength={80} placeholder={t("例如：光影风格")} disabled={!!busy}
              onChange={event => { setName(event.target.value); setSaved(false); }} />
          </div>
          <div className="cooc-type-form-actions">
            {selectedId && <IconButton icon={busy === "delete" ? LoaderCircle : Trash2} className={busy === "delete" ? "[&_svg]:animate-spin" : ""}
              label={t("删除标签类型")} disabled={!!busy} onClick={() => void remove()} />}
            <Button type="submit" size="sm" disabled={!!busy || !name.trim() || !tags.length}>
              {busy === "save" ? <LoaderCircle className="size-4 animate-spin" aria-hidden="true" /> : saved ? <Check className="size-4" aria-hidden="true" /> : <Save className="size-4" aria-hidden="true" />}
              {t("保存")}
            </Button>
          </div>
        </div>
        <div className="cooc-field">
          <div className="cooc-field-heading"><Label>{t("包含标签")}</Label></div>
          <Command shouldFilter={false} loop value={selectedValue} onValueChange={setSelectedValue} className="h-auto overflow-visible bg-transparent p-0">
            <Popover open={suggestionsOpen} onOpenChange={setSearchOpen}>
              <PopoverAnchor asChild>
                <div className="min-w-0">
                  <CommandInput disabled={!!busy} value={tagQuery} placeholder={t("输入提示词，回车添加")} aria-label={t("添加类型标签")}
                    onFocus={() => setSearchOpen(true)} onClick={() => setSearchOpen(true)}
                    onValueChange={value => { setTagQuery(value); setSearchOpen(true); }}
                    onKeyDown={event => {
                      if (event.nativeEvent.isComposing || event.nativeEvent.keyCode === 229) {
                        if (event.key === "Enter") { event.preventDefault(); event.stopPropagation(); }
                        return;
                      }
                      if (event.key === "ArrowDown" || event.key === "ArrowUp") setSearchOpen(true);
                      if (event.key === "Enter" && tagQuery.trim() && !hasSuggestions) {
                        event.preventDefault(); event.stopPropagation(); addTag(tagQuery);
                      }
                    }} />
                </div>
              </PopoverAnchor>
              <PopoverContent className="min-w-72 p-0" align="start" onOpenAutoFocus={event => event.preventDefault()}>
                <CommandList label={t("匹配标签")}>
                  <CommandEmpty>{searching ? t("搜索中…") : t("输入完整提示词并回车添加")}</CommandEmpty>
                  <CommandGroup>
                    {options.map(tag => <CommandItem key={tag.id} value={String(tag.id)} onSelect={() => addTag(tag.name)}><span className="break-words">{tag.name}</span></CommandItem>)}
                    {canAddCustom && <CommandItem value="__custom" onSelect={() => addTag(tagQuery)}>{tr`添加：${tagQuery}`}</CommandItem>}
                  </CommandGroup>
                </CommandList>
              </PopoverContent>
            </Popover>
          </Command>
          {tags.length > 0 && <div className="cooc-type-tags">
            {tags.map(tag => <span key={tag} className="cooc-type-tag-pill">
              <span>{tag}</span>
              <button type="button" className="cooc-type-tag-remove" aria-label={tr`移除 ${tag}`} onClick={() => removeTag(tag)}>
                <X className="size-3" aria-hidden="true" />
              </button>
            </span>)}
          </div>}
        </div>
      </form>
    </section>
    <section className="cooc-types-builtin" aria-label={t("内置标签类型")}>
      <div className="cooc-section-heading">
        <h2>{t("内置标签类型")}</h2>
        <Badge variant="secondary">{builtinTypes.length}</Badge>
        <HelpTip text={t("来自当前词库的只读标签分类；在漫游锚点中可点击分组标题或搜索以固定。")} />
      </div>
      {builtinTypes.length > 0 ? <>
        <Input className="cooc-library-search" aria-label={t("筛选内置标签类型")} placeholder={t("筛选内置标签类型")}
          value={builtinFilter} onChange={event => setBuiltinFilter(event.target.value)} />
        <div className="cooc-type-list">
          {filteredBuiltin.map(item => {
            const category = tagTypeCategory(item.name, item.source);
            const tone = tagTypeTone(item.name, item.source);
            return <span key={item.id} className="cooc-type-chip cooc-type-readonly" data-category={tone}>
              <TagTypeMark category={category} tone={tone} />
              <Shuffle className="size-3 opacity-60" aria-hidden="true" />
              <span>{tagTypeLabel(item.name)}</span>
              <span className="cooc-type-count">{item.count}</span>
            </span>;
          })}
        </div>
      </> : <p className="cooc-empty">{loading ? t("加载中…") : t("当前词库不包含内置标签类型。")}</p>}
    </section>
  </div>;
}
