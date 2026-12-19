export type RiskLevel = "safe" | "caution" | "high_risk" | "missed" | "unknown";
export type Feasibility = "feasible" | "marginal" | "infeasible" | "unknown";
export type Confidence = "high" | "medium" | "low";
export type JourneyStatus = "active" | "completed" | "cancelled";

export interface StationBrief {
  code: string;
  name: string;
  city: string;
}

export interface Station extends StationBrief {
  id: string;
  state: string;
  timezone: string;
  latitude: number | null;
  longitude: number | null;
  platform_count: number | null;
  minimum_transfer_minutes: number | null;
  default_transfer_minutes: number | null;
  is_demo: boolean;
}

export interface TrainSummary {
  id: string;
  number: string;
  name: string;
  operator: string;
  source_station: StationBrief;
  destination_station: StationBrief;
  runs_on: number[];
  data_source: string;
  is_live: boolean;
  is_demo: boolean;
}

export interface JourneyLeg {
  id: string;
  sequence: number;
  train: TrainSummary;
  from_station: StationBrief;
  to_station: StationBrief;
  service_date: string;
  scheduled_departure: string;
  scheduled_arrival: string;
  estimated_departure: string | null;
  estimated_arrival: string | null;
  delay_minutes: number | null;
  status: string;
  platform_from: string | null;
  platform_to: string | null;
  data_source: string;
  is_live: boolean;
  data_captured_at: string | null;
  source_updated_at?: string | null;
  fetched_at?: string | null;
  current_station_code?: string | null;
  current_station_name?: string | null;
  next_station_code?: string | null;
  next_station_name?: string | null;
  provider_expected_arrival?: string | null;
  provider_actual_arrival?: string | null;
  next_platform?: string | null;
  confidence: number | null;
  freshness_seconds: number | null;
  is_stale: boolean;
  note: string | null;
  booking_class?: string | null;
  booking_coach?: string | null;
  booking_seat?: number | null;
  booking_reference?: string | null;
  boarding_confirmed_at?: string | null;
}

export interface Alternative {
  id: string;
  train: TrainSummary;
  from_station: StationBrief;
  to_station: StationBrief;
  service_date: string;
  scheduled_departure: string;
  scheduled_arrival: string;
  estimated_departure: string | null;
  estimated_arrival: string | null;
  transfer_buffer_minutes: number | null;
  walking_requirement_minutes?: number | null;
  boarding_allowance_minutes?: number | null;
  safety_buffer_minutes?: number | null;
  personalised_required_minutes?: number | null;
  waiting_minutes?: number | null;
  additional_transfers?: number;
  data_basis?: "fresh_running" | "timetable_only" | string;
  booking_verification_required?: boolean;
  can_replan?: boolean;
  feasibility: Feasibility;
  rank: number;
  reason: string;
  data_source: string;
  is_live: boolean;
  data_freshness_seconds: number | null;
}

export interface RescueConnection {
  analysis: ConnectionAnalysis;
  message: string;
  status: string;
  provider_available: boolean;
}

export interface ActiveReplan {
  id: string;
  journey_id: string;
  analysis_id: string | null;
  alternative_train: TrainSummary;
  from_station: StationBrief;
  to_station: StationBrief;
  service_date: string;
  scheduled_departure: string;
  scheduled_arrival: string;
  status: string;
  reason: string;
  previous_onward: {
    train_number?: string;
    train_name?: string;
    from_station_code?: string;
    to_station_code?: string;
    service_date?: string;
  };
  invalidated_booking: {
    status?: string;
    cleared_booking_fields?: Record<string, unknown>;
    message?: string;
  };
  confirmed_at: string;
  ticket_disclaimer: string;
}

export interface RescueState {
  journey_id: string;
  journey_name: string;
  generated_at: string;
  activated: boolean;
  headline: string;
  summary: string;
  monitoring_state: MonitoringState;
  profile: JourneyTransferProfileInfo | null;
  requirements_source: string;
  connections: RescueConnection[];
  active_replan: ActiveReplan | null;
  ticket_disclaimer: string;
  ticket_disclaimer_short: string;
  data_note: string;
  rules: string[];
}

export interface ReplanResponse {
  journey: JourneyDetail;
  replan: ActiveReplan;
  notifications_created: number;
  ticket_disclaimer: string;
}

