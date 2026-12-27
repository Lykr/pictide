import { useEffect, useRef, useSyncExternalStore } from 'react';
import { snapshot, subscribe, tr } from './i18n/index.mjs';
import { createRoot } from "react-dom/client";
import { flushSync } from "react-dom";
import { FeedShell } from "./feed";
import { loadTheme } from "./controllers/theme.mjs";
import { fetchAuthStatus, getAccessLockState, setAccessLockState, subscribeAccessLock } from "./controllers/access-lock.mjs";
import { onSignal } from "./shared/signals.mjs";
import { TooltipLayer } from "./components/actions";
import { AccessLockScreen } from "./components/access-lock-screen";
import { createApplication } from "./controllers/app.js";
import { ApplicationContext } from "./shared/application-context";
import { ConfirmationLayer } from "./components/confirm-action";
import { GuideLayer } from "./components/onboarding/guide-layer";
import { NotificationLayer } from "./components/notifications";

let themeError = "";
await Promise.all([
  loadTheme().catch(error => { themeError = tr`通用设置读取失败：${error instanceof Error ? error.message : String(error)}`; }),
  fetchAuthStatus().catch(() => {}),
]);

const mount = document.getElementById("root");
if (!mount) throw new Error("Missing Pictide application mount.");

function Application() {
  useSyncExternalStore(subscribe, snapshot);
  const accessLock = useSyncExternalStore(subscribeAccessLock, getAccessLockState);
  const locked = accessLock.enabled && !accessLock.authenticated;
  const appRef = useRef<ReturnType<typeof createApplication> | null>(null);

  if (locked) {
    appRef.current = null;
  } else if (!appRef.current) {
    appRef.current = createApplication();
  }

  useEffect(() => {
    const offLocked = onSignal('access-locked', () => {
      setAccessLockState({ enabled: true, authenticated: false });
    });
    const offChanged = onSignal('access-lock-changed', () => {
      void fetchAuthStatus().catch(() => {});
    });
    return () => { offLocked(); offChanged(); };
  }, []);

  if (locked) {
    return <><AccessLockScreen /><TooltipLayer /><NotificationLayer /></>;
  }

  // There is one root and both workspaces stay mounted while navigation changes.
  return <ApplicationContext.Provider value={appRef.current!}>
    <FeedShell themeError={themeError} />
    <ConfirmationLayer />
    <TooltipLayer />
    <GuideLayer />
    <NotificationLayer />
  </ApplicationContext.Provider>;
}
flushSync(() => createRoot(mount).render(<Application />));
