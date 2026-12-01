"""Pydantic v2 mirror of master §8 (packages/contracts/src/types.ts), identical snake_case names."""
from typing import Any, Literal

from pydantic import BaseModel, Field

Lang = Literal['en', 'te', 'hi', 'ur', 'ta', 'kn', 'ml', 'mr', 'bn', 'gu', 'other']
DeepLang = Literal['en', 'te', 'hi', 'ur']
Role = Literal['citizen', 'guest', 'officer', 'supervisor', 'admin']
DepartmentId = Literal['roads', 'sanitation', 'water', 'streetlights', 'power', 'drainage', 'traffic', 'health',
                       'education', 'town_planning', 'other']
Priority = Literal['critical', 'high', 'medium', 'low']
Status = Literal['registered', 'needs_review', 'assigned', 'in_progress', 'resolved_pending_verification', 'closed',
                 'reopened', 'rejected', 'merged']
ClosureType = Literal['citizen_verified', 'auto_closed_unverified', 'rejected'] | None
LocationSource = Literal['gps', 'pin', 'text', 'qr']
Hazard = Literal['live_wire', 'fire', 'gas_leak', 'collapse_risk', 'flooding', 'open_manhole', 'contaminated_water',
                 'sewage_overflow', 'traffic_danger', 'disease_risk', 'near_school', 'near_hospital']
Vulnerable = Literal['children', 'elderly', 'disabled', 'pregnant']
Sentiment = Literal['calm', 'concerned', 'frustrated', 'angry', 'distressed']
ISODate = str


class Localized(BaseModel):
    original: str
    en: str
    lang: Lang


class GeoPoint(BaseModel):
    lat: float
    lng: float


class Location(GeoPoint):
    address: str | None = None
    landmark: str | None = None
    ward_id: str | None = None
    ward_name: str | None = None
    zone: str | None = None
    source: LocationSource
    accuracy_m: float | None = None


class Paged(BaseModel):
    items: list[Any]
    total: int
    page: int
    page_size: int


class ApiErrorBody(BaseModel):
    code: str
    message: str
    details: Any = None


class ApiError(BaseModel):
    error: ApiErrorBody


class RequiredField(BaseModel):
    key: str
    label_en: str
    question: dict[DeepLang, str]


class Department(BaseModel):
    id: DepartmentId
    name: dict[DeepLang, str]
    agency_en: str
    icon: str
    color: str
    sub_departments: list[str]
    required_fields: list[RequiredField]


class Ward(BaseModel):
    id: str
    name: str
    zone: str
    centroid: GeoPoint


class EmergencyContact(BaseModel):
    number: str
    label_en: str
    label: dict[DeepLang, str]


class Officer(BaseModel):
    id: str
    name: str
    designation: str
    department_id: DepartmentId
    ward_ids: list[str]
    office_name: str
    office_phone: str | None = None
    open_cases: int | None = None
    overdue_cases: int | None = None


class AssetHistory(BaseModel):
    grievance_id: str
    category: DepartmentId
    created_at: ISODate
    closed_at: ISODate | None = None


class Asset(BaseModel):
    id: str
    type: Literal['streetlight', 'drain', 'water_pipe', 'bin', 'road_segment', 'signal']
    label_en: str
    ward_id: str
    location: GeoPoint
    open_grievance_ids: list[str]
    history: list[AssetHistory]


class MediaQuality(BaseModel):
    ok: bool
    issue: Literal['blurry', 'dark', 'too_small', 'none'] | None = None


class MediaAI(BaseModel):
    category: DepartmentId | None = None
    severity: Priority | None = None
    description_en: str | None = None
    matches_text: bool | None = None


class Media(BaseModel):
    id: str
    url: str
    kind: Literal['image']
    uploaded_by: Literal['citizen', 'officer']
    purpose: Literal['evidence', 'resolution_proof', 'verification']
    quality: MediaQuality | None = None
    ai: MediaAI | None = None
    geo: GeoPoint | None = None
    created_at: ISODate


