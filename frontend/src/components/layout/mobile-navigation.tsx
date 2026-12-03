'use client';

import { useState } from 'react';
import { Dialog as DialogPrimitive } from '@base-ui/react/dialog';
import { PanelLeft, Plus, X } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Dialog, DialogClose, DialogOverlay, DialogPortal, DialogTitle, DialogTrigger } from '@/components/ui/dialog';
import { ConversationList } from './conversation-list';
import { SettingsMenu } from './settings-menu';
import { useNewConversation } from './use-new-conversation';

export function MobileNavigation() {
  const [open, setOpen] = useState(false);
  const close = () => setOpen(false);
  const { newDisabled, onCurrentMessageStateChange, handleNewConversation } = useNewConversation(close);

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <header className="tripilot-mobile-navigation flex shrink-0 items-center gap-2 border-b border-border px-3">
        <DialogTrigger aria-label="打开会话菜单" className="flex h-12 shrink-0 items-center gap-2 rounded-xl px-2 text-sm font-semibold text-primary hover:bg-muted">
          <PanelLeft aria-hidden="true" className="size-5" strokeWidth={1.75} />
          会话
        </DialogTrigger>
        <span className="tripilot-mobile-brand text-lg font-bold tracking-tight text-foreground">Tripilot</span>
      </header>
      <DialogPortal>
        <DialogOverlay className="bg-slate-950/30 supports-backdrop-filter:backdrop-blur-[2px]" />
        <DialogPrimitive.Popup className="tripilot-mobile-menu fixed left-0 z-50 w-4/5 max-w-88 rounded-r-3xl border-r bg-card shadow-xl outline-none transition-transform duration-200 data-starting-style:-translate-x-full data-ending-style:-translate-x-full motion-reduce:transition-none">
          <div className="flex h-full min-h-0 flex-col gap-5 px-4 pb-2">
            <div className="flex items-center justify-between">
              <DialogTitle className="text-xl font-bold"><span className="sr-only">会话菜单</span><span aria-hidden="true">会话</span></DialogTitle>
              <DialogClose className="flex size-11 items-center justify-center rounded-full bg-muted text-muted-foreground hover:bg-accent" aria-label="关闭会话菜单">
                <X aria-hidden="true" className="size-5" />
              </DialogClose>
            </div>
            <Button className="min-h-11 rounded-xl font-semibold shadow-sm" disabled={newDisabled} onClick={handleNewConversation}>
              <Plus aria-hidden="true" /> 新建规划
            </Button>
            <div className="flex min-h-0 flex-1 flex-col gap-2">
              <h2 className="px-2 text-sm font-semibold text-muted-foreground">历史会话</h2>
              <div className="min-h-0 flex-1">
                <ConversationList emptyMessage="发送第一条旅行需求后，会话会显示在这里" onCurrentMessageStateChange={onCurrentMessageStateChange} onNavigate={close} />
              </div>
            </div>
            <div className="border-t border-border pt-2">
              <SettingsMenu showLabel />
            </div>
          </div>
        </DialogPrimitive.Popup>
      </DialogPortal>
    </Dialog>
  );
}
