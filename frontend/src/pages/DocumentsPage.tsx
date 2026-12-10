import { useRef, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Download, FileText, Pencil, Trash2, Upload } from 'lucide-react'
import { api, downloadUrl } from '../api/client'
import type { DocumentRecord } from '../api/types'
import { dateTime, fileSize, label as toLabel, money } from '../lib/format'
import { useAgentRecord } from '../state/dock'
import { useOptions, useSession } from '../state/session'
import { AskAboutRecord } from '../agent/AgentDock'
import { ResourceTable, type Column, type FilterDef } from '../components/DataTable'
import { FormDialog, textOrUndefined } from '../components/FormDialog'
import { ModulePage } from '../components/Module'
import { ErrorBanner, useWrite } from '../components/Outcome'
import { ConfirmDialog, Dialog, Drawer, DrawerSection } from '../components/overlays'
import { EmptyState, QueryView } from '../components/states'
import { Badge, Button, Card, Facts, Field, Input, Note, PageBody, Select, SourceBadge } from '../components/ui'

const CLASS_TONE: Record<string, 'neutral' | 'info' | 'warn' | 'danger'> = { public: 'neutral', internal: 'info', confidential: 'warn', restricted: 'danger' }

const LINK_ROUTES: Record<string, (id: string) => string> = {
  invoice: (id) => `/finance/invoices/${id}`,
  purchase_order: (id) => `/procurement/purchase-orders/${id}`,
  purchase_requisition: (id) => `/procurement/requisitions/${id}`,
  requisition: (id) => `/procurement/requisitions/${id}`,
  supplier: (id) => `/procurement/suppliers/${id}`,
  quotation: () => '/procurement/quotations',
  customer: (id) => `/sales/customers/${id}`,
  employee: (id) => `/hr/employees/${id}`,
  project: (id) => `/projects/${id}`,
}

const LINK_TYPES = ['invoice', 'purchase_order', 'requisition', 'supplier', 'quotation', 'customer', 'employee', 'project'].map((value) => ({ value, label: toLabel(value) }))

function ClassificationBadge({ value }: { value: string }) {
  return <Badge tone={CLASS_TONE[value] ?? 'neutral'}>{toLabel(value)}</Badge>
}

function UploadDialog({ onClose }: { onClose: () => void }) {
  const navigate = useNavigate()
  const options = useOptions()
  const input = useRef<HTMLInputElement>(null)
  const [file, setFile] = useState<File | null>(null)
  const [title, setTitle] = useState('')
  const [docType, setDocType] = useState('')
  const [classification, setClassification] = useState('')
  const [department, setDepartment] = useState('')
  const write = useWrite<void, DocumentRecord>(
    () => {
      const form = new FormData()
      if (file) form.append('file', file)
      if (title.trim()) form.append('title', title.trim())
      if (docType) form.append('doc_type', docType)
      if (classification) form.append('classification', classification)
      if (department) form.append('department_id', department)
      return api.upload<DocumentRecord>('/api/documents', form)
    },
    {
      success: (d) => `"${d.title}" uploaded`,
      successBody: (d) => `Stored as ${toLabel(d.doc_type).toLowerCase()}, ${toLabel(d.classification).toLowerCase()}.${d.readable ? ' Its text can be searched.' : ' Its text could not be read, so it is stored but not searchable.'}`,
      onSuccess: (d) => {
        onClose()
        navigate(`/documents/${d.id}`)
      },
    },
  )
  return (
    <Dialog
      title="Upload a document"
      description="Text, PDF, Word, Excel and CSV files are read for search. Scanned images are stored but not read: there is no text recognition."
      onClose={onClose}
      width={560}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" icon={<Upload className="h-3.5 w-3.5" />} loading={write.isPending} disabled={!file} onClick={() => write.mutate()}>
            Upload
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        <div>
          <Button icon={<FileText className="h-3.5 w-3.5" />} onClick={() => input.current?.click()}>
            {file ? 'Choose another file' : 'Choose a file'}
          </Button>
          <input ref={input} type="file" className="sr-only" aria-label="Document file" data-testid="document-file" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          {file ? (
            <span className="ml-2 text-sm text-fg-2">
              {file.name} <span className="text-fg-3">({fileSize(file.size)})</span>
            </span>
          ) : null}
        </div>
        <Field label="Title" hint="Leave empty to use the file name.">
          <Input value={title} onChange={(e) => setTitle(e.target.value)} />
        </Field>
        <div className="grid grid-cols-1 gap-3 xs:grid-cols-3">
          <Field label="Type">
            <Select value={docType} onChange={(e) => setDocType(e.target.value)} options={options.documentTypes} placeholder="Detect" />
          </Field>
          <Field label="Classification">
            <Select value={classification} onChange={(e) => setClassification(e.target.value)} options={options.classifications} placeholder="Internal" />
          </Field>
          <Field label="Department">
            <Select value={department} onChange={(e) => setDepartment(e.target.value)} options={options.departments} placeholder="Mine" />
          </Field>
        </div>
        {write.error ? <ErrorBanner error={write.error} /> : null}
      </div>
    </Dialog>
  )
}

