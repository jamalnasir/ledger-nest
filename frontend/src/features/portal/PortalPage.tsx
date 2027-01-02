import { Alert, Anchor, Badge, Button, Container, Loader, Stack, Table, Text, Title } from '@mantine/core'
import { useMutation, useQuery } from '@tanstack/react-query'
import { useParams } from 'react-router'

import { apiFetch } from '../../api/client.ts'
import type { Portal, PortalDocument } from '../../api/workflow-types.ts'
import { FormError } from '../../components/FormError.tsx'
import { Logo } from '../../components/Logo.tsx'
import { formatDate } from '../../utils/dates.ts'
import { formatMoney } from '../../utils/money.ts'

const NAMES: Record<string, string> = {
  invoice: 'Invoice',
  credit_note: 'Credit note',
  bill: 'Bill',
  vendor_credit: 'Credit',
}

/** What a customer or vendor sees when they open their secret link. No sign-in. */
export function PortalPage() {
  const { token } = useParams()
  const portal = useQuery({
    queryKey: ['portal', token],
    queryFn: () => apiFetch<Portal>(`/portal/${token}`, { auth: false }),
    retry: false,
  })
  const pay = useMutation({
    mutationFn: (document: PortalDocument) =>
      apiFetch<{ url: string }>(`/portal/${token}/invoices/${document.id}/pay`, {
        method: 'POST',
        auth: false,
      }),
    // The provider's own page takes the payment and sends the customer back here.
    onSuccess: ({ url }) => window.location.assign(url),
  })
  const data = portal.data
  const owed = (data?.documents ?? []).filter((document) => Number(document.balance) > 0)
  const isCustomer = data?.party_kind === 'customer'

  return (
    <Container size="md" py="xl">
      <Stack>
        <Logo />
        {portal.isPending && <Loader aria-label="Loading" />}
        {portal.error && (
          <Alert color="red" variant="light" title="This link does not work">
            It may have run out or been withdrawn. Ask whoever sent it for a new one.
          </Alert>
        )}
        {data && (
          <>
            <div>
              <Title order={2}>{data.company_name}</Title>
              <Text c="dimmed">
                {isCustomer ? 'Invoices for' : 'Bills from'} {data.party_name}
              </Text>
            </div>
            <FormError error={pay.error} />
            {owed.length === 0 ? (
              <Alert color="teal" variant="light">
                {isCustomer ? 'Nothing is waiting to be paid.' : 'Nothing is waiting for payment.'}
              </Alert>
            ) : (
              <Text>
                {owed.length} {owed.length === 1 ? 'document is' : 'documents are'} waiting{' '}
                {isCustomer ? 'to be paid' : 'for payment'}.
              </Text>
            )}
            {data.documents.length > 0 && (
              <Table.ScrollContainer minWidth={620}>
                <Table verticalSpacing="sm" aria-label="Documents">
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th>Document</Table.Th>
                      <Table.Th>Date</Table.Th>
                      <Table.Th>Due</Table.Th>
                      <Table.Th ta="right">Total</Table.Th>
                      <Table.Th ta="right">{isCustomer ? 'To pay' : 'Still to be paid'}</Table.Th>
                      <Table.Th />
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {data.documents.map((document) => {
                      const open = Number(document.balance) > 0
                      return (
                        <Table.Tr key={`${document.kind}-${document.id}`}>
                          <Table.Td>
                            {isCustomer ? (
                              <Anchor
                                href={`/api/v1/portal/${token}/invoices/${document.id}/pdf`}
                                aria-label={`Download ${document.number}`}
                              >
                                {NAMES[document.kind]} {document.number}
                              </Anchor>
                            ) : (
                              `${NAMES[document.kind]} ${document.reference ?? document.number}`
                            )}
                          </Table.Td>
                          <Table.Td>{formatDate(document.document_date)}</Table.Td>
                          <Table.Td>{formatDate(document.due_date)}</Table.Td>
                          <Table.Td ta="right">{formatMoney(document.total, document.currency)}</Table.Td>
                          <Table.Td ta="right">
                            {open ? (
                              formatMoney(document.balance, document.currency)
                            ) : (
                              <Badge color="teal" variant="light">
                                {document.kind === 'invoice' || document.kind === 'bill' ? 'paid' : 'credit'}
                              </Badge>
                            )}
                          </Table.Td>
                          <Table.Td ta="right">
                            {data.can_pay && open && document.kind === 'invoice' && (
                              <Button
                                size="compact-sm"
                                aria-label={`Pay ${document.number}`}
                                loading={pay.isPending && pay.variables?.id === document.id}
                                onClick={() => pay.mutate(document)}
                              >
                                Pay now
                              </Button>
                            )}
                          </Table.Td>
                        </Table.Tr>
                      )
                    })}
                  </Table.Tbody>
                </Table>
              </Table.ScrollContainer>
            )}
          </>
        )}
      </Stack>
    </Container>
  )
}

/** The test provider's payment page: it takes no money, only says that it did. */
export function PayTestPage() {
  const params = new URLSearchParams(window.location.search)
  const back = params.get('back') ?? '/'
  const pay = useMutation({
    mutationFn: () =>
      apiFetch(`/gateway/test/${params.get('company')}/complete`, {
        method: 'POST',
        auth: false,
        body: { reference: params.get('ref') },
      }),
    onSuccess: () => window.location.assign(back),
  })
  return (
    <Container size="xs" py="xl">
      <Stack>
        <Logo />
        <Title order={2}>Test payment</Title>
        <Alert color="yellow" variant="light">
          This is the test provider. No money is taken: pressing the button only records the
          payment as if it had been.
        </Alert>
        <FormError error={pay.error} />
        <Text>
          {params.get('what')}: {formatMoney(params.get('amount') ?? '0', params.get('currency') ?? 'USD')}
        </Text>
        <Button loading={pay.isPending} onClick={() => pay.mutate()}>
          Pay
        </Button>
        <Anchor href={back}>Cancel and go back</Anchor>
      </Stack>
    </Container>
  )
}
