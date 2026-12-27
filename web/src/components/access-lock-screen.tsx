import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Eye, EyeOff, LoaderCircle, Lock } from 'lucide-react';
import { unlockAccess } from '../controllers/access-lock.mjs';
import { t, tr } from '../i18n/index.mjs';
import { Button } from './ui/button';
import { Card } from './ui/card';
import { Input } from './ui/input';
import { Label } from './ui/label';

export function AccessLockScreen() {
  const [password, setPassword] = useState('');
  const [revealed, setRevealed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [cooldown, setCooldown] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    inputRef.current?.focus();
  }, []);

  useEffect(() => {
    if (cooldown <= 0) return;
    const timer = window.setInterval(() => {
      setCooldown(value => (value <= 1 ? 0 : value - 1));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [cooldown > 0]);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (busy || cooldown > 0) return;
    if (!password) {
      setError(t('请输入访问密码。'));
      inputRef.current?.focus();
      return;
    }
    setBusy(true);
    setError('');
    try {
      await unlockAccess(password);
      setPassword('');
    } catch (failure: any) {
      if (failure?.retryAfter) {
        setCooldown(failure.retryAfter);
        setError('');
      } else {
        setError(failure instanceof Error ? failure.message : String(failure));
      }
      setPassword('');
      requestAnimationFrame(() => inputRef.current?.focus());
    } finally {
      setBusy(false);
    }
  };

  const statusError = cooldown > 0 ? tr`密码尝试次数过多，请 ${cooldown} 秒后再试。` : error;

  return <main className="flex min-h-dvh items-center justify-center bg-background p-4 text-foreground">
    <Card className="w-full max-w-sm gap-5 p-6 shadow-lg" data-access-lock-screen="">
      <div className="flex flex-col items-center gap-2 text-center">
        <span className="grid size-11 place-items-center overflow-hidden rounded-xl bg-primary" aria-hidden="true">
          <img className="block size-full" src={`${import.meta.env.BASE_URL}icons/pictide.svg?v=wave-v1`} alt="" />
        </span>
        <div className="space-y-1">
          <h1 className="text-lg font-semibold tracking-tight">Pictide</h1>
          <p className="text-sm text-muted-foreground">{t('页面已加密保护，请输入密码以继续。')}</p>
        </div>
      </div>

      <form className="flex flex-col gap-4" onSubmit={submit} noValidate>
        <div className="flex flex-col gap-2">
          <Label htmlFor="access-lock-password">{t('访问密码')}</Label>
          <div className="relative flex items-center">
            <Input
              ref={inputRef}
              id="access-lock-password"
              type={revealed ? 'text' : 'password'}
              autoComplete="current-password"
              value={password}
              disabled={busy || cooldown > 0}
              placeholder={t('输入访问密码')}
              className="pr-9"
              onChange={event => {
                setPassword(event.target.value);
                if (error) setError('');
              }}
            />
            <Button
              type="button"
              variant="ghost"
              size="icon-sm"
              className="absolute right-1 text-muted-foreground"
              aria-label={revealed ? t('隐藏密码') : t('显示密码')}
              onClick={() => setRevealed(value => !value)}
              tabIndex={-1}
            >
              {revealed ? <EyeOff className="size-4" aria-hidden="true" /> : <Eye className="size-4" aria-hidden="true" />}
            </Button>
          </div>
          {statusError && <p role="alert" className="text-sm text-destructive">{statusError}</p>}
        </div>

        <Button type="submit" className="w-full" disabled={busy || cooldown > 0}>
          {busy ? <LoaderCircle className="size-4 animate-spin" aria-hidden="true" /> : <Lock className="size-4" aria-hidden="true" />}
          {busy ? t('正在验证…') : t('解锁')}
        </Button>
      </form>
    </Card>
  </main>;
}
