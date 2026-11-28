/** API de Mailpit (instancia e2e, 127.0.0.1:8026): https://mailpit.axllent.org/docs/api-v1/ */
import { MAILPIT_URL } from '../env.ts'

export interface MailSummary {
  ID: string
  Subject: string
  To: { Address: string }[]
}

export interface MailFull extends MailSummary {
  Text: string
  HTML: string
}

async function call(path: string, init?: RequestInit): Promise<Response> {
  const r = await fetch(`${MAILPIT_URL}/api/v1${path}`, init)
  if (!r.ok) throw new Error(`Mailpit ${init?.method ?? 'GET'} ${path}: ${r.status}`)
  return r
}

export async function clearMail(): Promise<void> {
  await call('/messages', { method: 'DELETE' })
}

export async function listMail(): Promise<MailSummary[]> {
  const body = (await (await call('/messages?limit=1000')).json()) as { messages: MailSummary[] }
  return body.messages
}

export async function readMail(id: string): Promise<MailFull> {
  return (await (await call(`/message/${id}`)).json()) as MailFull
}
