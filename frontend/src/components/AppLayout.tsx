import {
  ActionIcon,
  Anchor,
  AppShell,
  Avatar,
  Breadcrumbs,
  Burger,
  Center,
  Group,
  Menu,
  Modal,
  NativeSelect,
  NavLink,
  Paper,
  ScrollArea,
  Stack,
  Text,
  Title,
  UnstyledButton,
  useComputedColorScheme,
  useMantineColorScheme,
} from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import {
  IconBook2,
  IconBuildingBank,
  IconBuildingStore,
  IconChartBar,
  IconHistory,
  IconHome,
  IconLayoutDashboard,
  IconMoon,
  IconReceipt2,
  IconSettings,
  IconShoppingCart,
  IconSun,
  IconUsers,
  type Icon,
} from '@tabler/icons-react'
import { Link, NavLink as RouterNavLink, Outlet, useLocation } from 'react-router'

import { roleAtLeast } from '../api/types.ts'
import { useAuth } from '../features/auth/auth-context.ts'
import { NewOrganisationForm } from '../features/settings/NewOrganisationForm.tsx'
import {
  activeChild,
  isUnder,
  navigation,
  type NavigationItem,
  settingsNavigation,
} from '../routes/navigation.ts'
import { ConfirmEmailBanner } from './ConfirmEmailBanner.tsx'
import { Logo } from './Logo.tsx'

const ICONS: Record<string, Icon> = {
  '/': IconLayoutDashboard,
  '/ledger': IconBook2,
  '/sales': IconReceipt2,
  '/purchases': IconShoppingCart,
  '/banking': IconBuildingBank,
  '/reports': IconChartBar,
  '/settings/organisation': IconBuildingStore,
  '/settings/members': IconUsers,
  '/settings/audit-log': IconHistory,
}

function initials(name: string | undefined): string {
  const words = (name ?? '').split(/\s+/).filter(Boolean)
  return (words.length > 1 ? words[0][0] + words[words.length - 1][0] : (name ?? '?').slice(0, 2))
    .toUpperCase()
}

export function AppLayout() {
  const { user, organisation, organisations, switchOrganisation, logout } = useAuth()
  const { pathname } = useLocation()
  const [navOpened, nav] = useDisclosure()
  const [newOrgOpened, newOrg] = useDisclosure()
  const { setColorScheme } = useMantineColorScheme()
  const dark = useComputedColorScheme('light') === 'dark'

  const visible = (item: NavigationItem) =>
    !item.minimumRole || (organisation && roleAtLeast(organisation.role, item.minimumRole))

  const link = (item: NavigationItem) => {
    const IconFor = ICONS[item.path] ?? IconSettings
    const open = isUnder(pathname, item.path)
    const current = activeChild(item, pathname)
    return (
      <div key={item.path}>
        <NavLink
          component={RouterNavLink}
          to={item.path}
          end={item.path === '/'}
          label={item.label}
          leftSection={<IconFor size={17} stroke={1.7} />}
          className="ln-nav-link"
          active={open}
          variant="subtle"
          onClick={item.children ? undefined : nav.close}
        />
        {open &&
          item.children?.map((child) => (
            <NavLink
              key={child.path}
              component={Link}
              to={child.path}
              label={child.label}
              className="ln-nav-link ln-nav-sub"
              active={child.path === current}
              variant="subtle"
              aria-current={child.path === current ? 'page' : undefined}
              onClick={nav.close}
            />
          ))}
      </div>
    )
  }

  const section = [...navigation, ...settingsNavigation].find((item) => isUnder(pathname, item.path))
  const page = section?.children?.find((child) => child.path === activeChild(section, pathname))

  return (
    <AppShell
      header={{ height: 60 }}
      navbar={{ width: 250, breakpoint: 'sm', collapsed: { mobile: !navOpened } }}
      padding="lg"
    >
      <AppShell.Header>
        <Group h="100%" px="md" justify="space-between" wrap="nowrap">
          <Group wrap="nowrap" gap="lg">
            <Burger
              opened={navOpened}
              onClick={nav.toggle}
              hiddenFrom="sm"
              size="sm"
              aria-label="Menu"
            />
            <Group w={218} visibleFrom="sm">
              <Logo />
            </Group>
            {section && (
              <Breadcrumbs separator="›" visibleFrom="md" aria-label="You are here">
                <Anchor component={Link} to="/" c="dimmed" aria-label="Dashboard" lh={1}>
                  <IconHome size={16} stroke={1.7} />
                </Anchor>
                {section.path !== '/' && (
                  <Anchor component={Link} to={section.path} c="dimmed" size="sm">
                    {section.label}
                  </Anchor>
                )}
                <Text size="sm" fw={500}>
                  {page?.label ?? section.label}
                </Text>
              </Breadcrumbs>
            )}
          </Group>

          <Group wrap="nowrap" gap="sm">
            {organisation && (
              <NativeSelect
                aria-label="Organisation"
                value={String(organisation.id)}
                onChange={(event) => switchOrganisation(Number(event.currentTarget.value))}
                data={organisations.map((o) => ({ value: String(o.id), label: o.name }))}
                maw={220}
              />
            )}
            <ActionIcon
              variant="default"
              size="lg"
              radius="xl"
              aria-label={dark ? 'Use the light theme' : 'Use the dark theme'}
              onClick={() => setColorScheme(dark ? 'light' : 'dark')}
            >
              {dark ? <IconSun size={17} stroke={1.7} /> : <IconMoon size={17} stroke={1.7} />}
            </ActionIcon>
            <Menu position="bottom-end" width={240}>
              <Menu.Target>
                <UnstyledButton aria-label={`Account: ${user?.full_name ?? ''}`}>
                  <Avatar color="orange" radius="xl" size={36}>
                    {initials(user?.full_name)}
                  </Avatar>
                </UnstyledButton>
              </Menu.Target>
              <Menu.Dropdown>
                <Menu.Label>
                  {user?.full_name}
                  <br />
                  {user?.email}
                </Menu.Label>
                <Menu.Item onClick={newOrg.open}>New organisation</Menu.Item>
                <Menu.Divider />
                <Menu.Item onClick={() => void logout()}>Sign out</Menu.Item>
              </Menu.Dropdown>
            </Menu>
          </Group>
        </Group>
      </AppShell.Header>

      <AppShell.Navbar>
        <AppShell.Section grow component={ScrollArea} px="sm" pb="md">
          {organisation && (
            <>
              <div className="ln-nav-label">Main menu</div>
              {navigation.filter(visible).map(link)}
              <div className="ln-nav-label">Settings</div>
              {settingsNavigation.filter(visible).map(link)}
            </>
          )}
        </AppShell.Section>
      </AppShell.Navbar>

      <AppShell.Main>
        <ConfirmEmailBanner />
        {!organisation ? (
          <Center>
            <Paper withBorder p="xl" maw={420} w="100%">
              <Stack>
                <Title order={3}>Create an organisation</Title>
                <Text c="dimmed">You are not a member of any organisation yet.</Text>
                <NewOrganisationForm />
              </Stack>
            </Paper>
          </Center>
        ) : pathname === '/' ? (
          // The dashboard lays out its own panels. The key remounts the page when the
          // organisation changes, so no state leaks across.
          <Outlet key={organisation.id} />
        ) : (
          <Paper withBorder p="lg" className="ln-page">
            <Outlet key={organisation.id} />
          </Paper>
        )}
      </AppShell.Main>

      <Modal opened={newOrgOpened} onClose={newOrg.close} title="New organisation">
        <NewOrganisationForm onCreated={newOrg.close} />
      </Modal>
    </AppShell>
  )
}
