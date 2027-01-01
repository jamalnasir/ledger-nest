import { Alert } from '@mantine/core'

/** Shows the message of a failed request, or nothing. */
export function FormError({ error }: { error: unknown }) {
  if (!error) return null
  const message = error instanceof Error ? error.message : 'Something went wrong'
  return (
    <Alert color="red" variant="light" role="alert">
      {message}
    </Alert>
  )
}
