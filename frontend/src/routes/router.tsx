import { createBrowserRouter } from 'react-router'

import { AppLayout } from '../components/AppLayout.tsx'
import { ComingSoon } from '../components/ComingSoon.tsx'
import { DashboardPage } from '../features/dashboard/DashboardPage.tsx'
import { navigation } from './navigation.ts'

export const router = createBrowserRouter([
  {
    path: '/',
    element: <AppLayout />,
    children: [
      { index: true, element: <DashboardPage /> },
      ...navigation
        .filter((item) => item.path !== '/')
        .map((item) => ({
          path: item.path,
          element: <ComingSoon title={item.label} summary={item.summary} />,
        })),
      { path: '*', element: <ComingSoon title="Page not found" summary="No page at this address." /> },
    ],
  },
])
