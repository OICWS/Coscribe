import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import { ErrorBoundary } from './components/ErrorBoundary.tsx'
import { startAppearance, useAppearance } from './lib/appearance.ts'
import { sendTokenWithWrites } from './lib/launchToken.ts'
import { PANEL_WINDOW } from './lib/panelWindows.ts'
import { moveOldAllowedSites } from './lib/oldAllowedSites.ts'
import { PanelWindow } from './components/dock'
import { FirstWorkspaceDialog } from './components/FirstWorkspaceDialog.tsx'
import { Tour } from './components/onboarding'
import { InterfaceZoomNotice } from './components/InterfaceZoomNotice'

startAppearance(Boolean(PANEL_WINDOW))
sendTokenWithWrites()
if (!PANEL_WINDOW) void moveOldAllowedSites().catch(() => undefined)

function Interface() {
  // Re-render the existing tree so switching language preserves dialogs, drafts and sockets.
  useAppearance()
  return PANEL_WINDOW ? <PanelWindow panel={PANEL_WINDOW} /> : <><App /><FirstWorkspaceDialog /><Tour /></>
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ErrorBoundary>
      <Interface />
      <InterfaceZoomNotice />
    </ErrorBoundary>
  </StrictMode>,
)
