import { useMemo, useRef, useState, type ReactNode } from 'react'
import { useSearchParams } from 'react-router-dom'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { ArrowDown, ArrowUp, ChevronLeft, ChevronRight, ChevronsUpDown, Download, Search, X } from 'lucide-react'
import { api, downloadUrl } from '../api/client'
import type { Page, Row } from '../api/types'
import { byFormat } from '../lib/format'
import { Button, Input, Select, Skeleton, StatusBadge, cx, type Option } from './ui'
import { EmptyState, ErrorState } from './states'
import { Popover, MenuItem } from './overlays'

export interface Column<T> {
  key: string
  header: string
  render?: (row: T) => ReactNode
  /** Formats `row[key]` when no render function is given. */
  format?: 'currency' | 'number' | 'percent' | 'date' | 'status' | 'days' | 'text'
  align?: 'left' | 'right'
  sortable?: boolean
  /** Server sort field when it differs from the key. */
  sortKey?: string
  width?: string
  /** Hide below the `md` breakpoint to keep narrow screens readable. */
  hideOnMobile?: boolean
  /** Total shown in the footer row; taken from `totals[key]` when present. */
  total?: boolean
}

export interface SortState {
  key: string
  order: 'asc' | 'desc'
}

function cell<T>(column: Column<T>, row: T): ReactNode {
  if (column.render) return column.render(row)
  const value = (row as Row)[column.key]
  if (column.format === 'status') return <StatusBadge status={value as string} />
  return byFormat(value, column.format)
}

function isNumeric<T>(column: Column<T>) {
  return column.align === 'right' || column.format === 'currency' || column.format === 'number' || column.format === 'percent' || column.format === 'days'
}

export interface DataTableProps<T> {
  columns: Column<T>[]
  rows: T[] | undefined
  rowKey: (row: T) => string | number
  loading?: boolean
  error?: unknown
  onRetry?: () => void
  sort?: SortState | null
  onSort?: (sort: SortState) => void
  onRowClick?: (row: T) => void
  selectedKey?: string | number | null
  totals?: Record<string, number> | null
  empty?: ReactNode
  dense?: boolean
  caption?: string
}

export function DataTable<T>({ columns, rows, rowKey, loading, error, onRetry, sort, onSort, onRowClick, selectedKey, totals, empty, dense, caption }: DataTableProps<T>) {
  if (error) return <ErrorState error={error} onRetry={onRetry} />
  const pad = dense ? 'px-3 py-1.5' : 'px-3 py-2'
  const hasTotals = totals && columns.some((c) => c.total && totals[c.key] !== undefined)
  return (
    <div className="scroll-thin overflow-x-auto">
      <table className="w-full border-collapse text-sm">
        {caption ? <caption className="sr-only">{caption}</caption> : null}
        <thead>
          <tr className="border-b border-line bg-bg/70 text-left">
            {columns.map((column) => {
              const active = sort?.key === (column.sortKey ?? column.key)
              const right = isNumeric(column)
              return (
                <th
                  key={column.key}
                  scope="col"
                  style={column.width ? { width: column.width } : undefined}
                  aria-sort={active ? (sort?.order === 'asc' ? 'ascending' : 'descending') : undefined}
                  className={cx('whitespace-nowrap text-xs font-medium text-fg-3', pad, right && 'text-right', column.hideOnMobile && 'hidden md:table-cell')}
                >
                  {column.sortable && onSort ? (
                    <button
                      type="button"
                      className={cx('inline-flex items-center gap-1 rounded hover:text-fg', active && 'text-fg', right && 'flex-row-reverse')}
                      onClick={() => onSort({ key: column.sortKey ?? column.key, order: active && sort?.order === 'asc' ? 'desc' : 'asc' })}
                    >
                      {column.header}
                      {active ? sort?.order === 'asc' ? <ArrowUp className="h-3 w-3" /> : <ArrowDown className="h-3 w-3" /> : <ChevronsUpDown className="h-3 w-3 opacity-50" />}
                    </button>
                  ) : (
                    column.header
                  )}
                </th>
              )
            })}
          </tr>
        </thead>
        <tbody>
          {loading && !rows
            ? Array.from({ length: 6 }).map((_, i) => (
                <tr key={i} className="border-b border-line/70">
                  {columns.map((column) => (
                    <td key={column.key} className={cx(pad, column.hideOnMobile && 'hidden md:table-cell')}>
                      <Skeleton className="h-3.5 w-3/4" />
                    </td>
                  ))}
                </tr>
              ))
            : (rows ?? []).map((row) => {
                const key = rowKey(row)
                return (
                  <tr
                    key={key}
                    tabIndex={onRowClick ? 0 : undefined}
                    onClick={onRowClick ? () => onRowClick(row) : undefined}
                    onKeyDown={
                      onRowClick
                        ? (event) => {
                            if (event.key === 'Enter') onRowClick(row)
                          }
                        : undefined
                    }
                    className={cx(
                      'border-b border-line/70 last:border-b-0',
                      onRowClick && 'cursor-pointer hover:bg-accent-soft/40 focus-visible:bg-accent-soft/40',
                      selectedKey === key && 'bg-accent-soft/60',
                    )}
                  >
                    {columns.map((column) => (
                      <td key={column.key} className={cx('align-middle text-fg', pad, isNumeric(column) && 'nums whitespace-nowrap text-right', column.hideOnMobile && 'hidden md:table-cell')}>
                        {cell(column, row)}
                      </td>
                    ))}
                  </tr>
                )
              })}
        </tbody>
        {hasTotals && rows && rows.length > 0 ? (
          <tfoot>
            <tr className="border-t border-line-strong bg-bg/70 font-medium">
              {columns.map((column, index) => (
                <td key={column.key} className={cx(pad, isNumeric(column) && 'nums whitespace-nowrap text-right', column.hideOnMobile && 'hidden md:table-cell')}>
                  {column.total && totals && totals[column.key] !== undefined ? byFormat(totals[column.key], column.format) : index === 0 ? 'Total (all pages)' : ''}
                </td>
              ))}
            </tr>
          </tfoot>
        ) : null}
      </table>
      {!loading && rows && rows.length === 0 ? (empty ?? <EmptyState title="Nothing matches" body="No records match the current filters." compact />) : null}
    </div>
  )
}

