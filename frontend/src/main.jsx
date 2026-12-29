import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.jsx'
import { Toaster } from './ui/toast.jsx'
import ConfirmDialogHost from './ui/ConfirmDialog.jsx'

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <App />
    <Toaster />
    <ConfirmDialogHost />
  </StrictMode>,
)
