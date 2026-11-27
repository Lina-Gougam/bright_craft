import { useLang } from '../i18n/LanguageContext'

// Loading skeleton / error with retry / content, for one react-query result
export default function Async({ q, h = 120, children }) {
    const { t } = useLang()
    if (q.isLoading || (q.fetchStatus === 'idle' && !q.data && !q.isError)) return <div className="skel" style={{ height: h }} />
    if (q.isError || !q.data) return <div className="err">{t.error} <button onClick={() => q.refetch()}>{t.retry}</button></div>
    return <>{children(q.data)}</>
}