export interface RiskCalculation {
  available_transfer_minutes?: number;
  usable_transfer_minutes?: number;
  required_transfer_minutes?: number;
  connection_buffer_minutes?: number;
  remaining_margin_minutes?: number;
  walking_requirement_minutes?: number;
  boarding_allowance_minutes?: number;
  safety_buffer_minutes?: number;
  personalised_required_minutes?: number;
  additional_delay_tolerance_minutes?: number;
  delay_tolerance_before_high_risk_minutes?: number;
  boarding_cutoff_deadline?: string;
  transfer_minutes?: number;
  uncertainty_minutes?: number;
  minutes_past_cutoff?: number;
}

export interface PersonalisationProfileInfo {
  id?: string | null;
  name: string;
  profile_type: string;
  walking_minutes?: number | null;
  boarding_allowance_minutes?: number | null;
  safety_buffer_minutes?: number | null;
  flags?: string[];
  notes?: string | null;
}

export interface PersonalisationInfo {
  source?: string;
  profile?: PersonalisationProfileInfo | null;
  profile_origin?: string;
  walking_origin?: string;
  walking_source?: string;
  walking_overridden?: boolean;
  provider_walking_minutes?: number | null;
  provider_transfer_source?: string;
  boarding_origin?: string;
  safety_origin?: string;
  explanation?: string[];
}

export interface RiskBreakdown {
  formula?: Record<string, string>;
  thresholds?: Record<string, number>;
  data?: {
    source?: string;
    is_live?: boolean;
    captured_at?: string | null;
    freshness_seconds?: number | null;
    fresh_data_seconds?: number;
    stale_data_seconds?: number;
    provider_confidence?: number | null;
  };
  times?: {
    scheduled_arrival?: string;
    estimated_arrival?: string | null;
    connecting_departure?: string;
    transfer_source?: string;
    from_platform?: string | null;
    to_platform?: string | null;
  };
  calculation?: RiskCalculation;
  result?: { risk_level?: RiskLevel; feasibility?: Feasibility; confidence?: Confidence };
  blocking_reason?: string;
  personalisation?: PersonalisationInfo;
  delay_tolerance?: {
    additional_delay_tolerance_minutes?: number;
    delay_tolerance_before_high_risk_minutes?: number;
    assumption?: string;
  };
}

