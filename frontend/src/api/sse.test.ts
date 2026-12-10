import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from './client'
import { SseParser, postStream, type StreamEvent } from './sse'

function streamOf(chunks: string[]): Response {
  const encoder = new TextEncoder()
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk))
      controller.close()
    },
  })
  return new Response(body, { status: 200, headers: { 'Content-Type': 'text/event-stream' } })
}

afterEach(() => vi.unstubAllGlobals())

describe('SseParser', () => {
  it('parses one complete event', () => {
    const parser = new SseParser()
    expect(parser.push('event: stage\ndata: {"index":1}\n\n')).toEqual([{ event: 'stage', data: '{"index":1}' }])
  })

  it('defaults the event name to "message" and keeps the id', () => {
    const parser = new SseParser()
    expect(parser.push('id: 7\ndata: hello\n\n')).toEqual([{ event: 'message', data: 'hello', id: '7' }])
  })

  it('joins several data lines with a newline', () => {
    const parser = new SseParser()
    expect(parser.push('event: message\ndata: first\ndata: second\n\n')[0].data).toBe('first\nsecond')
  })

  it('ignores comments and unknown fields, and strips only one leading space', () => {
    const parser = new SseParser()
    const out = parser.push(': keep-alive\nretry: 500\nevent: tool\ndata:  two spaces\n\n')
    expect(out).toEqual([{ event: 'tool', data: ' two spaces' }])
  })

  it('assembles events from chunks cut at any position', () => {
    const text = 'event: run\ndata: {"run_id":"run_1"}\n\nevent: stage\ndata: {"index":1,"status":"ok"}\n\nevent: done\ndata: {"status":"completed"}\n\n'
    for (let size = 1; size <= 9; size++) {
      const parser = new SseParser()
      const out = []
      for (let i = 0; i < text.length; i += size) out.push(...parser.push(text.slice(i, i + size)))
      out.push(...parser.flush())
      expect(out.map((m) => m.event)).toEqual(['run', 'stage', 'done'])
      expect(JSON.parse(out[1].data)).toEqual({ index: 1, status: 'ok' })
    }
  })

  it('handles CRLF line endings, including a pair split across chunks', () => {
    const parser = new SseParser()
    const out = [...parser.push('event: stage\r'), ...parser.push('\ndata: {"index":2}\r\n\r'), ...parser.push('\nevent: done\r\ndata: {}\r\n\r\n')]
    expect(out).toEqual([
      { event: 'stage', data: '{"index":2}' },
      { event: 'done', data: '{}' },
    ])
  })

  it('does not dispatch an event with no data', () => {
    const parser = new SseParser()
    expect(parser.push('event: ping\n\n')).toEqual([])
    // The dangling event name must not leak into the next event.
    expect(parser.push('data: x\n\n')).toEqual([{ event: 'message', data: 'x' }])
  })

  it('flush delivers a final event that lacks its blank line', () => {
    const parser = new SseParser()
    expect(parser.push('event: done\ndata: {"status":"completed"}')).toEqual([])
    expect(parser.flush()).toEqual([{ event: 'done', data: '{"status":"completed"}' }])
    expect(parser.flush()).toEqual([])
  })
})

describe('postStream', () => {
  it('posts JSON and delivers parsed events in order', async () => {
    const fetchMock = vi.fn(async () => streamOf(['event: run\ndata: {"run_id":"run_9"}\n\nevent: sta', 'ge\ndata: {"index":1}\n\n', 'event: done\ndata: {"status":"completed"}\n\n']))
    vi.stubGlobal('fetch', fetchMock)
    const events: StreamEvent[] = []
    await postStream('/api/agent/message/stream', { text: 'hello' }, (e) => events.push(e))
    expect(events).toEqual([
      { event: 'run', data: { run_id: 'run_9' } },
      { event: 'stage', data: { index: 1 } },
      { event: 'done', data: { status: 'completed' } },
    ])
    const init = (fetchMock.mock.calls[0] as unknown as [string, RequestInit])[1]
    expect(init.method).toBe('POST')
    expect(JSON.parse(String(init.body))).toEqual({ text: 'hello' })
  })

  it('keeps data that is not JSON as text', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => streamOf(['data: plain words\n\n'])))
    const events: StreamEvent[] = []
    await postStream('/x', {}, (e) => events.push(e))
    expect(events).toEqual([{ event: 'message', data: 'plain words' }])
  })

  it('throws the backend error before any event when the answer is not 2xx', async () => {
    const refusal = new Response(JSON.stringify({ error: { code: 'permission_denied', message: 'You may not use the agent.', details: { permission: 'agent.use' } } }), { status: 403 })
    vi.stubGlobal('fetch', vi.fn(async () => refusal))
    const seen: StreamEvent[] = []
    const error = await postStream('/x', {}, (e) => seen.push(e)).catch((e: unknown) => e)
    expect(error).toBeInstanceOf(ApiError)
    expect((error as ApiError).isNoAccess).toBe(true)
    expect((error as ApiError).permission).toBe('agent.use')
    expect(seen).toEqual([])
  })

  it('reports an unreachable server as a network error', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => Promise.reject(new TypeError('Failed to fetch'))))
    const error = (await postStream('/x', {}, () => {}).catch((e: unknown) => e)) as ApiError
    expect(error.code).toBe('network_error')
  })
})
