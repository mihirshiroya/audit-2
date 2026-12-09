import { useRef, useState } from 'react';
import type { ReactElement } from 'react';
import * as AlertDialog from '@radix-ui/react-alert-dialog';
import { Button } from '../primitives/button';

interface ConfirmDialogProps {
  trigger: ReactElement;
  title: string;
  description: string;
  confirmLabel?: string;
  destructive?: boolean;
  onConfirm: () => void | Promise<void>;
}

export function ConfirmDialog({
  trigger,
  title,
  description,
  confirmLabel = 'Confirm',
  destructive = false,
  onConfirm,
}: ConfirmDialogProps) {
  const [open, setOpen] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState('');
  const inFlight = useRef(false);

  const handleConfirm = async () => {
    if (inFlight.current) return;

    inFlight.current = true;
    setIsSaving(true);
    setError('');
    try {
      await onConfirm();
      setOpen(false);
    } catch {
      setError('The action failed. Try again.');
    } finally {
      inFlight.current = false;
      setIsSaving(false);
    }
  };

  return (
    <AlertDialog.Root
      open={open}
      onOpenChange={(nextOpen) => {
        if (inFlight.current) return;
        setOpen(nextOpen);
        setError('');
      }}
    >
      <AlertDialog.Trigger asChild>{trigger}</AlertDialog.Trigger>
      <AlertDialog.Portal>
        <AlertDialog.Overlay className="fixed inset-0 z-50 bg-black/45" />
        <AlertDialog.Content
          aria-busy={isSaving}
          className="fixed left-1/2 top-1/2 z-50 w-[calc(100%-2rem)] max-w-md -translate-x-1/2 -translate-y-1/2 rounded-xl border border-border bg-card p-6 text-foreground shadow-xl outline-none"
        >
          <AlertDialog.Title className="text-lg font-semibold">{title}</AlertDialog.Title>
          <AlertDialog.Description className="mt-2 text-sm leading-relaxed text-muted-foreground">
            {description}
          </AlertDialog.Description>
          {error && <p role="alert" className="mt-3 text-sm text-destructive">{error}</p>}
          <div className="mt-6 flex flex-wrap justify-end gap-2">
            <AlertDialog.Cancel asChild>
              <Button type="button" variant="outline" disabled={isSaving}>Cancel</Button>
            </AlertDialog.Cancel>
            <Button
              type="button"
              variant={destructive ? 'destructive' : 'default'}
              disabled={isSaving}
              onClick={handleConfirm}
            >
              {isSaving ? 'Working…' : confirmLabel}
            </Button>
          </div>
        </AlertDialog.Content>
      </AlertDialog.Portal>
    </AlertDialog.Root>
  );
}
