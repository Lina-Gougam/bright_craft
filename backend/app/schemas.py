from typing import Any, Dict, List, Optional, Union
from pydantic import BaseModel, ConfigDict, Field


class FilterMerchantItem(BaseModel):
    id: str
    category: str
    is_new: bool


class FiltersResponse(BaseModel):
    merchants: List[FilterMerchantItem]
    categories: List[str]
    channels: List[str]
    date_min: Optional[str] = None
    date_max: Optional[str] = None
    data_as_of: Optional[str] = None


class VsUsual(BaseModel):
    count: Optional[float] = None
    amount: Optional[float] = None
    rejection_rate: Optional[float] = None


class PeriodRange(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    date_from: Optional[str] = Field(default=None, alias="from")
    date_to: Optional[str] = Field(default=None, alias="to")


class KpisResponse(BaseModel):
    count: int
    amount: float
    success_amount: Optional[float] = None
    rejection_rate: Optional[float] = None
    vs_usual: VsUsual
    period: PeriodRange


class TrendDayPoint(BaseModel):
    date: str
    value: Optional[float] = None


class TrendHourPoint(BaseModel):
    ts: str
    value: Optional[float] = None


class HolidayMarker(BaseModel):
    date: str
    name: Optional[str] = None


class TrendAnomalyMarker(BaseModel):
    date: str
    anomaly_id: str
    merchant_id: str
    level: str
    level_before_adjust: Optional[str] = None
    score: float
    type: str


class TrendsResponse(BaseModel):
    metric: str
    granularity: str
    points: List[Union[TrendDayPoint, TrendHourPoint]]
    expected_band: List[Any]
    anomaly_markers: List[TrendAnomalyMarker]
    holiday_markers: List[HolidayMarker]


class BreakdownItem(BaseModel):
    key: str
    label: str
    count: int
    amount: float
    rejection_rate: Optional[float] = None
    share_of_count: float
    anomalies: int


class BreakdownResponse(BaseModel):
    items: List[BreakdownItem]
    total: int


class HealthSummary(BaseModel):
    score: Optional[float] = None
    band: Optional[str] = None


class MerchantListItem(BaseModel):
    id: str
    category: str
    first_seen: str
    active_days: int
    is_new: bool
    health: HealthSummary
    active_anomalies: int
    txn_count_total: int


class MerchantsListResponse(BaseModel):
    items: List[MerchantListItem]
    total: int


class MerchantProfile(BaseModel):
    id: str
    category: str
    first_seen: str
    last_seen: str
    active_days: int
    is_new: bool
    in_train: bool


class MerchantKpis(BaseModel):
    count: int
    amount: float
    rejection_rate: Optional[float] = None
    vs_usual: VsUsual
    period: PeriodRange


class WeekdayProfileItem(BaseModel):
    weekday: int
    avg_count: Optional[float] = None
    avg_amount: Optional[float] = None
    avg_rejection_rate: Optional[float] = None
    n_days: int


class MerchantChannelItem(BaseModel):
    channel: str
    count: int
    amount: float
    rejection_rate: Optional[float] = None
    share: float


class MerchantAnomalyItem(BaseModel):
    id: str
    date: str
    type: str
    level: str
    level_before_adjust: Optional[str] = None
    score: float
    impact_dzd: float
    incident_id: Optional[str] = None
    status: Optional[str] = None


class MerchantDetailResponse(BaseModel):
    profile: MerchantProfile
    health: HealthSummary
    kpis: MerchantKpis
    weekday_profile: List[WeekdayProfileItem]
    channels: List[MerchantChannelItem]
    segment: Optional[Any] = None
    anomalies: List[MerchantAnomalyItem] = []


class MerchantSeriesPoint(BaseModel):
    date: str
    value: Optional[float] = None


class MerchantSeriesAnomaly(BaseModel):
    date: str
    anomaly_id: str
    level: str
    level_before_adjust: Optional[str] = None
    score: float


class MerchantSeriesResponse(BaseModel):
    merchant_id: str
    metric: str
    points: List[MerchantSeriesPoint]
    expected: List[Optional[float]]
    lower: List[Optional[float]]
    upper: List[Optional[float]]
    anomalies: List[MerchantSeriesAnomaly]


class TransactionItem(BaseModel):
    ts: str
    date: str
    merchant_id: str
    category: str
    channel: str
    status_group: str
    amount: Optional[float] = None
    is_refund: bool


class TransactionsSummary(BaseModel):
    count: int
    amount: float
    rejection_rate: Optional[float] = None


class TransactionsResponse(BaseModel):
    items: List[TransactionItem]
    total: int
    page: int
    page_size: int
    summary: TransactionsSummary


class ConfigEntry(BaseModel):
    value: Any
    description: Optional[str] = None


class ConfigResponse(BaseModel):
    threshold: Optional[Any] = None
    bands: Optional[Any] = None
    costs: Optional[Any] = None
    all: Dict[str, ConfigEntry]


# ---------------------------------------------------------------------
# Anomalies & Evidence
# ---------------------------------------------------------------------

class AnomalyListItem(BaseModel):
    id: str
    merchant_id: str
    category: str
    date: str
    type: str
    level: str
    level_before_adjust: Optional[str] = None
    score: float
    indicator: Optional[str] = None
    observed: Optional[float] = None
    expected: Optional[float] = None
    change_pct: Optional[float] = None
    impact_dzd: float
    impact_txn: int
    confidence: str
    is_flagged: bool
    incident_id: Optional[str] = None
    status: Optional[str] = None
    cluster_id: Optional[int] = None
    day_type: Optional[str] = None
    holiday_window: bool


class AnomaliesListResponse(BaseModel):
    items: List[AnomalyListItem]
    total: int


class AnomalyMerchantInfo(BaseModel):
    id: str
    category: str
    is_new: bool


class AnomalyHolidayInfo(BaseModel):
    in_window: bool
    name: Optional[str] = None
    distance: Optional[int] = None
    related: bool


class AnomalyDetailResponse(BaseModel):
    id: str
    merchant: AnomalyMerchantInfo
    date: str
    type: str
    detector_type: Optional[str] = None
    level: str
    level_before_adjust: Optional[str] = None
    score: float
    indicator: Optional[str] = None
    observed: Optional[float] = None
    expected: Optional[float] = None
    ratio: Optional[float] = None
    change_pct: Optional[float] = None
    impact_dzd: float
    impact_txn: int
    impact_method: Optional[str] = None
    confidence: str
    confidence_score: Optional[float] = None
    factors: Optional[Any] = None
    explanation: str
    episode_start: Optional[str] = None
    duration_days: Optional[int] = None
    incident_id: Optional[str] = None
    status: str
    who_acts: str
    first_actions: List[str]
    recommended_action: Optional[str] = None
    holiday: AnomalyHolidayInfo
    cluster: Optional[Any] = None
    peer_share_deviating: Optional[float] = None
    dominant_channel: Optional[str] = None


class EvidenceObservedWindow(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    date_from: str = Field(alias="from")
    date_to: str = Field(alias="to")


class EvidenceBaselineWindow(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    date_from: Optional[str] = Field(default=None, alias="from")
    date_to: Optional[str] = Field(default=None, alias="to")
    kind: str = "expanding_history"
    note: str


class EvidenceWindows(BaseModel):
    observed: EvidenceObservedWindow
    baseline: EvidenceBaselineWindow


class EvidenceCounts(BaseModel):
    txn_count: int
    success_count: int
    rejected_count: int
    cancelled_count: int
    expected_count: Optional[float] = None
    baseline_active_days: int
    transactions_used_observed: int
    transactions_used_baseline: int


class EvidenceAmounts(BaseModel):
    total_amount: float
    success_amount: float
    expected_amount: Optional[float] = None
    impact_dzd: float
    impact_method: Optional[str] = None
    mean_ticket: Optional[float] = None


class EvidenceRates(BaseModel):
    rejection_rate: Optional[float] = None
    expected_rej_rate: Optional[float] = None


class EvidenceChannelItem(BaseModel):
    channel: str
    txn_count: int
    rejected_count: int
    amount: float
    share_of_count: float


class EvidencePeers(BaseModel):
    category: str
    merchants_active_that_day: int
    merchants_flagged_that_day: int


class AnomalyEvidenceResponse(BaseModel):
    windows: EvidenceWindows
    counts: EvidenceCounts
    amounts: EvidenceAmounts
    rates: EvidenceRates
    channels: List[EvidenceChannelItem]
    peers: EvidencePeers


# ---------------------------------------------------------------------
# Anomaly clusters
# ---------------------------------------------------------------------

class ClusterDefiningFeature(BaseModel):
    feature: str
    cluster_mean: float
    global_mean: float
    difference: float


class ClusterListItem(BaseModel):
    id: int
    name: str
    size: int
    share: float
    holiday_lift: Optional[float] = None
    silhouette: Optional[float] = None
    ari: Optional[float] = None
    low_quality: bool
    small_cluster: bool


class ClustersListResponse(BaseModel):
    items: List[ClusterListItem]
    total: int


class ClusterDetailResponse(ClusterListItem):
    defining_features: List[ClusterDefiningFeature]
    member_anomaly_ids: List[str]
    outlier_anomaly_ids: List[str]


# ---------------------------------------------------------------------
# Incidents
# ---------------------------------------------------------------------

class IncidentListItem(BaseModel):
    rank: int
    id: str
    level: str
    type: str
    scope: str
    shared_factor: Optional[str] = None
    merchants: List[str]
    merchant_count: int
    start_date: str
    end_date: str
    duration_days: int
    impact_dzd: float
    priority_score: float
    status: str
    who_acts: Optional[str] = None
    first_actions: List[str]
    confidence_score: Optional[float] = None
    cluster_id: Optional[int] = None
    holiday_related: bool
    level_before_adjust: Optional[str] = None
    member_count: int


class IncidentsCounts(BaseModel):
    by_level: Dict[str, int]
    by_status: Dict[str, int]


class IncidentsListResponse(BaseModel):
    items: List[IncidentListItem]
    total: int
    as_of: Optional[str] = None
    counts: IncidentsCounts


class IncidentMemberItem(BaseModel):
    id: str
    merchant_id: str
    category: str
    date: str
    type: str
    level: str
    level_before_adjust: Optional[str] = None
    score: float
    impact_dzd: float
    change_pct: Optional[float] = None
    confidence: str


class IncidentMerchantDetail(BaseModel):
    id: str
    category: str
    health_score: Optional[float] = None
    health_band: Optional[str] = None


class IncidentDiagnosis(BaseModel):
    scope: str
    shared_factor: Optional[str] = None
    merchant_count: int
    dominant_types: List[str]


class IncidentPriorityComponents(BaseModel):
    impact_pct: float
    urgency: float
    confidence: float
    actionability: float
    weights: Dict[str, float]


class IncidentStepperItem(BaseModel):
    stage: str
    current: bool


class IncidentTimelineItem(BaseModel):
    ts: str
    event_type: str
    status: Optional[str] = None
    actor: Optional[str] = None
    note: Optional[str] = None


class IncidentActionItem(BaseModel):
    text: str
    done: bool = False


class IncidentDetailResponse(BaseModel):
    rank: int
    id: str
    level: str
    type: str
    scope: str
    shared_factor: Optional[str] = None
    merchants: List[IncidentMerchantDetail]
    merchant_count: int
    start_date: str
    end_date: str
    duration_days: int
    impact_dzd: float
    priority_score: float
    status: str
    who_acts: Optional[str] = None
    first_actions: List[IncidentActionItem]
    confidence_score: Optional[float] = None
    cluster_id: Optional[int] = None
    holiday_related: bool
    level_before_adjust: Optional[str] = None
    member_count: int
    members: List[IncidentMemberItem]
    diagnosis: IncidentDiagnosis
    priority_components: IncidentPriorityComponents
    time_since_start_days: int
    time_to_recovery_days: Optional[int] = None
    recovered_on: Optional[str] = None
    stepper: List[IncidentStepperItem]
    timeline: List[IncidentTimelineItem]


class IncidentStatusUpdateRequest(BaseModel):
    status: str
    note: Optional[str] = Field(default=None, max_length=500)
    actor: Optional[str] = Field(default="operator", max_length=100)


# ---------------------------------------------------------------------
# Compare
# ---------------------------------------------------------------------

class CompareOptionsResponse(BaseModel):
    merchants: List[str]
    categories: List[str]
    clusters: List[str]
    cluster_names: Dict[str, str]
    date_min: Optional[str] = None
    date_max: Optional[str] = None


class ComparePeerItem(BaseModel):
    id: str
    category: str
    health: float


class ComparePeersResponse(BaseModel):
    items: List[ComparePeerItem]


class CompareResponse(BaseModel):
    mode: str
    status: str
    names: Dict[str, str]
    days: Dict[str, int]
    min_days: int
    step: int
    dates: Dict[str, List[str]]
    series: Dict[str, Any]
    channels: Dict[str, Dict[str, float]]
    weekday: Dict[str, List[List[float]]]
    anomalies: Dict[str, List[Dict[str, Any]]]
    kpis: List[Dict[str, Any]]
    shared: List[str]
    holidays: List[Dict[str, str]]
    insights: List[Dict[str, Any]]
    alpha: float
    test_method: str


# ---------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------

class SummaryActiveIncidents(BaseModel):
    total: int
    by_level: Dict[str, int]


class SummaryTopIncident(BaseModel):
    id: str
    rank: int
    type: str
    scope: str
    merchants: List[str]
    impact_dzd: float
    who_acts: Optional[str] = None


class SummaryForecastWarning(BaseModel):
    date: str
    weekday: str
    scope: str
    alert: str
    alert_level: str
    message: Optional[str] = None
    merchants_count: int


class SummaryHolidayInfo(BaseModel):
    in_window: bool
    name: Optional[str] = None
    distance: Optional[int] = None


class SummaryResponse(BaseModel):
    date: Optional[str] = None
    text: str
    status: Optional[str] = None
    network_health: Optional[float] = None
    network_health_change: Optional[float] = None
    active_incidents: SummaryActiveIncidents
    money_at_risk: float
    txn_vs_usual: Optional[float] = None
    top_incident: Optional[SummaryTopIncident] = None
    forecast_warning: Optional[SummaryForecastWarning] = None
    holiday: Optional[SummaryHolidayInfo] = None
    holiday_banner: Optional[Any] = None


class ChatResponse(BaseModel):
    answer: str
    evidence: List[Dict[str, Any]] = Field(default_factory=list)
    provider_used: str = "Template"
    refused: bool = False
    latency_ms: int = 0
    intent: str
    language: str
    suggestions: List[str] = Field(default_factory=list)


class CalendarDayItem(BaseModel):
    date: str
    day_type: str
    holiday_name: Optional[str] = None
    holiday_window: bool
    anomaly_count: int
    impact_dzd: float


class CalendarResponse(BaseModel):
    days: List[CalendarDayItem]
    total: int


class HolidayEffectResponse(BaseModel):
    scope: str
    merchant_id: Optional[str] = None
    effect: Optional[float] = None
    normal_median: Optional[float] = None
    holiday_median: Optional[float] = None
    anomaly_rate_normal: Optional[float] = None
    anomaly_rate_holiday: Optional[float] = None
    amplification: Optional[float] = None
    data_source: Optional[str] = None
    note: Optional[str] = None


# ---------------------------------------------------------------------
# Forecast & Look-Ahead Alerts
# ---------------------------------------------------------------------

class ForecastHistoryPoint(BaseModel):
    date: str
    value: Optional[float] = None


class ForecastPoint(BaseModel):
    date: str
    yhat: float
    lower: float
    upper: float


class ForecastAlertItem(BaseModel):
    date: str
    alert: str
    alert_level: Optional[str] = None
    message: Optional[str] = None
    p_below_normal: Optional[float] = None
    p_above_normal: Optional[float] = None
    normal_low: Optional[float] = None
    normal_high: Optional[float] = None
    expected: Optional[float] = None
    low_history: bool


class ForecastResponse(BaseModel):
    scope: str
    merchant_id: Optional[str] = None
    metric: str
    label: str = "estimate"
    generated_at: Optional[str] = None
    method: Optional[str] = None
    low_history: bool = False
    history: List[ForecastHistoryPoint]
    forecast: List[ForecastPoint]
    alerts: List[ForecastAlertItem]
    backtest: Optional[Any] = None


class ForecastAlertsListItem(BaseModel):
    scope: str
    merchant_id: Optional[str] = None
    category: Optional[str] = None
    target: str
    date: str
    weekday: str
    alert: str
    alert_level: Optional[str] = None
    message: Optional[str] = None
    expected: Optional[float] = None
    normal_low: Optional[float] = None
    normal_high: Optional[float] = None
    p_below_normal: Optional[float] = None
    p_above_normal: Optional[float] = None
    low_history: bool


class ForecastAlertsResponse(BaseModel):
    items: List[ForecastAlertsListItem]
    total: int
    generated_from: Optional[str] = None
    note: str = "Early warnings: a watch list, not confirmed incidents."


# ---------------------------------------------------------------------
# Replay
# ---------------------------------------------------------------------

class ReplayRange(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    date_from: str = Field(alias="from")
    date_to: str = Field(alias="to")


class ReplayMerchantState(BaseModel):
    merchant_id: str
    category: str
    state: Optional[str] = None
    score: Optional[float] = None
    has_alert: bool
    in_active_incident: bool


class ReplayAlertFired(BaseModel):
    id: str
    merchant_id: str
    level: str
    type: str
    score: float
    incident_id: Optional[str] = None


class ReplayResponse(BaseModel):
    date: str
    range: Optional[ReplayRange] = None
    network_health: Optional[float] = None
    network_health_change: Optional[float] = None
    incidents_active: SummaryActiveIncidents
    money_at_risk: float
    merchant_states: List[ReplayMerchantState]
    alerts_fired: List[ReplayAlertFired]
    holiday: Optional[Any] = None
    detector_trained_through: Optional[str] = None
    in_sample: Optional[bool] = None


class ReplayDayMarker(BaseModel):
    date: str
    active_incidents: int
    alerts_fired: int
    network_health: Optional[float] = None


class ReplayDaysResponse(BaseModel):
    items: List[ReplayDayMarker]
    total: int


# ---------------------------------------------------------------------
# Notify Draft
# ---------------------------------------------------------------------

class NotifyDraftRequest(BaseModel):
    anomaly_id: Union[str, int]
    recipient: str
    language: str


class NotifyDraftResponse(BaseModel):
    subject: str
    body: str
    language: str
    recipient: str
    anomaly_id: str
    incident_id: str
    logged: bool = True


# ---------------------------------------------------------------------
# Evaluation
# ---------------------------------------------------------------------

class CleaningCardItem(BaseModel):
    rule_id: str
    description: str
    action: str
    rows_affected: int


class CleaningNotAvailableItem(BaseModel):
    rule: str
    description: str
    reason: str


class EvaluationQuality(BaseModel):
    cards: List[CleaningCardItem]
    not_available: List[CleaningNotAvailableItem]


class EvaluationConfig(BaseModel):
    threshold: Optional[Any] = None
    bands: Optional[Any] = None
    costs: Optional[Any] = None
    confirmations: Dict[str, str]


class EvaluationResponse(BaseModel):
    quality: EvaluationQuality
    metrics: Optional[Any] = None
    alternative: Optional[Any] = None
    blind_spots: Optional[Any] = None
    backtest: Optional[Any] = None
    look_ahead: Optional[Any] = None
    clustering: Optional[Any] = None
    signals: Optional[Any] = None
    holiday_effect: Optional[Any] = None
    pr_curve: Optional[Any] = None
    config: EvaluationConfig
    missing: List[str]
    generated_from: str = "docs/reports"
