import { createTheme, type MantineColorsTuple } from '@mantine/core'

/** The accent: buttons, the active menu item, highlights in charts. */
const orange: MantineColorsTuple = [
  '#fff1ea',
  '#ffe1d3',
  '#fcc2a7',
  '#f9a077',
  '#f6834f',
  '#f47135',
  '#f26522',
  '#d85518',
  '#c14a12',
  '#a93d08',
]

/** The deep teal used for charts, dark buttons and figures that are not the accent. */
const ink: MantineColorsTuple = [
  '#eef6f8',
  '#d9e8ec',
  '#b0d0d9',
  '#84b7c5',
  '#60a2b4',
  '#4a95a9',
  '#3d8ea5',
  '#2d7a90',
  '#1d5f72',
  '#0e4a5b',
]

export const theme = createTheme({
  primaryColor: 'orange',
  primaryShade: { light: 6, dark: 5 },
  colors: { orange, ink },
  fontFamily:
    "'Inter Variable', Inter, system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif",
  fontSizes: { xs: '0.75rem', sm: '0.8125rem', md: '0.875rem', lg: '1rem', xl: '1.125rem' },
  defaultRadius: 'md',
  radius: { xs: '3px', sm: '5px', md: '6px', lg: '10px', xl: '16px' },
  headings: {
    fontWeight: '600',
    sizes: {
      h1: { fontSize: '1.75rem' },
      h2: { fontSize: '1.375rem' },
      h3: { fontSize: '1.125rem' },
      h4: { fontSize: '1rem' },
    },
  },
  components: {
    Button: { defaultProps: { fw: 500 } },
    Card: { defaultProps: { radius: 'md', padding: 'lg' } },
    Paper: { defaultProps: { radius: 'md' } },
    Badge: { defaultProps: { radius: 'sm', fw: 600 } },
    // Dialogs: centred, with the page dimmed and softened behind, a clear heading set
    // off from the content, and a quick pop so it is plain where they came from.
    Modal: {
      defaultProps: {
        centered: true,
        radius: 'lg',
        padding: 'lg',
        shadow: 'xl',
        overlayProps: { backgroundOpacity: 0.45, blur: 3 },
        transitionProps: { transition: 'pop', duration: 160 },
        closeButtonProps: { 'aria-label': 'Close' },
      },
      classNames: { header: 'dialog-header', title: 'dialog-title', body: 'dialog-body' },
    },
    Tabs: { defaultProps: { color: 'orange' } },
    Table: { defaultProps: { horizontalSpacing: 'md' } },
    Anchor: { defaultProps: { underline: 'hover' } },
  },
})
