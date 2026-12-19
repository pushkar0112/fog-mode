import { buildQuery, request } from "@/lib/api";
import type {
  AlternativesResponse,
  AnalyzeRequest,
  AnalyzeResponse,
  BoardingConfirmResult,
  BoardingOverview,
  CompanionMessagePayload,
  CompanionMeta,
  CompanionReply,
  DashboardSummary,
  DemoStatus,
  CompareConnectionsRequest,
  CompareConnectionsResponse,
  JourneyDetail,
  JourneyRisk,
  JourneySummary,
  NotificationItem,
  ReplanResponse,
  RescueState,
  NotificationList,
  Paginated,
  SimulationResult,
  StationList,
  TrainOptionList,
  TrainStatus,
  TransferProfile,
  TransferProfileInput,
  TransferProfileList,
  UserSettings,
} from "@/types/api";

export const api = {
  me: () =>
    request<{ id: string; email: string; full_name: string; role: string; is_demo: boolean }>(
      "/auth/me",
    ),
  login: (payload: { email: string; password: string }) =>
    request<{
      user: { id: string; email: string; full_name: string; role: string; is_demo: boolean };
      access_token: string;
      expires_in: number;
    }>("/auth/login", { method: "POST", body: JSON.stringify(payload) }),
  register: (payload: { email: string; full_name: string; password: string }) =>
    request<{
      user: { id: string; email: string; full_name: string; role: string; is_demo: boolean };
      access_token: string;
      expires_in: number;
    }>("/auth/register", { method: "POST", body: JSON.stringify(payload) }),
  refreshSession: () =>
    request<{
      user: { id: string; email: string; full_name: string; role: string; is_demo: boolean };
      access_token: string;
      expires_in: number;
    }>("/auth/refresh", { method: "POST" }),
  logout: () => request<{ status: string }>("/auth/logout", { method: "POST" }),

  dashboard: () => request<DashboardSummary>("/dashboard/summary"),

  journeys: (params: { status?: string; limit?: number } = {}) =>
    request<Paginated<JourneySummary>>(`/journeys${buildQuery(params)}`),
  journey: (id: string) => request<JourneyDetail>(`/journeys/${id}`),
  createJourney: (payload: {
    name: string;
    travel_date: string;
    notes?: string | null;
    legs: { train_number: string; from_station_code: string; to_station_code: string }[];
  }) =>
    request<{ journey: JourneyDetail; notifications_created: number }>("/journeys", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateJourney: (
    id: string,
    payload: { name?: string; status?: string; notes?: string | null },
  ) =>
    request<JourneyDetail>(`/journeys/${id}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  deleteJourney: (id: string) =>
    request<void>(`/journeys/${id}`, { method: "DELETE" }),
  refreshJourney: (id: string) =>
    request<{ journey: JourneyDetail; notifications_created: number }>(
      `/journeys/${id}/refresh`,
      { method: "POST" },
    ),
  journeyRisk: (id: string) => request<JourneyRisk>(`/journeys/${id}/risk`),
  alternatives: (id: string) => request<AlternativesResponse>(`/journeys/${id}/alternatives`),
  rescue: (id: string) => request<RescueState>(`/journeys/${id}/rescue`),
  boarding: (id: string) => request<BoardingOverview>(`/journeys/${id}/boarding`),
  companionMeta: () => request<CompanionMeta>("/companion/meta"),
  companionMessage: (payload: CompanionMessagePayload) =>
    request<CompanionReply>("/companion/messages", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  setBooking: (
    journeyId: string,
    legId: string,
    payload: { travel_class: string; coach: string; berth_number: number },
  ) =>
    request<BoardingOverview>(`/journeys/${journeyId}/legs/${legId}/booking`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  confirmBoarding: (journeyId: string, legId: string, confirm: boolean) =>
    request<BoardingConfirmResult>(
      `/journeys/${journeyId}/legs/${legId}/boarding/confirm`,
      { method: "POST", body: JSON.stringify({ confirm }) },
    ),
  replan: (id: string, payload: { analysis_id: string; alternative_id: string; confirm: boolean }) =>
    request<ReplanResponse>(`/journeys/${id}/rescue/replan`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  analyze: (payload: AnalyzeRequest) =>
    request<AnalyzeResponse>("/connections/analyze", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  compareConnections: (payload: CompareConnectionsRequest) =>
    request<CompareConnectionsResponse>("/connections/compare", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  transferProfiles: () => request<TransferProfileList>("/transfer-profiles"),
  createTransferProfile: (payload: TransferProfileInput) =>
    request<TransferProfile>("/transfer-profiles", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateTransferProfile: (id: string, payload: Partial<TransferProfileInput>) =>
    request<TransferProfile>(`/transfer-profiles/${id}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  setDefaultTransferProfile: (id: string) =>
    request<TransferProfile>(`/transfer-profiles/${id}/default`, { method: "POST" }),
  deleteTransferProfile: (id: string) =>
    request<void>(`/transfer-profiles/${id}`, { method: "DELETE" }),
  assignJourneyProfile: (journeyId: string, profileId: string | null) =>
    request<{ journey: JourneyDetail; notifications_created: number }>(
      `/journeys/${journeyId}/transfer-profile`,
      { method: "PUT", body: JSON.stringify({ profile_id: profileId }) },
    ),

  notifications: (params: { unread_only?: boolean; type?: string } = {}) =>
    request<NotificationList>(`/notifications${buildQuery(params)}`),
  markRead: (id: string) =>
    request<{ id: string; read_at: string; already_read: boolean }>(
      `/notifications/${id}/read`,
      { method: "PATCH" },
    ),
  markAllRead: () =>
    request<NotificationList>("/notifications/read-all", { method: "PATCH" }),

  settings: () => request<UserSettings>("/settings"),
  activateMonitoring: (journeyId: string) =>
    request<JourneyDetail>(`/journeys/${journeyId}/monitoring/activate`, { method: "POST" }),
  pauseMonitoring: (journeyId: string) =>
    request<JourneyDetail>(`/journeys/${journeyId}/monitoring/pause`, { method: "POST" }),
  resumeMonitoring: (journeyId: string) =>
    request<JourneyDetail>(`/journeys/${journeyId}/monitoring/resume`, { method: "POST" }),
  stopMonitoring: (journeyId: string) =>
    request<JourneyDetail>(`/journeys/${journeyId}/monitoring/stop`, { method: "POST" }),
  updateSettings: (payload: Partial<UserSettings>) =>
    request<UserSettings>("/settings", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  stations: () => request<StationList>("/stations"),
  connectionOptions: (source: string, destination: string, date: string, incoming_platform: string | null) =>
    request<TrainOptionList>(
      `/trains/connections${buildQuery({ source, destination, date, incoming_platform })}`,
    ),
  availableTrains: (source: string, destination: string, date: string) =>
    request<TrainOptionList>(
      `/trains/available${buildQuery({ source, destination, date })}`,
    ),
  trainStatus: (trainNumber: string, date: string) =>
    request<TrainStatus>(`/trains/${trainNumber}/status${buildQuery({ service_date: date })}`),

  demoStatus: () => request<DemoStatus>("/simulation/demo"),
  scenarios: () =>
    request<
      { id: string; label: string; delay_minutes: number; expected_risk: string; description: string }[]
    >("/simulation/scenarios"),
  applyScenario: (journeyId: string, scenario: string) =>
    request<SimulationResult>(`/simulation/journeys/${journeyId}/scenario`, {
      method: "POST",
      body: JSON.stringify({ scenario }),
    }),
  simulateDelay: (
    journeyId: string,
    payload: {
      delay_minutes: number;
      train_number?: string;
      confidence?: number;
      captured_at?: string;
      note?: string;
    },
  ) =>
    request<SimulationResult>(`/simulation/journeys/${journeyId}/delay`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  resetJourney: (journeyId: string) =>
    request<SimulationResult>(`/simulation/journeys/${journeyId}/reset`, {
      method: "POST",
    }),
  refreshAll: () =>
    request<{
      refreshed_journeys: number;
      notifications_created: number;
      failures: number;
      generated_at: string;
      message: string;
    }>("/simulation/refresh", { method: "POST" }),
};

export type NotificationFilter = "all" | "delay" | "risk_change" | "alternative" | "stale_data";

export function notificationIconType(item: NotificationItem): NotificationFilter {
  if (item.type === "delay") return "delay";
  if (item.type === "risk_change") return "risk_change";
  if (item.type === "alternative") return "alternative";
  if (item.type === "stale_data") return "stale_data";
  return "all";
}
