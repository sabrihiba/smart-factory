export type MachineStatus = "available" | "busy" | "degraded" | "unavailable";
export type Severity = "normal" | "warning" | "critical";

export interface Machine {
  machine_id: string;
  name: string;
  station: string;
  status: MachineStatus;
  severity?: Severity | null;
  compatible_operations: string[];
  capacity: number;
  speed_factor: number;
  workload: number;
}

export interface ProductionOrder {
  order_id: string;
  product_type: string;
  quantity: number;
  deadline: string;
  priority: "low" | "normal" | "high" | "critical";
  status: string;
}

export interface ProductionOperation {
  operation_id: string;
  order_id: string;
  operation_type: string;
  sequence: number;
  duration_minutes: number;
  compatible_machine_ids: string[];
}

export interface ScheduleAssignment {
  operation_id: string;
  order_id: string;
  machine_id: string;
  start_time: string;
  end_time: string;
}

export interface ProductionSchedule {
  schedule_id: string;
  assignments: ScheduleAssignment[];
  total_delay_minutes: number;
}

export interface AnomalyAlert {
  alert_id: string;
  machine_id: string;
  severity: Severity;
  confidence: number;
  description: string;
  timestamp: string;
}

export interface Decision {
  decision_id: string;
  alert_id: string;
  status: string;
  explanation: string;
  estimated_delay_minutes?: number | null;
  requires_human_approval: boolean;
  timestamp: string;
}

export interface Proposal {
  proposal_id: string;
  request_id: string;
  agent: string;
  explanation: string;
  estimated_delay_minutes: number;
  feasible: boolean;
  status: string;
  timestamp: string;
}

export interface AuditEntry {
  audit_id: string;
  entity_type: string;
  entity_id: string;
  action: string;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface WsEvent {
  event: string;
  data: unknown;
  timestamp: string;
}

export const API_BASE =
  import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";

export const WS_URL =
  import.meta.env.VITE_WS_URL ?? "ws://localhost:8000/ws/events";

function formatValidationDetail(detail: unknown): string | null {
  if (typeof detail === "string" && detail.trim()) {
    return detail;
  }
  if (Array.isArray(detail) && detail.length > 0) {
    const parts = detail
      .map((item) => {
        if (!item || typeof item !== "object") return null;
        const entry = item as { loc?: unknown; msg?: unknown };
        const field = Array.isArray(entry.loc)
          ? entry.loc.filter((seg) => seg !== "body").join(".")
          : "";
        const msg = typeof entry.msg === "string" ? entry.msg : "valeur invalide";
        return field ? `Champ « ${field} » : ${msg}` : msg;
      })
      .filter((part): part is string => part !== null);
    if (parts.length > 0) {
      return `Validation impossible — ${parts.join(" ; ")}`;
    }
  }
  return null;
}

export function extractApiErrorMessage(status: number, body: unknown): string {
  if (status >= 500) {
    return `Erreur interne du serveur (${status}). Veuillez réessayer.`;
  }
  if (body && typeof body === "object" && "detail" in body) {
    const formatted = formatValidationDetail((body as { detail: unknown }).detail);
    if (formatted) return formatted;
  }
  if (status === 422) {
    return "Données invalides (HTTP 422). Vérifiez les champs saisis.";
  }
  return `Erreur API (${status}).`;
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      headers: { "Content-Type": "application/json", ...init?.headers },
      ...init,
    });
  } catch {
    throw new Error(
      "Impossible de contacter le backend (erreur réseau). Vérifiez que l'API est démarrée.",
    );
  }
  if (!response.ok) {
    let body: unknown = null;
    try {
      body = await response.json();
    } catch {
      body = null;
    }
    throw new Error(extractApiErrorMessage(response.status, body));
  }
  try {
    return (await response.json()) as T;
  } catch {
    throw new Error("Réponse JSON invalide reçue du backend.");
  }
}

export const getMachines = () => requestJson<Machine[]>("/api/machines");
export const getOrders = () => requestJson<ProductionOrder[]>("/api/orders");
export const getOperations = () =>
  requestJson<ProductionOperation[]>("/api/operations");
export const getSchedules = () =>
  requestJson<ProductionSchedule[]>("/api/schedules");
export const getAnomalies = () =>
  requestJson<AnomalyAlert[]>("/api/anomalies");
export const getProposals = () => requestJson<Proposal[]>("/api/proposals");
export const getDecisions = () => requestJson<Decision[]>("/api/decisions");
export const getAudit = () => requestJson<AuditEntry[]>("/api/audit");

export function optimizeSchedule(startTime: string) {
  return requestJson<ProductionSchedule>("/api/schedules/optimize", {
    method: "POST",
    body: JSON.stringify({ start_time: startTime }),
  });
}

export function replanSchedule(payload: {
  incident_machine_id: string;
  completed_operation_ids: string[];
  now: string;
}) {
  return requestJson<ProductionSchedule>("/api/incidents/replan", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}