function EditDialog({ document, onClose }: { document: DocumentRecord; onClose: () => void }) {
  const options = useOptions()
  const write = useWrite<Record<string, string>, DocumentRecord>(
    (v) =>
      api.patch<DocumentRecord>(`/api/documents/${document.id}`, {
        title: textOrUndefined(v.title),
        doc_type: textOrUndefined(v.doc_type),
        classification: textOrUndefined(v.classification),
        department_id: textOrUndefined(v.department_id),
        linked_type: v.linked_type || null,
        linked_id: v.linked_type ? textOrUndefined(v.linked_id) ?? null : null,
      }),
    { success: (d) => `"${d.title}" updated`, onSuccess: onClose },
  )
  return (
    <FormDialog
      title="Classify and link"
      description="The classification decides who can open the document."
      fields={[
        { name: 'title', label: 'Title', required: true, wide: true },
        { name: 'doc_type', label: 'Type', type: 'select', options: options.documentTypes },
        { name: 'classification', label: 'Classification', type: 'select', options: options.classifications },
        { name: 'department_id', label: 'Department', type: 'select', options: options.departments, placeholder: 'None' },
        { name: 'linked_type', label: 'Linked to', type: 'select', options: LINK_TYPES, placeholder: 'Not linked' },
        { name: 'linked_id', label: 'Record id or number', when: (v) => Boolean(v.linked_type), wide: true, hint: 'For example an invoice or purchase order number.' },
      ]}
      initial={{ title: document.title, doc_type: document.doc_type, classification: document.classification, department_id: document.department_id ?? '', linked_type: document.linked_type ?? '', linked_id: document.linked_id ?? '' }}
      submitLabel="Save"
      busy={write.isPending}
      error={write.error}
      onSubmit={(v) => write.mutate(v)}
      onClose={onClose}
    />
  )
}

function DocumentDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const { can, session } = useSession()
  const query = useQuery({ queryKey: ['/api/documents', id], queryFn: () => api.get<DocumentRecord>(`/api/documents/${id}`) })
  const doc = query.data
  const [dialog, setDialog] = useState<'edit' | 'delete' | null>(null)
  useAgentRecord(doc ? { record_type: 'document', record_id: doc.id, label: doc.title } : null)
  const remove = useWrite<void, unknown>(() => api.delete(`/api/documents/${id}`), {
    success: 'Document deleted',
    onSuccess: () => {
      setDialog(null)
      onClose()
    },
  })
  const editable = doc ? can('documents.manage') || doc.owner_id === session.user.employee_id : false
  const linkTo = doc?.linked_type && doc.linked_id ? LINK_ROUTES[doc.linked_type]?.(doc.linked_id) : null
  return (
    <Drawer
      title={doc?.title ?? 'Document'}
      subtitle={doc ? `${doc.filename} · ${fileSize(doc.size)}` : undefined}
      badge={doc ? <span className="flex gap-1"><ClassificationBadge value={doc.classification} /><SourceBadge row={doc} /></span> : null}
      onClose={onClose}
      width={680}
      footer={
        doc ? (
          <>
            <AskAboutRecord />
            {editable ? (
              <>
                <Button variant="danger" icon={<Trash2 className="h-3.5 w-3.5" />} onClick={() => setDialog('delete')}>
                  Delete
                </Button>
                <Button icon={<Pencil className="h-3.5 w-3.5" />} onClick={() => setDialog('edit')}>
                  Classify and link
                </Button>
              </>
            ) : null}
            <a href={downloadUrl(`/api/documents/${doc.id}/download`)} download className="inline-flex h-8 items-center gap-1.5 rounded-md border border-transparent bg-accent px-3 text-sm font-medium text-white shadow-card hover:bg-accent-hover">
              <Download className="h-3.5 w-3.5" aria-hidden />
              Download
            </a>
          </>
        ) : null
      }
    >
      <QueryView query={query}>
        {(d) => {
          const extracted = (d.extracted ?? null) as Record<string, unknown> | null
          return (
            <>
              <Facts
                columns={3}
                items={[
                  { label: 'Type', value: toLabel(d.doc_type) },
                  { label: 'Department', value: d.department ?? '–' },
                  { label: 'Owner', value: d.owner ?? '–' },
                  { label: 'Uploaded', value: dateTime(d.created_at) },
                  { label: 'Linked to', value: d.linked_type ? linkTo ? <Link className="text-accent-text hover:underline" to={linkTo}>{toLabel(d.linked_type)} {d.linked_id}</Link> : `${toLabel(d.linked_type)} ${d.linked_id ?? ''}` : 'Not linked' },
                  { label: 'Searchable text', value: d.readable ? 'Yes' : 'No' },
                ]}
              />
              {extracted && Object.keys(extracted).length > 0 ? (
                <DrawerSection title="Extracted fields">
                  <Facts
                    columns={3}
                    items={Object.entries(extracted)
                      .filter(([, v]) => v !== null && v !== '' && typeof v !== 'object')
                      .map(([key, value]) => ({ label: toLabel(key), value: typeof value === 'number' && /net|vat|total|amount/.test(key) ? money(value) : String(value) }))}
                  />
                  <p className="mt-1.5 text-xs text-fg-3">Read from the document text by rules. Check the values against the original before relying on them.</p>
                </DrawerSection>
              ) : null}
              <DrawerSection title="Preview">
                {d.text ? (
                  <pre className="scroll-thin max-h-[26rem] overflow-auto whitespace-pre-wrap rounded-md border border-line bg-bg p-3 font-mono text-xs leading-relaxed text-fg-2" data-testid="document-text">
                    {d.text}
                  </pre>
                ) : (
                  <Note tone="info">{d.readable ? 'This document has no text to preview.' : 'The text of this file could not be read (for example a scanned image). Download it to view the original.'}</Note>
                )}
              </DrawerSection>
            </>
          )
        }}
      </QueryView>
      {dialog === 'edit' && doc ? <EditDialog document={doc} onClose={() => setDialog(null)} /> : null}
      {dialog === 'delete' && doc ? <ConfirmDialog title={`Delete "${doc.title}"?`} body={<>{remove.error ? <ErrorBanner error={remove.error} className="mb-2" /> : null}The file and its extracted text are removed. This cannot be undone.</>} confirmLabel="Delete document" danger busy={remove.isPending} onConfirm={() => remove.mutate()} onClose={() => setDialog(null)} /> : null}
    </Drawer>
  )
}

