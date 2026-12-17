import { useEffect, useState } from "react";
import { onSignal } from "./signals.mjs";

export type TagTypeItem = {
  id: string;
  name: string;
  source: "builtin" | "custom";
  count: number;
  tags?: string[];
};

export type TagTypeRef = {
  id: string;
  name: string;
  source: "builtin" | "custom";
};

const KNOWN_CATEGORIES = new Set(["appearance", "clothing", "equipment", "pose", "scenery", "creature", "other"]);
const CUSTOM_TONES = 6;

export function tagTypeCategory(name: string, source?: "builtin" | "custom"): string {
  if (source === "custom") return "custom";
  const prefix = name.split(":", 1)[0]?.toLowerCase() ?? "";
  return KNOWN_CATEGORIES.has(prefix) ? prefix : "other";
}

export function tagTypeTone(name: string, source?: "builtin" | "custom"): string {
  const category = tagTypeCategory(name, source);
  if (category !== "custom") return category;
  let hash = 0;
  for (const ch of name.toLowerCase()) hash = ((hash * 31) + ch.charCodeAt(0)) >>> 0;
  return `custom-${hash % CUSTOM_TONES}`;
}

export function compareTagText(a: string, b: string): number {
  return a.localeCompare(b, undefined, { sensitivity: "base" });
}

export function tagTypeLabel(name: string): string {
  const index = name.indexOf(":");
  if (index <= 0) return name;
  return `${name.slice(0, index)} · ${name.slice(index + 1)}`;
}

export function useTagTypes(enabled: boolean) {
  const [revision, setRevision] = useState(0);
  const [items, setItems] = useState<TagTypeItem[]>([]);
  const [loading, setLoading] = useState(false);
  useEffect(() => {
    const bump = () => setRevision(value => value + 1);
    const offLib = onSignal("candidate-library-changed", bump);
    const offTypes = onSignal("tag-types-changed", bump);
    return () => { offLib(); offTypes(); };
  }, []);
  useEffect(() => {
    if (!enabled) return;
    const abort = new AbortController();
    setLoading(true);
    fetch("/api/candidate/tag-types", { signal: abort.signal })
      .then(async response => {
        if (!response.ok) return [];
        const data = await response.json();
        return Array.isArray(data.tag_types) ? data.tag_types as TagTypeItem[] : [];
      })
      .then(list => { if (!abort.signal.aborted) { setItems(list); setLoading(false); } })
      .catch(() => { if (!abort.signal.aborted) setLoading(false); });
    return () => abort.abort();
  }, [enabled, revision]);
  return { tagTypes: items, loading, refresh: () => setRevision(value => value + 1) };
}

export function useResolvedTagTypes(terms: string[], enabled: boolean) {
  const [revision, setRevision] = useState(0);
  const [resolved, setResolved] = useState<Record<string, TagTypeRef[]>>({});
  const key = JSON.stringify(terms);
  useEffect(() => {
    const bump = () => setRevision(value => value + 1);
    const offLib = onSignal("candidate-library-changed", bump);
    const offTypes = onSignal("tag-types-changed", bump);
    return () => { offLib(); offTypes(); };
  }, []);
  useEffect(() => {
    if (!enabled || !terms.length) { setResolved({}); return; }
    const abort = new AbortController();
    fetch("/api/candidate/tag-types/resolve", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tags: terms }),
      signal: abort.signal,
    })
      .then(async response => {
        if (!response.ok) return {};
        const data = await response.json();
        return (data.types && typeof data.types === "object") ? data.types as Record<string, TagTypeRef[]> : {};
      })
      .then(map => { if (!abort.signal.aborted) setResolved(map); })
      .catch(() => {});
    return () => abort.abort();
  }, [enabled, key, revision]);
  return resolved;
}
