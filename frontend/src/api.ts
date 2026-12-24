export interface Machine {
  machine_id: string;
  name: string;
  status: "available" | "busy" | "degraded" | "unavailable";
  station: string;
}

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";

export async function getMachines(): Promise<Machine[]> {
  const response = await fetch(`${API_BASE}/api/machines`);
  if (!response.ok) {
    throw new Error(`Erreur API: ${response.status}`);
  }
  return response.json();
}
