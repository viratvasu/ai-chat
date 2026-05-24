import { useState } from 'react'

export default function Login({ onSubmit }) {
  const [value, setValue] = useState('')

  function submit(e) {
    e.preventDefault()
    const v = value.trim()
    if (!v) return
    onSubmit(v)
  }

  return (
    <div className="login-overlay">
      <form className="login-card" onSubmit={submit}>
        <div className="login-logo">✦</div>
        <h1>Welcome to ai-chat</h1>
        <p className="muted">Enter a username to continue. No password — this is a demo.</p>
        <input
          autoFocus
          placeholder="e.g. vasu"
          value={value}
          onChange={(e) => setValue(e.target.value)}
        />
        <button type="submit" className="btn primary block" disabled={!value.trim()}>
          Continue
        </button>
      </form>
    </div>
  )
}
