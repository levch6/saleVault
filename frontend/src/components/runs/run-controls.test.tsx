import { act, screen, waitFor } from '@testing-library/react'
import { toast } from 'sonner'
import { describe, expect, it, vi } from 'vitest'
import type { SiteOut } from '@/api/types'
import { mockApi, newClient, renderWithClient, run, site } from '@/test/utils'
import { RunControls, runSummary } from './run-controls'

const prm = site()
const answear = site({
  code: 'answear_ua',
  name: 'Answear.ua',
  active_products: 0,
  last_completed: null,
  latest: null,
})
const runningAnswear = site({
  ...answear,
  latest: run({
    id: 9,
    site: 'answear_ua',
    status: 'running',
    finished_at: null,
    pages_total: 100,
    pages_done: 12,
    items_seen: 1234,
  }),
})

function renderControls(sites: SiteOut[]) {
  const calls = mockApi({
    'GET /api/sites': sites,
    'POST /api/runs': { run_ids: [21, 22] },
    'POST /api/runs/9/cancel': run({ id: 9, status: 'running' }),
  })
  const client = newClient()
  client.setQueryData(['sites'], sites)
  return { ...renderWithClient(<RunControls />, client), calls }
}

describe('runSummary', () => {
  it('sums up a finished run', () => {
    expect(runSummary('PRM', run())).toBe('PRM: 100 items, 5 new, 3 cheaper, 2 removed')
  })
})

describe('RunControls', () => {
  it('shows every shop, including one that was never scraped', () => {
    renderControls([prm, answear])

    expect(screen.getByText('PRM')).toBeInTheDocument()
    expect(screen.getByText('Answear.ua')).toBeInTheDocument()
    expect(screen.getByText('never scraped')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Refresh' })).toBeInTheDocument()
  })

  it('shows the progress of a running shop and cancels it', async () => {
    const { user, calls } = renderControls([prm, runningAnswear])

    expect(screen.getByText(/12\/100 pages, 1,234 items/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Cancel Answear.ua run' }))

    await waitFor(() =>
      expect(calls).toContainEqual(
        expect.objectContaining({ method: 'POST', path: '/api/runs/9/cancel' }),
      ),
    )
  })

  it('starts all shops from the refresh menu', async () => {
    const { user, calls } = renderControls([prm, answear])

    await user.click(screen.getByRole('button', { name: 'Refresh' }))
    await user.click(await screen.findByRole('menuitem', { name: 'All shops' }))

    await waitFor(() =>
      expect(calls).toContainEqual({
        method: 'POST',
        path: '/api/runs',
        body: { site: 'all', resume: false },
      }),
    )
  })

  it('says which shops were skipped when starting all of them', async () => {
    const warned = vi.spyOn(toast, 'warning')
    mockApi({
      'GET /api/sites': [prm, answear],
      'POST /api/runs': { run_ids: [21], skipped: ['Run #3 of prm is already running'] },
    })
    const client = newClient()
    client.setQueryData(['sites'], [prm, answear])
    const { user } = renderWithClient(<RunControls />, client)

    await user.click(screen.getByRole('button', { name: 'Refresh' }))
    await user.click(await screen.findByRole('menuitem', { name: 'All shops' }))

    await waitFor(() => expect(warned).toHaveBeenCalledWith('Run #3 of prm is already running'))
  })

  it('offers to resume an interrupted run instead of starting over', async () => {
    const cancelled = run({ id: 4, status: 'cancelled', pages_done: 12, pages_total: 100 })
    const interrupted = site({ latest: cancelled, resumable: true })
    const calls = mockApi({
      'GET /api/sites': [interrupted],
      'POST /api/runs': { run_ids: [4], skipped: [] },
    })
    const client = newClient()
    client.setQueryData(['sites'], [interrupted])
    const { user } = renderWithClient(<RunControls />, client)

    await user.click(screen.getByRole('button', { name: 'Refresh' }))
    expect(await screen.findByRole('menuitem', { name: /^PRM\s*starts over/ })).toBeInTheDocument()
    await user.click(screen.getByRole('menuitem', { name: /^Resume PRM\s*12\/100 pages/ }))

    await waitFor(() =>
      expect(calls).toContainEqual({
        method: 'POST',
        path: '/api/runs',
        body: { site: 'prm', resume: true },
      }),
    )
  })

  it.each([
    [true, 'PRM: run cancelled. Continue it from the Refresh menu.'],
    [false, 'PRM: run cancelled.'],
  ])('announces a cancelled run (resumable: %s)', async (resumable, text) => {
    const info = vi.spyOn(toast, 'info')
    const running = site({ latest: run({ id: 5, status: 'running', finished_at: null }) })
    const { client } = renderControls([running])

    const latest = run({ id: 5, status: 'cancelled' })
    act(() => client.setQueryData(['sites'], [site({ latest, resumable })]))

    await waitFor(() => expect(info).toHaveBeenCalledWith(text))
  })

  it('announces a run that finished', async () => {
    const success = vi.spyOn(toast, 'success')
    const running = site({ latest: run({ id: 5, status: 'running', finished_at: null }) })
    const { client } = renderControls([running])
    expect(screen.getByText(/pages/)).toBeInTheDocument()

    act(() => client.setQueryData(['sites'], [site({ latest: run({ id: 5 }) })]))

    await waitFor(() =>
      expect(success).toHaveBeenCalledWith('PRM: 100 items, 5 new, 3 cheaper, 2 removed.'),
    )
  })
})
