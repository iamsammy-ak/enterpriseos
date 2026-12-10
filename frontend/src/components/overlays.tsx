import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { AlertTriangle, CheckCircle2, Info, X } from 'lucide-react'
import { Button, IconButton, cx } from './ui'

function useEscape(onClose: () => void, active = true) {
  useEffect(() => {
    if (!active) return
    const handler = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.stopPropagation()
        onClose()
      }
    }
    document.addEventListener('keydown', handler)
    return () => document.removeEventListener('keydown', handler)
  }, [onClose, active])
}

function useInitialFocus(ref: React.RefObject<HTMLElement>) {
  useEffect(() => {
    const node = ref.current
    if (!node) return
    const previous = document.activeElement as HTMLElement | null
    const target = node.querySelector<HTMLElement>('[data-autofocus], input:not([type=hidden]), select, textarea') ?? node
    target.focus({ preventScroll: true })
    return () => previous?.focus?.({ preventScroll: true })
  }, [ref])
}

/* ---------- Dialog ---------- */

export function Dialog({ title, description, onClose, children, footer, width = 520 }: { title: string; description?: ReactNode; onClose: () => void; children: ReactNode; footer?: ReactNode; width?: number }) {
  const ref = useRef<HTMLDivElement>(null)
  useEscape(onClose)
  useInitialFocus(ref)
  return createPortal(
    <div className="fixed inset-0 z-50 flex items-end justify-center p-0 sm:items-center sm:p-4">
      <div className="absolute inset-0 animate-fade-in bg-nav/45" onClick={onClose} aria-hidden />
      <div
        ref={ref}
        role="dialog"
        aria-modal="true"
        aria-label={title}
        tabIndex={-1}
        className="relative flex max-h-[92vh] w-full animate-pop-in flex-col rounded-t-xl border border-line bg-panel shadow-pop outline-none sm:rounded-xl"
        style={{ maxWidth: width }}
      >
        <div className="flex items-start justify-between gap-3 border-b border-line px-5 py-3.5">
          <div className="min-w-0">
            <h2 className="text-lg font-semibold text-fg">{title}</h2>
            {description ? <p className="mt-0.5 text-sm text-fg-2">{description}</p> : null}
          </div>
          <IconButton label="Close" onClick={onClose}>
            <X className="h-4 w-4" />
          </IconButton>
        </div>
        <div className="scroll-thin min-h-0 flex-1 overflow-y-auto px-5 py-4">{children}</div>
        {footer ? <div className="flex flex-wrap items-center justify-end gap-2 border-t border-line bg-bg/60 px-5 py-3">{footer}</div> : null}
      </div>
    </div>,
    document.body,
  )
}

/* ---------- Drawer ---------- */

export function Drawer({ title, subtitle, onClose, children, footer, width = 560, badge }: { title: ReactNode; subtitle?: ReactNode; onClose: () => void; children: ReactNode; footer?: ReactNode; width?: number; badge?: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null)
  useEscape(onClose)
  return createPortal(
    <div className="fixed inset-y-0 left-0 z-40 flex justify-end" style={{ right: 'var(--dock-offset, 0px)' }}>
      <div className="absolute inset-0 animate-fade-in bg-nav/30" onClick={onClose} aria-hidden />
      <aside
        ref={ref}
        role="dialog"
        aria-modal="true"
        aria-label={typeof title === 'string' ? title : 'Details'}
        className="relative flex h-full w-full animate-slide-in flex-col border-l border-line bg-panel shadow-drawer"
        style={{ maxWidth: width }}
      >
        <div className="flex items-start justify-between gap-3 border-b border-line px-5 py-3.5">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="break-words text-lg font-semibold text-fg">{title}</h2>
              {badge}
            </div>
            {subtitle ? <div className="mt-0.5 text-sm text-fg-2">{subtitle}</div> : null}
          </div>
          <IconButton label="Close" onClick={onClose} data-autofocus>
            <X className="h-4 w-4" />
          </IconButton>
        </div>
        <div className="scroll-thin min-h-0 flex-1 space-y-5 overflow-y-auto px-5 py-4">{children}</div>
        {footer ? <div className="flex flex-wrap items-center justify-end gap-2 border-t border-line bg-bg/60 px-5 py-3">{footer}</div> : null}
      </aside>
    </div>,
    document.body,
  )
}

export function DrawerSection({ title, children, actions }: { title: string; children: ReactNode; actions?: ReactNode }) {
  return (
    <section>
      <div className="mb-2 flex items-center justify-between gap-2">
        <h3 className="text-sm font-semibold text-fg">{title}</h3>
        {actions}
      </div>
      {children}
    </section>
  )
}

/* ---------- Popover menu ---------- */

