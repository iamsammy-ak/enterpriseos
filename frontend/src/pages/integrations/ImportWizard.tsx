import { useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, ArrowRight, Check, FileSpreadsheet, Lock, RotateCcw, Upload, Wand2 } from 'lucide-react'
import { api } from '../../api/client'
import type { ImportBatch, ImportPreview, ImportResult, Row, UndoResult } from '../../api/types'
import { fileSize, number } from '../../lib/format'
import { DataTable } from '../../components/DataTable'
import { ErrorBanner, useWrite } from '../../components/Outcome'
import { Dialog } from '../../components/overlays'
import { ErrorState, LoadingBlock } from '../../components/states'
import { Badge, Button, Note, Select, Stat, cx } from '../../components/ui'

export interface ImportField {
  key: string
  label: string
  required: boolean
}

export interface RecordTypeInfo {
  key: string
  label: string
  permission: string
  allowed: boolean
  natural_key?: string | null
  note?: string | null
  fields: ImportField[]
}

/** Where a record type's rows end up, for the link after an import. */
const TARGET_LINKS: Record<string, string> = {
  invoices: '/finance/invoices',
  expenses: '/finance/expenses',
  budgets: '/finance/budgets',
  employees: '/hr',
  suppliers: '/procurement/suppliers',
  purchase_orders: '/procurement/purchase-orders',
  customers: '/sales/customers',
}

const STEPS = ['Upload', 'Sheet and record type', 'Map columns', 'Validate', 'Result'] as const

function StepRail({ step }: { step: number }) {
  return (
    <ol className="flex flex-wrap items-center gap-x-1 gap-y-1 text-xs" data-testid="import-steps">
      {STEPS.map((name, index) => (
        <li key={name} className="flex items-center gap-1" aria-current={index === step ? 'step' : undefined}>
          <span
            className={cx(
              'flex h-5 w-5 items-center justify-center rounded-full border text-2xs font-semibold',
              index < step ? 'border-accent bg-accent text-white' : index === step ? 'border-accent bg-accent-soft text-accent-text' : 'border-line-strong text-fg-3',
            )}
          >
            {index < step ? <Check className="h-3 w-3" /> : index + 1}
          </span>
          <span className={cx(index === step ? 'font-medium text-fg' : 'text-fg-3')}>{name}</span>
          {index < STEPS.length - 1 ? <span className="mx-1 h-px w-4 bg-line-strong" aria-hidden /> : null}
        </li>
      ))}
    </ol>
  )
}

/* ---------- step 3: column mapping ---------- */

export interface MappingStepProps {
  fields: ImportField[]
  headers: string[]
  mapping: Record<string, string>
  suggested?: Record<string, string> | null
  sample?: Row[] | null
  onChange: (mapping: Record<string, string>) => void
}

