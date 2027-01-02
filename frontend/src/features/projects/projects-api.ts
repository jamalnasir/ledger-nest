import { useQuery } from '@tanstack/react-query'

import { apiFetch } from '../../api/client.ts'
import type { Project } from '../../api/planning-types.ts'
import { can } from '../../api/types.ts'
import { useOrganisation } from '../auth/auth-context.ts'
import { useLedgerKey } from '../ledger/ledger-api.ts'

/** The company's projects. Empty for a member who may not see sales. */
export function useProjects() {
  const organisation = useOrganisation()
  const key = useLedgerKey()
  return useQuery({
    queryKey: key('projects'),
    queryFn: () => apiFetch<Project[]>('/projects'),
    enabled: can(organisation, 'sales', 'view'),
  })
}

/** Options for a project picker: open projects, plus the one already chosen. */
export function projectOptions(projects: Project[], chosen: string) {
  return [
    { value: '', label: 'None' },
    ...projects
      .filter((project) => project.status === 'active' || String(project.id) === chosen)
      .map((project) => ({ value: String(project.id), label: `${project.code} ${project.name}` })),
  ]
}
