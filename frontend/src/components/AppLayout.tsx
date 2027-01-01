import {
  AppShell,
  Burger,
  Button,
  Center,
  Divider,
  Group,
  Menu,
  Modal,
  NativeSelect,
  NavLink,
  Paper,
  Stack,
  Text,
  Title,
} from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { NavLink as RouterNavLink, Outlet } from 'react-router'

import { roleAtLeast } from '../api/types.ts'
import { useAuth } from '../features/auth/auth-context.ts'
import { NewOrganisationForm } from '../features/settings/NewOrganisationForm.tsx'
import { ConfirmEmailBanner } from './ConfirmEmailBanner.tsx'
import { Logo } from './Logo.tsx'
import { navigation, type NavigationItem, settingsNavigation } from '../routes/navigation.ts'

export function AppLayout() {
  const { user, organisation, organisations, switchOrganisation, logout } = useAuth()
  const [navOpened, nav] = useDisclosure()
  const [newOrgOpened, newOrg] = useDisclosure()

  const visible = (item: NavigationItem) =>
    !item.minimumRole || (organisation && roleAtLeast(organisation.role, item.minimumRole))

  const link = (item: NavigationItem) => (
    <NavLink
      key={item.path}
      component={RouterNavLink}
      to={item.path}
      end={item.path === '/'}
      label={item.label}
      onClick={nav.close}
    />
  )

  return (
    <AppShell
      header={{ height: 56 }}
      navbar={{ width: 240, breakpoint: 'sm', collapsed: { mobile: !navOpened } }}
      padding="lg"
    >
      <AppShell.Header>
        <Group h="100%" px="md" justify="space-between" wrap="nowrap">
          <Group wrap="nowrap">
            <Burger
              opened={navOpened}
              onClick={nav.toggle}
              hiddenFrom="sm"
              size="sm"
              aria-label="Menu"
            />
            <Logo />
          </Group>

          <Group wrap="nowrap">
            {organisation && (
              <NativeSelect
                aria-label="Organisation"
                value={String(organisation.id)}
                onChange={(event) => switchOrganisation(Number(event.currentTarget.value))}
                data={organisations.map((o) => ({ value: String(o.id), label: o.name }))}
                maw={220}
              />
            )}
            <Menu position="bottom-end" width={240}>
              <Menu.Target>
                <Button variant="default">{user?.full_name ?? 'Account'}</Button>
              </Menu.Target>
              <Menu.Dropdown>
                <Menu.Label>{user?.email}</Menu.Label>
                <Menu.Item onClick={newOrg.open}>New organisation</Menu.Item>
                <Menu.Divider />
                <Menu.Item onClick={() => void logout()}>Sign out</Menu.Item>
              </Menu.Dropdown>
            </Menu>
          </Group>
        </Group>
      </AppShell.Header>

      <AppShell.Navbar p="sm">
        {organisation && (
          <>
            {navigation.filter(visible).map(link)}
            <Divider my="sm" label="Settings" labelPosition="left" />
            {settingsNavigation.filter(visible).map(link)}
          </>
        )}
      </AppShell.Navbar>

      <AppShell.Main>
        <ConfirmEmailBanner />
        {organisation ? (
          // The key remounts the page when the organisation changes, so no state leaks across.
          <Outlet key={organisation.id} />
        ) : (
          <Center>
            <Paper withBorder p="xl" maw={420} w="100%">
              <Stack>
                <Title order={3}>Create an organisation</Title>
                <Text c="dimmed">You are not a member of any organisation yet.</Text>
                <NewOrganisationForm />
              </Stack>
            </Paper>
          </Center>
        )}
      </AppShell.Main>

      <Modal opened={newOrgOpened} onClose={newOrg.close} title="New organisation">
        <NewOrganisationForm onCreated={newOrg.close} />
      </Modal>
    </AppShell>
  )
}