class PriorityFactor(BaseModel):
    key: str
    label_en: str
    points: int


class RoutingVote(BaseModel):
    source: Literal['classifier', 'rule', 'human']
    department: DepartmentId
    confidence: float | None = None


class Routing(BaseModel):
    department: DepartmentId
    sub_department: str | None = None
    secondary_departments: list[DepartmentId] = []
    confidence: float
    votes: list[RoutingVote]
    explanation_en: str
    needs_review: bool
    method: Literal['auto', 'auto_flagged', 'human']


class SLA(BaseModel):
    hours: int
    due_at: ISODate
    breached: bool
    remaining_minutes: int
    eta_at: ISODate | None = None
    delay_risk: Literal['low', 'medium', 'high']
    delay_reason: Localized | None = None


TimelineEventType = Literal['registered', 'classified', 'routing_review', 'assigned', 'reassigned', 'status_changed',
                            'note', 'message', 'evidence_added', 'priority_changed', 'escalated', 'emergency_flagged',
                            'emergency_confirmed', 'resolution_submitted', 'ai_verification', 'citizen_verified',
                            'citizen_rejected', 'reopened', 'appeal_filed', 'appeal_decided', 'merged', 'support_added',
                            'closed']


class TimelineEvent(BaseModel):
    id: str
    grievance_id: str
    type: TimelineEventType
    actor_role: Literal['citizen', 'guest', 'officer', 'supervisor', 'admin', 'system', 'ai']
    actor_name: str | None = None
    message_en: str
    message: Localized | None = None
    internal: bool
    payload: dict[str, Any] | None = None
    created_at: ISODate
    hash: str
    prev_hash: str | None = None


class Appeal(BaseModel):
    id: str
    grievance_id: str
    reason: Localized
    status: Literal['filed', 'under_review', 'upheld', 'dismissed']
    decision_note: Localized | None = None
    created_at: ISODate
    decided_at: ISODate | None = None


class AIVerificationChecks(BaseModel):
    same_location: bool | None = None
    issue_resolved_visible: bool | None = None
    duplicate_photo: bool
    distance_m: float | None = None


class AIVerification(BaseModel):
    verdict: Literal['verified', 'suspicious', 'unclear']
    confidence: float
    reasons_en: list[str]
    checks: AIVerificationChecks
    created_at: ISODate
    assessment: Literal['verified', 'likely_resolved', 'needs_human_review', 'rejected_evidence'] | None = None  # additive


class Grievance(BaseModel):
    id: str
    title: Localized
    summary_en: str
    description: Localized
    formal_text: Localized
    language: Lang
    script: Literal['native', 'latin', 'mixed']
    is_code_mixed: bool
    category: DepartmentId
    routing: Routing
    status: Status
    closure_type: ClosureType = None
    priority: Priority
    priority_score: int
    priority_factors: list[PriorityFactor]
    is_emergency: bool
    emergency_confirmed: bool | None = None
    hazards: list[Hazard]
    vulnerable: list[Vulnerable]
    sentiment: Sentiment
    distress_score: float
    location: Location
    asset_id: str | None = None
    media: list[Media]
    assigned_officer: Officer | None = None
    escalation_level: Literal[0, 1, 2, 3]
    sla: SLA
    incident_id: str | None = None
    support_count: int
    related_ids: list[str]
    is_anonymous: bool
    is_private: bool
    citizen_display_name: str | None = None
    rating: int | None = None
    feedback_comment: str | None = None
    reopen_count: int
    appeal: Appeal | None = None
    ai_verification: AIVerification | None = None
    created_at: ISODate
    updated_at: ISODate
    resolved_at: ISODate | None = None
    closed_at: ISODate | None = None


class Message(BaseModel):
    id: str
    grievance_id: str | None = None
    session_id: str | None = None
    sender: Literal['citizen', 'bot', 'officer', 'system']
    sender_name: str | None = None
    text: Localized
    created_at: ISODate


