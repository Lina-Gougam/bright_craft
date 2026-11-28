// Texts of the incident detail page (t.inc3)
const LRM = '‎'
export const ID = {
    en: {
        measure: { rate: 'Rejection rate', count: 'Transaction count' },
        back: '← Back to incidents', score: 'Score', note: 'Add a note...', ack: '✓ Acknowledge', dismiss: '✕ Dismiss', saveError: 'Could not save. Please try again.',
        happened: 'What happened', chart: 'Observed vs expected',
        chartHint: { count: 'Transactions per day, with 13 days of context', rate: 'Rejection rate per day, with 13 days of context' },
        compare: 'Compare and insight', cols: { indicator: 'Indicator', observed: 'Observed', usual: 'Usual', change: 'Change' },
        why: 'Why', whyHint: 'Contributing factors, ranked.',
        impact: 'Financial impact', affected: (n) => `${n} transactions affected`, assumption: 'Assumption: expected amount minus observed amount.',
        diagnosis: 'Diagnosis', single: 'Single merchant', several: (n) => `${n} merchants together`, shared: 'Shared factor:', none: 'none',
        todo: 'What to do', whoActs: (w) => `Who acts: ${w}`,
        similar: 'Similar past cases', similarDemo: 'Static demo examples — not matched against live incidents.', similarPct: (n) => `${n}%  similar`, when: (d, n) => `${d} · duration ${n} day(s)`,
        ended: { normal: (d) => `Ended: back to normal on ${d}`, dismissed: 'Ended: dismissed by the operator' },
        evidence: 'Evidence', observedW: 'Observed window', referenceW: 'Reference window', used: 'Transactions used', affectedL: 'Affected transactions', amount: 'Amount behind the impact', aggregated: 'Aggregated figures only. No card data.',
        draftBtn: '✉ Draft merchant message', viewMerchant: 'View merchant', viewTx: 'View transactions', replay: '↺ Replay this day',
        draft: '✉ Draft message', toMerchant: 'Merchant', toBank: 'Acquiring bank', close: 'Close',
        send: '✉ Send SMS', sending: 'Sending...', sent: 'SMS sent.', sentDemo: 'Demo mode: no real SMS was sent.', sendError: 'The SMS could not be sent. Please try again.',
        sendHint: (to) => `Will be sent to: ${to}`,
        notFound: 'This incident was not found.',
    },
    fr: {
        measure: { rate: 'Taux de rejet', count: 'Nombre de transactions' },
        back: '← Retour aux incidents', score: 'Score', note: 'Ajouter une note...', ack: '✓ Prendre en compte', dismiss: '✕ Rejeter', saveError: 'Impossible d’enregistrer. Veuillez réessayer.',
        happened: 'Ce qui s’est passé', chart: 'Observé vs attendu',
        chartHint: { count: 'Transactions par jour, avec 13 jours de contexte', rate: 'Taux de rejet par jour, avec 13 jours de contexte' },
        compare: 'Comparaison et analyse', cols: { indicator: 'Indicateur', observed: 'Observé', usual: 'Habituel', change: 'Écart' },
        why: 'Pourquoi', whyHint: 'Facteurs contributifs, classés.',
        impact: 'Impact financier', affected: (n) => `${n} transactions concernées`, assumption: 'Hypothèse : montant attendu moins montant observé.',
        diagnosis: 'Diagnostic', single: 'Un seul commerçant', several: (n) => `${n} commerçants ensemble`, shared: 'Facteur commun :', none: 'aucun',
        todo: 'Que faire', whoActs: (w) => `Responsable : ${w}`,
        similar: 'Cas passés similaires', similarDemo: 'Exemples statiques — non rapprochés des incidents réels.', similarPct: (n) => `${n} %  similaire`, when: (d, n) => `${d} · durée ${n} jour(s)`,
        ended: { normal: (d) => `Fin : retour à la normale le ${d}`, dismissed: 'Fin : rejeté par l’opérateur' },
        evidence: 'Preuves', observedW: 'Période observée', referenceW: 'Période de référence', used: 'Transactions utilisées', affectedL: 'Transactions concernées', amount: 'Montant à l’origine de l’impact', aggregated: 'Chiffres agrégés uniquement. Aucune donnée de carte.',
        draftBtn: '✉ Rédiger un message', viewMerchant: 'Voir le commerçant', viewTx: 'Voir les transactions', replay: '↺ Rejouer ce jour',
        draft: '✉ Brouillon du message', toMerchant: 'Commerçant', toBank: 'Banque acquéreuse', close: 'Fermer',
        send: '✉ Envoyer par SMS', sending: 'Envoi...', sent: 'SMS envoyé.', sentDemo: 'Mode démo : aucun SMS réel n’a été envoyé.', sendError: 'Le SMS n’a pas pu être envoyé. Veuillez réessayer.',
        sendHint: (to) => `Sera envoyé à : ${to}`,
        notFound: 'Incident introuvable.',
    },
    ar: {
        measure: { rate: 'نسبة الرفض', count: 'عدد المعاملات' },
        back: 'العودة إلى الحوادث →', score: 'الدرجة', note: 'أضف ملاحظة...', ack: '✓ إقرار', dismiss: '✕ استبعاد', saveError: 'تعذّر الحفظ. حاول مرة أخرى.',
        happened: 'ماذا حدث', chart: 'المرصود مقابل المتوقع',
        chartHint: { count: 'المعاملات يومياً، مع 13 يوماً من السياق', rate: 'نسبة الرفض يومياً، مع 13 يوماً من السياق' },
        compare: 'مقارنة وتحليل', cols: { indicator: 'المؤشر', observed: 'المرصود', usual: 'المعتاد', change: 'التغير' },
        why: 'لماذا', whyHint: 'العوامل المساهمة، مرتبة.',
        impact: 'الأثر المالي', affected: (n) => `${n} معاملة متأثرة`, assumption: 'الافتراض: المبلغ المتوقع ناقص المبلغ المرصود.',
        diagnosis: 'التشخيص', single: 'تاجر واحد', several: (n) => `${n} تجار معاً`, shared: 'العامل المشترك:', none: 'لا يوجد',
        todo: 'ما العمل', whoActs: (w) => `الجهة المسؤولة: ${w}`,
        similar: 'حالات سابقة مشابهة', similarDemo: 'أمثلة تجريبية ثابتة — غير مطابقة للحوادث الفعلية.', similarPct: (n) => `تشابه ${n}%`, when: (d, n) => `${d} · المدة ${n} يوم`,
        ended: { normal: (d) => `انتهت: عودة إلى الوضع الطبيعي في ${d}`, dismissed: 'انتهت: استبعدها المشغّل' },
        evidence: 'الأدلة', observedW: 'فترة الرصد', referenceW: 'الفترة المرجعية', used: 'المعاملات المستخدمة', affectedL: 'المعاملات المتأثرة', amount: 'المبلغ وراء الأثر', aggregated: 'أرقام مجمّعة فقط. لا توجد بيانات بطاقات.',
        draftBtn: '✉ صياغة رسالة للتاجر', viewMerchant: 'عرض التاجر', viewTx: 'عرض المعاملات', replay: '↺ إعادة عرض هذا اليوم',
        draft: '✉ مسودة الرسالة', toMerchant: 'التاجر', toBank: 'البنك المقتني', close: 'إغلاق',
        send: '✉ إرسال SMS', sending: 'جارٍ الإرسال...', sent: 'تم إرسال الرسالة.', sentDemo: 'وضع تجريبي: لم يتم إرسال أي رسالة حقيقية.', sendError: 'تعذّر إرسال الرسالة. حاول مرة أخرى.',
        sendHint: (to) => `سيتم الإرسال إلى: ${to}`,
        notFound: 'لم يتم العثور على هذا الحادث.',
    },
}

