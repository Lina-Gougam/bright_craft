import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter, Routes, Route, Navigate, useLocation } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import Shell from './components/Shell'
import Home from './pages/Home'
import Overview from './pages/Overview'
import Incidents from './pages/Incidents'
import IncidentDetail from './pages/IncidentDetail'
import Merchants from './pages/Merchants'
import MerchantDetail from './pages/MerchantDetail'
import Transactions from './pages/Transactions'
import Forecast from './pages/Forecast'
import Replay from './pages/Replay'
import Clustering from './pages/Clustering'
import Compare from './pages/Compare'
import Evaluation from './pages/Evaluation'
import Login from './pages/Login'
import { getSession } from './api/auth'
import { LanguageProvider } from './i18n/LanguageContext'
import './styles/home.css'
import './styles/merchants.css'
import './styles/Transactions.css'
import './styles/forecast.css'
import './styles/incident.css'
import './styles/replay.css'
import './styles/evaluation.css'
import './styles/sidebar.css'
import './styles/clustering.css'
import './styles/compare.css'

// apply the saved theme before the first paint (no flash)
document.documentElement.dataset.theme = localStorage.getItem('theme') || (window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light')

const queryClient = new QueryClient({ defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } } })

// pages are only shown to a signed-in admin, others go to the sign-in page
function Protected() {
  const { pathname, search } = useLocation()
  return getSession() ? <Shell /> : <Navigate to="/login" replace state={{ from: { pathname, search } }} />
}

ReactDOM.createRoot(document.getElementById('root')).render(
  <QueryClientProvider client={queryClient}>
    <LanguageProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route element={<Protected />}>
            <Route path="/" element={<Home />} />
            <Route path="/overview" element={<Overview />} />
            <Route path="/incidents" element={<Incidents />} />
            <Route path="/incidents/:id" element={<IncidentDetail />} />
            <Route path="/merchants" element={<Merchants />} />
            <Route path="/merchants/:id" element={<MerchantDetail />} />
            <Route path="/transactions" element={<Transactions />} />
            <Route path="/forecast" element={<Forecast />} />
            <Route path="/replay" element={<Replay />} />
            <Route path="/clustering" element={<Clustering />} />
            <Route path="/compare" element={<Compare />} />
            <Route path="/evaluation" element={<Evaluation />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </LanguageProvider>
  </QueryClientProvider>
)