/* ---------- Filters ---------- */

export type FilterDef =
  | { key: string; label: string; type: 'select'; options: Option[]; placeholder?: string }
  | { key: string; label: string; type: 'search'; placeholder?: string }
  | { key: string; label: string; type: 'date' }
  | { key: string; label: string; type: 'toggle' }

export function FiltersBar({ filters, values, onChange, onClear, children }: { filters: FilterDef[]; values: Record<string, string>; onChange: (key: string, value: string) => void; onClear?: () => void; children?: ReactNode }) {
  const active = filters.some((f) => values[f.key])
  return (
    <div className="flex flex-wrap items-end gap-2 border-b border-line px-3 py-2.5">
      {filters.map((filter) => {
        if (filter.type === 'search') {
          return (
            <div key={filter.key} className="relative w-full xs:w-56">
              <Search className="pointer-events-none absolute left-2.5 top-2 h-4 w-4 text-fg-3" aria-hidden />
              <DebouncedInput ariaLabel={filter.label} placeholder={filter.placeholder ?? filter.label} value={values[filter.key] ?? ''} onChange={(v) => onChange(filter.key, v)} />
            </div>
          )
        }
        if (filter.type === 'select') {
          return (
            <Select
              key={filter.key}
              aria-label={filter.label}
              className="w-auto min-w-[9rem] max-w-[14rem]"
              value={values[filter.key] ?? ''}
              onChange={(e) => onChange(filter.key, e.target.value)}
              options={filter.options}
              placeholder={filter.placeholder ?? `${filter.label}: all`}
            />
          )
        }
        if (filter.type === 'toggle') {
          const on = values[filter.key] === 'true' || values[filter.key] === '1'
          return (
            <button
              key={filter.key}
              type="button"
              aria-pressed={on}
              onClick={() => onChange(filter.key, on ? '' : 'true')}
              className={cx('h-8 rounded-md border px-2.5 text-sm transition-colors', on ? 'border-accent bg-accent-soft text-accent-text' : 'border-line-strong bg-panel text-fg-2 hover:bg-sunken')}
            >
              {filter.label}
            </button>
          )
        }
        return (
          <label key={filter.key} className="flex items-center gap-1.5 text-xs text-fg-3">
            {filter.label}
            <Input type="date" className="w-auto" value={values[filter.key] ?? ''} onChange={(e) => onChange(filter.key, e.target.value)} />
          </label>
        )
      })}
      {active && onClear ? (
        <Button variant="ghost" size="md" icon={<X className="h-3.5 w-3.5" />} onClick={onClear}>
          Clear
        </Button>
      ) : null}
      {children ? <div className="ml-auto flex items-center gap-2">{children}</div> : null}
    </div>
  )
}

