export default function TopBar({ userId, onLogout, onToggleSidebar }) {
  return (
    <header className="topbar">
      <button className="icon-btn mobile-only" onClick={onToggleSidebar} aria-label="Menu">
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
          <line x1="3" y1="6" x2="21" y2="6" />
          <line x1="3" y1="12" x2="21" y2="12" />
          <line x1="3" y1="18" x2="21" y2="18" />
        </svg>
      </button>
      <div className="brand">
        <span className="brand-mark">✦</span>
        <span className="brand-name">ai-chat</span>
      </div>
      <div className="topbar-right">
        <div className="user-chip">
          <div className="avatar">{userId.slice(0, 1).toUpperCase()}</div>
          <span className="user-name">{userId}</span>
        </div>
        <button className="btn ghost" onClick={onLogout}>Logout</button>
      </div>
    </header>
  )
}
