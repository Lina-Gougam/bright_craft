export const LANGS = ['en', 'fr', 'ar']
export const LOCALES = { en: 'en-GB', fr: 'fr-FR', ar: 'ar-DZ-u-nu-latn' } // Latin digits in Arabic (Algerian usage)

export const T = {
    en: {
        dec: '.', units: { M: 'M', K: 'K', cur: 'DZD' },
        title: 'Home', brandSub: 'Pulse monitoring', dataUpTo: 'Data up to',
        nav: ['Home', 'Overview', 'Incidents', 'Merchants', 'Transactions', 'Forecast', 'Replay', 'Evaluation'],
        search: 'Search...', refresh: 'Refresh', theme: 'Theme', ask: '✦ Ask SATIM',
        period: { day: 'Day', week: 'Week', month: 'Month', year: 'Year' },
        f: { merchant: 'Merchant', category: 'By category', channel: 'Channel' },
        status: { Stable: 'Stable', Watch: 'Watch', Disrupted: 'Disrupted' },
        level: { Critical: 'Critical', High: 'High', Medium: 'Medium', Low: 'Low' },
        mStatus: { Healthy: 'Healthy', Watch: 'Watch', Risk: 'At risk' },
        cat: { grocery: 'Grocery', pharmacy: 'Pharmacy', fuel: 'Fuel', restaurant: 'Restaurant', retail: 'Retail' },
        chan: { card: 'Card (terminal)', mobile: 'Mobile / QR', online: 'Online' },
        kpi: { health: 'Network health', incidents: 'Active incidents', money: 'Money at risk', txn: 'Transactions vs usual', below: 'below normal today', above: 'above normal today' },
        pts: (n) => `${n} pts`, critical: (n) => `${n} Critical`, pct: (n) => `${n}%`,
        vsLast: (n) => `${n} vs last week`, moneySub: (n) => `${n}% vs last week`,
        pulse: { title: 'Network Pulse: today by hour', hint: 'Each spoke is an hour. The red line is today; the glowing band is the normal range. Red dots are hours below normal.', open: 'Open Overview →', normal: 'Normal range', today: 'Today', unusual: 'Unusual hour', how: 'How to read it:', howText: 'farther from the centre means more transactions. Where the red line falls inside the band, activity was below normal.', between: (a, b, p) => `Between ${a} and ${b} volume fell about ${p}% below normal.`, center: 'Network health' },
        inc: { title: 'Top incidents', all: 'See all →', impact: 'Impact', ongoing: 'Ongoing', since: 'Since', acts: 'Acts:' },
        fc: { title: 'Next 7 days (estimate)', hint: 'Expected transactions with the likely range.', link: 'Forecast →', drop: 'Expected drop' },
        mh: { title: 'Merchant health', hint: 'Worst first. Score out of 100.', all: 'All merchants →' },
        chat: {
            note: 'Answers come from the dashboard figures.', placeholder: 'Type a question...', close: 'Close', send: 'Send', error: 'Could not get an answer. Please try again.',
            suggestions: ['What is the top incident today?', 'Why was M017 flagged?', 'How much money is at risk?', 'Which merchants are expected to drop on Sunday?', 'Compare M003 and M011']
        },
        ov: {
            clear: 'Clear filters', remove: 'Remove filter', sub: 'Activity monitoring against the usual level.', tx: 'Transactions today', amt: 'Amount today', rej: 'Rejection rate',
            vs: (n) => `${n > 0 ? '+' : ''}${n}% vs usual`, vsPts: (n) => `${n > 0 ? '+' : ''}${n} points vs usual`,
            trend: { title: 'Activity trend', hint: 'Click a white marker to open the anomaly.', count: 'Count', amount: 'Amount', rate: 'Rejection rate', day: 'Day', hour: 'Hour', normal: 'Normal range', actual: 'Actual', anomaly: 'Anomaly', pick: 'Pick a day', prev: 'Previous day', next: 'Next day' },
            channel: { title: 'By channel', hint: 'Success, rejected, cancelled. Click to filter.', success: 'Success', rejected: 'Rejected', cancelled: 'Cancelled' },
            category: { title: 'By category', hint: 'Successful amount. Click to filter.' },
            merchants: { title: 'Merchants', hint: 'Click a row to filter by that merchant.', merchant: 'Merchant', category: 'Category', trend: 'Trend', health: 'Health', anomalies: 'Anomalies' },
            heat: { title: 'Merchant by day: anomaly score', hint: 'Darker means more unusual. Columns of dark cells show clusters of incidents.' }
        },
        inc2: {
            sub: 'Ranked queue of detected anomalies.', export: 'Export CSV', low: 'Low (watch)',
            statuses: { Active: 'Active', Acknowledged: 'Acknowledged', Recovering: 'Recovering', Resolved: 'Resolved', Dismissed: 'Dismissed' },
            types: { sudden_drop: 'Sudden drop', surge: 'Surge', rejection_rise: 'Rejection rise', interruption: 'Interruption', atypical: 'Atypical', gradual_decline: 'Gradual decline' },
            f: { title: 'Filters', level: 'Level', type: 'Type', status: 'Status', merchant: 'Merchant', date: 'Date', allLevels: 'All levels', allTypes: 'All types', allStatuses: 'All statuses', allMerchants: 'All merchants', anyDate: 'Any date', min: 'Minimum score', showLow: 'Show Low (watch)' },
            remain: (n) => (n === 1 ? '1 alert remains' : `${n} alerts remain`), reset: 'Reset',
            empty: { title: 'Nothing to show', text: 'No incident matches. Lower the minimum score or clear the filters.', clear: 'Clear filters' },
            members: (n) => `Members (${n})`, cols: { merchant: 'Merchant', date: 'Date', type: 'Type', score: 'Score', impact: 'Impact' }
        },
        error: 'Could not load this section.', retry: 'Retry',
    },
    fr: {
        dec: ',', units: { M: ' M', K: ' k', cur: 'DZD' },
        title: 'Accueil', brandSub: 'Suivi en temps réel', dataUpTo: 'Données jusqu’au',
        nav: ['Accueil', 'Aperçu', 'Incidents', 'Commerçants', 'Transactions', 'Prévisions', 'Rejeu', 'Évaluation'],
        search: 'Rechercher...', refresh: 'Actualiser', theme: 'Thème', ask: '✦ Demander à SATIM',
        period: { day: 'Jour', week: 'Semaine', month: 'Mois', year: 'Année' },
        f: { merchant: 'Commerçant', category: 'Par catégorie', channel: 'Canal' },
        status: { Stable: 'Stable', Watch: 'Surveillance', Disrupted: 'Perturbé' },
        level: { Critical: 'Critique', High: 'Élevé', Medium: 'Moyen', Low: 'Faible' },
        mStatus: { Healthy: 'Sain', Watch: 'Surveillance', Risk: 'À risque' },
        cat: { grocery: 'Alimentation', pharmacy: 'Pharmacie', fuel: 'Carburant', restaurant: 'Restaurant', retail: 'Commerce' },
        chan: { card: 'Carte (terminal)', mobile: 'Mobile / QR', online: 'En ligne' },
        kpi: { health: 'Santé du réseau', incidents: 'Incidents actifs', money: 'Argent à risque', txn: 'Transactions vs habituel', below: 'sous la normale aujourd’hui', above: 'au-dessus de la normale aujourd’hui' },
        pts: (n) => `${n} pts`, critical: (n) => `${n} critique${n > 1 ? 's' : ''}`, pct: (n) => `${n} %`,
        vsLast: (n) => `${n} vs sem. dernière`, moneySub: (n) => `${n} % vs sem. dernière`,
        pulse: { title: 'Pouls du réseau : aujourd’hui par heure', hint: 'Chaque rayon est une heure. La ligne rouge est aujourd’hui ; la bande lumineuse est la plage normale. Les points rouges sont les heures sous la normale.', open: 'Ouvrir l’aperçu →', normal: 'Plage normale', today: 'Aujourd’hui', unusual: 'Heure inhabituelle', how: 'Comment lire :', howText: 'plus on s’éloigne du centre, plus il y a de transactions. Là où la ligne rouge passe sous la bande, l’activité était inférieure à la normale.', between: (a, b, p) => `Entre ${a} et ${b}, le volume a baissé d’environ ${p} % sous la normale.`, center: 'Santé du réseau' },
        inc: { title: 'Principaux incidents', all: 'Voir tout →', impact: 'Impact', ongoing: 'En cours', since: 'Depuis le', acts: 'Action :' },
        fc: { title: '7 prochains jours (estimation)', hint: 'Transactions attendues avec la plage probable.', link: 'Prévisions →', drop: 'Baisse attendue' },
        mh: { title: 'Santé des commerçants', hint: 'Les pires d’abord. Score sur 100.', all: 'Tous les commerçants →' },
        chat: {
            note: 'Les réponses proviennent des chiffres du tableau de bord.', placeholder: 'Posez une question...', close: 'Fermer', send: 'Envoyer', error: 'Impossible d’obtenir une réponse. Veuillez réessayer.',
            suggestions: ['Quel est l’incident principal aujourd’hui ?', 'Pourquoi M017 a-t-il été signalé ?', 'Combien d’argent est à risque ?', 'Quels commerçants devraient baisser dimanche ?', 'Comparer M003 et M011']
        },
        ov: {
            clear: 'Effacer les filtres', remove: 'Retirer le filtre', sub: 'Suivi de l’activité par rapport au niveau habituel.', tx: 'Transactions aujourd’hui', amt: 'Montant aujourd’hui', rej: 'Taux de rejet',
            vs: (n) => `${n > 0 ? '+' : ''}${n} % vs habituel`, vsPts: (n) => `${n > 0 ? '+' : ''}${String(n).replace('.', ',')} points vs habituel`,
            trend: { title: 'Tendance d’activité', hint: 'Cliquez sur un marqueur blanc pour ouvrir l’anomalie.', count: 'Nombre', amount: 'Montant', rate: 'Taux de rejet', day: 'Jour', hour: 'Heure', normal: 'Plage normale', actual: 'Réel', anomaly: 'Anomalie', pick: 'Choisir un jour', prev: 'Jour précédent', next: 'Jour suivant' },
            channel: { title: 'Par canal', hint: 'Succès, rejetées, annulées. Cliquez pour filtrer.', success: 'Succès', rejected: 'Rejetées', cancelled: 'Annulées' },
            category: { title: 'Par catégorie', hint: 'Montant des transactions réussies. Cliquez pour filtrer.' },
            merchants: { title: 'Commerçants', hint: 'Cliquez sur une ligne pour filtrer par commerçant.', merchant: 'Commerçant', category: 'Catégorie', trend: 'Tendance', health: 'Santé', anomalies: 'Anomalies' },
            heat: { title: 'Commerçant par jour : score d’anomalie', hint: 'Plus c’est foncé, plus c’est inhabituel. Les colonnes de cellules foncées montrent des grappes d’incidents.' }
        },
        inc2: {
            sub: 'File classée des anomalies détectées.', export: 'Exporter en CSV', low: 'Faible (surveillance)',
            statuses: { Active: 'Actif', Acknowledged: 'Pris en compte', Recovering: 'En rétablissement', Resolved: 'Résolu', Dismissed: 'Rejeté' },
            types: { sudden_drop: 'Chute soudaine', surge: 'Pic d’activité', rejection_rise: 'Hausse des rejets', interruption: 'Interruption', atypical: 'Atypique', gradual_decline: 'Baisse progressive' },
            f: { title: 'Filtres', level: 'Niveau', type: 'Type', status: 'Statut', merchant: 'Commerçant', date: 'Date', allLevels: 'Tous les niveaux', allTypes: 'Tous les types', allStatuses: 'Tous les statuts', allMerchants: 'Tous les commerçants', anyDate: 'Toutes les dates', min: 'Score minimum', showLow: 'Afficher Faible (surveillance)' },
            remain: (n) => (n === 1 ? '1 alerte restante' : `${n} alertes restantes`), reset: 'Réinitialiser',
            empty: { title: 'Rien à afficher', text: 'Aucun incident ne correspond. Baissez le score minimum ou effacez les filtres.', clear: 'Effacer les filtres' },
            members: (n) => `Membres (${n})`, cols: { merchant: 'Commerçant', date: 'Date', type: 'Type', score: 'Score', impact: 'Impact' }
        },
        error: 'Impossible de charger cette section.', retry: 'Réessayer',
    },
    ar: {
        dec: '.', units: { M: ' مليون', K: ' ألف', cur: 'د.ج' },
        title: 'الرئيسية', brandSub: 'مراقبة النبض', dataUpTo: 'البيانات حتى',
        nav: ['الرئيسية', 'نظرة عامة', 'الحوادث', 'التجار', 'المعاملات', 'التوقعات', 'إعادة العرض', 'التقييم'],
        search: 'بحث...', refresh: 'تحديث', theme: 'المظهر', ask: '✦ اسأل SATIM',
        period: { day: 'يوم', week: 'أسبوع', month: 'شهر', year: 'سنة' },
        f: { merchant: 'التاجر', category: 'حسب الفئة', channel: 'القناة' },
        status: { Stable: 'مستقر', Watch: 'مراقبة', Disrupted: 'متعطل' },
        level: { Critical: 'حرج', High: 'مرتفع', Medium: 'متوسط', Low: 'منخفض' },
        mStatus: { Healthy: 'سليم', Watch: 'مراقبة', Risk: 'في خطر' },
        cat: { grocery: 'بقالة', pharmacy: 'صيدلية', fuel: 'وقود', restaurant: 'مطعم', retail: 'تجارة' },
        chan: { card: 'بطاقة (جهاز دفع)', mobile: 'هاتف / QR', online: 'عبر الإنترنت' },
        kpi: { health: 'صحة الشبكة', incidents: 'الحوادث النشطة', money: 'الأموال المعرّضة للخطر', txn: 'المعاملات مقابل المعتاد', below: 'أقل من المعتاد اليوم', above: 'أعلى من المعتاد اليوم' },
        pts: (n) => `${n} نقاط`, critical: (n) => `${n} حرجة`, pct: (n) => `${n}%`,
        vsLast: (n) => `${n} عن الأسبوع الماضي`, moneySub: (n) => `${n}% عن الأسبوع الماضي`,
        pulse: { title: 'نبض الشبكة: اليوم بحسب الساعة', hint: 'كل خط شعاعي يمثّل ساعة. الخط الأحمر هو اليوم؛ والنطاق المتوهج هو النطاق الطبيعي. النقاط الحمراء هي ساعات أقل من المعتاد.', open: '← فتح نظرة عامة', normal: 'النطاق الطبيعي', today: 'اليوم', unusual: 'ساعة غير معتادة', how: 'كيف تقرأه:', howText: 'كلما ابتعدنا عن المركز زادت المعاملات. حيث يقع الخط الأحمر داخل النطاق، كان النشاط أقل من المعتاد.', between: (a, b, p) => `بين ${a} و${b} انخفض الحجم بنحو ${p}% عن المعتاد.`, center: 'صحة الشبكة' },
        inc: { title: 'أبرز الحوادث', all: '← عرض الكل', impact: 'الأثر', ongoing: 'مستمر', since: 'منذ', acts: 'الجهة المسؤولة:' },
        fc: { title: 'الأيام السبعة القادمة (تقدير)', hint: 'المعاملات المتوقعة مع النطاق المحتمل.', link: '← التوقعات', drop: 'انخفاض متوقع' },
        mh: { title: 'صحة التجار', hint: 'الأسوأ أولاً. الدرجة من 100.', all: '← كل التجار' },
        chat: {
            note: 'الإجابات مصدرها أرقام لوحة المتابعة.', placeholder: 'اكتب سؤالاً...', close: 'إغلاق', send: 'إرسال', error: 'تعذّر الحصول على إجابة. حاول مرة أخرى.',
            suggestions: ['ما هو أبرز حادث اليوم؟', 'لماذا تم رصد M017؟', 'كم من المال معرّض للخطر؟', 'أي التجار يُتوقع أن ينخفض نشاطهم يوم الأحد؟', 'قارن بين M003 وM011']
        },
        ov: {
            clear: 'مسح التصفية', remove: 'إزالة التصفية', sub: 'متابعة النشاط مقارنة بالمستوى المعتاد.', tx: 'المعاملات اليوم', amt: 'المبلغ اليوم', rej: 'نسبة الرفض',
            vs: (n) => `\u200E${n > 0 ? '+' : ''}${n}% مقارنة بالمعتاد`, vsPts: (n) => `\u200E${n > 0 ? '+' : ''}${n} نقطة مقارنة بالمعتاد`,
            trend: { title: 'منحنى النشاط', hint: 'انقر على علامة بيضاء لفتح الحالة الشاذة.', count: 'العدد', amount: 'المبلغ', rate: 'نسبة الرفض', day: 'يوم', hour: 'ساعة', normal: 'النطاق الطبيعي', actual: 'الفعلي', anomaly: 'حالة شاذة', pick: 'اختر يوماً', prev: 'اليوم السابق', next: 'اليوم التالي' },
            channel: { title: 'حسب القناة', hint: 'نجاح، رفض، إلغاء. انقر للتصفية.', success: 'نجاح', rejected: 'مرفوضة', cancelled: 'ملغاة' },
            category: { title: 'حسب الفئة', hint: 'مبلغ المعاملات الناجحة. انقر للتصفية.' },
            merchants: { title: 'التجار', hint: 'انقر على صف للتصفية حسب التاجر.', merchant: 'التاجر', category: 'الفئة', trend: 'الاتجاه', health: 'الصحة', anomalies: 'الحالات الشاذة' },
            heat: { title: 'التاجر حسب اليوم: درجة الشذوذ', hint: 'كلما كان اللون أغمق كان أكثر غرابة. أعمدة الخلايا الغامقة تشير إلى تجمعات حوادث.' }
        },
        inc2: {
            sub: 'قائمة مرتبة بالحالات الشاذة المكتشفة.', export: 'تصدير CSV', low: 'منخفض (مراقبة)',
            statuses: { Active: 'نشط', Acknowledged: 'تم الإقرار', Recovering: 'قيد التعافي', Resolved: 'تم الحل', Dismissed: 'مستبعد' },
            types: { sudden_drop: 'انخفاض مفاجئ', surge: 'ارتفاع مفاجئ', rejection_rise: 'ارتفاع الرفض', interruption: 'انقطاع', atypical: 'غير معتاد', gradual_decline: 'تراجع تدريجي' },
            f: { title: 'التصفية', level: 'المستوى', type: 'النوع', status: 'الحالة', merchant: 'التاجر', date: 'التاريخ', allLevels: 'كل المستويات', allTypes: 'كل الأنواع', allStatuses: 'كل الحالات', allMerchants: 'كل التجار', anyDate: 'أي تاريخ', min: 'الحد الأدنى للدرجة', showLow: 'عرض المنخفض (مراقبة)' },
            remain: (n) => `${n} تنبيه متبقٍ`, reset: 'إعادة ضبط',
            empty: { title: 'لا شيء لعرضه', text: 'لا يوجد حادث مطابق. خفّض الحد الأدنى للدرجة أو امسح التصفية.', clear: 'مسح التصفية' },
            members: (n) => `الأعضاء (${n})`, cols: { merchant: 'التاجر', date: 'التاريخ', type: 'النوع', score: 'الدرجة', impact: 'الأثر' }
        },
        error: 'تعذّر تحميل هذا القسم.', retry: 'إعادة المحاولة',
    },
}