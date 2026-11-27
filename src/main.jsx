import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter, Routes, Route } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import Shell from './components/Shell'
import Home from './pages/Home'
import { LanguageProvider } from './i18n/LanguageContext'
import './styles/home.css'

// apply the saved theme before the first paint (no flash)
document.documentElement.dataset.theme = localStorage.getItem('theme') || (window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light')

const queryClient = new QueryClient({ defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } } })

ReactDOM.createRoot(document.getElementById('root')).render(
  <QueryClientProvider client={queryClient}>
    <LanguageProvider>
      <BrowserRouter>
        <Routes>
          <Route element={<Shell />}>
            <Route path="/" element={<Home />} />
            {/* next pages: /overview /incidents /merchants /transactions /forecast /replay /evaluation */}
          </Route>
        </Routes>
      </BrowserRouter>
    </LanguageProvider>
  </QueryClientProvider>
)