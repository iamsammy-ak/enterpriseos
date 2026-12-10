import { ApiError, parseError } from './client'

export interface SseMessage {
  event: string
  data: string
  id?: string
}

/**
 * Incremental parser for `text/event-stream`.
 * Feed it decoded text chunks of any size; chunk boundaries may split lines, CRLF pairs or events.
 */
export class SseParser {
  private buffer = ''
  private event = ''
  private data: string[] = []
  private id: string | undefined
  private pendingCR = false

  push(chunk: string): SseMessage[] {
    const out: SseMessage[] = []
    let text = chunk
    if (this.pendingCR) {
      // A CR at the end of the previous chunk already ended a line; skip a following LF.
      if (text.startsWith('\n')) text = text.slice(1)
      this.pendingCR = false
    }
    this.buffer += text
    let start = 0
    for (let i = 0; i < this.buffer.length; i++) {
      const ch = this.buffer[i]
      if (ch !== '\n' && ch !== '\r') continue
      const line = this.buffer.slice(start, i)
      if (ch === '\r') {
        if (i + 1 < this.buffer.length) {
          if (this.buffer[i + 1] === '\n') i++
        } else {
          this.pendingCR = true
        }
      }
      start = i + 1
      const msg = this.line(line)
      if (msg) out.push(msg)
    }
    this.buffer = this.buffer.slice(start)
    return out
  }

  /** Call at end of stream: dispatches a final event that lacks its trailing blank line. */
  flush(): SseMessage[] {
    const out: SseMessage[] = []
    if (this.buffer) {
      const msg = this.line(this.buffer)
      if (msg) out.push(msg)
      this.buffer = ''
    }
    const last = this.dispatch()
    if (last) out.push(last)
    return out
  }

  private line(line: string): SseMessage | null {
    if (line === '') return this.dispatch()
    if (line.startsWith(':')) return null
    const colon = line.indexOf(':')
    const field = colon === -1 ? line : line.slice(0, colon)
    let value = colon === -1 ? '' : line.slice(colon + 1)
    if (value.startsWith(' ')) value = value.slice(1)
    switch (field) {
      case 'event':
        this.event = value
        break
      case 'data':
        this.data.push(value)
        break
      case 'id':
        this.id = value
        break
      default:
        break
    }
    return null
  }

  private dispatch(): SseMessage | null {
    if (this.data.length === 0) {
      this.event = ''
      return null
    }
    const msg: SseMessage = { event: this.event || 'message', data: this.data.join('\n') }
    if (this.id !== undefined) msg.id = this.id
    this.event = ''
    this.data = []
    return msg
  }
}

export interface StreamEvent {
  event: string
  data: unknown
}

/**
 * POSTs JSON and reads the answer as server-sent events. Each event's data is parsed as JSON.
 * A non-2xx answer is thrown as an ApiError before any event is delivered.
 */
export async function postStream(
  path: string,
  body: unknown,
  onEvent: (event: StreamEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  let response: Response
  try {
    response = await fetch(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
      body: JSON.stringify(body),
      credentials: 'same-origin',
      signal,
    })
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new ApiError(0, 'network_error', 'The server could not be reached. Check that EnterpriseOS is running.')
  }
  if (!response.ok) throw await parseError(response)
  if (!response.body) throw new ApiError(0, 'stream_error', 'The server sent no stream.')

  const parser = new SseParser()
  const decoder = new TextDecoder()
  const reader = response.body.getReader()
  const deliver = (messages: SseMessage[]) => {
    for (const message of messages) {
      let data: unknown = message.data
      try {
        data = JSON.parse(message.data)
      } catch {
        /* keep the raw text */
      }
      onEvent({ event: message.event, data })
    }
  }
  for (;;) {
    const { done, value } = await reader.read()
    if (done) break
    deliver(parser.push(decoder.decode(value, { stream: true })))
  }
  deliver(parser.push(decoder.decode()))
  deliver(parser.flush())
}