class GrievanceDetail(Grievance):
    timeline: list[TimelineEvent]
    messages: list[Message]


class Incident(BaseModel):
    id: str
    title_en: str
    category: DepartmentId
    ward_id: str
    centroid: GeoPoint
    grievance_ids: list[str]
    support_count: int
    languages: list[Lang]
    status: Status
    created_at: ISODate


class PriorityPreview(BaseModel):
    score: int
    level: Priority
    factors: list[PriorityFactor]
    sla_hours: int


class RoutingPreview(Routing):
    officer_name: str | None = None
    office_name: str | None = None


class GrievanceDraft(BaseModel):
    draft_id: str
    title: Localized
    formal_text: Localized
    summary_en: str
    cleaned_original: str
    category: DepartmentId
    sub_department: str | None = None
    urgency: Priority
    hazards: list[Hazard]
    location: Location | None = None
    media_ids: list[str]
    fields: dict[str, str]
    missing_fields: list[str]
    routing_preview: RoutingPreview | None = None
    priority_preview: PriorityPreview | None = None


class DuplicateMatch(BaseModel):
    grievance_id: str | None = None
    incident_id: str | None = None
    title: Localized
    similarity: float
    distance_m: float
    support_count: int
    status: Status
    created_at: ISODate
    language: Lang
    signals: dict[str, Any] | None = None   # additive: explainable matching signals


class EmergencyInfo(BaseModel):
    matched_terms: list[str]
    contacts: list[EmergencyContact]
    message: Localized


class QuickReply(BaseModel):
    label: str
    value: str


class SubmitOptions(BaseModel):
    is_anonymous: bool | None = None
    is_private: bool | None = None


class ChatTurnRequest(BaseModel):
    session_id: str | None = None
    text: str | None = Field(None, max_length=4000)
    input_mode: Literal['text', 'voice'] = 'text'
    lang_hint: Lang | None = None
    ui_lang: DeepLang = 'en'
    media_ids: list[str] = []
    location: Location | None = None
    asset_id: str | None = None
    action: Literal['confirm', 'edit', 'cancel', 'split_confirm', 'support_existing', 'file_new_anyway', 'continue_after_emergency'] | None = None
    action_payload: dict[str, Any] = {}
    submit_options: SubmitOptions = SubmitOptions()


class Submitted(BaseModel):
    grievance_id: str
    guest_pin: str | None = None


class ChatTurnResponse(BaseModel):
    session_id: str
    intent: Literal['new_complaint', 'track_status', 'ask_info', 'smalltalk', 'emergency']
    stage: Literal['collecting', 'confirming', 'duplicate_check', 'submitted', 'emergency', 'answered']
    detected_language: Lang
    is_code_mixed: bool
    reply: Localized
    quick_replies: list[QuickReply]
    missing_fields: list[str]
    draft: GrievanceDraft | None = None
    drafts: list[GrievanceDraft] | None = None
    duplicates: list[DuplicateMatch] | None = None
    emergency: EmergencyInfo | None = None
    submitted: list[Submitted] | None = None
    tracked: list[Grievance] | None = None


class Notification(BaseModel):
    id: str
    grievance_id: str | None = None
    type: Literal['status', 'message', 'escalation', 'community_update', 'verification_request', 'alert']
    title: Localized
    body: Localized
    read: bool
    created_at: ISODate


class LiveEvent(BaseModel):
    id: str
    audience: str
    kind: Literal['grievance_created', 'grievance_updated', 'notification', 'alert']
    grievance_id: str | None = None
    created_at: ISODate


class SimilarResolved(BaseModel):
    grievance_id: str
    title_en: str
    resolution_note: str


class OfficerBrief(BaseModel):
    situation: str
    evidence: list[str]
    risks: list[str]
    suggested_next_steps: list[str]
    missing_info: list[str]
    similar_resolved: list[SimilarResolved]
    generated_by: Literal['template']
    created_at: ISODate


