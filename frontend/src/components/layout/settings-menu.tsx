// frontend/src/components/layout/settings-menu.tsx
'use client';

import { useState } from 'react';
import { Settings, LogOut } from 'lucide-react';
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
// 菜单宽 180 用 inline style 覆盖 anchor 宽度；菜单项 hover 显示 pointer 光标。
// 退出登录用 variant="destructive"（自动排除非 destructive 变体在 focus 时把子孙文字压成深色的规则、
// 并带浅红 hover 底），再将其颜色覆盖回画布红 #E5484D（不走项目 token #D64545，按「重实还原」决策），
// 从而保证正常态与 hover/focus 态文字与图标均保持 #E5484D。
export function SettingsMenu() {
  const { logout } = useAuth();
  const [dialogOpen, setDialogOpen] = useState(false);

  return (
    <>
      <DropdownMenu>
        <DropdownMenuTrigger
          render={
            <button
              type="button"
              aria-label="设置"
              className="ml-auto flex h-7 w-7 shrink-0 items-center justify-center text-muted-foreground"
            />
          }
        >
          <Settings className="h-6 w-6" />
        </DropdownMenuTrigger>

        <DropdownMenuContent side="top" align="end" sideOffset={8} style={{ width: 180 }}>
          <DropdownMenuItem className="hover:cursor-pointer" onClick={() => setDialogOpen(true)}>
            <Settings className="h-4 w-4" />
            系统设置
          </DropdownMenuItem>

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
