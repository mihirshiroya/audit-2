import * as DropdownMenu from '@radix-ui/react-dropdown-menu';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Bell } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { assistantKeys, notificationsApi, type Notification } from '../../api/assistant';
import { formatDateTime } from '../../lib/format';
import { cn } from '@/lib/utils';
import { Button } from '../primitives/button';

const LEVEL_DOT: Record<Notification['level'], string> = {
  info: 'bg-primary',
  warning: 'bg-risk-medium',
  critical: 'bg-risk-high',
};

export function NotificationsMenu() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const inbox = useQuery({
    queryKey: assistantKeys.notifications,
    queryFn: ({ signal }) => notificationsApi.list(signal),
    refetchInterval: 60_000,
  });
  const refresh = () => void queryClient.invalidateQueries({ queryKey: assistantKeys.notifications });
  const read = useMutation({ mutationFn: notificationsApi.read, onSuccess: refresh });
  const readAll = useMutation({ mutationFn: notificationsApi.readAll, onSuccess: refresh });
  const unread = inbox.data?.unread ?? 0;

  return (
    <DropdownMenu.Root>
      <DropdownMenu.Trigger asChild>
        <Button type="button" variant="ghost" size="icon" className="relative" aria-label={unread ? `Notifications, ${unread} unread` : 'Notifications'}>
          <Bell aria-hidden="true" />
          {unread > 0 && (
            <span aria-hidden="true" className="absolute top-1.5 right-1.5 grid min-w-4 place-items-center rounded-full bg-risk-high px-1 text-[10px] leading-4 font-semibold text-primary-foreground">
              {unread > 9 ? '9+' : unread}
            </span>
          )}
        </Button>
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content align="end" sideOffset={8} className="z-50 w-80 max-w-[calc(100vw-2rem)] rounded-lg border border-border bg-popover p-1 text-popover-foreground shadow-lg">
          <div className="flex items-center justify-between px-3 py-2">
            <DropdownMenu.Label className="text-sm font-semibold">Notifications</DropdownMenu.Label>
            {unread > 0 && (
              <button type="button" className="text-xs font-medium text-primary hover:underline" onClick={() => readAll.mutate()} disabled={readAll.isPending}>
                Mark all read
              </button>
            )}
          </div>
          <DropdownMenu.Separator className="mx-2 my-1 h-px bg-border" />
          <div className="max-h-96 overflow-y-auto">
            {inbox.isError && <p className="px-3 py-4 text-sm text-muted-foreground">Unable to load notifications.</p>}
            {inbox.data && inbox.data.items.length === 0 && (
              <p className="px-3 py-4 text-sm text-muted-foreground">Scheduled checks will notify you here.</p>
            )}
            {inbox.data?.items.map(item => (
              <DropdownMenu.Item
                key={item.id}
                className="grid cursor-pointer grid-cols-[0.5rem_minmax(0,1fr)] gap-x-3 gap-y-0.5 rounded-sm px-3 py-2 outline-none data-highlighted:bg-muted"
                onSelect={() => {
                  if (!item.readAt) read.mutate(item.id);
                  if (item.link) navigate(item.link);
                }}
              >
                <span aria-hidden="true" className={cn('mt-1.5 size-2 rounded-full', item.readAt ? 'bg-border' : LEVEL_DOT[item.level])} />
                <span className={cn('text-sm', !item.readAt && 'font-semibold')}>
                  {item.title}{!item.readAt && <span className="sr-only"> (unread)</span>}
                </span>
                {item.body && <span className="col-start-2 line-clamp-2 text-xs text-muted-foreground">{item.body}</span>}
                <span className="col-start-2 text-[11px] text-muted-foreground">{formatDateTime(item.createdAt)}</span>
              </DropdownMenu.Item>
            ))}
          </div>
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}
