const LRM = '\u200E'
export const TX = {
    en: {
        sub: 'Transaction records, 50 per page. No card data is stored or shown.', export: 'Export CSV',
        allMerchants: 'All merchants', allCategories: 'All categories', allChannels: 'All channels', allStatuses: 'All statuses',
        from: 'From', to: 'To', count: 'Count', amount: 'Amount (excluding refunds)', rate: 'Rejection rate', inFilter: 'in this filter',
        refund: 'Refund',
        prev: 'Previous', next: 'Next', page: (p, n) => `Page ${p} / ${n}`,
        empty: 'No transaction matches these filters.', openMerchant: 'Open merchant',
        note: 'Design preview with sample data. In production every number comes from the API.',
    },
    fr: {
        sub: 'Enregistrements des transactions, 50 par page. Aucune donnée de carte n’est stockée ni affichée.', export: 'Exporter en CSV',
        allMerchants: 'Tous les commerçants', allCategories: 'Toutes les catégories', allChannels: 'Tous les canaux', allStatuses: 'Tous les statuts',
        from: 'Du', to: 'Au', count: 'Nombre', amount: 'Montant hors remboursements', rate: 'Taux de rejet', inFilter: 'dans ce filtre',
        refund: 'Remboursement',
        prev: 'Précédent', next: 'Suivant', page: (p, n) => `Page ${p} / ${n}`,
        empty: 'Aucune transaction ne correspond à ces filtres.', openMerchant: 'Ouvrir le commerçant',
        note: 'Aperçu du design avec des données d’exemple. En production, chaque chiffre vient de l’API.',
    },
    ar: {
        sub: 'سجلات المعاملات، 50 في الصفحة. لا تُخزَّن بيانات البطاقات ولا تُعرض.', export: 'تصدير CSV',
        allMerchants: 'كل التجار', allCategories: 'كل الفئات', allChannels: 'كل القنوات', allStatuses: 'كل الحالات',
        from: 'من', to: 'إلى', count: 'العدد', amount: 'المبلغ باستثناء المبالغ المستردة', rate: 'نسبة الرفض', inFilter: 'ضمن هذا الفلتر',
        refund: 'استرداد',
        prev: 'السابق', next: 'التالي', page: (p, n) => `${LRM}الصفحة ${p} / ${n}`,
        empty: 'لا توجد معاملة مطابقة لهذه الفلاتر.', openMerchant: 'فتح التاجر',
        note: 'معاينة التصميم ببيانات تجريبية. في الإنتاج تأتي كل الأرقام من الـ API.',
    },
}