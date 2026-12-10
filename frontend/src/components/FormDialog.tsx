import { useState, type ReactNode } from 'react'
import type { ActionOutcome } from '../api/types'
import { Dialog } from './overlays'
import { ErrorBanner, OutcomeBanner } from './Outcome'
import { Button, Field, Input, Select, Textarea, cx, type Option } from './ui'

export interface FieldSpec {
  name: string
  label: string
  type?: 'text' | 'number' | 'date' | 'select' | 'textarea' | 'email' | 'month'
  options?: Option[]
  placeholder?: string
  required?: boolean
  hint?: ReactNode
  /** Take the full row in the two-column grid. */
  wide?: boolean
  min?: number
  step?: string
  /** Hide the field depending on the other values. */
  when?: (values: Record<string, string>) => boolean
}

export type FormValues = Record<string, string>

export interface FormDialogProps {
  title: string
  description?: ReactNode
  fields: FieldSpec[]
  initial?: FormValues
  submitLabel: string
  /** Shown above the buttons, e.g. an honest note about what the action does not do. */
  note?: ReactNode
  busy?: boolean
  error?: unknown
  /** When set, the form is replaced by what the backend reported. */
  outcome?: ActionOutcome | null
  onSubmit: (values: FormValues) => void
  onClose: () => void
  width?: number
  children?: (values: FormValues, set: (name: string, value: string) => void) => ReactNode
}

export function numberOrUndefined(value: string | undefined): number | undefined {
  if (value === undefined || value.trim() === '') return undefined
  const n = Number(value)
  return Number.isNaN(n) ? undefined : n
}

export function textOrUndefined(value: string | undefined): string | undefined {
  return value && value.trim() ? value.trim() : undefined
}

/** A create or edit form in a dialog. Success is only shown after the backend answered. */
export function FormDialog({ title, description, fields, initial, submitLabel, note, busy, error, outcome, onSubmit, onClose, width = 560, children }: FormDialogProps) {
  const [values, setValues] = useState<FormValues>(initial ?? {})
  const [touched, setTouched] = useState(false)
  const set = (name: string, value: string) => setValues((v) => ({ ...v, [name]: value }))
  const visible = fields.filter((f) => !f.when || f.when(values))
  const missing = visible.filter((f) => f.required && !(values[f.name] ?? '').trim())

  if (outcome) {
    return (
      <Dialog
        title={title}
        onClose={onClose}
        width={width}
        footer={
          <Button variant="primary" onClick={onClose} data-autofocus>
            Done
          </Button>
        }
      >
        <OutcomeBanner outcome={outcome} />
      </Dialog>
    )
  }

  const submit = () => {
    setTouched(true)
    if (missing.length > 0) return
    onSubmit(values)
  }

  return (
    <Dialog
      title={title}
      description={description}
      onClose={onClose}
      width={width}
      footer={
        <>
          <Button onClick={onClose} disabled={busy}>
            Cancel
          </Button>
          <Button variant="primary" onClick={submit} loading={busy}>
            {submitLabel}
          </Button>
        </>
      }
    >
      <form
        className="space-y-3"
        onSubmit={(e) => {
          e.preventDefault()
          submit()
        }}
        noValidate
      >
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {visible.map((field) => {
            const value = values[field.name] ?? ''
            const fieldError = touched && field.required && !value.trim() ? `${field.label} is required` : null
            return (
              <Field key={field.name} label={field.label} hint={field.hint} error={fieldError} required={field.required} className={cx(field.wide || field.type === 'textarea' ? 'sm:col-span-2' : '')}>
                {field.type === 'select' ? (
                  <Select name={field.name} value={value} onChange={(e) => set(field.name, e.target.value)} options={field.options ?? []} placeholder={field.placeholder ?? 'Choose'} />
                ) : field.type === 'textarea' ? (
                  <Textarea name={field.name} value={value} onChange={(e) => set(field.name, e.target.value)} placeholder={field.placeholder} rows={3} />
                ) : (
                  <Input
                    name={field.name}
                    type={field.type ?? 'text'}
                    value={value}
                    onChange={(e) => set(field.name, e.target.value)}
                    placeholder={field.placeholder}
                    min={field.min}
                    step={field.step ?? (field.type === 'number' ? 'any' : undefined)}
                    inputMode={field.type === 'number' ? 'decimal' : undefined}
                  />
                )}
              </Field>
            )
          })}
        </div>
        {children ? children(values, set) : null}
        {note ? <div className="rounded-md border border-line bg-bg px-3 py-2 text-xs text-fg-2">{note}</div> : null}
        {error ? <ErrorBanner error={error} /> : null}
        <button type="submit" className="hidden" aria-hidden tabIndex={-1} />
      </form>
    </Dialog>
  )
}
