import { useState } from 'react'
import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, within } from '@testing-library/react'
import { IntegrationStatus, statusLook } from './status'
import { MappingStep, type ImportField } from './ImportWizard'

describe('integration status badges', () => {
  const statuses = ['connected', 'simulated', 'needs_configuration', 'not_connected', 'error']

  it.each([
    ['connected', 'Connected'],
    ['simulated', 'Simulated'],
    ['needs_configuration', 'Needs configuration'],
    ['not_connected', 'Not connected'],
    ['error', 'Error'],
  ])('%s reads "%s" and carries its status', (status, label) => {
    render(<IntegrationStatus status={status} />)
    const badge = screen.getByTestId('integration-status')
    expect(badge).toHaveTextContent(label)
    expect(badge).toHaveAttribute('data-status', status)
    expect(badge.getAttribute('title')).toBeTruthy()
  })

  it('gives every status its own word, look and icon', () => {
    const looks = statuses.map((s) => statusLook(s))
    expect(new Set(looks.map((l) => l.label)).size).toBe(5)
    expect(new Set(looks.map((l) => l.className)).size).toBe(5)
    const icons = statuses.map((s) => {
      const { container, unmount } = render(<IntegrationStatus status={s} />)
      const svg = container.querySelector('svg')?.getAttribute('class') ?? ''
      unmount()
      return svg
    })
    expect(new Set(icons).size).toBe(5)
  })

  it('a simulator can never be read as a live connection', () => {
    const simulated = statusLook('simulated')
    const connected = statusLook('connected')
    expect(simulated.className).toContain('border-dashed')
    expect(simulated.className).toContain('sim-hatch')
    expect(simulated.className).not.toMatch(/\bok\b|bg-ok|text-ok/)
    expect(connected.className).not.toContain('border-dashed')
    expect(connected.className).not.toContain('sim')
    expect(simulated.meaning).toMatch(/Nothing is connected/)
    expect(connected.meaning).toMatch(/real connection/)
  })

  it('shows an unknown status in words instead of guessing a known one', () => {
    render(<IntegrationStatus status="rate_limited" />)
    expect(screen.getByTestId('integration-status')).toHaveTextContent('rate limited')
    expect(screen.getByTestId('integration-status').className).not.toContain('bg-ok')
  })
})

const FIELDS: ImportField[] = [
  { key: 'name', label: 'Supplier name', required: true },
  { key: 'country', label: 'Country', required: false },
  { key: 'email', label: 'Contact email', required: true },
]
const HEADERS = ['Company', 'Land', 'E-mail', 'Remarks']
const SAMPLE = [
  { Company: 'Nordwind Components', Land: 'DE', 'E-mail': 'sales@nordwind.example', Remarks: '' },
  { Company: 'Atlas Packaging', Land: 'IT', 'E-mail': 'orders@atlas.example', Remarks: 'new' },
]

function Harness({ initial, suggested, onChange }: { initial: Record<string, string>; suggested?: Record<string, string>; onChange?: (m: Record<string, string>) => void }) {
  const [mapping, setMapping] = useState(initial)
  return (
    <MappingStep
      fields={FIELDS}
      headers={HEADERS}
      mapping={mapping}
      suggested={suggested}
      sample={SAMPLE}
      onChange={(next) => {
        setMapping(next)
        onChange?.(next)
      }}
    />
  )
}

describe('import wizard: mapping step', () => {
  const suggested = { name: 'Company', country: 'Land', email: 'E-mail' }

  it('lists every target field with the suggested column and the first values from the file', () => {
    render(<Harness initial={suggested} suggested={suggested} />)
    const step = screen.getByTestId('mapping-step')
    expect(within(step).getAllByRole('combobox')).toHaveLength(3)
    expect(screen.getByLabelText('Column for Supplier name')).toHaveValue('Company')
    expect(screen.getByLabelText('Column for Country')).toHaveValue('Land')
    expect(within(step).getAllByText('Suggested')).toHaveLength(3)
    expect(within(step).getByText('Nordwind Components · Atlas Packaging')).toBeInTheDocument()
    expect(screen.queryByTestId('mapping-missing')).not.toBeInTheDocument()
    // Nothing to restore while the mapping still equals the suggestion.
    expect(screen.queryByRole('button', { name: 'Use suggestions' })).not.toBeInTheDocument()
  })

  it('changing a column reports the new mapping and drops the suggested mark', () => {
    const onChange = vi.fn()
    render(<Harness initial={suggested} suggested={suggested} onChange={onChange} />)
    fireEvent.change(screen.getByLabelText('Column for Country'), { target: { value: 'Remarks' } })
    expect(onChange).toHaveBeenLastCalledWith({ name: 'Company', country: 'Remarks', email: 'E-mail' })
    const row = screen.getByLabelText('Column for Country').closest('tr') as HTMLElement
    expect(within(row).queryByText('Suggested')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Use suggestions' }))
    expect(onChange).toHaveBeenLastCalledWith(suggested)
    expect(screen.getByLabelText('Column for Country')).toHaveValue('Land')
  })

  it('names the required fields that are not mapped', () => {
    const onChange = vi.fn()
    render(<Harness initial={suggested} suggested={suggested} onChange={onChange} />)
    fireEvent.change(screen.getByLabelText('Column for Contact email'), { target: { value: '' } })
    expect(onChange).toHaveBeenLastCalledWith({ name: 'Company', country: 'Land' })
    expect(screen.getByTestId('mapping-missing')).toHaveTextContent('Contact email')
    // An optional field may stay unmapped without a warning.
    fireEvent.change(screen.getByLabelText('Column for Contact email'), { target: { value: 'E-mail' } })
    fireEvent.change(screen.getByLabelText('Column for Country'), { target: { value: '' } })
    expect(screen.queryByTestId('mapping-missing')).not.toBeInTheDocument()
  })

  it('warns when one column feeds two fields', () => {
    render(<Harness initial={{ name: 'Company', email: 'Company' }} suggested={suggested} />)
    expect(screen.getAllByText('Used twice')).toHaveLength(2)
  })

  it('starts empty when the server suggested nothing', () => {
    render(<Harness initial={{}} />)
    expect(screen.getByLabelText('Column for Supplier name')).toHaveValue('')
    expect(screen.getByTestId('mapping-missing')).toHaveTextContent('Supplier name')
    expect(screen.getByTestId('mapping-missing')).toHaveTextContent('Contact email')
    expect(screen.queryByText('Suggested')).not.toBeInTheDocument()
  })
})
