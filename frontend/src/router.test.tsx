import { createMemoryHistory, RouterProvider } from '@tanstack/react-router'
import { act, screen, waitFor, within } from '@testing-library/react'
import { toast } from 'sonner'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { facets, mockApi, newClient, product, renderWithClient, site } from '@/test/utils'
import { createAppRouter } from './router'

/** Whole pages behind the real router, with only `fetch` stubbed. */

const busy = () =>
  Response.json({ detail: 'The database is busy', code: 'database_busy' }, { status: 503 })
const page = (number: number, total = 120) => ({
  items: Array.from({ length: 60 }, (_, i) => product({ id: number * 1000 + i })),
  total,
  page: number,
  page_size: 60,
})
const pageOf = (url: string) => Number(new URL(url).searchParams.get('page'))
const requests = () => vi.mocked(fetch).mock.calls.map(([request]) => (request as Request).url)

/** The scroll sentinel is always in view, like at the bottom of the page. */
class InView {
  callback: IntersectionObserverCallback
  constructor(callback: IntersectionObserverCallback) {
    this.callback = callback
  }
  observe() {
    const entry = { isIntersecting: true } as IntersectionObserverEntry
    queueMicrotask(() => this.callback([entry], this as unknown as IntersectionObserver))
  }
  disconnect() {}
}

beforeEach(() => {
  vi.stubGlobal('IntersectionObserver', InView)
  vi.stubGlobal('scrollTo', () => {})
  // jsdom has no matchMedia; the toaster asks it for the color scheme.
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener: () => {} }))
})

function renderApp(url: string, routes: Parameters<typeof mockApi>[0]) {
  const calls = mockApi({
    'GET /api/health': { status: 'ok', version: '0.1.0', db: 'ok' },
    'GET /api/sites': [site()],
    'GET /api/settings': { my_sizes: ['M'] },
    'GET /api/facets': facets({
      sizes: ['M', 'L', 'XL', '43'].map((label) => ({ label, count: 1 })),
    }),
    'GET /api/products': page(1, 60),
    ...routes,
  })
  const client = newClient()
  const router = createAppRouter(client, createMemoryHistory({ initialEntries: [url] }))
  return { ...renderWithClient(<RouterProvider router={router} />, client), calls }
}

const slow = { timeout: 5000 } // the first test of a page also loads its code