export default function DocumentsPage() {
  const { id } = useParams()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const options = useOptions()
  const [uploading, setUploading] = useState(false)
  const columns: Column<DocumentRecord>[] = [
    {
      key: 'title',
      header: 'Document',
      render: (r) => (
        <span className="block min-w-[14rem]">
          <span className="flex flex-wrap items-center gap-1.5">
            <span className="font-medium text-fg">{r.title}</span>
            <SourceBadge row={r} />
          </span>
          {r.snippet ? <span className="mt-0.5 line-clamp-2 block text-xs text-fg-2">{r.snippet}</span> : <span className="block text-xs text-fg-3">{r.filename}</span>}
        </span>
      ),
    },
    { key: 'doc_type', header: 'Type', render: (r) => toLabel(r.doc_type) },
    { key: 'department', header: 'Department', hideOnMobile: true },
    { key: 'classification', header: 'Classification', render: (r) => <ClassificationBadge value={r.classification} /> },
    { key: 'owner', header: 'Owner', hideOnMobile: true },
    { key: 'size', header: 'Size', align: 'right', hideOnMobile: true, render: (r) => fileSize(r.size) },
    { key: 'created_at', header: 'Uploaded', hideOnMobile: true, render: (r) => <span className="whitespace-nowrap">{dateTime(r.created_at)}</span> },
  ]
  const filters: FilterDef[] = [
    { key: 'q', label: 'Search', type: 'search', placeholder: 'Title or text inside the document' },
    { key: 'doc_type', label: 'Type', type: 'select', options: options.documentTypes },
    { key: 'classification', label: 'Classification', type: 'select', options: options.classifications },
    { key: 'department_id', label: 'Department', type: 'select', options: options.departments },
  ]
  return (
    <ModulePage title="Documents" description="Invoices, quotations, contracts, policies and reports. Classification decides who can open a document; the text of readable files is searchable." module="documents">
      <PageBody>
        <Card pad={false}>
          <ResourceTable<DocumentRecord>
            path="/api/documents"
            columns={columns}
            rowKey={(r) => r.id}
            filters={filters}
            passthrough={['linked_type', 'linked_id']}
            onRowClick={(r) => navigate({ pathname: `/documents/${r.id}`, search: params.toString() })}
            selectedKey={id}
            empty={<EmptyState compact title="No document matches" body="Documents above your clearance are not listed." />}
            toolbar={
              <Button variant="primary" icon={<Upload className="h-3.5 w-3.5" />} onClick={() => setUploading(true)}>
                Upload
              </Button>
            }
          />
        </Card>
      </PageBody>
      {id ? <DocumentDrawer key={id} id={id} onClose={() => navigate({ pathname: '/documents', search: params.toString() })} /> : null}
      {uploading ? <UploadDialog onClose={() => setUploading(false)} /> : null}
    </ModulePage>
  )
}
