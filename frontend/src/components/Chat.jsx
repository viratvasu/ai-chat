import { useEffect, useRef, useState } from 'react'
import { api, streamMessage } from '../api/client.js'
import ModelPicker, { loadModel, saveModel } from './ModelPicker.jsx'
import Markdown from './Markdown.jsx'

export default function Chat({ conversationId, pendingNew, onConversationCreated, onConversationChanged }) {
  const [conv, setConv] = useState(null)
  const [messages, setMessages] = useState([])
  const [input, setInput] = useState('')
  const [streaming, setStreaming] = useState(false)
  const [streamingText, setStreamingText] = useState('')
  const [model, setModel] = useState(loadModel())
  const controllerRef = useRef(null)
  const scrollerRef = useRef(null)
  const taRef = useRef(null)
  const skipNextLoadRef = useRef(false)

  function updateModel(id) {
    setModel(id)
    saveModel(id)
  }

  useEffect(() => {
    if (!conversationId) {
      setConv(null); setMessages([]); setStreamingText('')
      return
    }
    if (skipNextLoadRef.current) {
      skipNextLoadRef.current = false
      return  // we just created it via send(); don't wipe in-flight messages
    }
    api.getConversation(conversationId).then((c) => {
      setConv(c); setMessages(c.messages || []); setStreamingText('')
    }).catch(console.error)
  }, [conversationId])

  useEffect(() => {
    scrollerRef.current?.scrollTo({ top: scrollerRef.current.scrollHeight, behavior: 'smooth' })
  }, [messages, streamingText])

  function autoGrow() {
    const ta = taRef.current
    if (!ta) return
    ta.style.height = 'auto'
    ta.style.height = Math.min(ta.scrollHeight, 200) + 'px'
  }
  useEffect(autoGrow, [input])

  async function send(e) {
    e?.preventDefault()
    if (!input.trim() || streaming) return
    if (!conversationId && !pendingNew) return

    const userText = input
    const usedModel = model
    setInput('')
    setMessages((m) => [
      ...m,
      {
        id: `tmp-${Date.now()}`,
        role: 'user',
        content: userText,
        status: 'complete',
        model: usedModel,
      },
    ])
    setStreaming(true)
    setStreamingText('')

    // Create conversation lazily if this is a brand-new chat.
    let convId = conversationId
    if (!convId && pendingNew) {
      try {
        const c = await api.createConversation(null)
        convId = c.id
        skipNextLoadRef.current = true  // keep the in-flight user message
        onConversationCreated?.(c.id)
      } catch (e) {
        finish(null, '', 'error', e.message, usedModel)
        return
      }
    }

    let assistantId = null
    let assistantModel = usedModel
    let accumulated = ''

    const payload = usedModel ? { model: usedModel } : {}

    controllerRef.current = streamMessage(convId, userText, payload, (ev) => {
      if (ev.type === 'assistant_start') {
        assistantId = ev.data.id
        assistantModel = ev.data.model || usedModel
      } else if (ev.type === 'token') {
        accumulated += ev.data.delta || ''
        setStreamingText(accumulated)
      } else if (ev.type === 'done') {
        finish(assistantId, accumulated, ev.data.status || 'complete', null, assistantModel)
      } else if (ev.type === 'error') {
        finish(assistantId, accumulated, 'error', ev.data.message, assistantModel)
      }
    })
  }

  function finish(id, text, status, errorMsg, usedModel) {
    const isError = status === 'error'
    const hasContent = !!text
    if (isError || hasContent) {
      setMessages((m) => [
        ...m,
        {
          id: id || `err-${Date.now()}`,
          role: 'assistant',
          content: isError ? `⚠ ${errorMsg || 'error'}` : text,
          status,
          model: usedModel,
        },
      ])
    }
    setStreamingText('')
    setStreaming(false)
    controllerRef.current = null
    onConversationChanged?.()
  }

  // Refresh header title when conversation changes (title may have been auto-set).
  useEffect(() => {
    if (!conversationId || streaming) return
    api.getConversation(conversationId).then((c) => setConv(c)).catch(() => {})
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [conversationId, messages.length])

  function cancel() {
    controllerRef.current?.abort()
    finish(null, streamingText, 'cancelled', null, model)
  }

  function onKeyDown(e) {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      send()
    }
  }

  if (!conversationId && !pendingNew) {
    return (
      <section className="chat">
        <div className="empty">
          <div className="empty-mark">✦</div>
          <h2>Start a new conversation</h2>
          <p className="muted">Pick one from the sidebar or create a new chat.</p>
        </div>
      </section>
    )
  }

  return (
    <section className="chat">
      <header className="chat-head">
        <div className="chat-title-block">
          <div className="chat-title">{conv?.title || 'Untitled chat'}</div>
        </div>
      </header>

      <div className="messages" ref={scrollerRef}>
        {messages.length === 0 && !streaming && (
          <div className="empty">
            <div className="empty-mark small">✦</div>
            <p className="muted">Say hi to start the conversation.</p>
          </div>
        )}
        {messages.map((m, i) => (
          <div key={m.id || i} className={`msg-row ${m.role}`}>
            <div className="avatar small">{m.role === 'user' ? 'U' : '✦'}</div>
            <div className="msg-bubble">
              <div className="msg-body">
                {m.role === 'assistant' ? <Markdown>{m.content}</Markdown> : m.content}
              </div>
              <div className="msg-meta">
                {m.model && <span className="tag">{prettyModel(m.model)}</span>}
                {m.status === 'cancelled' && <span className="tag warn">cancelled</span>}
              </div>
            </div>
          </div>
        ))}
        {streaming && (
          <div className="msg-row assistant">
            <div className="avatar small">✦</div>
            <div className="msg-bubble">
              <div className="msg-body">
                {streamingText ? (
                  <>
                    <Markdown>{streamingText}</Markdown>
                    <span className="cursor" />
                  </>
                ) : (
                  <div className="dot-loader"><span /><span /><span /></div>
                )}
              </div>
              {model && <div className="msg-meta"><span className="tag">{prettyModel(model)}</span></div>}
            </div>
          </div>
        )}
      </div>

      <form className="composer" onSubmit={send}>
        <div className="composer-box">
          <textarea
            ref={taRef}
            rows={1}
            placeholder="Message ai-chat…"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={onKeyDown}
          />
          <div className="composer-actions">
            <ModelPicker value={model} onChange={updateModel} />
            {streaming ? (
              <button type="button" className="btn danger send-btn" onClick={cancel} title="Stop">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor">
                  <rect x="6" y="6" width="12" height="12" rx="2" />
                </svg>
                <span className="send-label">Stop</span>
              </button>
            ) : (
              <button type="submit" className="btn primary send-btn" disabled={!input.trim()} title="Send">
                <span className="send-label">Send</span>
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
                  <line x1="22" y1="2" x2="11" y2="13" />
                  <polygon points="22 2 15 22 11 13 2 9 22 2" />
                </svg>
              </button>
            )}
          </div>
        </div>
      </form>
    </section>
  )
}

function prettyModel(id) {
  // "groq/llama-3.3-70b-versatile" -> "llama-3.3-70b-versatile · groq"
  if (!id) return ''
  const [provider, ...rest] = id.split('/')
  const name = rest.join('/') || provider
  return `${name} · ${provider}`
}
