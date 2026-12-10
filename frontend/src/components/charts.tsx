import { useState, type ReactNode } from 'react'
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Table2, BarChart3 } from 'lucide-react'
import type { Row } from '../api/types'
import { byFormat, moneyCompact, numberCompact, percent } from '../lib/format'
import { cx } from './ui'

export const SERIES_COLORS = ['var(--series-1)', 'var(--series-2)', 'var(--series-3)', 'var(--series-4)', 'var(--series-5)', 'var(--series-6)', 'var(--series-7)', 'var(--series-8)']

export interface Series {
  key: string
  label: string
  format?: string
}

export type ChartKind = 'bar' | 'line' | 'area' | 'stacked_bar'

function axisFormat(format?: string) {
  return (value: number) => (format === 'currency' ? moneyCompact(value) : format === 'percent' ? percent(value, 0) : numberCompact(value))
}

function ChartTooltip({ active, payload, label, series }: { active?: boolean; payload?: { dataKey?: string | number; value?: number; color?: string }[]; label?: string; series: Series[] }) {
  if (!active || !payload || payload.length === 0) return null
  return (
    <div className="rounded-md border border-line bg-panel px-2.5 py-2 text-xs shadow-pop">
      <div className="mb-1 font-medium text-fg">{label}</div>
      {payload.map((entry) => {
        const s = series.find((x) => x.key === entry.dataKey)
        return (
          <div key={String(entry.dataKey)} className="flex items-center justify-between gap-4 text-fg-2">
            <span className="flex items-center gap-1.5">
              <span className="h-2 w-2 rounded-sm" style={{ background: entry.color }} aria-hidden />
              {s?.label ?? String(entry.dataKey)}
            </span>
            <span className="nums font-medium text-fg">{byFormat(entry.value, s?.format)}</span>
          </div>
        )
      })}
    </div>
  )
}

export function Legend({ series }: { series: Series[] }) {
  if (series.length < 2) return null
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-fg-2">
      {series.map((s, i) => (
        <li key={s.key} className="flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-sm" style={{ background: SERIES_COLORS[i % SERIES_COLORS.length] }} aria-hidden />
          {s.label}
        </li>
      ))}
    </ul>
  )
}

/** Bar, line, area or stacked bar on one axis, with a legend for two or more series and a hover tooltip. */
export function SeriesChart({ kind, data, xKey, series, height = 240 }: { kind: ChartKind; data: Row[]; xKey: string; series: Series[]; height?: number }) {
  const format = series[0]?.format
  const common = { data, margin: { top: 8, right: 8, bottom: 0, left: 0 } }
  const axes = (
    <>
      <CartesianGrid stroke="var(--chart-grid)" vertical={false} />
      <XAxis dataKey={xKey} tick={{ fontSize: 11, fill: 'var(--chart-axis)' }} tickLine={false} axisLine={{ stroke: 'var(--chart-grid)' }} interval="preserveStartEnd" minTickGap={16} />
      <YAxis tick={{ fontSize: 11, fill: 'var(--chart-axis)' }} tickLine={false} axisLine={false} width={56} tickFormatter={axisFormat(format)} />
      <Tooltip content={<ChartTooltip series={series} />} cursor={{ fill: 'rgb(15 23 42 / 0.04)', stroke: 'var(--chart-grid)' }} isAnimationActive={false} />
    </>
  )
  return (
    <div style={{ height }} className="w-full" role="img" aria-label={`Chart of ${series.map((s) => s.label).join(', ')} by ${xKey.replace(/_/g, ' ')}`}>
      <ResponsiveContainer width="100%" height="100%">
        {kind === 'line' ? (
          <LineChart {...common}>
            {axes}
            {series.map((s, i) => (
              <Line key={s.key} type="monotone" dataKey={s.key} name={s.label} stroke={SERIES_COLORS[i % SERIES_COLORS.length]} strokeWidth={2} dot={false} activeDot={{ r: 4, strokeWidth: 2, stroke: '#fff' }} isAnimationActive={false} />
            ))}
          </LineChart>
        ) : kind === 'area' ? (
          <AreaChart {...common}>
            {axes}
            {series.map((s, i) => (
              <Area key={s.key} type="monotone" dataKey={s.key} name={s.label} stroke={SERIES_COLORS[i % SERIES_COLORS.length]} strokeWidth={2} fill={SERIES_COLORS[i % SERIES_COLORS.length]} fillOpacity={0.1} isAnimationActive={false} />
            ))}
          </AreaChart>
        ) : (
          <BarChart {...common} barGap={2} barCategoryGap="24%">
            {axes}
            {series.map((s, i) => (
              <Bar
                key={s.key}
                dataKey={s.key}
                name={s.label}
                stackId={kind === 'stacked_bar' ? 'stack' : undefined}
                fill={SERIES_COLORS[i % SERIES_COLORS.length]}
                maxBarSize={24}
                radius={kind === 'stacked_bar' ? 0 : [4, 4, 0, 0]}
                stroke="#fff"
                strokeWidth={kind === 'stacked_bar' ? 2 : 0}
                isAnimationActive={false}
              />
            ))}
          </BarChart>
        )}
      </ResponsiveContainer>
    </div>
  )
}

