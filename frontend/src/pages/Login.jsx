import { useEffect, useState } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router-dom'
import { DEMO, getSession, login } from '../api/auth'
import { USE_MOCK } from '../api/home'
import { useLang } from '../i18n/LanguageContext'
import { LANGS } from '../i18n/translations'
import PulseSculpture from '../components/PulseSculpture'
import '../styles/login.css'

const TXT = {
    en: {
        product: 'Pulse Dashboard', welcome: 'Welcome back', hint: 'Sign in to your administrator space.', email: 'Email address', password: 'Password',
        show: 'Show password', hide: 'Hide password', remember: 'Keep me signed in', submit: 'Sign in', loading: 'Signing in…', ok: 'Welcome!',
        eEmail: 'Enter a valid email address.', ePass: 'Enter your password.', eWrong: 'Wrong email or password.', eServer: 'The server did not answer. Try again.',
        demo: 'Use the demo account', secure: 'Restricted to authorised administrators', theme: 'Theme', lang: 'Language',
        shapes: ['Merchants', 'Payments', 'Network', 'Pulse', 'SATIM'], play: 'Move · drag to spin · click to send a pulse',
    },
    fr: {
        product: 'Pulse Dashboard', welcome: 'Bon retour', hint: 'Connectez-vous à votre espace administrateur.', email: 'Adresse e-mail', password: 'Mot de passe',
        show: 'Afficher le mot de passe', hide: 'Masquer le mot de passe', remember: 'Rester connecté', submit: 'Se connecter', loading: 'Connexion…', ok: 'Bienvenue !',
        eEmail: 'Saisissez une adresse e-mail valide.', ePass: 'Saisissez votre mot de passe.', eWrong: 'E-mail ou mot de passe incorrect.', eServer: 'Le serveur n’a pas répondu. Réessayez.',
        demo: 'Utiliser le compte de démo', secure: 'Réservé aux administrateurs autorisés', theme: 'Thème', lang: 'Langue',
        shapes: ['Commerçants', 'Paiements', 'Réseau', 'Pouls', 'SATIM'], play: 'Bougez · glissez pour tourner · cliquez pour envoyer une impulsion',
    },
    ar: {
        product: 'Pulse Dashboard', welcome: 'مرحباً بعودتك', hint: 'سجّل الدخول إلى فضاء المسؤول.', email: 'البريد الإلكتروني', password: 'كلمة المرور',
        show: 'إظهار كلمة المرور', hide: 'إخفاء كلمة المرور', remember: 'ابقَ متصلاً', submit: 'تسجيل الدخول', loading: 'جارٍ الدخول…', ok: 'أهلاً بك!',
        eEmail: 'أدخل عنوان بريد صحيحاً.', ePass: 'أدخل كلمة المرور.', eWrong: 'البريد الإلكتروني أو كلمة المرور غير صحيحة.', eServer: 'لم يستجب الخادم. حاول مجدداً.',
        demo: 'استخدم حساب العرض', secure: 'خاص بالمسؤولين المصرّح لهم', theme: 'المظهر', lang: 'اللغة',
        shapes: ['التجار', 'المدفوعات', 'الشبكة', 'النبض', 'SATIM'], play: 'حرّك · اسحب للتدوير · انقر لإرسال نبضة',
    },
}

// the heartbeat line moving at the bottom of the background
const WAVE = 'M0 60' + 'h70l12-14 12 14h16l10-44 16 78 12-34h22l14-18 16 18h100'.repeat(4)

export function PulseLogo() {
    return (
        <svg className="au-mark" viewBox="0 0 64 64" aria-hidden="true">
            <rect width="64" height="64" rx="18" />
            <path d="M9 34h11l5-13 9 27 7-20 3 6h11" />
        </svg>
    )
}

const Icon = ({ d }) => <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={d} /></svg>
const MAIL = 'M4 5h16a1 1 0 0 1 1 1v12a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1zm-1 2 9 6 9-6'
const LOCK = 'M6 11h12a1 1 0 0 1 1 1v8a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1v-8a1 1 0 0 1 1-1zm2 0V7a4 4 0 0 1 8 0v4m-4 4v2'
const EYE = 'M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12zm10 3a3 3 0 1 0 0-6 3 3 0 0 0 0 6z'
const EYE_OFF = EYE + 'M3 3l18 18'

