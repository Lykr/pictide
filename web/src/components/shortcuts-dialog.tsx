import { t } from "../i18n/index.mjs";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "./ui/dialog";

const SHORTCUTS: readonly [string, string][] = [
  ["← / →", "切换上一张 / 下一张图片"],
  ["↑ / ↓", "喜欢 / 不喜欢"],
  ["空格", "切换毛玻璃"],
  ["P", "播放 / 暂停漫游"],
  ["A", "展开 / 收起锚点"],
  ["R", "基于当前提示词重新生成"],
  ["I", "查看 / 关闭图片信息"],
  ["F", "进入 / 退出沉浸模式"],
  ["Shift + 点击", "喜欢页多选范围"],
  ["?", "显示 / 关闭快捷键"],
];

export function ShortcutsDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  return <Dialog open={open} onOpenChange={onOpenChange}>
    <DialogContent className="shortcuts-dialog max-w-sm" aria-describedby={undefined}
      onKeyDown={event => {
        if (!event.repeat && !event.ctrlKey && !event.altKey && !event.metaKey && event.key === "?") {
          event.preventDefault();
          onOpenChange(false);
        }
      }}>
      <DialogHeader>
        <DialogTitle>{t("快捷键")}</DialogTitle>
      </DialogHeader>
      <dl className="grid grid-cols-[auto_minmax(0,1fr)] items-center gap-x-4 gap-y-2.5 text-sm">
        {SHORTCUTS.map(([keys, label]) => <div key={keys} className="contents">
          <dt><kbd className="inline-flex min-w-7 items-center justify-center rounded-md border border-border bg-muted px-2 py-0.5 font-mono text-xs font-medium text-foreground">{t(keys)}</kbd></dt>
          <dd className="m-0 text-muted-foreground">{t(label)}</dd>
        </div>)}
      </dl>
    </DialogContent>
  </Dialog>;
}
