import { act, screen, waitFor } from '@testing-library/react'
import { useState } from 'react'
import { describe, expect, it, vi } from 'vitest'
import { type CatalogSearch, validateCatalogSearch } from '@/lib/search'
import { facets, mockApi, newClient, renderWithClient } from '@/test/utils'
import { CatalogToolbar } from './catalog-toolbar'

function renderToolbar(search: CatalogSearch = {}) {
  mockApi({ 'GET /api/settings': { my_sizes: ['M', '42'] } })
  const client = newClient()
  // Saved sizes are known up front, as after the first load of the app.
  client.setQueryData(['settings'], { my_sizes: ['M', '42'] })
  const onChange = vi.fn()
  const onReset = vi.fn()
  const view = renderWithClient(
    <CatalogToolbar
      search={search}
      facets={facets()}
      filters={null}
      onChange={onChange}
      onReset={onReset}
    />,
    client,
  )
  return { ...view, onChange, onReset }
}

/** The toolbar over real state: what it sends comes back validated, like through the URL. */
function LiveToolbar({ onSearch }: { onSearch: (search: CatalogSearch) => void }) {
  const [search, setSearch] = useState<CatalogSearch>({})
  const change = (next: CatalogSearch) => {
    setSearch(next)
    onSearch(next)
  }
  return (
    <CatalogToolbar
      search={search}
      facets={facets()}
      filters={null}
      onChange={(patch) => change(validateCatalogSearch({ ...search, ...patch }))}
      onReset={() => change({})}
    />
  )
}

function renderLive() {
  mockApi({ 'GET /api/settings': { my_sizes: ['M'] } })
  const client = newClient()
  client.setQueryData(['settings'], { my_sizes: ['M'] })
  const onSearch = vi.fn()
  const view = renderWithClient(<LiveToolbar onSearch={onSearch} />, client)
  return { ...view, onSearch, box: screen.getByRole('searchbox', { name: 'Search' }) }
}

const pause = () => act(() => new Promise((resolve) => setTimeout(resolve, 400)))

describe('CatalogToolbar', () => {
  it('keeps a space typed before a pause', async () => {
    const { user, box, onSearch } = renderLive()

    await user.type(box, 'polo ')
    await pause()
    expect(onSearch).toHaveBeenLastCalledWith({ q: 'polo' })
    expect(box).toHaveValue('polo ')
    await user.type(box, 'ralph')
    await pause()

    expect(box).toHaveValue('polo ralph')
    expect(onSearch).toHaveBeenLastCalledWith({ q: 'polo ralph' })
  })

  it('empties the search box on reset', async () => {
    const { user, box } = renderLive()
    await user.type(box, 'polo')
    await pause()

    await user.click(screen.getByRole('button', { name: 'Reset all' }))
    expect(box).toHaveValue('')
    await user.type(box, 'polo')
    await pause()

    expect(box).toHaveValue('polo')
  })

  it('searches once the user stops typing', async () => {
    const { user, onChange } = renderToolbar()

    await user.type(screen.getByRole('searchbox', { name: 'Search' }), 'wool coat')

    await waitFor(() => expect(onChange).toHaveBeenCalledWith({ q: 'wool coat' }))
    expect(onChange).toHaveBeenCalledTimes(1)
  })

  it('shows the number of matching items', () => {
    renderToolbar()

    expect(screen.getByText('1,234 items')).toBeInTheDocument()
  })

  it('offers a reset only while filters are active', async () => {
    const { unmount } = renderToolbar()
    expect(screen.queryByRole('button', { name: 'Reset all' })).not.toBeInTheDocument()
    unmount()

    const { user, onReset } = renderToolbar({ brand: ['acme'], discount_min: 50 })
    expect(screen.getByRole('button', { name: /Filters \(2\)/ })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Reset all' }))

    expect(onReset).toHaveBeenCalledOnce()
  })

  it('switches to my sizes and back', async () => {
    const { user, onChange, unmount } = renderToolbar()
    await user.click(screen.getByRole('switch', { name: 'Only my sizes' }))
    expect(onChange).toHaveBeenLastCalledWith({ my_sizes: true })
    unmount()

    const second = renderToolbar({ my_sizes: true })
    await second.user.click(screen.getByRole('switch', { name: 'Only my sizes' }))
    expect(second.onChange).toHaveBeenLastCalledWith({ my_sizes: undefined })
  })
})
