import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { useLocation } from 'react-router-dom'
import type { PageContext } from '../api/types'
import { moduleForPath } from '../lib/nav'

export interface RecordContext {
  record_type: string
  record_id: string
  label: string
}

interface DockValue {
  open: boolean
  setOpen: (open: boolean) => void
  /** Module of the current page plus the record the user has open, sent with every dock message. */
  page: PageContext
  record: RecordContext | null
  setRecord: (record: RecordContext | null) => void
  /** Opens the dock; with a prompt it is sent at once. */
  ask: (prompt?: string) => void
  /** A prompt waiting for the dock to send (consumed once). */
  takePrompt: () => string | null
  promptSeq: number
}

const DockContext = createContext<DockValue | null>(null)

export function DockProvider({ children }: { children: ReactNode }) {
  const location = useLocation()
  const [open, setOpen] = useState(false)
  const [record, setRecord] = useState<RecordContext | null>(null)
  const [promptSeq, setPromptSeq] = useState(0)
  const promptRef = useRef<string | null>(null)
  const module = moduleForPath(location.pathname)

  const ask = useCallback((prompt?: string) => {
    if (prompt) {
      promptRef.current = prompt
      setPromptSeq((n) => n + 1)
    }
    setOpen(true)
  }, [])
  const takePrompt = useCallback(() => {
    const p = promptRef.current
    promptRef.current = null
    return p
  }, [])

  const value = useMemo<DockValue>(
    () => ({
      open,
      setOpen,
      page: { module, record_type: record?.record_type ?? null, record_id: record?.record_id ?? null },
      record,
      setRecord,
      ask,
      takePrompt,
      promptSeq,
    }),
    [open, module, record, ask, takePrompt, promptSeq],
  )
  return <DockContext.Provider value={value}>{children}</DockContext.Provider>
}

export function useDock(): DockValue {
  const value = useContext(DockContext)
  if (!value) throw new Error('useDock must be used inside DockProvider')
  return value
}

/** A page calls this while a record is open so the agent knows what "this" refers to. */
export function useAgentRecord(record: RecordContext | null) {
  const { setRecord } = useDock()
  const key = record ? `${record.record_type}:${record.record_id}:${record.label}` : ''
  useEffect(() => {
    setRecord(record)
    return () => setRecord(null)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, setRecord])
}
