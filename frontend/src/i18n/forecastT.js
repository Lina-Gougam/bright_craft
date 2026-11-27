export const FC = {
    en: {
        sub: 'Daily transactions for the next 7 days. These are estimates, not measurements.', estimate: '≈ Estimate',
        network: 'Network', oneMerchant: 'One merchant',
        chartTitle: 'History and 7-day estimate', chartHint: 'Solid: observed. Dashed: estimate with its likely range.',
        alertsTitle: 'Expected drops and capacity peaks', cols: { day: 'Day', warning: 'Warning', merchants: 'Merchants' },
        types: { expected_drop: 'Expected drop', capacity_peak: 'Capacity peak' }, noAlerts: 'No expected drop or peak.',
        backtest: 'Backtest', folds: (n) => `${n} rolling folds, sample values.`, mape: 'Average error (MAPE)', coverage: 'Interval coverage',
        openIncident: 'Open the anomaly in Incidents',
    },
    fr: {
        sub: 'Transactions quotidiennes pour les 7 prochains jours. Ce sont des estimations, pas des mesures.', estimate: '≈ Estimation',
        network: 'Réseau', oneMerchant: 'Un commerçant',
        chartTitle: 'Historique et estimation à 7 jours', chartHint: 'Trait plein : observé. Pointillés : estimation avec sa plage probable.',
        alertsTitle: 'Baisses attendues et pics de capacité', cols: { day: 'Jour', warning: 'Alerte', merchants: 'Commerçants' },
        types: { expected_drop: 'Baisse attendue', capacity_peak: 'Pic de capacité' }, noAlerts: 'Aucune baisse ni aucun pic attendu.',
        backtest: 'Test rétrospectif', folds: (n) => `${n} découpages glissants, valeurs d’exemple.`, mape: 'Erreur moyenne (MAPE)', coverage: 'Couverture de l’intervalle',
        openIncident: 'Ouvrir l’anomalie dans Incidents',
    },
    ar: {
        sub: 'المعاملات اليومية للأيام السبعة القادمة. هذه تقديرات وليست قياسات.', estimate: '≈ تقدير',
        network: 'الشبكة', oneMerchant: 'تاجر واحد',
        chartTitle: 'السجل وتقدير 7 أيام', chartHint: 'خط متصل: المرصود. خط متقطع: التقدير مع نطاقه المحتمل.',
        alertsTitle: 'الانخفاضات المتوقعة وذروات السعة', cols: { day: 'اليوم', warning: 'التنبيه', merchants: 'التجار' },
        types: { expected_drop: 'انخفاض متوقع', capacity_peak: 'ذروة السعة' }, noAlerts: 'لا انخفاضات أو ذروات متوقعة.',
        backtest: 'الاختبار الرجعي', folds: (n) => `${n} طيات متدحرجة، قيم تجريبية.`, mape: 'متوسط الخطأ (MAPE)', coverage: 'تغطية النطاق',
        openIncident: 'فتح الحالة الشاذة في الحوادث',
    },
}