export default function Login() {
    const { lang, setLang } = useLang()
    const L = TXT[lang] || TXT.en
    const navigate = useNavigate()
    const from = useLocation().state?.from
    const [already] = useState(() => Boolean(getSession()))
    const [email, setEmail] = useState('')
    const [password, setPassword] = useState('')
    const [remember, setRemember] = useState(false)
    const [show, setShow] = useState(false)
    const [state, setState] = useState('idle') // idle | loading | ok
    const [error, setError] = useState(null) // { field, key }
    const [tries, setTries] = useState(0) // replays the shake animation
    const [theme, setTheme] = useState(document.documentElement.dataset.theme || 'light')

    useEffect(() => { document.documentElement.dataset.theme = theme; localStorage.setItem('theme', theme) }, [theme])
    useEffect(() => {
        if (state !== 'ok') return
        const id = setTimeout(() => navigate(from || '/', { replace: true }), 900)
        return () => clearTimeout(id)
    }, [state]) // eslint-disable-line react-hooks/exhaustive-deps

    if (already) return <Navigate to="/" replace />

    // the background follows the mouse a little
    const move = (e) => {
        e.currentTarget.style.setProperty('--mx', (e.clientX / window.innerWidth - .5).toFixed(3))
        e.currentTarget.style.setProperty('--my', (e.clientY / window.innerHeight - .5).toFixed(3))
    }
    const fail = (field, key) => { setError({ field, key }); setTries((n) => n + 1) }
    const submit = async (e) => {
        e.preventDefault()
        if (state !== 'idle') return
        if (!/^[^\s@]+@[^\s@]+$/.test(email.trim())) return fail('email', 'eEmail')
        if (!password) return fail('password', 'ePass')
        setError(null); setState('loading')
        try {
            await login(email, password, remember)
            setState('ok')
        } catch (err) {
            setState('idle')
            fail('both', err.message === '401' ? 'eWrong' : 'eServer')
        }
    }
    const type = (setter) => (e) => { setter(e.target.value); setError(null) }
    const bad = (field) => Boolean(error) && (error.field === field || error.field === 'both')

    return (
        <div className={'au' + (state === 'ok' ? ' done' : '')} onPointerMove={move}>
            <div className="au-bg" aria-hidden="true">
                <div className="au-shapes">{[1, 2, 3, 4, 5].map((n) => <i key={n} className={`au-blob b${n}`} />)}</div>
                <div className="au-grid" />
                <svg className="au-wave" viewBox="0 0 1200 120" preserveAspectRatio="none">
                    <path d={WAVE} pathLength="100" />
                </svg>
            </div>

            <div className="au-tools">
                <button type="button" title={L.theme} aria-label={L.theme} onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}>{theme === 'dark' ? '☀' : '☾'}</button>
                <button type="button" className="au-lang" title={L.lang} onClick={() => setLang(LANGS[(LANGS.indexOf(lang) + 1) % LANGS.length])}>{lang.toUpperCase()}</button>
            </div>

            <div className="au-layout">
                <PulseSculpture labels={L.shapes} hint={L.play} done={state === 'ok'} errors={tries} />

                <div className="au-card">
                    <form key={tries} className={'au-form' + (error ? ' shake' : '')} onSubmit={submit} noValidate>
                        <div className="au-id"><PulseLogo /><div><b>SATIM</b><small>{L.product}</small></div></div>

                        <h2>{L.welcome}</h2>
                        <p className="au-mu">{L.hint}</p>

                        <label htmlFor="au-email">{L.email}</label>
                        <div className={'au-field' + (bad('email') ? ' bad' : '')}>
                            <Icon d={MAIL} />
                            <input id="au-email" type="email" dir="ltr" autoComplete="username" autoFocus placeholder={DEMO.email} value={email} onChange={type(setEmail)} aria-invalid={bad('email')} />
                        </div>

                        <label htmlFor="au-pass">{L.password}</label>
                        <div className={'au-field' + (bad('password') ? ' bad' : '')}>
                            <Icon d={LOCK} />
                            <input id="au-pass" type={show ? 'text' : 'password'} dir="ltr" autoComplete="current-password" placeholder={DEMO.password} value={password} onChange={type(setPassword)} aria-invalid={bad('password')} />
                            <button type="button" title={show ? L.hide : L.show} aria-label={show ? L.hide : L.show} onClick={() => setShow(!show)}><Icon d={show ? EYE_OFF : EYE} /></button>
                        </div>

                        <label className="au-check"><input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} /><span>{L.remember}</span></label>
                        <p className="au-error" role="alert">{error ? L[error.key] : ''}</p>

                        <button type="submit" className={'au-submit ' + state} disabled={state !== 'idle'}>
                            {state === 'loading' && <i className="au-spin" />}
                            {state === 'ok' ? `✓ ${L.ok}` : state === 'loading' ? L.loading : <>{L.submit}<span className="au-arrow">→</span></>}
                        </button>
                        {USE_MOCK && <button type="button" className="au-demo" onClick={() => { setEmail(DEMO.email); setPassword(DEMO.password); setError(null) }}>{L.demo}</button>}
                        <p className="au-secure"><Icon d={LOCK} />{L.secure}</p>
                    </form>
                </div>
            </div>
        </div>
    )
}