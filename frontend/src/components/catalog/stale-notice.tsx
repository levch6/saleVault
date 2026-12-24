import type { SiteOut } from '@/api/types'
import { formatDate } from '@/lib/format'

const STALE_AFTER_MS = 7 * 24 * 60 * 60 * 1000

/** Names the shops on screen whose data is over a week old: their prices look current otherwise. */
export function StaleNotice({
  sites,
  selected,
}: {
  sites: readonly SiteOut[] | undefined
  /** Shop codes of the active filter; undefined means every shop. */
  selected: readonly string[] | undefined
}) {
  const limit = Date.now() - STALE_AFTER_MS
  const stale = (sites ?? []).flatMap((s) => {
    const updated = s.last_completed?.finished_at
    const shown = s.active_products > 0 && (selected?.includes(s.code) ?? true)
    return shown && updated && Date.parse(updated) < limit
      ? [`${s.name} (${formatDate(updated)})`]
      : []
  })
  if (!stale.length) return null
  return (
    <p className="text-sm text-amber-700 dark:text-amber-400">
      Prices may be out of date. Last updated: {stale.join(', ')}.
    </p>
  )
}
