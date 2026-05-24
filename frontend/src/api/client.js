const BASE = import.meta.env.VITE_CHAT_API_URL || 'http://localhost:8000'

export function getUserId() {
  return localStorage.getItem('user_id')
}

export function setUserId(id) {
  localStorage.setItem('user_id', id)
}

export function clearUserId() {
  localStorage.removeItem('user_id')
}

async function request(path, opts = {}) {
  const userId = getUserId()
  if (!userId) throw new Error('not_logged_in')

  const res = await fetch(`${BASE}${path}`, {
    ...opts,
    headers: {
      'Content-Type': 'application/json',
      'X-User-Id': userId,
      ...(opts.headers || {}),
    },
  })
  if (!res.ok) {
    const text = await res.text()
    throw new Error(`${res.status} ${text}`)
  }
  return res.json()
}

export const api = {
  listConversations: (activeOnly = true) =>
    request(`/conversations?active_only=${activeOnly}&limit=100`),
  createConversation: (title) =>
    request('/conversations', { method: 'POST', body: JSON.stringify({ title: title || null }) }),
  getConversation: (id) => request(`/conversations/${id}`),
  patchConversation: (id, body) =>
    request(`/conversations/${id}`, { method: 'PATCH', body: JSON.stringify(body) }),
  listModels: () => request('/models'),
}

export function streamMessage(convId, content, opts, onEvent) {
  const controller = new AbortController()

  ;(async () => {
    try {
      const res = await fetch(`${BASE}/conversations/${convId}/messages`, {
        method: 'POST',
        signal: controller.signal,
        headers: {
          'Content-Type': 'application/json',
          'Accept': 'text/event-stream',
          'X-User-Id': getUserId(),
        },
        body: JSON.stringify({ content, ...(opts || {}) }),
      })
      if (!res.ok) {
        const text = await res.text()
        onEvent({ type: 'error', data: { message: text } })
        return
      }
      const reader = res.body.getReader()
      const decoder = new TextDecoder()
      let buffer = ''
      while (true) {
        const { value, done } = await reader.read()
        if (done) break
        buffer += decoder.decode(value, { stream: true })

        const chunks = buffer.split('\n\n')
        buffer = chunks.pop()
        for (const chunk of chunks) {
          const lines = chunk.split('\n')
          let event = 'message'
          let data = ''
          for (const line of lines) {
            if (line.startsWith('event: ')) event = line.slice(7)
            else if (line.startsWith('data: ')) data += line.slice(6)
          }
          if (data) {
            try { onEvent({ type: event, data: JSON.parse(data) }) }
            catch { onEvent({ type: event, data: { raw: data } }) }
          }
        }
      }
    } catch (e) {
      if (e.name !== 'AbortError') {
        onEvent({ type: 'error', data: { message: e.message } })
      }
    }
  })()

  return controller
}
