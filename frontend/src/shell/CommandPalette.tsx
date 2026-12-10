import { useEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { useNavigate } from 'react-router-dom'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { CornerDownLeft, FileSearch, Lock, Search, Sparkles } from 'lucide-react'
import { api } from '../api/client'
import type { SearchResults } from '../api/types'
import { NAV } from '../lib/nav'
import { useDock } from '../state/dock'
import { useSession } from '../state/session'
import { Spinner, cx } from '../components/ui'

interface Entry {
  id: string
  group: string
  title: string
  subtitle?: string
  icon: 'page' | 'record' | 'agent'
  run: () => void
  disabled?: string
}

/** Global search and command palette (Ctrl+K): pages, permission-filtered records, and a hand-off to the agent. */
export function CommandPalette({ onClose }: { onClose: () => void }) {
  const [text, setText] = useState('')
  const [query, setQuery] = useState('')
  const [active, setActive] = useState(0)
  const inputRef = useRef<HTMLInputElement>(null)
  const listRef = useRef<HTMLDivElement>(null)
  const navigate = useNavigate()
  const dock = useDock()
  const { can } = useSession()

  useEffect(() => {
    inputRef.current?.focus()
  }, [])
  useEffect(() => {
    const timer = window.setTimeout(() => setQuery(text.trim()), 180)
    return () => window.clearTimeout(timer)
  }, [text])

  const search = useQuery({
    queryKey: ['/api/search', query],
    queryFn: ({ signal }) => api.get<SearchResults>('/api/search', { q: query, limit: 6 }, signal),
    enabled: query.length >= 2,
    placeholderData: keepPreviousData,
  })

  const entries = useMemo<Entry[]>(() => {
    const out: Entry[] = []
    const q = text.trim().toLowerCase()
    for (const item of NAV) {
      if (q && !item.label.toLowerCase().includes(q)) continue
      const allowed = item.permissions.length === 0 || can(...item.permissions)
      out.push({
        id: `nav-${item.key}`,
        group: 'Go to',
        title: item.label,
        icon: 'page',
        disabled: allowed ? undefined : item.lockedReason,
        run: () => navigate(item.to),
      })
    }
    if (query.length >= 2 && search.data && search.data.query === query) {
      for (const group of search.data.groups as { type: string; label: string; items: { id: string; title: string; subtitle?: string; link: string }[] }[]) {
        for (const item of group.items) {
          out.push({ id: `rec-${group.type}-${item.id}`, group: group.label, title: item.title, subtitle: item.subtitle, icon: 'record', run: () => navigate(item.link) })
        }
      }
    }
    if (q.length >= 2 && can('agent.use')) {
      out.push({ id: 'ask', group: 'Agent', title: `Ask the agent: "${text.trim()}"`, subtitle: 'Opens the agent dock and sends this request', icon: 'agent', run: () => dock.ask(text.trim()) })
    }
    return out
  }, [text, query, search.data, can, navigate, dock])

  useEffect(() => setActive(0), [text, entries.length])
  useEffect(() => {
    listRef.current?.querySelector<HTMLElement>(`[data-index="${active}"]`)?.scrollIntoView({ block: 'nearest' })
  }, [active])

  const choose = (entry: Entry | undefined) => {
    if (!entry || entry.disabled) return
    onClose()
    entry.run()
  }
  const move = (delta: number) => {
    if (entries.length === 0) return
    let next = active
    for (let i = 0; i < entries.length; i++) {
      next = (next + delta + entries.length) % entries.length
      if (!entries[next].disabled) break
    }
    setActive(next)
  }

  let lastGroup = ''
  return createPortal(
    <div className="fixed inset-0 z-[70] flex items-start justify-center p-3 pt-[10vh]">
      <div className="absolute inset-0 animate-fade-in bg-nav/45" onClick={onClose} aria-hidden />
      <div role="dialog" aria-modal="true" aria-label="Search and commands" className="relative w-full max-w-[600px] animate-pop-in overflow-hidden rounded-xl border border-line bg-panel shadow-pop">
        <div className="flex items-center gap-2 border-b border-line px-3.5">
          <Search className="h-4 w-4 shrink-0 text-fg-3" aria-hidden />
          <input
            ref={inputRef}
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'ArrowDown') {
                e.preventDefault()
                move(1)
              } else if (e.key === 'ArrowUp') {
                e.preventDefault()
                move(-1)
              } else if (e.key === 'Enter') {
                e.preventDefault()
                choose(entries[active])
              } else if (e.key === 'Escape') {
                onClose()
              }
            }}
            placeholder="Search invoices, people, suppliers, projects, or type a request"
            aria-label="Search"
            role="combobox"
            aria-expanded="true"
            aria-controls="palette-list"
            className="h-12 min-w-0 flex-1 bg-transparent text-base text-fg placeholder:text-fg-3 focus:outline-none"
          />
          {search.isFetching ? <Spinner /> : null}
          <kbd className="rounded border border-line bg-bg px-1.5 py-0.5 font-sans text-2xs text-fg-3">Esc</kbd>
        </div>
        <div ref={listRef} id="palette-list" role="listbox" className="scroll-thin max-h-[52vh] overflow-y-auto py-1.5">
          {entries.length === 0 ? (
            <div className="px-4 py-8 text-center text-sm text-fg-3">{query.length >= 2 && !search.isFetching ? 'No records or pages match. Results only include what your role may see.' : 'Type at least two characters to search records.'}</div>
          ) : (
            entries.map((entry, index) => {
              const header = entry.group !== lastGroup ? entry.group : null
              lastGroup = entry.group
              return (
                <div key={entry.id}>
                  {header ? <div className="px-3.5 pb-1 pt-2 text-xs font-medium text-fg-3">{header}</div> : null}
                  <button
                    type="button"
                    role="option"
                    aria-selected={index === active}
                    aria-disabled={Boolean(entry.disabled)}
                    data-index={index}
                    title={entry.disabled ? `Not available to your role. ${entry.disabled}.` : undefined}
                    onMouseMove={() => !entry.disabled && setActive(index)}
                    onClick={() => choose(entry)}
                    className={cx('flex w-full items-center gap-2.5 px-3.5 py-1.5 text-left', index === active && !entry.disabled ? 'bg-accent-soft' : '', entry.disabled ? 'cursor-not-allowed opacity-50' : '')}
                  >
                    <span className={cx('flex h-6 w-6 shrink-0 items-center justify-center rounded-md', entry.icon === 'agent' ? 'bg-violet-soft text-violet' : 'bg-sunken text-fg-2')}>
                      {entry.disabled ? <Lock className="h-3 w-3" /> : entry.icon === 'agent' ? <Sparkles className="h-3.5 w-3.5" /> : entry.icon === 'record' ? <FileSearch className="h-3.5 w-3.5" /> : <CornerDownLeft className="h-3 w-3" />}
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-sm text-fg">{entry.title}</span>
                      {entry.subtitle ? <span className="block truncate text-xs text-fg-3">{entry.subtitle}</span> : null}
                    </span>
                  </button>
                </div>
              )
            })
          )}
        </div>
        <div className="flex items-center justify-between border-t border-line bg-bg/60 px-3.5 py-1.5 text-2xs text-fg-3">
          <span>Results are limited to what your role may see.</span>
          <span>Up and down to move, Enter to open</span>
        </div>
      </div>
    </div>,
    document.body,
  )
}
