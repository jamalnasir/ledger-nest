import {
  ActionIcon,
  Alert,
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
  useDirection,
  useMantineColorScheme,
} from '@mantine/core'
import { useTranslation } from 'react-i18next'
import { useDisclosure } from '@mantine/hooks'
import {
  IconBook2,
  IconBuildingBank,
  IconBuildingSkyscraper,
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
  IconGauge,
  IconHash,
  IconLanguage,
  IconPackage,
  IconBuildingWarehouse,
  IconBriefcase,
  IconChecklist,
  IconMessageChatbot,
  IconBuildings,
  IconRobot,
  IconLink,
  IconCash,
  IconLock,
  IconServerCog,
  IconShieldLock,
  IconSparkles,
  IconUsers,
  type Icon,
} from '@tabler/icons-react'
import { Link, NavLink as RouterNavLink, Outlet, useLocation } from 'react-router'

import { can, roleAtLeast } from '../api/types.ts'
import { useAuth } from '../features/auth/auth-context.ts'
import { usePlan } from '../features/settings/plan-api.ts'
import { NewOrganisationForm } from '../features/settings/NewOrganisationForm.tsx'
import {
  activeChild,
  isUnder,
  navigation,
  type NavigationItem,
  settingsNavigation,
} from '../routes/navigation.ts'
import { ConfirmEmailBanner } from './ConfirmEmailBanner.tsx'
import { directionOf, type LanguageCode, LANGUAGES, setLanguage } from '../i18n/index.ts'
import { Logo } from './Logo.tsx'

const ICONS: Record<string, Icon> = {
  '/': IconLayoutDashboard,
  '/ledger': IconBook2,
  '/sales': IconReceipt2,
  '/purchases': IconShoppingCart,
  '/banking': IconBuildingBank,
  '/items': IconPackage,
  '/inventory': IconBuildingWarehouse,
  '/projects': IconBriefcase,
  '/approvals': IconChecklist,
  '/assistant': IconMessageChatbot,
  '/clients': IconBuildings,
  '/settings/automation': IconRobot,
  '/settings/portal': IconLink,
  '/payroll': IconCash,
  '/reports': IconChartBar,
  '/settings/organisation': IconBuildingStore,
  '/settings/companies': IconBuildingSkyscraper,
  '/settings/members': IconUsers,
  '/settings/roles': IconShieldLock,
  '/settings/numbering': IconHash,
  '/settings/security': IconLock,
  '/settings/ai': IconSparkles,
  '/settings/plan': IconGauge,
  '/platform': IconServerCog,
  '/settings/audit-log': IconHistory,
}

function initials(name: string | undefined): string {
  const words = (name ?? '').split(/\s+/).filter(Boolean)
  return (words.length > 1 ? words[0][0] + words[words.length - 1][0] : (name ?? '?').slice(0, 2))
    .toUpperCase()
}

/** Says so on every page when the plan has made the books read-only. */
function ReadOnlyBanner() {
  const plan = usePlan()
  if (!plan.data?.read_only) return null
  return (
    <Alert color="red" variant="light" mb="md" title="Nothing can be changed at the moment">
      The trial or subscription of this organisation has ended. Its books can still be read
      and exported. <Link to="/settings/plan">See the plan</Link>.
    </Alert>
  )
}

