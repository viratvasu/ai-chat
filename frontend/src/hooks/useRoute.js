import { useEffect, useState } from 'react'

const CONV_RE = /^\/c\/([0-9a-fA-F-]{36})$/

function readConvFromPath() {
  const m = CONV_RE.exec(window.location.pathname)
  return m ? m[1] : null
}

export function useConversationRoute() {
  const [convId, setConvId] = useState(readConvFromPath)

  useEffect(() => {
    function onPop() { setConvId(readConvFromPath()) }
    window.addEventListener('popstate', onPop)
    return () => window.removeEventListener('popstate', onPop)
  }, [])

  function navigate(id) {
    const path = id ? `/c/${id}` : '/'
    if (window.location.pathname !== path) {
      window.history.pushState({}, '', path)
    }
    setConvId(id)
  }

  return [convId, navigate]
}
