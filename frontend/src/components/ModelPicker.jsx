import { useEffect, useRef, useState } from 'react'
import { api } from '../api/client.js'

const STORAGE_KEY = 'selected_model'

export function loadModel() {
  return localStorage.getItem(STORAGE_KEY) || ''
}
export function saveModel(id) {
  if (id) localStorage.setItem(STORAGE_KEY, id)
  else localStorage.removeItem(STORAGE_KEY)
}

export default function ModelPicker({ value, onChange }) {
  const [models, setModels] = useState([])
  const [defaultId, setDefaultId] = useState(null)
  const [loading, setLoading] = useState(true)
  const [open, setOpen] = useState(false)
  const wrapRef = useRef(null)

  useEffect(() => {
    api.listModels()
      .then((r) => {
        const items = r.items || []
        setModels(items)
        setDefaultId(r.default || null)
        if (value && !items.some((m) => m.id === value)) onChange('')
      })
      .catch(console.error)
      .finally(() => setLoading(false))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    function onDoc(e) {
      if (!wrapRef.current?.contains(e.target)) setOpen(false)
    }
    function onKey(e) { if (e.key === 'Escape') setOpen(false) }
    if (open) {
      document.addEventListener('mousedown', onDoc)
      document.addEventListener('keydown', onKey)
    }
    return () => {
      document.removeEventListener('mousedown', onDoc)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])

  if (loading) return <span className="muted small">Loading models…</span>
  if (models.length === 0) {
    return <span className="muted small warn-text">No provider keys configured</span>
  }

  const selected = models.find((m) => m.id === value)
  const defaultLabel = models.find((m) => m.id === defaultId)?.label || defaultId
  const buttonLabel = selected
    ? selected.label
    : defaultLabel ? `Default · ${defaultLabel}` : 'Default'

  function pick(id) {
    onChange(id)
    setOpen(false)
  }

  return (
    <div className={`mp ${open ? 'open' : ''}`} ref={wrapRef}>
      <button
        type="button"
        className="mp-button"
        onClick={() => setOpen((v) => !v)}
        title="Switch model"
      >
        <span className="mp-label">{buttonLabel}</span>
        <svg className="mp-chev" width="10" height="10" viewBox="0 0 10 10">
          <path d="M2 4l3 3 3-3" stroke="currentColor" strokeWidth="1.5" fill="none" strokeLinecap="round" />
        </svg>
      </button>

      {open && (
        <div className="mp-menu" role="listbox">
          <button
            type="button"
            className={`mp-option ${!value ? 'selected' : ''}`}
            onClick={() => pick('')}
            role="option"
          >
            <span className="mp-option-label">
              {defaultLabel ? `Default · ${defaultLabel}` : 'Default'}
            </span>
            {!value && <Check />}
          </button>
          {models.map((m) => (
            <button
              key={m.id}
              type="button"
              className={`mp-option ${value === m.id ? 'selected' : ''}`}
              onClick={() => pick(m.id)}
              role="option"
            >
              <span className="mp-option-label">{m.label}</span>
              {value === m.id && <Check />}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

function Check() {
  return (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
      <polyline points="20 6 9 17 4 12" />
    </svg>
  )
}
