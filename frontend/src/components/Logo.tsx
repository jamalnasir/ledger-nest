import { Group, Text } from '@mantine/core'

interface Props {
  /** Height of the mark in pixels. */
  size?: number
  withWordmark?: boolean
}

/**
 * The LedgerNest logo: a coin resting in a nest of two ledger rules.
 * The same mark is in public/favicon.svg and docs/logo.svg.
 */
export function Logo({ size = 30, withWordmark = true }: Props) {
  return (
    <Group gap={size / 3} wrap="nowrap" aria-label="LedgerNest" role="img">
      <svg
        xmlns="http://www.w3.org/2000/svg"
        viewBox="0 0 64 64"
        width={size}
        height={size}
        aria-hidden="true"
      >
        <rect width="64" height="64" rx="15" fill="#f26522" />
        <path
          d="M13 29a19 19 0 0 0 38 0"
          fill="none"
          stroke="#fff"
          strokeWidth="5.5"
          strokeLinecap="round"
        />
        <path
          d="M23 29a9 9 0 0 0 18 0"
          fill="none"
          stroke="#ffd3bd"
          strokeWidth="5.5"
          strokeLinecap="round"
        />
        <circle cx="32" cy="17.5" r="5.5" fill="#fff" />
      </svg>
      {withWordmark && (
        <Text span fz={size * 0.73} lh={1} style={{ letterSpacing: '-0.02em' }} aria-hidden="true">
          <Text span inherit fw={700}>
            Ledger
          </Text>
          <Text span inherit fw={700} c="orange.6">
            Nest
          </Text>
        </Text>
      )}
    </Group>
  )
}
