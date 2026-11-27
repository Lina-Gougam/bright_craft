import { createContext, useContext, useEffect, useState } from 'react'
import { T, LOCALES } from './translations'
import { MT } from './merchantsT'
import { TX } from './transactionsT'
import { FC } from './forecastT'
import { ID } from './incidentT'
import { RP } from './replayT'
import { EV } from './evaluationT'
import { CL } from './clusteringT'
import { CM } from './compareT'

// adds the Merchants pages texts to the translations (t.mer), the Transactions page texts (t.tx) and the Forecast page texts (t.fc2)
Object.keys(MT).forEach((l) => { T[l].mer = MT[l] })
Object.keys(TX).forEach((l) => { T[l].tx = TX[l] })
Object.keys(FC).forEach((l) => { T[l].fc2 = FC[l] }) // Forecast page texts (t.fc2)
Object.keys(ID).forEach((l) => { T[l].inc3 = ID[l] }) // Incident detail page texts (t.inc3)
Object.keys(RP).forEach((l) => { T[l].rp = RP[l] }) // Replay page texts (t.rp)
Object.keys(EV).forEach((l) => { T[l].ev = EV[l] }) // Evaluation page texts (t.ev)
Object.keys(CL).forEach((l) => { T[l].cl = CL[l]; T[l].nav[8] = CL[l].nav }) // Clustering page texts (t.cl) and its menu label
Object.keys(CM).forEach((l) => { T[l].cm = CM[l]; T[l].nav[9] = CM[l].nav }) // Compare page texts (t.cm) and its menu label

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