export function Popover({ trigger, children, align = 'right', width = 240, className }: { trigger: (props: { open: boolean; toggle: () => void }) => ReactNode; children: (close: () => void) => ReactNode; align?: 'left' | 'right'; width?: number; className?: string }) {
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)
  const close = useCallback(() => setOpen(false), [])
  useEscape(close, open)
  useEffect(() => {
    if (!open) return
    const handler = (event: MouseEvent) => {
      if (ref.current && !ref.current.contains(event.target as Node)) setOpen(false)
    }
    document.addEventListener('mousedown', handler)
    return () => document.removeEventListener('mousedown', handler)
  }, [open])
  return (
    <div ref={ref} className={cx('relative', className)}>
      {trigger({ open, toggle: () => setOpen((v) => !v) })}
      {open ? (
        <div
          className={cx('absolute z-50 mt-1.5 max-w-[calc(100vw-24px)] animate-pop-in rounded-lg border border-line bg-panel shadow-pop', align === 'right' ? 'right-0' : 'left-0')}
          style={{ width }}
        >
          {children(close)}
        </div>
      ) : null}
    </div>
  )
}

export function MenuItem({ children, onClick, icon, danger, disabled, title }: { children: ReactNode; onClick?: () => void; icon?: ReactNode; danger?: boolean; disabled?: boolean; title?: string }) {
  return (
    <button
      type="button"
      role="menuitem"
      disabled={disabled}
      title={title}
      onClick={onClick}
      className={cx(
        'flex w-full items-center gap-2 px-3 py-1.5 text-left text-sm transition-colors disabled:cursor-not-allowed disabled:opacity-50',
        danger ? 'text-danger hover:bg-danger-soft' : 'text-fg hover:bg-sunken',
      )}
    >
      {icon ? <span className="shrink-0 text-fg-3">{icon}</span> : null}
      <span className="min-w-0 flex-1">{children}</span>
    </button>
  )
}

/* ---------- Toasts ---------- */

type ToastTone = 'success' | 'error' | 'info' | 'warning'
interface ToastItem {
  id: number
  tone: ToastTone
  title: string
  body?: string
}

const ToastContext = createContext<(tone: ToastTone, title: string, body?: string) => void>(() => {})

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([])
  const counter = useRef(0)
  const push = useCallback((tone: ToastTone, title: string, body?: string) => {
    const id = ++counter.current
    setItems((list) => [...list.slice(-3), { id, tone, title, body }])
    window.setTimeout(() => setItems((list) => list.filter((t) => t.id !== id)), tone === 'error' ? 9000 : 6000)
  }, [])
  const dismiss = (id: number) => setItems((list) => list.filter((t) => t.id !== id))
  return (
    <ToastContext.Provider value={push}>
      {children}
      {createPortal(
        <div className="pointer-events-none fixed bottom-4 right-4 z-[60] flex w-[min(380px,calc(100vw-32px))] flex-col gap-2" role="status" aria-live="polite">
          {items.map((item) => (
            <div key={item.id} className="pointer-events-auto flex animate-pop-in items-start gap-2.5 rounded-lg border border-line bg-panel p-3 shadow-pop">
              {item.tone === 'success' ? (
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-ok" />
              ) : item.tone === 'error' ? (
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-danger" />
              ) : item.tone === 'warning' ? (
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warn" />
              ) : (
                <Info className="mt-0.5 h-4 w-4 shrink-0 text-accent" />
              )}
              <div className="min-w-0 flex-1">
                <div className="text-sm font-medium text-fg">{item.title}</div>
                {item.body ? <div className="mt-0.5 break-words text-xs text-fg-2">{item.body}</div> : null}
              </div>
              <button type="button" aria-label="Dismiss" className="rounded p-0.5 text-fg-3 hover:bg-sunken hover:text-fg" onClick={() => dismiss(item.id)}>
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          ))}
        </div>,
        document.body,
      )}
    </ToastContext.Provider>
  )
}

export function useToast() {
  const push = useContext(ToastContext)
  return useMemo(
    () => ({
      success: (title: string, body?: string) => push('success', title, body),
      error: (title: string, body?: string) => push('error', title, body),
      info: (title: string, body?: string) => push('info', title, body),
      warning: (title: string, body?: string) => push('warning', title, body),
    }),
    [push],
  )
}

/* ---------- Confirm ---------- */

export function ConfirmDialog({ title, body, confirmLabel, danger, busy, onConfirm, onClose }: { title: string; body: ReactNode; confirmLabel: string; danger?: boolean; busy?: boolean; onConfirm: () => void; onClose: () => void }) {
  return (
    <Dialog
      title={title}
      onClose={onClose}
      width={440}
      footer={
        <>
          <Button onClick={onClose} disabled={busy}>
            Cancel
          </Button>
          <Button variant={danger ? 'danger' : 'primary'} onClick={onConfirm} loading={busy} data-autofocus>
            {confirmLabel}
          </Button>
        </>
      }
    >
      <div className="text-sm text-fg-2">{body}</div>
    </Dialog>
  )
}