function DebouncedInput({ value, onChange, placeholder, ariaLabel }: { value: string; onChange: (value: string) => void; placeholder: string; ariaLabel: string }) {
  const [draft, setDraft] = useState(value)
  const [last, setLast] = useState(value)
  const timer = useRef<number | undefined>(undefined)
  if (value !== last) {
    setLast(value)
    setDraft(value)
  }
  const commit = (next: string) => {
    window.clearTimeout(timer.current)
    setLast(next)
    onChange(next)
  }
  return (
    <Input
      type="search"
      aria-label={ariaLabel}
      className="pl-8"
      placeholder={placeholder}
      value={draft}
      onChange={(e) => {
        const next = e.target.value
        setDraft(next)
        window.clearTimeout(timer.current)
        timer.current = window.setTimeout(() => commit(next), 250)
      }}
      onKeyDown={(e) => {
        if (e.key === 'Enter') commit(draft)
      }}
    />
  )
}

export function Pagination({ page, pageSize, total, onPage }: { page: number; pageSize: number; total: number; onPage: (page: number) => void }) {
  const pages = Math.max(1, Math.ceil(total / pageSize))
  const from = total === 0 ? 0 : (page - 1) * pageSize + 1
  const to = Math.min(total, page * pageSize)
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line px-3 py-2 text-xs text-fg-2">
      <span className="nums">
        {from}
        {'–'}
        {to} of {total}
      </span>
      <div className="flex items-center gap-1">
        <Button size="sm" variant="ghost" disabled={page <= 1} onClick={() => onPage(page - 1)} icon={<ChevronLeft className="h-3.5 w-3.5" />}>
          Previous
        </Button>
        <span className="nums px-1">
          Page {page} of {pages}
        </span>
        <Button size="sm" variant="ghost" disabled={page >= pages} onClick={() => onPage(page + 1)}>
          Next
          <ChevronRight className="h-3.5 w-3.5" />
        </Button>
      </div>
    </div>
  )
}

export function ExportMenu({ path, params, formats = ['csv', 'xlsx'] }: { path: string; params?: Record<string, string | number | boolean | undefined | null>; formats?: string[] }) {
  return (
    <Popover
      width={180}
      trigger={({ toggle }) => (
        <Button icon={<Download className="h-3.5 w-3.5" />} onClick={toggle}>
          Export
        </Button>
      )}
    >
      {(close) => (
        <div className="py-1" role="menu">
          {formats.map((format) => (
            <a
              key={format}
              role="menuitem"
              href={downloadUrl(path, { ...params, format })}
              download
              onClick={close}
              className="block px-3 py-1.5 text-sm text-fg hover:bg-sunken"
            >
              {format === 'csv' ? 'CSV (.csv)' : format === 'xlsx' ? 'Excel (.xlsx)' : format === 'md' ? 'Markdown (.md)' : format}
            </a>
          ))}
          <div className="border-t border-line px-3 py-1.5 text-2xs text-fg-3">Uses the current filters</div>
        </div>
      )}
    </Popover>
  )
}

export { MenuItem }

/* ---------- URL-synced filter state ---------- */

export function useUrlFilters(keys: string[]) {
  const [params, setParams] = useSearchParams()
  const values = useMemo(() => {
    const out: Record<string, string> = {}
    for (const key of keys) {
      const v = params.get(key)
      if (v) out[key] = v
    }
    return out
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params, keys.join('|')])
  const set = (key: string, value: string) => {
    const next = new URLSearchParams(params)
    if (value) next.set(key, value)
    else next.delete(key)
    next.delete('page')
    setParams(next, { replace: true })
  }
  const clear = () => {
    const next = new URLSearchParams(params)
    for (const key of keys) next.delete(key)
    next.delete('page')
    setParams(next, { replace: true })
  }
  const page = Math.max(1, Number(params.get('page') ?? '1') || 1)
  const setPage = (p: number) => {
    const next = new URLSearchParams(params)
    if (p <= 1) next.delete('page')
    else next.set('page', String(p))
    setParams(next, { replace: true })
  }
  return { values, set, clear, page, setPage, params, setParams }
}