export interface TransferProfile {
  id: string;
  name: string;
  profile_type: string;
  walking_minutes: number | null;
  boarding_allowance_minutes: number | null;
  safety_buffer_minutes: number | null;
  has_children: boolean;
  travelling_with_elderly: boolean;
  heavy_luggage: boolean;
  reduced_mobility: boolean;
  wheelchair_assistance: boolean;
  is_default: boolean;
  notes: string | null;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface TransferProfileInput {
  name: string;
  profile_type: string;
  walking_minutes: number | null;
  boarding_allowance_minutes: number | null;
  safety_buffer_minutes: number | null;
  has_children: boolean;
  travelling_with_elderly: boolean;
  heavy_luggage: boolean;
  reduced_mobility: boolean;
  wheelchair_assistance: boolean;
  is_default: boolean;
  notes: string | null;
}

export interface TransferProfileList {
  items: TransferProfile[];
  total: number;
}

export interface JourneyTransferProfileInfo {
  id: string;
  name: string;
  profile_type: string;
  is_default: boolean;
  origin: "journey" | "default" | "none" | string;
  flags: string[];
}

export interface PassengerComparisonInput {
  label: string;
  profile_type: string;
  walking_minutes: number;
  boarding_allowance_minutes: number;
  safety_buffer_minutes: number;
  has_children?: boolean;
  travelling_with_elderly?: boolean;
  heavy_luggage?: boolean;
  reduced_mobility?: boolean;
  wheelchair_assistance?: boolean;
  notes?: string | null;
}

export interface CompareConnectionsRequest {
  first_train_number?: string;
  connecting_train_number?: string;
  interchange_station_code?: string;
  interchange_station_name?: string;
  first_train_scheduled_arrival: string;
  first_delay_minutes: number;
  connecting_scheduled_departure: string;
  connecting_delay_minutes?: number;
  data_captured_at?: string | null;
  data_source?: string;
  is_live?: boolean;
  provider_confidence?: number | null;
  from_platform?: string | null;
  to_platform?: string | null;
  passengers: PassengerComparisonInput[];
}

export interface ComparedPassenger {
  label: string;
  profile_type: string;
  walking_requirement_minutes: number | null;
  boarding_allowance_minutes: number;
  safety_buffer_minutes: number;
  available_transfer_minutes: number | null;
  personalised_required_minutes: number | null;
  remaining_margin_minutes: number | null;
  additional_delay_tolerance_minutes: number;
  delay_tolerance_before_high_risk_minutes: number;
  risk_level: RiskLevel;
  risk_score: number;
  feasibility: Feasibility;
  confidence: Confidence;
  reasons: string[];
  recommended_action: string;
  personalisation: PersonalisationInfo;
  breakdown: RiskBreakdown;
  thresholds: Record<string, number>;
}

export interface CompareConnectionsResponse {
  first_train_number: string;
  connecting_train_number: string;
  interchange_station_code: string;
  interchange_station_name: string;
  scheduled_arrival: string;
  estimated_arrival: string;
  delay_minutes: number;
  connecting_departure: string;
  available_transfer_minutes: number;
  data_source: string;
  is_live: boolean;
  data_captured_at: string | null;
  formula: Record<string, string>;
  passengers: ComparedPassenger[];
}

export interface ConnectionAnalysis {
  id: string;
  journey_id: string;
  from_leg_id: string;
  to_leg_id: string;
  from_leg_sequence: number;
  to_leg_sequence: number;
  interchange: StationBrief;
  risk_level: RiskLevel;
  risk_score: number;
  feasibility: Feasibility;
  confidence: Confidence;
  connection_buffer_minutes: number | null;
  available_transfer_minutes: number | null;
  required_transfer_minutes: number | null;
  usable_transfer_minutes: number | null;
  boarding_cutoff_minutes: number;
  transfer_minutes: number | null;
  safety_buffer_minutes: number;
  walking_requirement_minutes?: number | null;
  boarding_allowance_minutes?: number;
  personalised_required_minutes?: number | null;
  remaining_margin_minutes?: number | null;
  additional_delay_tolerance_minutes?: number;
  delay_tolerance_before_high_risk_minutes?: number;
  personalisation: PersonalisationInfo;
  data_captured_at: string | null;
  uncertainty_minutes: number;
  data_freshness_seconds: number | null;
  is_data_stale: boolean;
  data_source: string;
  is_live: boolean;
  reasons: string[];
  recommended_action: string;
  breakdown: RiskBreakdown;
  thresholds: Record<string, number>;
  created_at: string;
  alternatives: Alternative[];
}

export type MonitoringState =
  | "not_monitored"
  | "active"
  | "paused"
  | "completed"
  | "disrupted";

export interface JourneySummary {
  id: string;
  name: string;
  travel_date: string;
  status: JourneyStatus;
  monitoring_state?: MonitoringState;
  last_monitored_at?: string | null;
  created_at: string;
  updated_at: string | null;
  leg_count: number;
  connection_count: number;
  route_label: string;
  departure_time: string | null;
  arrival_time: string | null;
  delay_minutes: number | null;
  worst_risk: RiskLevel;
  worst_risk_score: number;
  worst_risk_label: string;
  simulated: boolean;
  transfer_profile?: JourneyTransferProfileInfo | null;
  legs: JourneyLeg[];
}

export interface JourneyDetail extends JourneySummary {
  notes: string | null;
  connections: ConnectionAnalysis[];
  provider_note: string;
  last_refreshed_at: string | null;
}

export interface JourneyRisk {
  journey_id: string;
  journey_name: string;
  travel_date: string;
  generated_at: string;
  worst_risk: RiskLevel;
  worst_risk_score: number;
  data_source: string;
  is_live: boolean;
  simulated: boolean;
  connections: ConnectionAnalysis[];
  overall_recommendation: string;
}

export interface AlternativesResponse {
  journey_id: string;
  journey_name: string;
  generated_at: string;
  connections: ConnectionAnalysis[];
  available: boolean;
  message: string;
}

export interface NotificationItem {
  id: string;
  type: "delay" | "risk_change" | "alternative" | "stale_data" | "journey";
  severity: "info" | "warning" | "critical";
  title: string;
  message: string;
  journey_id: string | null;
  analysis_id: string | null;
  payload: Record<string, unknown>;
  created_at: string;
  read_at: string | null;
}

export interface RiskCounts {
  safe: number;
  caution: number;
  high_risk: number;
  missed: number;
  unknown: number;
}

export interface ProviderHealth {
  name: string;
  status: string;
  data_source: string;
  is_live: boolean;
  checked_at: string;
  latency_ms: number;
  last_data_at: string | null;
  notes: string | null;
  details: Record<string, unknown>;
}

export interface DashboardSummary {
  user: { id: string; name: string; email: string; is_demo: boolean };
  active_journeys: JourneySummary[];
  counts: RiskCounts;
  unread_notifications: number;
  recent_notifications: NotificationItem[];
  provider: ProviderHealth;
  generated_at: string;
  simulated: boolean;
  next_departure: {
    journey_id: string;
    journey_name: string;
    train_number: string;
    train_name: string;
    station_code: string;
    station_name: string;
    departure: string;
  } | null;
  recommended_actions: string[];
}

export interface UserSettings {
  id: string;
  email: string;
  full_name: string;
  is_demo: boolean;
  email_notifications: boolean;
  sms_notifications: boolean;
  push_notifications: boolean;
  delay_alerts: boolean;
  risk_alerts: boolean;
  alternative_alerts: boolean;
  stale_data_alerts: boolean;
  safety_buffer_minutes: number;
  quiet_hours_start: string | null;
  quiet_hours_end: string | null;
}

export interface TrainOption {
  transfer?: {
    walk: number | null;
    source: string;
    boarding: number;
    safety: number;
    required: number | null;
  } | null;
  train_id: string;
  train_number: string;
  train_name: string;
  operator: string;
  from_station: StationBrief;
  to_station: StationBrief;
  service_date: string;
  departure: string;
  arrival: string;
  duration_minutes: number;
  from_platform: string | null;
  to_platform: string | null;
  data_source: string;
  is_live: boolean;
}

export interface TimetableStop {
  station: StationBrief;
  station_timezone: string;
  sequence: number;
  scheduled_arrival: string | null;
  scheduled_departure: string | null;
  estimated_arrival: string | null;
  estimated_departure: string | null;
  delay_minutes: number | null;
  platform: string | null;
  day_offset: number;
  distance_km: number | null;
}

export interface TrainStatus {
  train: TrainSummary;
  service_date: string;
  status: string;
  delay_minutes: number | null;
  captured_at: string | null;
  data_source: string;
  is_live: boolean;
  confidence: number | null;
  freshness_seconds: number | null;
  is_stale: boolean;
  stale_after_seconds: number | null;
  current_station: StationBrief | null;
  current_station_code: string | null;
  current_station_name: string | null;
  next_station: StationBrief | null;
  next_station_code: string | null;
  next_station_name: string | null;
  expected_arrival: string | null;
  actual_arrival: string | null;
  platform: string | null;
  fetched_at: string | null;
  source_updated_at: string | null;
  note: string | null;
  simulated: boolean;
  stops: TimetableStop[];
  data_quality: {
    source: string;
    is_live: boolean;
    confidence: number | null;
    freshness_seconds: number | null;
    is_stale: boolean;
    simulated: boolean;
    note: string;
  };
}

export interface AnalyzeRequest {
  first_train_number?: string;
  connecting_train_number?: string;
  interchange_station_code?: string;
  interchange_station_name?: string;
  first_train_scheduled_arrival: string;
  first_train_estimated_arrival: string | null;
  connecting_scheduled_departure: string;
  boarding_cutoff_minutes?: number | null;
  platform_transfer_minutes?: number | null;
  safety_buffer_minutes?: number | null;
  from_platform?: string | null;
  to_platform?: string | null;
  transfer_source?: string;
  data_captured_at?: string | null;
  data_source?: string;
  is_live?: boolean;
  provider_confidence?: number | null;
  first_train_cancelled?: boolean;
  connecting_train_cancelled?: boolean;
}

export interface AnalyzeResponse {
  risk_level: RiskLevel;
  risk_score: number;
  feasibility: Feasibility;
  confidence: Confidence;
  confidence_score: number;
  connection_buffer_minutes: number | null;
  available_transfer_minutes: number | null;
  required_transfer_minutes: number | null;
  usable_transfer_minutes: number | null;
  boarding_cutoff_minutes: number;
  transfer_minutes: number | null;
  safety_buffer_minutes: number;
  walking_requirement_minutes?: number | null;
  boarding_allowance_minutes?: number;
  personalised_required_minutes?: number | null;
  remaining_margin_minutes?: number | null;
  additional_delay_tolerance_minutes?: number;
  delay_tolerance_before_high_risk_minutes?: number;
  uncertainty_minutes: number;
  data_freshness_seconds: number | null;
  is_data_stale: boolean;
  reasons: string[];
  recommended_action: string;
  breakdown: RiskBreakdown;
  thresholds: Record<string, number>;
}

export interface SimulationResult {
  journey: JourneyDetail;
  notifications_created: NotificationItem[];
  scenario: string | null;
  simulated_at: string;
  message: string;
}

export interface DemoScenario {
  scenario: string;
  label: string;
  expected_risk: RiskLevel;
  journey_id: string;
  journey_name: string;
  delay_minutes: number;
  current_risk: RiskLevel;
}

export interface DemoStatus {
  scenarios: DemoScenario[];
  provider_note: string;
  generated_at: string;
}

export interface ApiErrorBody {
  error: {
    code: string;
    message: string;
    details: Record<string, unknown>;
  };
}

export interface Paginated<T> {
  items: T[];
  total: number;
}

export interface NotificationList {
  items: NotificationItem[];
  total: number;
  unread: number;
}

export interface StationList {
  items: Station[];
  total: number;
}

export interface TrainOptionList {
  items: TrainOption[];
  total: number;
  query: Record<string, string | null>;
}

export interface BoardingBerth {
  number: number;
  label: string;
  kind: "bay" | "side";
  bay: number;
  side: string;
  level: "lower" | "middle" | "upper";
  short_code: string;
  position: { x: number; y: number; z: number };
}

export interface BoardingLayout {
  scheme: string;
  name: string;
  is_illustrative: boolean;
  note: string;
  bays: number;
  berth_count: number;
  coach_dimensions: { length: number; width: number; height: number };
  door: { x: number; z: number; side: string };
  berths: BoardingBerth[];
}

export interface FormationVehicle {
  id: string;
  kind: "locomotive" | "coach";
  label: string;
  travel_class: string | null;
  model: string;
  berth_count: number | null;
  supported: boolean;
}

export interface TrainFormation {
  train_number: string;
  train_name: string;
  is_illustrative: boolean;
  note: string;
  vehicles: FormationVehicle[];
}

export interface BoardingBooking {
  travel_class: string;
  travel_class_name: string;
  coach: string;
  berth_number: number;
  berth: BoardingBerth;
  booking_reference: string | null;
  boarding_confirmed_at: string | null;
  status: "selected" | "confirmed";
}

export interface SupportedClass {
  code: string;
  name: string;
  layout: string;
  berth_count: number;
  coach_labels: string[];
  description: string;
}

export interface BoardingLeg {
  leg_id: string;
  sequence: number;
  train_number: string;
  train_name: string;
  from_station: { code: string; name: string };
  to_station: { code: string; name: string };
  service_date: string;
  scheduled_departure: string;
  platform_from: string | null;
  status: "not_set" | "selected" | "confirmed";
  booking: BoardingBooking | null;
  formation: TrainFormation;
  supported_classes: SupportedClass[];
  supported_coaches: string[];
  layout: BoardingLayout | null;
  data_note: string;
}

export interface BoardingOverview {
  journey_id: string;
  journey_name: string;
  travel_date: string;
  status: string;
  monitoring_state: string;
  legs: BoardingLeg[];
  supported_classes: SupportedClass[];
  data_note: string;
}

export interface BoardingConfirmResult {
  journey: JourneyDetail;
  boarding: BoardingOverview;
  notifications_created: number;
}

// M6 — Contextual AI travel companion.
export interface CompanionAction {
  type: "open_boarding" | "highlight_coach" | "highlight_seat" | "replan";
  label: string;
  leg_id: string | null;
  coach: string | null;
  berth_number: number | null;
  analysis_id: string | null;
  alternative_id: string | null;
  train_number: string | null;
  requires_confirmation: boolean;
}

export interface CompanionToolCall {
  name: string;
  ok: boolean;
  summary: string;
}

export interface CompanionReply {
  provider: "bedrock" | "deterministic";
  provider_label: string;
  is_generative: boolean;
  fallback_active: boolean;
  fallback_reason: string | null;
  language: string;
  intent: string;
  reply: string;
  actions: CompanionAction[];
  tool_calls: CompanionToolCall[];
  data_as_of: string | null;
  journey_id: string | null;
  disclaimer: string;
  suggestions: string[];
}

export interface CompanionLanguage {
  code: string;
  name: string;
  native_name: string;
}

export interface CompanionMeta {
  provider_configured: string;
  generative_available: boolean;
  provider_label: string;
  languages: CompanionLanguage[];
  quick_prompts: Record<string, string[]>;
  voice_supported: boolean;
  ticket_disclaimer: string;
  limits: { max_message_chars: number; max_history_turns: number; rate_limit: string };
  disclaimer: string;
}

export interface CompanionMessagePayload {
  message: string;
  journey_id?: string | null;
  language?: string;
  history?: { role: "user" | "assistant"; content: string }[];
}
