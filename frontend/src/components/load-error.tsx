import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

/** A failed request, said out loud: an empty list must never stand in for an error. */
export function LoadError({
  title,
  error,
  onRetry,
  retrying = false,
  className,
}: {
  title: string
  error: Error
  onRetry: () => void
  retrying?: boolean
  className?: string
}) {
  return (
    // Wraps instead of using AlertAction, which covers the title in the narrow filter sidebar.
    <Alert
      variant="destructive"
      className={cn('flex flex-wrap items-center justify-between gap-2', className)}
    >
      <div>
        <AlertTitle>{title}</AlertTitle>
        <AlertDescription>{error.message}</AlertDescription>
      </div>
      <Button size="sm" variant="outline" disabled={retrying} onClick={onRetry}>
        Try again
      </Button>
    </Alert>
  )
}
