import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { SiteOut } from '@/api/types'
import { run, site } from '@/test/utils'
import { StaleNotice } from './stale-notice'

const DAY = 24 * 60 * 60 * 1000

function updated(code: string, name: string, daysAgo: number, overrides: Partial<SiteOut> = {}) {
  const finished_at = new Date(Date.now() - daysAgo * DAY).toISOString()
  return site({ code, name, last_completed: run({ site: code, finished_at }), ...overrides })
}

const fresh = updated('prm', 'PRM', 2)
const old = updated('footshop_ua', 'Footshop', 30)

describe('StaleNotice', () => {
  it('names only the shops that were not updated for over a week', () => {
    render(<StaleNotice sites={[fresh, old]} selected={undefined} />)

    expect(screen.getByText(/Prices may be out of date/)).toHaveTextContent(/Footshop \(/)
    expect(screen.getByText(/Prices may be out of date/)).not.toHaveTextContent(/PRM/)
  })

  it('says nothing when the shops on screen are fresh', () => {
    const empty = updated('saks85', 'Saks85', 30, { active_products: 0 })
    const { container } = render(<StaleNotice sites={[fresh, old, empty]} selected={['prm']} />)
    expect(container).toBeEmptyDOMElement()

    render(<StaleNotice sites={[fresh, empty]} selected={undefined} />)
    expect(screen.queryByText(/out of date/)).not.toBeInTheDocument()
  })
})
