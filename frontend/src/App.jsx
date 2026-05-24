import { useState } from 'react'
import Sidebar from './components/Sidebar.jsx'
import Chat from './components/Chat.jsx'
import Login from './components/Login.jsx'
import TopBar from './components/TopBar.jsx'
import Confirm from './components/Confirm.jsx'
import { getUserId, setUserId, clearUserId } from './api/client.js'
import { useConversationRoute } from './hooks/useRoute.js'
import './app.css'

export default function App() {
  const [userId, setUid] = useState(getUserId())
  const [activeId, navigate] = useConversationRoute()
  const [pendingNew, setPendingNew] = useState(false)
  const [refreshKey, setRefreshKey] = useState(0)
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [logoutOpen, setLogoutOpen] = useState(false)

  function login(id) {
    setUserId(id)
    setUid(id)
  }

  function doLogout() {
    clearUserId()
    setUid(null)
    navigate(null)
    setPendingNew(false)
    setLogoutOpen(false)
  }

  function onNew() {
    navigate(null)
    setPendingNew(true)
  }

  function onSelect(id) {
    navigate(id)
    setPendingNew(false)
  }

  function onConversationCreated(id) {
    navigate(id)
    setPendingNew(false)
    setRefreshKey((k) => k + 1)
  }

  if (!userId) {
    return <Login onSubmit={login} />
  }

  return (
    <div className="app">
      <TopBar
        userId={userId}
        onLogout={() => setLogoutOpen(true)}
        onToggleSidebar={() => setSidebarOpen((v) => !v)}
      />
      <Confirm
        open={logoutOpen}
        title="Log out?"
        message="You'll need to enter your username again to continue."
        confirmLabel="Log out"
        danger
        onConfirm={doLogout}
        onCancel={() => setLogoutOpen(false)}
      />
      <div className="main">
        <Sidebar
          activeId={activeId}
          onSelect={onSelect}
          onNew={onNew}
          refreshKey={refreshKey}
          open={sidebarOpen}
          onClose={() => setSidebarOpen(false)}
        />
        <Chat
          conversationId={activeId}
          pendingNew={pendingNew}
          onConversationCreated={onConversationCreated}
          onConversationChanged={() => setRefreshKey((k) => k + 1)}
        />
      </div>
    </div>
  )
}