// SMS draft, written in the language chosen inside the window (not necessarily the interface language)
const DATE_LOC = { en: 'en-GB', fr: 'fr-FR', ar: 'ar-DZ-u-nu-latn' }
export function buildMessage(lang, to, d) {
    const date = new Date(d.start_date).toLocaleDateString(DATE_LOC[lang], { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' })
    const who = d.merchants.join(', ')
    const type = d.typeNames[lang], ind = d.indicatorNames[lang]
    const cur = lang === 'ar' ? 'د.ج' : 'DZD'
    const amt = d.impact >= 1e6 ? `${(d.impact / 1e6).toFixed(1)}${lang === 'ar' ? ' مليون ' : 'M '}${cur}` : `${Math.round(d.impact / 1e3)}${lang === 'ar' ? ' ألف ' : 'K '}${cur}`
    const val = (v) => (d.metric === 'rate' ? `${LRM}${Math.round(v * 100)}%` : String(v))
    const bank = to === 'bank'
    const L = {
        en: [`Subject: ${type} on ${date} (${who})`, '', bank ? 'Hello,' : `Hello ${who},`, '',
        `The system detected unusual activity since ${date} for ${who}.`, `Observed ${ind}: ${val(d.observed)}. Usual: about ${val(d.usual)}.`,
        d.impact ? `Estimated amount not processed: ${amt}.` : null, '',
        bank ? 'Could you check whether anything changed on the acquiring side (authorisation, routing, terminals)?' : 'Could you confirm whether anything changed on your side (terminal, connection, opening hours)?',
            '', 'Thank you,', 'SATIM monitoring'],
        fr: [`Objet : ${type} le ${date} (${who})`, '', bank ? 'Bonjour,' : `Bonjour ${who},`, '',
        `Le système a détecté une activité inhabituelle depuis le ${date} pour ${who}.`, `${ind} observé : ${val(d.observed)}. Habituel : environ ${val(d.usual)}.`,
        d.impact ? `Montant estimé non traité : ${amt}.` : null, '',
        bank ? 'Pouvez-vous vérifier si quelque chose a changé côté acquéreur (autorisation, routage, terminaux) ?' : 'Pouvez-vous confirmer si quelque chose a changé de votre côté (terminal, connexion, horaires d’ouverture) ?',
            '', 'Merci,', 'Supervision SATIM'],
        ar: [`الموضوع: ${type} بتاريخ ${date} (${who})`, '', bank ? 'مرحباً،' : `مرحباً ${who}،`, '',
        `رصد النظام نشاطاً غير معتاد منذ ${date} لدى ${who}.`, `${ind} المرصود: ${val(d.observed)}. المعتاد: حوالي ${val(d.usual)}.`,
        d.impact ? `المبلغ المقدّر غير المعالج: ${amt}.` : null, '',
        bank ? 'هل يمكنكم التحقق مما إذا تغيّر شيء من جهة البنك (التفويض، التوجيه، أجهزة الدفع)؟' : 'هل يمكنكم تأكيد ما إذا تغيّر شيء من جهتكم (جهاز الدفع، الاتصال، ساعات العمل)؟',
            '', 'شكراً،', 'مراقبة SATIM'],
    }
    return L[lang].filter((x) => x !== null).join('\n')
}