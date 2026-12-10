import { Keyboard } from "lucide-react";
import { useStudio } from "../../context/StudioContext";
import { Modal } from "../ui/Primitives";

const SHORTCUTS = [
  ["打开快捷指令面板", "⌘K / Ctrl+K"],
  ["保存当前页面修改或脚本", "⌘S / Ctrl+S"],
  ["上一条选题（审稿台）", "["],
  ["下一条选题（审稿台）", "]"],
  ["播放 / 暂停配音试听（审稿台）", "Space"],
  ["查看快捷键速查卡", "?"],
  ["关闭当前抽屉或浮层", "Esc"],
];

export function ShortcutsModal() {
  const { shortcutsOpen, setShortcutsOpen } = useStudio();
  return (
    <Modal
      open={shortcutsOpen}
      onClose={() => setShortcutsOpen(false)}
      title={
        <span className="inline-flex items-center gap-2">
          <Keyboard className="h-4 w-4 text-[var(--accent-text)]" />
          <span>键盘快捷键</span>
        </span>
      }
      maxWidth="max-w-[440px]"
    >
      <div className="divide-y divide-[var(--edge)] px-5 py-2">
        {SHORTCUTS.map(([label, keys]) => (
          <div key={label} className="flex items-center justify-between gap-4 py-2.5 text-[13px]">
            <span className="text-[var(--ink-2)]">{label}</span>
            <kbd className="rounded-md border border-[var(--edge-strong)] bg-[var(--surface-sub)] px-2 py-0.5 font-[var(--mono)] text-[11.5px] font-semibold text-[var(--ink)]">
              {keys}
            </kbd>
          </div>
        ))}
      </div>
    </Modal>
  );
}