export function AppLayout() {
  const { user, organisation, organisations, company, switchOrganisation, switchCompany, logout } =
    useAuth()
  const { pathname } = useLocation()
  const { t, i18n } = useTranslation()
  const { setDirection } = useDirection()
  const changeLanguage = (code: LanguageCode) => {
    setDirection(directionOf(code))
    void setLanguage(code)
  }
  const [navOpened, nav] = useDisclosure()
  const [newOrgOpened, newOrg] = useDisclosure()
  const { setColorScheme } = useMantineColorScheme()
  const dark = useComputedColorScheme('light') === 'dark'

  const visible = (item: NavigationItem) =>
    (!item.minimumRole || (organisation && roleAtLeast(organisation.role, item.minimumRole))) &&
    (!item.module || (organisation && can(organisation, item.module, 'view')))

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
          label={t(item.label)}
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
              label={t(child.label)}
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
              aria-label={t('Menu')}
            />
            <Group w={218} visibleFrom="sm">
              <Logo />
            </Group>
            {section && (
              <Breadcrumbs separator="›" visibleFrom="md" aria-label={t('You are here')}>
                <Anchor component={Link} to="/" c="dimmed" aria-label={t('Dashboard')} lh={1}>
                  <IconHome size={16} stroke={1.7} />
                </Anchor>
                {section.path !== '/' && page && (
                  <Anchor component={Link} to={section.path} c="dimmed" size="sm">
                    {t(section.label)}
                  </Anchor>
                )}
                <Text size="sm" fw={500}>
                  {t(page?.label ?? section.label)}
                </Text>
              </Breadcrumbs>
            )}
          </Group>

          <Group wrap="nowrap" gap="sm">
            {organisation && (
              <NativeSelect
                aria-label={t('Organisation')}
                value={String(organisation.id)}
                onChange={(event) => switchOrganisation(Number(event.currentTarget.value))}
                data={organisations.map((o) => ({ value: String(o.id), label: o.name }))}
                maw={220}
              />
            )}
            {organisation && company && organisation.companies.length > 1 && (
              <NativeSelect
                aria-label={t('Company')}
                value={String(company.id)}
                onChange={(event) => switchCompany(Number(event.currentTarget.value))}
                data={organisation.companies.map((c) => ({ value: String(c.id), label: c.name }))}
                maw={200}
              />
            )}
            <ActionIcon
              variant="default"
              size="lg"
              radius="xl"
              aria-label={dark ? t('Use the light theme') : t('Use the dark theme')}
              onClick={() => setColorScheme(dark ? 'light' : 'dark')}
            >
              {dark ? <IconSun size={17} stroke={1.7} /> : <IconMoon size={17} stroke={1.7} />}
            </ActionIcon>
            <Menu position="bottom-end" width={160}>
              <Menu.Target>
                <ActionIcon variant="default" size="lg" radius="xl" aria-label={t('Language')}>
                  <IconLanguage size={17} stroke={1.7} />
                </ActionIcon>
              </Menu.Target>
              <Menu.Dropdown>
                {LANGUAGES.map((language) => (
                  <Menu.Item
                    key={language.code}
                    lang={language.code}
                    aria-current={i18n.language === language.code ? 'true' : undefined}
                    fw={i18n.language === language.code ? 600 : undefined}
                    onClick={() => changeLanguage(language.code)}
                  >
                    {language.name}
                  </Menu.Item>
                ))}
              </Menu.Dropdown>
            </Menu>
            <Menu position="bottom-end" width={240}>
              <Menu.Target>
                <UnstyledButton aria-label={t('Account: {{name}}', { name: user?.full_name ?? '' })}>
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
                <Menu.Item component={RouterNavLink} to="/settings/security">
                  {t('Security')}
                </Menu.Item>
                <Menu.Item onClick={newOrg.open}>{t('New organisation')}</Menu.Item>
                <Menu.Divider />
                <Menu.Item onClick={() => void logout()}>{t('Sign out')}</Menu.Item>
              </Menu.Dropdown>
            </Menu>
          </Group>
        </Group>
      </AppShell.Header>

      <AppShell.Navbar>
        <AppShell.Section grow component={ScrollArea} px="sm" pb="md">
          {organisation && (
            <>
              <div className="ln-nav-label">{t('Main menu')}</div>
              {navigation.filter(visible).map(link)}
              <div className="ln-nav-label">{t('Settings')}</div>
              {settingsNavigation.filter(visible).map(link)}
              {user?.is_platform_admin && (
                <>
                  <div className="ln-nav-label">{t('Platform')}</div>
                  {link({
                    path: '/platform',
                    label: 'Platform',
                    summary: 'Organisations, plans and usage.',
                  })}
                </>
              )}
            </>
          )}
        </AppShell.Section>
      </AppShell.Navbar>

      <AppShell.Main>
        <ConfirmEmailBanner />
        {organisation && <ReadOnlyBanner />}
        {!organisation ? (
          <Center>
            <Paper withBorder p="xl" maw={420} w="100%">
              <Stack>
                <Title order={3}>{t('Create an organisation')}</Title>
                <Text c="dimmed">{t('You are not a member of any organisation yet.')}</Text>
                <NewOrganisationForm />
              </Stack>
            </Paper>
          </Center>
        ) : pathname === '/' ? (
          // The dashboard lays out its own panels. The key remounts the page when the
          // organisation or company changes, so no state leaks across.
          <Outlet key={`${organisation.id}-${company?.id}`} />
        ) : (
          <Paper withBorder p="lg" className="ln-page">
            <Outlet key={`${organisation.id}-${company?.id}`} />
          </Paper>
        )}
      </AppShell.Main>

      <Modal opened={newOrgOpened} onClose={newOrg.close} title={t('New organisation')}>
        <NewOrganisationForm onCreated={newOrg.close} />
      </Modal>
    </AppShell>
  )
}
