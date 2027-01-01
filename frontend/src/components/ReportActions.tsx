import { Button, Group } from '@mantine/core'

interface Props {
  /** Saves the report as a CSV file. Left out: no download button. */
  onDownload?: () => void
  disabled?: boolean
}

/** Print (or save as PDF, from the browser's print dialog) and download buttons. */
export function ReportActions({ onDownload, disabled = false }: Props) {
  return (
    <Group className="no-print" gap="xs">
      <Button variant="default" size="xs" disabled={disabled} onClick={() => window.print()}>
        Print or save as PDF
      </Button>
      {onDownload && (
        <Button variant="default" size="xs" disabled={disabled} onClick={onDownload}>
          Download CSV
        </Button>
      )}
    </Group>
  )
}
