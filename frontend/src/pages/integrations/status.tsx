import { AlertTriangle, CheckCircle2, CircleDashed, FlaskConical, Settings2 } from 'lucide-react'
import type { ReactNode } from 'react'
import { cx } from '../../components/ui'

export type IntegrationStatusKey = 'connected' | 'simulated' | 'needs_configuration' | 'not_connected' | 'error'

interface StatusLook {
  label: string
  /** One line that says what the status means for the data. */
  meaning: string
  className: string
  icon: ReactNode
}

const LOOKS: Record<IntegrationStatusKey, StatusLook> = {
  connected: {
    label: 'Connected',
    meaning: 'A real connection was checked and answered.',
    className: 'border-ok/30 bg-ok-soft text-ok',
    icon: <CheckCircle2 className="h-3.5 w-3.5" aria-hidden />,
  },
  simulated: {
    label: 'Simulated',
    meaning: 'Demo simulator only. Nothing is connected; its records are fixtures labelled Simulated.',
    className: 'sim-hatch border-dashed border-sim/50 text-sim',
    icon: <FlaskConical className="h-3.5 w-3.5" aria-hidden />,
  },
  needs_configuration: {
    label: 'Needs configuration',
    meaning: 'Settings are missing or were refused. Nothing is connected.',
    className: 'border-warn/30 bg-warn-soft text-warn',
    icon: <Settings2 className="h-3.5 w-3.5" aria-hidden />,
  },
  not_connected: {
    label: 'Not connected',
    meaning: 'No connection and no simulator.',
    className: 'border-line-strong bg-sunken text-fg-2',
    icon: <CircleDashed className="h-3.5 w-3.5" aria-hidden />,
  },
  error: {
    label: 'Error',
    meaning: 'The last connection check or synchronisation failed.',
    className: 'border-danger/30 bg-danger-soft text-danger',
    icon: <AlertTriangle className="h-3.5 w-3.5" aria-hidden />,
  },
}

export function statusLook(status: string): StatusLook {
  return LOOKS[status as IntegrationStatusKey] ?? { label: status.replace(/_/g, ' '), meaning: '', className: 'border-line-strong bg-sunken text-fg-2', icon: <CircleDashed className="h-3.5 w-3.5" aria-hidden /> }
}

/**
 * The five connector states, each with its own word, icon, colour and border style, so that a simulator
 * (dashed, hatched amber, flask) can never be read as a live connection (solid green, tick).
 */
export function IntegrationStatus({ status, className }: { status: string; className?: string }) {
  const look = statusLook(status)
  return (
    <span
      data-testid="integration-status"
      data-status={status}
      title={look.meaning}
      className={cx('inline-flex items-center gap-1 whitespace-nowrap rounded border px-1.5 py-0.5 text-2xs font-semibold leading-4', look.className, className)}
    >
      {look.icon}
      {look.label}
    </span>
  )
}
