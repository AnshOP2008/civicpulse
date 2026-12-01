// "Past chats": earlier report conversations on this device. Open one to read it again, continue an unfinished one,
// or start a new chat.
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { CircleCheckBig, Clock3, MessageSquarePlus, Trash2 } from 'lucide-react';
import { Button } from '@/design/ui/button';
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from '@/design/ui/sheet';
import { useLangFormat } from '@/lib/i18n/useLangFormat';
import { cn } from '@/lib/utils';
import { deleteChat, listChats, type ChatHistoryEntry } from './history';

export function ChatHistorySheet({
  open,
  onOpenChange,
  currentId,
  onPick,
  onNew,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  currentId: string;
  onPick: (c: ChatHistoryEntry) => void;
  onNew: () => void;
}) {
  const { t } = useTranslation('citizen');
  const fmt = useLangFormat();
  const [items, setItems] = useState<ChatHistoryEntry[] | null>(null);
  useEffect(() => {
    if (!open) return;
    let alive = true;
    listChats().then((x) => alive && setItems(x));
    return () => {
      alive = false;
    };
  }, [open]);

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent side="right" className="flex w-full flex-col gap-0 p-0 sm:max-w-sm" data-testid="chat-history">
        <SheetHeader className="border-b p-4">
          <SheetTitle>{t('history.title')}</SheetTitle>
          <SheetDescription>{t('history.device_note')}</SheetDescription>
        </SheetHeader>
        <div className="p-3">
          <Button className="w-full" onClick={onNew} data-testid="history-new">
            <MessageSquarePlus className="size-4" aria-hidden />
            {t('history.new_chat')}
          </Button>
        </div>
        <ul className="flex-1 space-y-1 overflow-y-auto px-3 pb-4">
          {items?.length === 0 && <li className="text-muted-foreground px-1 py-6 text-center text-sm">{t('history.empty')}</li>}
          {items?.map((c) => (
            <li key={c.id} className="group relative">
              <button
                type="button"
                onClick={() => onPick(c)}
                className={cn(
                  'hover:bg-surface-2 w-full rounded-xl px-3 py-2.5 pe-10 text-start transition-colors',
                  c.id === currentId && 'bg-primary/10',
                )}
                data-testid="history-item"
              >
                <p className="line-clamp-2 text-sm font-medium" dir="auto">
                  {c.title}
                </p>
                <p className="text-muted-foreground mt-1 flex items-center gap-1.5 text-xs">
                  {c.status === 'filed' ? (
                    <CircleCheckBig className="text-success size-3.5" aria-hidden />
                  ) : (
                    <Clock3 className="size-3.5" aria-hidden />
                  )}
                  <span>
                    {c.status === 'filed'
                      ? t('history.filed_as', { id: c.grievance_ids.join(', ') })
                      : t(`history.status_${c.status}`)}
                  </span>
                  <span aria-hidden>·</span>
                  <span>{fmt.relative(c.updated_at)}</span>
                </p>
              </button>
              <button
                type="button"
                onClick={async () => {
                  await deleteChat(c.id);
                  setItems((x) => x?.filter((y) => y.id !== c.id) ?? null);
                }}
                className="text-muted-foreground hover:text-danger absolute end-1 top-2 grid size-8 place-items-center rounded-full opacity-70 hover:opacity-100"
                aria-label={t('history.delete')}
              >
                <Trash2 className="size-4" aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      </SheetContent>
    </Sheet>
  );
}
