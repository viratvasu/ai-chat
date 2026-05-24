import { useEffect, useState } from 'react'
import { api } from '../api/client.js'
import Confirm from './Confirm.jsx'

export default function Sidebar({ activeId, onSelect, onNew, refreshKey, open, onClose }) {
  const [items, setItems] = useState([])
  const [showArchived, setShowArchived] = useState(false)
  const [loading, setLoading] = useState(false)
  const [confirm, setConfirm] = useState(null) // { id, action: 'archive' | 'restore', title }

  async function load() {
    setLoading(true)
    try {
      const r = await api.listConversations(!showArchived)
      setItems(r.items)
    } catch (e) {
      console.error(e)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { load() }, [showArchived, refreshKey])

  function askArchive(c, e) {
    e.stopPropagation()
    setConfirm({ id: c.id, action: 'archive', title: c.title || 'Untitled chat' })
  }

  function askRestore(c, e) {
    e.stopPropagation()
    setConfirm({ id: c.id, action: 'restore', title: c.title || 'Untitled chat' })
  }

  async function applyConfirm() {
    if (!confirm) return
    const isArchive = confirm.action === 'archive'
    await api.patchConversation(confirm.id, { is_active: !isArchive })
    setConfirm(null)
    load()
  }

  function pick(id) {
    onSelect(id)
    onClose?.()
  }

  return (
    <>
      <div className={`backdrop ${open ? 'show' : ''}`} onClick={onClose} />
      <aside className={`sidebar ${open ? 'open' : ''}`}>
        <button className="btn primary block new-chat" onClick={() => { onNew(); onClose?.() }}>
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5">
            <line x1="12" y1="5" x2="12" y2="19" />
            <line x1="5" y1="12" x2="19" y2="12" />
          </svg>
          New chat
        </button>

        <div className="sidebar-section-head">
          <span>Conversations</span>
          <label className="switch" title="Show archived">
            <input
              type="checkbox"
              checked={showArchived}
              onChange={(e) => setShowArchived(e.target.checked)}
            />
            <span className="switch-track"><span className="switch-thumb" /></span>
            <span className="switch-label">Archived</span>
          </label>
        </div>

        <div className="conv-list">
          {loading && (
            <div className="muted center small empty-list">
              <span className="spinner" />
            </div>
          )}
          {!loading && items.length === 0 && (
            <div className="muted center small empty-list">No conversations yet</div>
          )}
          {items.map((c) => (
            <div
              key={c.id}
              className={`conv-item ${c.id === activeId ? 'active' : ''}`}
              onClick={() => pick(c.id)}
            >
              <div className="conv-title">{c.title || 'Untitled chat'}</div>
              <div className="conv-meta">
                <span>{c.message_count} msg</span>
                <span>·</span>
                <span>{formatDate(c.updated_at)}</span>
              </div>
              {c.is_active ? (
                <button
                  className="icon-btn conv-action"
                  onClick={(e) => askArchive(c, e)}
                  aria-label="Archive"
                  title="Archive"
                >
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                    <rect x="2" y="4" width="20" height="5" rx="1" />
                    <path d="M4 9v10a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1V9" />
                    <line x1="10" y1="13" x2="14" y2="13" />
                  </svg>
                </button>
              ) : (
                <button
                  className="icon-btn conv-action"
                  onClick={(e) => askRestore(c, e)}
                  aria-label="Restore"
                  title="Restore"
                >
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                    <path d="M3 12a9 9 0 1 0 3-6.7" />
                    <polyline points="3 4 3 10 9 10" />
                  </svg>
                </button>
              )}
            </div>
          ))}
        </div>
      </aside>

      <Confirm
        open={!!confirm}
        title={confirm?.action === 'archive' ? 'Archive this conversation?' : 'Restore this conversation?'}
        message={
          confirm?.action === 'archive'
            ? `"${confirm.title}" will be hidden from your main list. You can restore it anytime.`
            : `"${confirm?.title}" will be moved back to your active list.`
        }
        confirmLabel={confirm?.action === 'archive' ? 'Archive' : 'Restore'}
        danger={confirm?.action === 'archive'}
        onConfirm={applyConfirm}
        onCancel={() => setConfirm(null)}
      />
    </>
  )
}

function formatDate(iso) {
  const d = new Date(iso)
  const now = new Date()
  const sameDay = d.toDateString() === now.toDateString()
  if (sameDay) return d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })
  const days = Math.floor((now - d) / 86400000)
  if (days < 7) return d.toLocaleDateString([], { weekday: 'short' })
  return d.toLocaleDateString([], { month: 'short', day: 'numeric' })
}
