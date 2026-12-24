import { BrowserRouter, Route, Routes } from 'react-router-dom'
import { LiveProvider } from './hooks/useLive'
import { ToastProvider } from './hooks/useToast'
import AppLayout from './layouts/AppLayout'
import Overview from './pages/Overview'
import EdgeIntelligence from './pages/EdgeIntelligence'
import AgentCenter from './pages/AgentCenter'
import FeedbackIntelligence from './pages/FeedbackIntelligence'
import ClassExplorer from './pages/ClassExplorer'
import ValidationCenter from './pages/ValidationCenter'
import MemoryManager from './pages/MemoryManager'
import EvaluationCenter from './pages/EvaluationCenter'

export const ROUTES = [
  ['/', Overview], ['/edge', EdgeIntelligence], ['/agent', AgentCenter], ['/feedback', FeedbackIntelligence],
  ['/classes', ClassExplorer], ['/validation', ValidationCenter], ['/memory', MemoryManager], ['/evaluation', EvaluationCenter],
]

export default function App() {
  return (
    <ToastProvider>
      <LiveProvider>
        <BrowserRouter>
          <Routes>
            <Route element={<AppLayout />}>
              {ROUTES.map(([path, C]) => <Route key={path} index={path === '/'} path={path === '/' ? undefined : path.slice(1)} element={<C />} />)}
            </Route>
          </Routes>
        </BrowserRouter>
      </LiveProvider>
    </ToastProvider>
  )
}
