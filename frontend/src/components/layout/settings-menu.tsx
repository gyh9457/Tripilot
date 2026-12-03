// frontend/src/components/layout/settings-menu.tsx
'use client';

import { useRef, useState } from 'react';
import Link from 'next/link';
import { Settings, LogOut } from 'lucide-react';
import { api, type ModelUsage } from '@/lib/api';
import { accessErrorMessage, localRecoveryTime } from '@/lib/access-errors';
import { useAuth } from '@/lib/auth-context';
import {
  DropdownMenu,
  DropdownMenuTrigger,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
} from '@/components/ui/dropdown-menu';
import { SettingsDialog } from './settings-dialog';

// settings-menu 2：侧边栏设置图标的下拉菜单（画布「13. 设置菜单」）。
// 复用 components/ui/dropdown-menu（Base UI）：Trigger 用 render 包自定义按钮避免嵌套 button；
// 菜单宽 280 用 inline style 覆盖 anchor 宽度以容纳个人用量；菜单项 hover 显示 pointer 光标。
// 退出登录用 variant="destructive"（自动排除非 destructive 变体在 focus 时把子孙文字压成深色的规则、
// 并带浅红 hover 底），再将其颜色覆盖回画布红 #E5484D（不走项目 token #D64545，按「重实还原」决策），
// 从而保证正常态与 hover/focus 态文字与图标均保持 #E5484D。
export function SettingsMenu({ showLabel = false }: { showLabel?: boolean } = {}) {
  const { logout, user } = useAuth();
  const [evalAllowed, setEvalAllowed] = useState<string | null>(null);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [usage, setUsage] = useState<ModelUsage | null>(null);
  const [usageError, setUsageError] = useState('');
  const menuEpoch = useRef(0);
  const onOpenChange = (open: boolean) => {
    const epoch = ++menuEpoch.current;
    if (!open) return;
    setEvalAllowed(null);
    void Promise.resolve().then(() => api.knowledgeEvals.access()).then(({ allowed }) => {
      if (menuEpoch.current === epoch) setEvalAllowed(allowed ? user?.id ?? null : null);
    }).catch(() => { if (menuEpoch.current === epoch) setEvalAllowed(null); });
    setUsage(null);
    setUsageError('');
    void api.usage
      .me()
      .then((value) => {
        if (menuEpoch.current === epoch) setUsage(value);
      })
      .catch((error) => {
        if (menuEpoch.current === epoch) setUsageError(accessErrorMessage(error));
      });
  };

  return (
    <>
      <DropdownMenu onOpenChange={onOpenChange}>
        <DropdownMenuTrigger
          render={
            <button
              type="button"
              aria-label="设置"
              className={showLabel
                ? 'flex min-h-11 w-full items-center gap-2 rounded-lg px-2 text-sm hover:bg-background/60'
                : 'ml-auto flex h-7 w-7 shrink-0 items-center justify-center text-muted-foreground'}
            />
          }
        >
          <Settings aria-hidden="true" className={showLabel ? 'size-5' : 'size-6'} />
          {showLabel && '设置'}
        </DropdownMenuTrigger>

        <DropdownMenuContent
          side="top"
          align="end"
          sideOffset={8}
          style={{ width: 280, maxWidth: 'calc(100vw - 24px)' }}
        >
          <div data-testid="model-usage" className="px-2 py-2 text-xs leading-5 whitespace-normal">
            <p className="font-medium">今日模型调用额度</p>
            {usage ? (
              <>
                <p>
                  已用 {usage.used} / {usage.limit} · 剩余 {usage.remaining}
                </p>
                <p data-testid="usage-reset-time">
                  恢复时间：{localRecoveryTime(usage.reset_at)}（本地时间）
                </p>
                <p className="text-muted-foreground">按模型请求计数，生成过程中也可能用尽。</p>
              </>
            ) : (
              <p>{usageError || '正在读取用量…'}</p>
            )}
          </div>
          <DropdownMenuSeparator />
          <DropdownMenuItem className="hover:cursor-pointer" onClick={() => setDialogOpen(true)}>
            <Settings className="h-4 w-4" />
            系统设置
          </DropdownMenuItem>

          {user && evalAllowed === user.id && <DropdownMenuItem render={<Link href="/internal/knowledge-evals" />}>旅行知识评测</DropdownMenuItem>}
          <DropdownMenuSeparator />

          <DropdownMenuItem
            variant="destructive"
            className="hover:cursor-pointer data-[variant=destructive]:text-[#E5484D] data-[variant=destructive]:focus:text-[#E5484D] data-[variant=destructive]:*:[svg]:text-[#E5484D]"
            onClick={() => {
              void logout();
            }}
          >
            <LogOut className="h-4 w-4" />
            退出登录
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>

      <SettingsDialog open={dialogOpen} onOpenChange={setDialogOpen} />
    </>
  );
}