describe('catalog', () => {
  it('ignores invalid filters in the URL instead of sending them to the API', async () => {
    renderApp('/?sort=random&discount_min=150&foo=bar&brand=%5B%22424%22%5D', {})

    await screen.findAllByRole('article', undefined, slow)

    const queries = requests()
      .map((url) => new URL(url))
      .filter((url) => url.pathname === '/api/products')
      .map((url) => url.search)
    expect(queries).toEqual(['?brand=424&page=1&page_size=60'])
  })

  it('keeps the loaded items when the next page fails, and asks again only on demand', async () => {
    let broken = true
    const { user } = renderApp('/', {})
    const api = vi.mocked(fetch).getMockImplementation()
    vi.mocked(fetch).mockImplementation(async (input, init) => {
      const { pathname } = new URL((input as Request).url)
      if (pathname !== '/api/products') return (api as typeof fetch)(input, init)
      const number = pageOf((input as Request).url)
      return number === 2 && broken ? busy() : Response.json(page(number))
    })

    const alert = await screen.findByRole('alert', undefined, slow)
    expect(alert).toHaveTextContent('Could not load more items')
    expect(alert).toHaveTextContent('The database is busy')
    expect(screen.getAllByRole('article')).toHaveLength(60)
    await act(() => new Promise((resolve) => setTimeout(resolve, 100)))
    expect(requests().filter((url) => pageOf(url) === 2)).toHaveLength(1)

    broken = false
    await user.click(within(alert).getByRole('button', { name: 'Try again' }))

    await waitFor(() => expect(screen.getAllByRole('article')).toHaveLength(120))
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('says that the filters did not load', async () => {
    renderApp('/', { 'GET /api/facets': busy })

    expect(await screen.findByText('Could not load the filters', undefined, slow)).toBeVisible()
    expect(screen.getAllByRole('article')).toHaveLength(60)
  })
})

describe('favorites', () => {
  it('does not call an error an empty list', async () => {
    let broken = true
    const { user } = renderApp('/favorites', {
      'GET /api/favorites': () => (broken ? busy() : []),
    })

    const alert = await screen.findByRole('alert', undefined, slow)
    expect(alert).toHaveTextContent('Could not load the favorites')
    expect(screen.queryByText('No favorites yet')).not.toBeInTheDocument()

    broken = false
    await user.click(within(alert).getByRole('button', { name: 'Try again' }))

    expect(await screen.findByText('No favorites yet')).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })
})

describe('runs', () => {
  it('does not show an error as an empty table', async () => {
    renderApp('/runs', { 'GET /api/runs': busy })

    const alert = await screen.findByRole('alert', undefined, slow)
    expect(alert).toHaveTextContent('Could not load the runs')
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
  })
})

describe('settings', () => {
  /** An API that takes a moment to save, as while a merge holds the database. */
  function savingApi(fails: (sizes: string[]) => boolean = () => false) {
    const api = { saved: ['M', '43'] }
    const routes = {
      'GET /api/settings': () => ({ my_sizes: api.saved }),
      'PUT /api/settings': async ({ body }: { body: unknown }) => {
        await new Promise((resolve) => setTimeout(resolve, 50))
        const { my_sizes } = body as { my_sizes: string[] }
        if (fails(my_sizes)) return busy()
        api.saved = my_sizes
        return { my_sizes }
      },
    }
    return { api, routes }
  }
  const size = (label: string) => screen.findByRole('button', { name: label }, slow)
  const saves = (calls: { method: string }[]) => calls.filter((c) => c.method === 'PUT')

  it('keeps every one of several quick clicks', async () => {
    const { api, routes } = savingApi()
    const { user, calls } = renderApp('/settings', routes)

    await user.click(await size('L'))
    await user.click(await size('XL'))
    await user.click(await size('M'))

    expect(await size('XL')).toHaveAttribute('aria-pressed', 'true')
    await waitFor(() => expect(saves(calls)).toHaveLength(3))
    await waitFor(() => expect(api.saved).toEqual(['43', 'L', 'XL']))
    expect(screen.getByText('43, L, XL')).toBeInTheDocument()
  })

  it('goes back to the saved list when saving fails', async () => {
    const failed = vi.spyOn(toast, 'error')
    const { api, routes } = savingApi((sizes) => sizes.includes('XL'))
    const { user } = renderApp('/settings', routes)

    await user.click(await size('L'))
    await user.click(await size('XL'))

    await waitFor(() => expect(screen.getByText('M, 43, L')).toBeInTheDocument())
    expect(await size('XL')).toHaveAttribute('aria-pressed', 'false')
    expect(api.saved).toEqual(['M', '43', 'L'])
    expect(failed).toHaveBeenCalledExactlyOnceWith('Could not save the sizes: The database is busy')
  })

  it('saves a click whose own request failed with the next one', async () => {
    const failed = vi.spyOn(toast, 'error')
    let failures = 1
    const { api, routes } = savingApi(() => failures-- > 0)
    const { user, calls } = renderApp('/settings', routes)

    await user.click(await size('L'))
    await user.click(await size('XL'))

    await waitFor(() => expect(saves(calls)).toHaveLength(2))
    await waitFor(() => expect(api.saved).toEqual(['M', '43', 'L', 'XL']))
    expect(await size('L')).toHaveAttribute('aria-pressed', 'true')
    expect(failed).not.toHaveBeenCalled()
  })

  it('offers no sizes to click while the saved ones are unknown', async () => {
    const { calls } = renderApp('/settings', { 'GET /api/settings': busy })

    expect(await screen.findByRole('alert', undefined, slow)).toHaveTextContent(
      'Could not load your sizes',
    )
    expect(screen.queryByRole('button', { name: 'L' })).not.toBeInTheDocument()
    expect(saves(calls)).toEqual([])
  })
})
