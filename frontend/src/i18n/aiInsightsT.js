// AI Insights page texts (Tasks A, B, D, F, G, I) -- same per-language-module pattern
// as clusteringT.js / compareT.js: exports one dict per language, and the first key
// doubles as this page's sidebar nav label (see LanguageContext.jsx).
export const AI = {
    en: {
        nav: 'AI Insights',
        title: 'AI Insights', sub: 'New-merchant baseline, contactless watch list, shared incidents, slow degradation, threshold simulator, bank report.',
        newMerchant: 'New-merchant baseline', merchantIdPlaceholder: 'Merchant ID (e.g. MER-6060)', load: 'Load',
        contactless: 'Contactless limit watch list', shared: 'Shared incidents (network-wide)', degradation: 'Slow degradation warnings',
        threshold: 'Alert threshold simulator', bankReport: 'Bank report', noData: 'No data for the current window.',
        feedback: 'Operator feedback', confirm: 'Confirm', dismiss: 'Dismiss', undo: 'Undo',
        anomalyIdPlaceholder: 'Anomaly ID (e.g. a_0001)', feedbackSaved: 'Feedback saved.',
        real: 'Real', savedThreshold: 'current saved threshold',
    },
    fr: {
        nav: 'Analyses IA',
        title: 'Analyses IA', sub: "Référence nouveau commerçant, liste de surveillance sans contact, incidents partagés, dégradation lente, simulateur de seuil, rapport bancaire.",
        newMerchant: 'Référence nouveau commerçant', merchantIdPlaceholder: 'ID commerçant (ex. MER-6060)', load: 'Charger',
        contactless: 'Liste de surveillance plafond sans contact', shared: 'Incidents partagés (réseau)', degradation: 'Avertissements de dégradation lente',
        threshold: "Simulateur de seuil d'alerte", bankReport: 'Rapport bancaire', noData: 'Aucune donnée pour la période actuelle.',
        feedback: "Retour de l'opérateur", confirm: 'Confirmer', dismiss: 'Rejeter', undo: 'Annuler',
        anomalyIdPlaceholder: 'ID anomalie (ex. a_0001)', feedbackSaved: 'Retour enregistré.',
        real: 'Réel', savedThreshold: 'seuil actuellement enregistré',
    },
    ar: {
        nav: 'رؤى الذكاء الاصطناعي',
        title: 'رؤى الذكاء الاصطناعي', sub: 'خط أساس للتاجر الجديد، قائمة مراقبة حد الدفع اللاتلامسي، حوادث مشتركة، تدهور بطيء، محاكي عتبة التنبيه، تقرير بنكي.',
        newMerchant: 'خط أساس للتاجر الجديد', merchantIdPlaceholder: 'معرّف التاجر (مثال MER-6060)', load: 'تحميل',
        contactless: 'قائمة مراقبة حد الدفع اللاتلامسي', shared: 'حوادث مشتركة (على مستوى الشبكة)', degradation: 'تحذيرات التدهور البطيء',
        threshold: 'محاكي عتبة التنبيه', bankReport: 'تقرير بنكي', noData: 'لا توجد بيانات للفترة الحالية.',
        feedback: 'ملاحظات المشغل', confirm: 'تأكيد', dismiss: 'رفض', undo: 'تراجع',
        anomalyIdPlaceholder: 'معرّف الشذوذ (مثال a_0001)', feedbackSaved: 'تم حفظ الملاحظات.',
        real: 'حقيقي', savedThreshold: 'العتبة المحفوظة حاليًا',
    },
}