ReplyIntent = Literal['acknowledge', 'request_info', 'schedule_visit', 'work_started', 'resolved', 'delay_update', 'transfer']


class DraftReply(BaseModel):
    intent: ReplyIntent
    draft_en: str
    draft_citizen: Localized


class KPIs(BaseModel):
    total: int
    open: int
    resolved: int
    overdue: int
    critical_open: int
    avg_resolution_hours: float
    avg_first_response_hours: float
    sla_compliance_pct: float
    satisfaction_avg: float
    reopened_pct: float
    needs_review: int
    deltas: dict[str, float]


class DepartmentPerformance(BaseModel):
    department_id: DepartmentId
    total: int
    open: int
    resolved: int
    overdue: int
    avg_resolution_hours: float
    sla_compliance_pct: float
    satisfaction_avg: float
    reopen_rate: float
    score: float
    rank: int


class OfficerWorkload(BaseModel):
    officer: Officer
    open: int
    critical: int
    overdue: int
    resolved_7d: int


class TrendPoint(BaseModel):
    date: str
    created: int
    resolved: int
    by_category: dict[str, int] | None = None


class BreakdownRow(BaseModel):
    key: str
    label: str
    total: int
    open: int
    overdue: int
    avg_resolution_hours: float


class Alert(BaseModel):
    id: str
    kind: Literal['spike', 'overdue_critical', 'repeated_reopen', 'suspicious_closure', 'routing_review_backlog',
                  'emergency_unconfirmed']
    severity: Literal['info', 'warning', 'critical']
    title_en: str
    detail_en: str
    ward_id: str | None = None
    category: DepartmentId | None = None
    grievance_ids: list[str]
    languages: list[Lang] | None = None
    created_at: ISODate


class MapPoint(BaseModel):
    id: str | None = None
    lat: float
    lng: float
    category: DepartmentId
    priority: Priority
    status: Status
    incident_id: str | None = None


class LangAcc(BaseModel):
    accuracy: float
    n: int


class HumanTest(BaseModel):
    accuracy: float
    n: int
    per_language: dict[str, LangAcc]


class Confusion(BaseModel):
    labels: list[DepartmentId]
    matrix: list[list[int]]


class LiveOps(BaseModel):
    auto_routed_pct: float
    needs_review_pct: float
    agreement_rate: float
    avg_pipeline_ms: float
    fallback_rate: float
    calls_24h: int


class ModelHistory(BaseModel):
    model_version: str
    accuracy: float
    macro_f1: float
    trained_at: ISODate
    corrections_used: int


class AIMetrics(BaseModel):
    model_version: str
    trained_at: ISODate
    embedding_model: str
    n_train: int
    n_test: int
    accuracy: float
    macro_f1: float
    per_language: dict[str, LangAcc]
    human_test: HumanTest | None = None
    confusion: Confusion
    live: LiveOps
    history: list[ModelHistory]


class AuditVerification(BaseModel):
    grievance_id: str | None = None
    events_checked: int
    valid: bool
    first_broken_event_id: str | None = None


class InsightSummary(BaseModel):
    bullets_en: list[str]
    generated_by: Literal['template']
    numbers_verified: bool
    created_at: ISODate


class PublicDept(BaseModel):
    department_id: DepartmentId
    total: int
    resolved_pct: float
    avg_resolution_hours: float


class PublicZone(BaseModel):
    zone: str
    total: int
    resolved_pct: float


class RecentResolved(BaseModel):
    title_en: str
    category: DepartmentId
    zone: str
    before_url: str | None = None
    after_url: str | None = None
    resolved_at: ISODate


class PublicStats(BaseModel):
    total: int
    resolved: int
    resolution_rate_pct: float
    avg_resolution_hours: float
    by_department: list[PublicDept]
    by_zone: list[PublicZone]
    trend: list[TrendPoint]
    recent_resolved: list[RecentResolved]


class DemoClock(BaseModel):
    now: ISODate
    offset_minutes: int