/* ---------- Server-driven table ---------- */

export interface ResourceTableProps<T> {
  /** Query key prefix and API path, e.g. `/api/finance/invoices`. */
  path: string
  columns: Column<T>[]
  rowKey: (row: T) => string | number
  filters?: FilterDef[]
  /** Parameters that always apply (not shown as filters). */
  fixed?: Record<string, string | number | boolean | undefined>
  /** Extra URL keys the backend links use that are passed through as parameters without a control. */
  passthrough?: string[]
  defaultSort?: SortState
  pageSize?: number
  exportPath?: string
  exportFormats?: string[]
  onRowClick?: (row: T) => void
  selectedKey?: string | number | null
  toolbar?: ReactNode
  empty?: ReactNode
  /** Shown above the rows, e.g. the scope the backend applied. */
  summary?: (page: Page<T>) => ReactNode
}

export function ResourceTable<T>({ path, columns, rowKey, filters = [], fixed, passthrough = [], defaultSort, pageSize = 25, exportPath, exportFormats, onRowClick, selectedKey, toolbar, empty, summary }: ResourceTableProps<T>) {
  const keys = useMemo(() => [...filters.map((f) => f.key), ...passthrough], [filters, passthrough])
  const { values, set, clear, page, setPage } = useUrlFilters(keys)
  const [sort, setSort] = useState<SortState | null>(defaultSort ?? null)
  const query = { ...fixed, ...values }
  const listParams = { ...query, page, page_size: pageSize, sort: sort?.key, order: sort?.order }
  const result = useQuery({
    queryKey: [path, listParams],
    queryFn: ({ signal }) => api.get<Page<T>>(path, listParams, signal),
    placeholderData: keepPreviousData,
  })
  const data = result.data
  const extra = passthrough.filter((k) => values[k])
  return (
    <div>
      {filters.length > 0 || toolbar || exportPath ? (
        <FiltersBar filters={filters} values={values} onChange={set} onClear={clear}>
          {toolbar}
          {exportPath ? <ExportMenu path={exportPath} params={query} formats={exportFormats} /> : null}
        </FiltersBar>
      ) : null}
      {extra.length > 0 ? (
        <div className="flex flex-wrap items-center gap-2 border-b border-line bg-accent-soft/40 px-3 py-1.5 text-xs text-fg-2">
          Filtered by link:
          {extra.map((key) => (
            <span key={key} className="inline-flex items-center gap-1 rounded border border-accent/20 bg-panel px-1.5 py-px">
              {key.replace(/_/g, ' ')}: <span className="font-medium text-fg">{values[key]}</span>
              <button type="button" aria-label={`Remove filter ${key}`} className="text-fg-3 hover:text-fg" onClick={() => set(key, '')}>
                <X className="h-3 w-3" />
              </button>
            </span>
          ))}
        </div>
      ) : null}
      {data && summary ? <div className="border-b border-line px-3 py-2 text-xs text-fg-2">{summary(data)}</div> : null}
      <DataTable
        columns={columns}
        rows={data?.items}
        rowKey={rowKey}
        loading={result.isLoading}
        error={result.error}
        onRetry={() => result.refetch()}
        sort={sort}
        onSort={(next) => {
          setSort(next)
          setPage(1)
        }}
        onRowClick={onRowClick}
        selectedKey={selectedKey}
        totals={data?.totals}
        empty={empty}
      />
      {data && data.total > 0 ? <Pagination page={data.page ?? page} pageSize={data.page_size ?? pageSize} total={data.total} onPage={setPage} /> : null}
    </div>
  )
}

/** Client-side sorting for small tables that arrive whole. */
export function useClientSort<T>(rows: T[] | undefined, initial?: SortState | null) {
  const [sort, setSort] = useState<SortState | null>(initial ?? null)
  const sorted = useMemo(() => {
    if (!rows || !sort) return rows
    const copy = [...rows]
    copy.sort((a, b) => {
      const x = (a as Row)[sort.key]
      const y = (b as Row)[sort.key]
      if (x === y) return 0
      if (x === null || x === undefined) return 1
      if (y === null || y === undefined) return -1
      const result = typeof x === 'number' && typeof y === 'number' ? x - y : String(x).localeCompare(String(y), 'en-GB', { numeric: true })
      return sort.order === 'asc' ? result : -result
    })
    return copy
  }, [rows, sort])
  return { rows: sorted, sort, setSort }
}
