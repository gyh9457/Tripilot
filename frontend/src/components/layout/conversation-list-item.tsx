// frontend/src/components/layout/conversation-list-item.tsx
'use client';

import { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { MapPin, MessageSquare, MoreVertical, Pencil, Trash2 } from 'lucide-react';
import { api } from '@/lib/api';
import { formatListDate } from '@/lib/conversations';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogTitle,
} from '@/components/ui/dialog';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';

interface ConversationListItemProps {
  id: string;
  title: string;
  updatedAt: string;
  selected: boolean;
  hasTrip: boolean;
  onRenamed?: (id: string, title: string) => void;
  onDeleted?: (id: string) => void;
  onNavigate?: () => void;
}

// conversation-list-ui：列表项视觉与「已生成行程」标记，并补「重命名 / 删除」操作入口
// （conversation-item-actions，对齐画布 conversation-list-item `167:1` 的 kebabIcon 与 conversation-item-menu `183:5`）。
// 主点击区为进入会话的 Link，右端绝对定位一个 hover 显隐的 kebab，与 Link 平级互不嵌套；
// 点开菜单含「重命名」（就地输入框）与「删除」（确认对话框）。
export function ConversationListItem({
  id,
  title,
  updatedAt,
  selected,
  hasTrip,
  onRenamed,
  onDeleted,
  onNavigate,
}: ConversationListItemProps) {
  const [menuOpen, setMenuOpen] = useState(false);
  const [editing, setEditing] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [draft, setDraft] = useState(title);
  const editingRef = useRef(false);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (editing) {
      inputRef.current?.focus();
      inputRef.current?.select();
    }
  }, [editing]);

  function startRename() {
    setMenuOpen(false);
    setDraft(title);
    editingRef.current = true;
    setEditing(true);
  }

  function commitRename() {
    if (!editingRef.current) return; // 防止 Enter 提交后 onBlur 二次触发
    editingRef.current = false;
    setEditing(false);
    const next = draft.trim();
    if (!next || next === title) return; // 空或不变则直接退出，不发请求
    api.conversations
      .rename(id, next)
      .then(() => onRenamed?.(id, next))
      .catch(() => {});
  }

  function cancelRename() {
    editingRef.current = false;
    setEditing(false);
    setDraft(title);
  }

  function handleKeyDown(e: React.KeyboardEvent<HTMLInputElement>) {
    if (e.key === 'Enter') {
      e.preventDefault();
      commitRename();
    } else if (e.key === 'Escape') {
      e.preventDefault();
      cancelRename();
    }
  }

  async function confirmDelete() {
    setDeleteOpen(false);
    try {
      await api.conversations.delete(id);
      onDeleted?.(id);
    } catch {
      // 删除失败不改动列表，由用户重试
    }
  }

  if (editing) {
    return (
      <div className="flex items-center px-3 py-2">
        <Input
          ref={inputRef}
          value={draft}
          aria-label="重命名会话"
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={handleKeyDown}
          onBlur={commitRename}
          className="h-7"
        />
      </div>
    );
  }

  return (
    <div className="group relative flex items-center">
      <Link
        href={`/conversations/${id}`}
        onNavigate={onNavigate}
        onClick={(e) => {
          // 已在当前会话（selected）：点击不得触发导航/重载，保持右侧视图不动。
          // 例外：只读行程视图态（?readonly=1）下，列表项 href 不含 readonly，点击即返回续聊态，
          // 必须放行——否则从「查看行程」进入后点当前会话无反应，出不去只读。
          // 在事件回调内读 location，避开 useSearchParams 的 Suspense 边界要求（侧边栏无该边界）。
          if (selected && !window.location.search.includes('readonly=1')) {
            e.preventDefault();
            onNavigate?.();
          }
        }}
        aria-current={selected ? 'page' : undefined}
        className={`flex min-w-0 flex-1 items-center gap-2 rounded-sm py-2 pl-3 pr-10 text-[14px] font-sans transition-colors max-md:min-h-14 max-md:gap-3 max-md:rounded-xl max-md:pr-12 ${
          selected ? 'bg-primary-soft text-primary' : 'text-foreground hover:bg-muted'
        }`}
      >
        <span aria-hidden="true" className="grid size-8 shrink-0 place-items-center rounded-lg border bg-card text-primary md:hidden">
          {hasTrip ? <MapPin className="size-4" /> : <MessageSquare className="size-4" />}
        </span>
        <div className="min-w-0 flex-1">
          <div className="truncate max-md:font-medium">{title}</div>
          <div className="flex items-center gap-2 max-md:flex-wrap max-md:gap-x-1.5 max-md:gap-y-0">
            <span className="shrink-0 text-[12px] text-muted-foreground">
              {formatListDate(updatedAt)}
            </span>
            {hasTrip && (
              <span className="shrink-0 rounded-full bg-primary-soft px-2 py-0.5 text-[12px] text-primary">
                已生成行程
              </span>
            )}
          </div>
        </div>
      </Link>

      <DropdownMenu open={menuOpen} onOpenChange={setMenuOpen}>
        <DropdownMenuTrigger
          render={
            <button
              type="button"
              aria-label="会话操作"
            className={`absolute right-2 z-10 flex h-7 w-7 shrink-0 items-center justify-center rounded-sm text-muted-foreground transition-opacity max-md:h-11 max-md:w-9 ${
                menuOpen ? 'opacity-100' : 'opacity-0 group-hover:opacity-100 focus-visible:opacity-100 pointer-coarse:opacity-100 max-md:opacity-100'
              }`}
            />
          }
        >
          <MoreVertical className="h-4 w-4" />
        </DropdownMenuTrigger>

        <DropdownMenuContent side="bottom" align="end" sideOffset={4} style={{ width: 140 }}>
          <DropdownMenuItem className="hover:cursor-pointer" onClick={startRename}>
            <Pencil className="h-4 w-4" />
            重命名
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuItem
            variant="destructive"
            className="hover:cursor-pointer data-[variant=destructive]:text-[#D64545] data-[variant=destructive]:focus:text-[#D64545] data-[variant=destructive]:*:[svg]:text-[#D64545]"
            onClick={() => setDeleteOpen(true)}
          >
            <Trash2 className="h-4 w-4" />
            删除
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>

      <Dialog open={deleteOpen} onOpenChange={setDeleteOpen}>
        <DialogContent>
          <DialogTitle>删除会话</DialogTitle>
          <DialogDescription>删除后无法恢复，会话内的对话记录将一并移除。</DialogDescription>
          <DialogFooter>
            <Button variant="outline" onClick={() => setDeleteOpen(false)}>
              取消
            </Button>
            <Button variant="destructive" onClick={() => void confirmDelete()}>
              删除
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
