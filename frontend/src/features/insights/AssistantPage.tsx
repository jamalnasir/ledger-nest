import { Alert, Button, Group, Paper, Stack, Text, Textarea, Title } from '@mantine/core'
import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'

import { apiFetch } from '../../api/client.ts'
import { FormError } from '../../components/FormError.tsx'
import { useAiStatus } from '../ai/ai-api.ts'

interface Exchange {
  question: string
  answer: string
}

const EXAMPLES = [
  'How is this year going compared with what we spend?',
  'Who owes us the most, and how much of it is overdue?',
  'Will we have enough cash over the next three months?',
]

/** Ask a question about the books and get an answer from the company's own figures. */
export function AssistantPage() {
  const ai = useAiStatus().data
  const [question, setQuestion] = useState('')
  const [asked, setAsked] = useState<Exchange[]>([])
  const ask = useMutation({
    mutationFn: (text: string) =>
      apiFetch<{ answer: string }>('/insights/assistant', { method: 'POST', body: { question: text } }),
    onSuccess: (answer, text) => {
      setAsked([{ question: text, answer: answer.answer }, ...asked])
      setQuestion('')
    },
  })
  const ready = ai?.enabled ?? false

  return (
    <Stack maw={760}>
      <div>
        <Title order={2}>Ask the books</Title>
        <Text c="dimmed">
          Ask a question in your own words. The answer is written by the AI provider your
          company has connected, from a summary of your figures: cash, income and expenses,
          who owes what, the cash forecast. It cannot look up a single invoice, and it can be
          wrong: check a figure in the reports before you act on it.
        </Text>
      </div>
      {ai && !ready && (
        <Alert color="blue" variant="light" title="AI is not switched on">
          An admin can connect a provider and allow AI for the company under Settings, AI.
        </Alert>
      )}
      <FormError error={ask.error} />
      <Textarea
        label="Your question"
        autosize
        minRows={2}
        maxLength={500}
        disabled={!ready}
        value={question}
        onChange={(event) => setQuestion(event.currentTarget.value)}
      />
      <Group>
        <Button
          disabled={!ready || question.trim().length < 3}
          loading={ask.isPending}
          onClick={() => ask.mutate(question.trim())}
        >
          Ask
        </Button>
        {asked.length === 0 &&
          ready &&
          EXAMPLES.map((example) => (
            <Button key={example} variant="subtle" size="compact-sm" onClick={() => setQuestion(example)}>
              {example}
            </Button>
          ))}
      </Group>
      {asked.map((exchange, index) => (
        <Paper key={asked.length - index} withBorder p="md" aria-label="Answer">
          <Text fw={600}>{exchange.question}</Text>
          <Text mt="xs" style={{ whiteSpace: 'pre-wrap' }}>
            {exchange.answer}
          </Text>
        </Paper>
      ))}
    </Stack>
  )
}
