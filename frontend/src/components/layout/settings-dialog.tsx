// frontend/src/components/layout/settings-dialog.tsx
'use client';

import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogFooter,
  DialogClose,
} from '@/components/ui/dialog';
import { Button } from '@/components/ui/button';

interface SettingsDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

// settings-menu 3：系统设置模态弹窗（画布「8. 系统设置展开」）。
// 复用 components/ui/dialog（Base UI）：DialogContent 自带关闭「×」与遮罩点击关闭，
// 视觉走主题令牌（bg-popover / rounded-xl≈12 / sm:max-w-sm≈400 / 遮罩 bg-black/10），
// 已贴合画布；占位内容区用画布次表面 #EFF1F4 与文本 #8A8F95。
export function SettingsDialog({ open, onOpenChange }: SettingsDialogProps) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>系统设置</DialogTitle>
        </DialogHeader>

        {/* 占位内容区：352×140 圆角 8，文案「设置项待定（后续补充）」 */}
        <div className="flex h-[140px] w-full items-center justify-center rounded-lg bg-muted text-sm text-muted-foreground">
          设置项待定（后续补充）
        </div>

        {/* 取消 / 确定：确定为占位，点击仅关闭、不持久化 */}
        <DialogFooter>
          <DialogClose render={<Button variant="outline" />}>取消</DialogClose>
          <Button onClick={() => onOpenChange(false)}>确定</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
