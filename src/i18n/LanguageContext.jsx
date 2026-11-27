import { createContext, useContext, useEffect, useState } from 'react'
import { T, LOCALES } from './translations'

const Ctx = createContext(null)

export function LanguageProvider({ children }) {
    const [lang, setLang] = useState(() => localStorage.getItem('lang') || 'en')
    useEffect(() => {
        document.documentElement.lang = lang
        document.documentElement.dir = lang === 'ar' ? 'rtl' : 'ltr'
        localStorage.setItem('lang', lang)
    }, [lang])
    return <Ctx.Provider value={{ lang, setLang, t: T[lang], locale: LOCALES[lang] }}>{children}</Ctx.Provider>
}
export const useLang = () => useContext(Ctx)