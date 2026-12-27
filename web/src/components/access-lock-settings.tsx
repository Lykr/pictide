import { useState, useSyncExternalStore, type FormEvent } from 'react';
import { KeyRound, LoaderCircle, Lock, LockOpen, ShieldCheck } from 'lucide-react';
import {
  disableAccessPassword,
  getAccessLockState,
  lockAccess,
  saveAccessPassword,
  subscribeAccessLock,
} from '../controllers/access-lock.mjs';
import { t } from '../i18n/index.mjs';
import { notifySuccess } from '../shared/notifications.mjs';
import { useErrorNotice } from './notifications';
import { SettingsRow } from './settings-row';
import { HelpTip } from './actions';
import { Badge } from './ui/badge';
import { Button } from './ui/button';
import { Input } from './ui/input';
import { Label } from './ui/label';

type Mode = 'idle' | 'enable' | 'change' | 'disable';

export function AccessLockSettings() {
  const lockState = useSyncExternalStore(subscribeAccessLock, getAccessLockState);
  const [mode, setMode] = useState<Mode>('idle');
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  useErrorNotice(error, { id: 'access-lock-settings' });

  const resetForm = (nextMode: Mode = 'idle') => {
    setMode(nextMode);
    setCurrentPassword('');
    setNewPassword('');
    setConfirmPassword('');
    setError('');
  };

  const submitForm = async (event: FormEvent) => {
    event.preventDefault();
    if (busy) return;
    setError('');

    if (mode === 'enable' || mode === 'change') {
      if (mode === 'change' && !currentPassword) {
        setError(t('请输入当前密码。'));
        return;
      }
      if (!newPassword.trim()) {
        setError(t('请输入新密码。'));
        return;
      }
      if (newPassword !== confirmPassword) {
        setError(t('两次输入的密码不一致。'));
        return;
      }
      setBusy(true);
      try {
        await saveAccessPassword({
          currentPassword: mode === 'change' ? currentPassword : undefined,
          newPassword,
        });
        notifySuccess(
          mode === 'enable' ? t('已开启页面密码保护') : t('访问密码已更新，其他设备需重新解锁'),
          { id: 'access-lock' },
        );
        resetForm('idle');
      } catch (failure) {
        setError(failure instanceof Error ? failure.message : String(failure));
      } finally {
        setBusy(false);
      }
      return;
    }

    if (mode === 'disable') {
      if (!currentPassword) {
        setError(t('请输入当前密码。'));
        return;
      }
      setBusy(true);
      try {
        await disableAccessPassword(currentPassword);
        notifySuccess(t('已关闭页面密码保护'), { id: 'access-lock' });
        resetForm('idle');
      } catch (failure) {
        setError(failure instanceof Error ? failure.message : String(failure));
      } finally {
        setBusy(false);
      }
    }
  };

  const lockNow = async (allSessions: boolean) => {
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      await lockAccess({ allSessions });
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : String(failure));
    } finally {
      setBusy(false);
    }
  };

  return <SettingsRow
    separated
    stackOnMobile
    align="start"
    label={<span className="flex items-center gap-1">
      {t('页面密码保护')}
      <HelpTip text={t('开启后，本机与局域网访问均需输入密码；解锁状态仅在当前浏览器会话内有效。忘记密码可在命令行使用 --reset-password 重置。')} />
    </span>}
  >
    <div className="flex w-full min-w-0 flex-col items-start gap-3" data-access-lock-settings="">
      <div className="flex flex-wrap items-center gap-2">
        <Badge variant={lockState.enabled ? 'default' : 'secondary'} className="gap-1">
          {lockState.enabled ? <ShieldCheck className="size-3.5" aria-hidden="true" /> : <LockOpen className="size-3.5" aria-hidden="true" />}
          {lockState.enabled ? t('已开启') : t('未开启')}
        </Badge>

        {!lockState.enabled && mode === 'idle' && <Button variant="outline" size="sm" type="button" onClick={() => resetForm('enable')}>
          <Lock className="size-3.5" aria-hidden="true" />{t('开启密码保护')}
        </Button>}

        {lockState.enabled && mode === 'idle' && <>
          <Button variant="outline" size="sm" type="button" disabled={busy} onClick={() => void lockNow(false)}>
            {busy ? <LoaderCircle className="size-3.5 animate-spin" aria-hidden="true" /> : <Lock className="size-3.5" aria-hidden="true" />}
            {t('立即锁定')}
          </Button>
          <Button variant="outline" size="sm" type="button" disabled={busy} onClick={() => void lockNow(true)}>
            {t('锁定全部设备')}
          </Button>
          <Button variant="ghost" size="sm" type="button" disabled={busy} onClick={() => resetForm('change')}>
            <KeyRound className="size-3.5" aria-hidden="true" />{t('修改密码')}
          </Button>
          <Button variant="ghost" size="sm" type="button" disabled={busy} onClick={() => resetForm('disable')}>
            {t('关闭保护')}
          </Button>
        </>}
      </div>

      {mode !== 'idle' && <form className="flex w-full max-w-md flex-col gap-3 rounded-lg border border-border/70 bg-muted/25 p-3" onSubmit={submitForm} noValidate>
        {(mode === 'change' || mode === 'disable') && <div className="flex flex-col gap-1.5">
          <Label htmlFor="access-lock-current">{t('当前密码')}</Label>
          <Input
            id="access-lock-current"
            type="password"
            autoComplete="current-password"
            value={currentPassword}
            disabled={busy}
            onChange={event => setCurrentPassword(event.target.value)}
          />
        </div>}

        {(mode === 'enable' || mode === 'change') && <>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="access-lock-new">{t('新密码')}</Label>
            <Input
              id="access-lock-new"
              type="password"
              autoComplete="new-password"
              value={newPassword}
              disabled={busy}
              onChange={event => setNewPassword(event.target.value)}
            />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="access-lock-confirm">{t('确认密码')}</Label>
            <Input
              id="access-lock-confirm"
              type="password"
              autoComplete="new-password"
              value={confirmPassword}
              disabled={busy}
              onChange={event => setConfirmPassword(event.target.value)}
            />
          </div>
        </>}

        <div className="flex items-center gap-2 pt-1">
          <Button type="submit" size="sm" disabled={busy}>
            {busy && <LoaderCircle className="size-3.5 animate-spin" aria-hidden="true" />}
            {mode === 'enable' ? t('保存并开启') : mode === 'change' ? t('更新密码') : t('确认关闭')}
          </Button>
          <Button type="button" variant="ghost" size="sm" disabled={busy} onClick={() => resetForm('idle')}>
            {t('取消')}
          </Button>
        </div>
      </form>}
    </div>
  </SettingsRow>;
}