/** A chart with its legend and a switch to the same numbers as a table. */
export function ChartWithTable({ kind, data, xKey, xLabel, series, height, footer }: { kind: ChartKind; data: Row[]; xKey: string; xLabel?: string; series: Series[]; height?: number; footer?: ReactNode }) {
  const [view, setView] = useState<'chart' | 'table'>('chart')
  return (
    <div>
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <Legend series={series} />
        <div className="ml-auto inline-flex overflow-hidden rounded-md border border-line-strong text-xs" role="group" aria-label="View">
          <button type="button" aria-pressed={view === 'chart'} onClick={() => setView('chart')} className={cx('flex items-center gap-1 px-2 py-1', view === 'chart' ? 'bg-sunken font-medium text-fg' : 'text-fg-2 hover:bg-sunken')}>
            <BarChart3 className="h-3 w-3" aria-hidden />
            Chart
          </button>
          <button type="button" aria-pressed={view === 'table'} onClick={() => setView('table')} className={cx('flex items-center gap-1 border-l border-line-strong px-2 py-1', view === 'table' ? 'bg-sunken font-medium text-fg' : 'text-fg-2 hover:bg-sunken')}>
            <Table2 className="h-3 w-3" aria-hidden />
            Table
          </button>
        </div>
      </div>
      {data.length === 0 ? (
        <div className="py-8 text-center text-sm text-fg-3">No data for this period.</div>
      ) : view === 'chart' ? (
        <SeriesChart kind={kind} data={data} xKey={xKey} series={series} height={height} />
      ) : (
        <div className="scroll-thin max-h-[320px] overflow-auto rounded-md border border-line">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-line bg-bg/70 text-left text-xs text-fg-3">
                <th className="px-3 py-1.5 font-medium">{xLabel ?? xKey.replace(/_/g, ' ')}</th>
                {series.map((s) => (
                  <th key={s.key} className="px-3 py-1.5 text-right font-medium">
                    {s.label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.map((row, i) => (
                <tr key={i} className="border-b border-line/70 last:border-0">
                  <td className="px-3 py-1.5">{String(row[xKey] ?? '')}</td>
                  {series.map((s) => (
                    <td key={s.key} className="nums px-3 py-1.5 text-right">
                      {byFormat(row[s.key], s.format)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {footer}
    </div>
  )
}

/** Ranked horizontal bars with the value at the tip: one hue, labels in ink. */
export function BarList({ items, format = 'number', max, tone = 'accent', onSelect }: { items: { key: string; label: ReactNode; value: number; detail?: ReactNode }[]; format?: string; max?: number; tone?: 'accent' | 'violet'; onSelect?: (key: string) => void }) {
  const top = max ?? Math.max(1, ...items.map((i) => i.value))
  if (items.length === 0) return <div className="py-6 text-center text-sm text-fg-3">No data for this period.</div>
  return (
    <ul className="space-y-2">
      {items.map((item) => {
        const body = (
          <>
            <div className="flex items-baseline justify-between gap-3 text-sm">
              <span className="min-w-0 truncate text-fg">{item.label}</span>
              <span className="nums shrink-0 font-medium text-fg">{byFormat(item.value, format)}</span>
            </div>
            <div className="mt-1 h-1.5 w-full rounded-full bg-sunken">
              <div className={cx('h-full rounded-full', tone === 'accent' ? 'bg-accent' : 'bg-violet')} style={{ width: `${Math.max(1.5, (item.value / top) * 100)}%` }} />
            </div>
            {item.detail ? <div className="mt-0.5 text-xs text-fg-3">{item.detail}</div> : null}
          </>
        )
        return (
          <li key={item.key}>
            {onSelect ? (
              <button type="button" className="block w-full rounded text-left hover:opacity-80" onClick={() => onSelect(item.key)}>
                {body}
              </button>
            ) : (
              body
            )}
          </li>
        )
      })}
    </ul>
  )
}

/** One whole split into labelled parts (ageing buckets, pipeline stages). Every part is named with its value. */
export function SegmentBar({ segments, format = 'currency' }: { segments: { key: string; label: string; value: number; detail?: string }[]; format?: string }) {
  const total = segments.reduce((sum, s) => sum + Math.max(0, s.value), 0)
  const shades = ['#bcd3fb', '#84b0f6', '#4f8bef', '#2563eb', '#1741a6']
  return (
    <div>
      <div className="flex h-3 w-full gap-0.5 overflow-hidden rounded" role="img" aria-label={segments.map((s) => `${s.label}: ${byFormat(s.value, format)}`).join('; ')}>
        {total > 0 ? segments.map((s, i) => (s.value > 0 ? <div key={s.key} style={{ width: `${(s.value / total) * 100}%`, background: shades[Math.min(i, shades.length - 1)] }} /> : null)) : <div className="w-full bg-sunken" />}
      </div>
      <ul className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1.5 text-xs sm:grid-cols-3 lg:grid-cols-5">
        {segments.map((s, i) => (
          <li key={s.key} className="min-w-0">
            <div className="flex items-center gap-1.5 text-fg-3">
              <span className="h-2 w-2 shrink-0 rounded-sm" style={{ background: shades[Math.min(i, shades.length - 1)] }} aria-hidden />
              <span className="truncate">{s.label}</span>
            </div>
            <div className="nums font-medium text-fg">{byFormat(s.value, format)}</div>
            {s.detail ? <div className="text-fg-3">{s.detail}</div> : null}
          </li>
        ))}
      </ul>
    </div>
  )
}
