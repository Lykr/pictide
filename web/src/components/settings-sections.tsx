import { memo, useRef, type ComponentType } from "react";
import { GeneralSettings } from "./general-settings";
import { ApiSettings } from "../features/api-settings";
import { CanvasPools } from "../features/canvas-pools";
import { PromptSettings } from "../features/prompt-settings";
import { RoamSettings } from "../features/roam-settings";
import { UserDataSettings } from "./user-data-settings";
import { HistorySettings } from "../features/history-settings";

const MemoSection = memo(function MemoSection<P extends object>({ Component, lang: _lang, ...props }: { Component: ComponentType<P>; lang: string } & P) {
  return <Component {...(props as P)} />;
}) as <P extends object>(props: { Component: ComponentType<P>; lang: string } & P) => React.ReactElement;

export function SettingsSections({ section, lang, themeError }: { section: string; lang: string; themeError: string }) {
  const visited = useRef(new Set<string>(["general"]));
  visited.current.add(section);
  return <div className="settings-content">
    <section id="settings-general" className="settings-category" hidden={section !== "general"}>{visited.current.has("general") && <MemoSection Component={GeneralSettings} lang={lang} initialError={themeError} />}</section>
    <section id="settings-backend" className="settings-category" hidden={section !== "backend"}>{visited.current.has("backend") && <MemoSection Component={ApiSettings} lang={lang} />}</section>
    <section id="settings-canvas" className="settings-category" hidden={section !== "canvas"}>{visited.current.has("canvas") && <MemoSection Component={CanvasPools} lang={lang} />}</section>
    <section id="settings-llm" className="settings-category" hidden={section !== "llm"}>{visited.current.has("llm") && <MemoSection Component={PromptSettings} lang={lang} />}</section>
    <section id="settings-roam" className="settings-category" hidden={section !== "roam"}>{visited.current.has("roam") && <MemoSection Component={RoamSettings} lang={lang} />}</section>
    <section id="settings-user-data" className="settings-category" hidden={section !== "user-data"}>{visited.current.has("user-data") && <MemoSection Component={UserDataSettings} lang={lang} />}</section>
    <section id="settings-history" className="settings-category space-y-6" hidden={section !== "history"}>{visited.current.has("history") && <MemoSection Component={HistorySettings} lang={lang} />}</section>
  </div>;
}