/** One row per target field: which file column feeds it. Suggestions from the server are marked as such. */
export function MappingStep({ fields, headers, mapping, suggested, sample, onChange }: MappingStepProps) {
  const used = new Map<string, number>()
  for (const column of Object.values(mapping)) if (column) used.set(column, (used.get(column) ?? 0) + 1)
  const missing = fields.filter((f) => f.required && !mapping[f.key])
  const unmapped = headers.filter((h) => !used.has(h))
  const set = (key: string, column: string) => {
    const next = { ...mapping }
    if (column) next[key] = column
    else delete next[key]
    onChange(next)
  }
  const differs = suggested && JSON.stringify(suggested) !== JSON.stringify(mapping)
  return (
    <div className="space-y-3" data-testid="mapping-step">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-fg-2">Choose the file column for each field. Columns matched automatically are marked as suggested; check them before continuing.</p>
        {differs ? (
          <Button size="sm" icon={<Wand2 className="h-3.5 w-3.5" />} onClick={() => onChange({ ...(suggested ?? {}) })}>
            Use suggestions
          </Button>
        ) : null}
      </div>
      <div className="overflow-hidden rounded-md border border-line">
        <table className="w-full border-collapse text-sm">
          <thead>
            <tr className="border-b border-line bg-bg/70 text-left text-xs text-fg-3">
              <th scope="col" className="px-3 py-1.5 font-medium">
                Field
              </th>
              <th scope="col" className="px-3 py-1.5 font-medium">
                Column in the file
              </th>
              <th scope="col" className="hidden px-3 py-1.5 font-medium sm:table-cell">
                First values
              </th>
            </tr>
          </thead>
          <tbody>
            {fields.map((field) => {
              const column = mapping[field.key] ?? ''
              const isSuggested = Boolean(column) && suggested?.[field.key] === column
              const duplicate = Boolean(column) && (used.get(column) ?? 0) > 1
              const values = column ? (sample ?? []).map((row) => row[column]).filter((v) => v !== null && v !== undefined && v !== '').slice(0, 3) : []
              return (
                <tr key={field.key} className="border-b border-line/70 last:border-b-0" data-field={field.key}>
                  <th scope="row" className="px-3 py-1.5 text-left font-normal text-fg">
                    {field.label}
                    {field.required ? <span className="ml-1 text-xs text-danger">required</span> : null}
                  </th>
                  <td className="px-3 py-1.5">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <Select
                        aria-label={`Column for ${field.label}`}
                        className={cx('w-auto min-w-[11rem]', field.required && !column && 'border-danger')}
                        value={column}
                        onChange={(e) => set(field.key, e.target.value)}
                        options={headers.map((h) => ({ value: h, label: h }))}
                        placeholder="Not mapped"
                      />
                      {isSuggested ? <Badge tone="violet">Suggested</Badge> : null}
                      {duplicate ? <Badge tone="warn">Used twice</Badge> : null}
                    </div>
                  </td>
                  <td className="hidden px-3 py-1.5 text-xs text-fg-2 sm:table-cell">{values.length > 0 ? values.map(String).join(' · ') : <span className="text-fg-3">{'–'}</span>}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      {missing.length > 0 ? (
        <Note tone="warn" data-testid="mapping-missing">
          Required fields without a column: <span className="font-medium">{missing.map((f) => f.label).join(', ')}</span>. Rows cannot be imported until they are mapped.
        </Note>
      ) : null}
      {unmapped.length > 0 ? <p className="text-xs text-fg-3">Columns that will be ignored: {unmapped.join(', ')}</p> : null}
    </div>
  )
}

/* ---------- wizard ---------- */

export function ImportWizard({ batchId, onBatch, onClose }: { batchId: string | null; onBatch: (id: string) => void; onClose: () => void }) {
  const client = useQueryClient()
  const input = useRef<HTMLInputElement>(null)
  const [step, setStep] = useState(batchId ? 1 : 0)
  const [sheet, setSheet] = useState<string | null>(null)
  const [recordType, setRecordType] = useState<string | null>(null)
  const [mapping, setMapping] = useState<Record<string, string> | null>(null)
  const [suggested, setSuggested] = useState<Record<string, string> | null>(null)
  const [preview, setPreview] = useState<ImportPreview | null>(null)
  const [result, setResult] = useState<ImportResult | null>(null)
  const [undone, setUndone] = useState<UndoResult | null>(null)
  const [dragging, setDragging] = useState(false)

  const types = useQuery({ queryKey: ['/api/imports/record-types'], queryFn: () => api.get<RecordTypeInfo[]>('/api/imports/record-types'), staleTime: 60_000 })
  const batchQuery = useQuery({
    queryKey: ['/api/imports', batchId, sheet],
    queryFn: () => api.get<ImportBatch>(`/api/imports/${batchId}`, { sheet: sheet ?? undefined }),
    enabled: Boolean(batchId),
  })
  const batch = batchQuery.data

  // Take over the server's detection once per loaded batch (and again when the sheet changes).
  const seen = useRef<string>('')
  useEffect(() => {
    if (!batch) return
    const key = `${batch.id}|${batch.sheet}`
    if (seen.current === key) return
    seen.current = key
    setRecordType((current) => current ?? batch.record_type ?? null)
    setSuggested((batch.suggested_mapping ?? null) as Record<string, string> | null)
    setMapping(((batch.mapping && Object.keys(batch.mapping).length > 0 ? batch.mapping : batch.suggested_mapping) ?? {}) as Record<string, string>)
    if (batch.status === 'imported' || batch.status === 'undone') setStep(4)
  }, [batch])

  const upload = useWrite<File, ImportBatch>(
    (file) => {
      const form = new FormData()
      form.append('file', file)
      return api.upload<ImportBatch>('/api/imports', form)
    },
    {
      silent: true,
      onSuccess: (b) => {
        client.setQueryData(['/api/imports', b.id, null], b)
        onBatch(b.id)
        setStep(1)
      },
    },
  )

  const body = () => ({ record_type: recordType ?? undefined, mapping: mapping ?? undefined, sheet: (sheet ?? batch?.sheet) ?? undefined })
  const suggest = useWrite<string, ImportPreview>((type) => api.post<ImportPreview>(`/api/imports/${batchId}/preview`, { record_type: type, sheet: (sheet ?? batch?.sheet) ?? undefined }), {
    silent: true,
    onSuccess: (p) => {
      setSuggested(p.mapping as Record<string, string>)
      setMapping(p.mapping as Record<string, string>)
    },
  })
  const validate = useWrite<void, ImportPreview>(() => api.post<ImportPreview>(`/api/imports/${batchId}/preview`, body()), {
    silent: true,
    onSuccess: (p) => {
      setPreview(p)
      setStep(3)
    },
  })
  const commit = useWrite<void, ImportResult>(() => api.post<ImportResult>(`/api/imports/${batchId}/commit`, body()), {
    silent: true,
    onSuccess: (r) => {
      setResult(r)
      setStep(4)
    },
  })
  const undo = useWrite<void, UndoResult>(() => api.post<UndoResult>(`/api/imports/${batchId}/undo`), { silent: true, onSuccess: (u) => setUndone(u) })

  const typeInfo = useMemo(() => types.data?.find((t) => t.key === recordType) ?? null, [types.data, recordType])
  const headers = (batch?.headers ?? []) as string[]
  const fields = typeInfo?.fields ?? []
  const missingRequired = fields.filter((f) => f.required && !(mapping ?? {})[f.key])
  const finalBatch = undone?.batch ?? result?.batch ?? batch
  const target = TARGET_LINKS[finalBatch?.record_type ?? recordType ?? '']

  const pickType = (type: string) => {
    setRecordType(type)
    setPreview(null)
    if (batchId) suggest.mutate(type)
  }

  const footer = (
    <>
      {step > 0 && step < 4 ? (
        <Button
          icon={<ArrowLeft className="h-3.5 w-3.5" />}
          onClick={() => setStep(step === 1 ? 1 : step - 1)}
          disabled={step === 1 || validate.isPending || commit.isPending}
        >
          Back
        </Button>
      ) : null}
      <Button onClick={onClose}>{step === 4 ? 'Close' : 'Cancel'}</Button>
      {step === 1 ? (
        <Button variant="primary" disabled={!recordType || !typeInfo?.allowed || !batch} onClick={() => setStep(2)} data-testid="import-next">
          Map columns
          <ArrowRight className="h-3.5 w-3.5" />
        </Button>
      ) : null}
      {step === 2 ? (
        <Button variant="primary" loading={validate.isPending} disabled={missingRequired.length > 0} onClick={() => validate.mutate()} data-testid="import-validate">
          Validate rows
          <ArrowRight className="h-3.5 w-3.5" />
        </Button>
      ) : null}
      {step === 3 && preview ? (
        <Button variant="primary" loading={commit.isPending} disabled={!preview.can_import || preview.valid_rows === 0} onClick={() => commit.mutate()} data-testid="import-commit">
          Import {number(preview.valid_rows)} rows
        </Button>
      ) : null}
    </>
  )

  return (
    <Dialog title="Import data from a file" description="Excel (.xlsx) or CSV. Nothing is written until the last step, and an import can be undone." onClose={onClose} width={920} footer={footer}>
      <div className="space-y-4" data-testid="import-wizard">
        <StepRail step={step} />

        {step === 0 ? (
          <div>
            <button
              type="button"
              onClick={() => input.current?.click()}
              onDragOver={(e) => {
                e.preventDefault()
                setDragging(true)
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={(e) => {
                e.preventDefault()
                setDragging(false)
                const file = e.dataTransfer.files[0]
                if (file) upload.mutate(file)
              }}
              className={cx('flex w-full flex-col items-center justify-center gap-2 rounded-lg border-2 border-dashed px-4 py-10 text-center transition-colors', dragging ? 'border-accent bg-accent-soft' : 'border-line-strong bg-bg hover:border-accent/60')}
            >
              <Upload className="h-6 w-6 text-fg-3" aria-hidden />
              <span className="text-sm font-medium text-fg">{upload.isPending ? 'Reading the file…' : 'Choose a file or drop it here'}</span>
              <span className="text-xs text-fg-3">.xlsx or .csv. The file is staged on the server for mapping; no records are created yet.</span>
            </button>
            <input
              ref={input}
              type="file"
              accept=".xlsx,.csv,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
              className="sr-only"
              data-testid="import-file"
              aria-label="File to import"
              onChange={(e) => {
                const file = e.target.files?.[0]
                if (file) upload.mutate(file)
                e.target.value = ''
              }}
            />
            {upload.error ? <ErrorBanner error={upload.error} className="mt-3" /> : null}
          </div>
        ) : null}

        {step > 0 && batchQuery.isLoading ? <LoadingBlock rows={5} /> : null}
        {step > 0 && batchQuery.error ? <ErrorState error={batchQuery.error} onRetry={() => batchQuery.refetch()} /> : null}

        {step > 0 && batch ? (
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-md border border-line bg-bg px-3 py-2 text-sm">
            <FileSpreadsheet className="h-4 w-4 shrink-0 text-fg-3" aria-hidden />
            <span className="font-medium text-fg">{batch.filename}</span>
            <span className="text-fg-3">
              sheet {batch.sheet ?? '–'}, {number(batch.total_rows)} rows
              {(batch as Row).size ? `, ${fileSize((batch as Row).size)}` : ''}
            </span>
            {batch.connector && batch.connector !== 'file' ? <Badge tone="neutral">from {batch.connector.replace(/_/g, ' ')}</Badge> : null}
            {(batch as Row).simulated ? <Badge tone="sim">Simulated</Badge> : null}
          </div>
        ) : null}

        {step === 1 && batch ? (
          <div className="grid gap-4 md:grid-cols-2">
            <div>
              <h3 className="mb-1.5 text-xs font-medium text-fg-3">Sheet</h3>
              <div className="space-y-1.5">
                {((batch.sheets ?? []) as Row[]).map((s) => {
                  const active = (sheet ?? batch.sheet) === s.name
                  return (
                    <button
                      key={String(s.name)}
                      type="button"
                      aria-pressed={active}
                      onClick={() => {
                        setSheet(String(s.name))
                        setPreview(null)
                      }}
                      className={cx('flex w-full items-center justify-between rounded-md border px-3 py-2 text-left text-sm', active ? 'border-accent bg-accent-soft' : 'border-line-strong bg-panel hover:bg-sunken')}
                    >
                      <span className="font-medium text-fg">{String(s.name)}</span>
                      <span className="nums text-xs text-fg-3">
                        {String(s.rows)} rows, {String(s.columns)} columns
                      </span>
                    </button>
                  )
                })}
              </div>
              <p className="mt-2 text-xs text-fg-3">One sheet is imported per run.</p>
            </div>
            <div>
              <h3 className="mb-1.5 text-xs font-medium text-fg-3">Import as</h3>
              {types.isLoading ? <LoadingBlock rows={4} className="p-0" /> : null}
              <div className="space-y-1.5" role="radiogroup" aria-label="Record type">
                {(types.data ?? []).map((t) => {
                  const active = recordType === t.key
                  return (
                    <button
                      key={t.key}
                      type="button"
                      role="radio"
                      aria-checked={active}
                      disabled={!t.allowed}
                      title={t.allowed ? undefined : `Your role cannot import ${t.label.toLowerCase()}. Needs ${t.permission}.`}
                      onClick={() => pickType(t.key)}
                      data-record-type={t.key}
                      className={cx(
                        'flex w-full items-center justify-between gap-2 rounded-md border px-3 py-2 text-left text-sm',
                        active ? 'border-accent bg-accent-soft' : 'border-line-strong bg-panel',
                        t.allowed ? 'hover:bg-sunken' : 'cursor-not-allowed opacity-60',
                      )}
                    >
                      <span className="min-w-0">
                        <span className="font-medium text-fg">{t.label}</span>
                        {batch.record_type === t.key ? <Badge tone="violet" className="ml-1.5">Detected</Badge> : null}
                        <span className="block truncate text-xs text-fg-3">Matched on {t.natural_key}</span>
                      </span>
                      {t.allowed ? null : (
                        <span className="flex shrink-0 items-center gap-1 text-xs text-fg-3">
                          <Lock className="h-3 w-3" aria-hidden />
                          {t.permission}
                        </span>
                      )}
                    </button>
                  )
                })}
              </div>
              {typeInfo?.note ? <p className="mt-2 text-xs text-fg-2">{typeInfo.note}</p> : null}
              {suggest.error ? <ErrorBanner error={suggest.error} className="mt-2" /> : null}
            </div>
          </div>
        ) : null}

        {step === 2 && batch ? (
          <>
            <MappingStep fields={fields} headers={headers} mapping={mapping ?? {}} suggested={suggested} sample={batch.sample as Row[] | null} onChange={(m) => { setMapping(m); setPreview(null) }} />
            {validate.error ? <ErrorBanner error={validate.error} /> : null}
          </>
        ) : null}

        {step === 3 && preview ? (
          <div className="space-y-3" data-testid="import-preview">
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <Stat label="Rows in the sheet" value={number(preview.total_rows)} />
              <Stat label="Ready to import" value={number(preview.valid_rows)} tone="ok" detail={`as ${preview.record_type_label.toLowerCase()}`} />
              <Stat label="Already present" value={number(preview.duplicate_rows)} detail="Skipped, not duplicated" />
              <Stat label="Rows with errors" value={number(preview.error_rows)} tone={preview.error_rows ? 'danger' : undefined} detail={preview.error_rows ? 'Left out' : undefined} />
            </div>
            {!preview.allowed ? (
              <Note tone="danger">
                Your role cannot import {preview.record_type_label.toLowerCase()}. Missing permission: <code className="font-mono text-xs">{preview.permission}</code>
              </Note>
            ) : null}
            {preview.missing_columns.length > 0 ? <Note tone="warn">Required fields without a column: {preview.missing_columns.join(', ')}.</Note> : null}
            {preview.note ? <Note tone="info">{preview.note}</Note> : null}
            {preview.errors.length > 0 ? (
              <div className="rounded-md border border-danger/25">
                <div className="border-b border-danger/20 bg-danger-soft px-3 py-1.5 text-xs font-medium text-danger">Row errors (these rows are not imported)</div>
                <div className="max-h-48 overflow-y-auto">
                  <DataTable<Row>
                    dense
                    rows={preview.errors as Row[]}
                    rowKey={(r) => `${r.row}-${r.field}-${r.message}`}
                    columns={[
                      { key: 'row', header: 'Row', width: '64px' },
                      { key: 'field', header: 'Field' },
                      { key: 'message', header: 'Problem' },
                    ]}
                  />
                </div>
              </div>
            ) : null}
            {preview.sample.length > 0 ? (
              <div className="rounded-md border border-line">
                <div className="border-b border-line bg-bg/70 px-3 py-1.5 text-xs font-medium text-fg-3">First rows as they will be imported</div>
                <DataTable<Row>
                  dense
                  rows={preview.sample as Row[]}
                  rowKey={(r) => JSON.stringify(r)}
                  columns={(preview.fields as unknown as ImportField[]).filter((f) => (preview.sample as Row[]).some((r) => r[f.key] !== undefined && r[f.key] !== null)).map((f) => ({ key: f.key, header: f.label }))}
                />
              </div>
            ) : null}
            {commit.error ? <ErrorBanner error={commit.error} /> : null}
          </div>
        ) : null}

        {step === 4 && finalBatch ? (
          <div className="space-y-3" data-testid="import-result" data-status={finalBatch.status}>
            {undone ? (
              <Note tone="info" icon={<RotateCcw className="h-4 w-4 text-accent" />}>
                <div className="font-semibold">Import undone</div>
                {undone.message}
              </Note>
            ) : finalBatch.status === 'undone' ? (
              <Note tone="info">This import was undone{finalBatch.undone_at ? ` on ${new Date(finalBatch.undone_at).toLocaleDateString('en-GB')}` : ''}. Its records were removed.</Note>
            ) : (
              <Note tone="ok" icon={<Check className="h-4 w-4 text-ok" />}>
                <div className="font-semibold">Import finished</div>
                {result?.message ?? `Imported ${finalBatch.created_count} records; ${finalBatch.skipped_count} skipped; ${finalBatch.error_count} with errors.`}
              </Note>
            )}
            <div className="grid grid-cols-3 gap-3">
              <Stat label="Created" value={number(finalBatch.created_count)} />
              <Stat label="Skipped (already present)" value={number(finalBatch.skipped_count)} />
              <Stat label="Rows with errors" value={number(finalBatch.error_count)} tone={finalBatch.error_count ? 'danger' : undefined} />
            </div>
            {((result?.errors ?? finalBatch.errors ?? []) as Row[]).length > 0 ? (
              <DataTable<Row>
                dense
                rows={(result?.errors ?? finalBatch.errors) as Row[]}
                rowKey={(r) => `${r.row}-${r.field}-${r.message}`}
                columns={[
                  { key: 'row', header: 'Row', width: '64px' },
                  { key: 'field', header: 'Field' },
                  { key: 'message', header: 'Problem' },
                ]}
              />
            ) : null}
            {undo.error ? <ErrorBanner error={undo.error} /> : null}
            <div className="flex flex-wrap items-center gap-2">
              {finalBatch.can_undo && !undone ? (
                <Button variant="danger" icon={<RotateCcw className="h-3.5 w-3.5" />} loading={undo.isPending} onClick={() => undo.mutate()} data-testid="import-undo">
                  Undo this import
                </Button>
              ) : null}
              {target && finalBatch.status === 'imported' && !undone ? (
                <Link to={target} onClick={onClose} className="text-sm font-medium text-accent-text hover:underline">
                  Open the imported {(typeInfo?.label ?? finalBatch.record_type ?? 'records').toString().toLowerCase().replace(/_/g, ' ')}
                </Link>
              ) : null}
            </div>
            <p className="text-xs text-fg-3">Imported records carry this import as their source, so undo removes exactly what it created.</p>
          </div>
        ) : null}
      </div>
    </Dialog>
  )
}
