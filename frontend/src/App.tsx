import { useCallback, useEffect, useMemo, useState } from "react";
import {
  getAnomalies,
  getDecisions,
  getMachines,
  getOperations,
  getOrders,
  getProposals,
  getSchedules,
  optimizeSchedule,
  replanSchedule,
  type AnomalyAlert,
  type Decision,
  type Machine,
  type ProductionOperation,
  type ProductionOrder,
  type ProductionSchedule,
  type Proposal,
  type WsEvent,
} from "./api";
import { GanttChart } from "./components/GanttChart";
import { useFactorySocket } from "./useFactorySocket";

function currentUtcDateTimeLocal(): string {
  const now = new Date();
  now.setSeconds(0, 0);
  return now.toISOString().slice(0, 16);
}

export function toUtcIso(localValue: string): string | null {
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(localValue.trim())) {
    return null;
  }
  const iso = `${localValue.trim()}:00Z`;
  return Number.isNaN(Date.parse(iso)) ? null : iso;
}

export default function App() {
  const [machines, setMachines] = useState<Machine[]>([]);
  const [orders, setOrders] = useState<ProductionOrder[]>([]);
  const [operations, setOperations] = useState<ProductionOperation[]>([]);
  const [schedules, setSchedules] = useState<ProductionSchedule[]>([]);
  const [anomalies, setAnomalies] = useState<AnomalyAlert[]>([]);
  const [proposals, setProposals] = useState<Proposal[]>([]);
  const [decisions, setDecisions] = useState<Decision[]>([]);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionMessage, setActionMessage] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const [startTime, setStartTime] = useState(() => currentUtcDateTimeLocal());
  const [incidentMachineId, setIncidentMachineId] = useState("");
  const [replanTime, setReplanTime] = useState(() => currentUtcDateTimeLocal());
  const [lastSimulatedMachine, setLastSimulatedMachine] = useState<string | null>(
    null,
  );

  const loadAll = useCallback(async () => {
    try {
      const [m, o, op, sc, an, pr, dc] = await Promise.all([
        getMachines(),
        getOrders(),
        getOperations(),
        getSchedules(),
        getAnomalies(),
        getProposals(),
        getDecisions(),
      ]);
      setMachines(m);
      setOrders(o);
      setOperations(op);
      setSchedules(sc);
      setAnomalies(an);
      setProposals(pr);
      setDecisions(dc);
      setError(null);
      if (m.length > 0) {
        setIncidentMachineId((prev) => prev || m[0].machine_id);
      }
    } catch (reason: unknown) {
      setError(
        reason instanceof Error
          ? reason.message
          : "Impossible de joindre l'API backend.",
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleWsEvent = useCallback(
    (event: WsEvent) => {
      setActionMessage(`Événement temps réel : ${event.event}`);
      void loadAll();
    },
    [loadAll],
  );

  const socketStatus = useFactorySocket(handleWsEvent);

  const currentSchedule =
    schedules.length > 0 ? schedules[schedules.length - 1] : null;
  const previousSchedule =
    schedules.length > 1 ? schedules[schedules.length - 2] : null;

  const stats = useMemo(() => {
    const available = machines.filter((m) => m.status === "available").length;
    const unavailable = machines.filter(
      (m) => m.status === "unavailable",
    ).length;
    return { available, unavailable };
  }, [machines]);

  const currentScheduleStartMs = useMemo(() => {
    if (!currentSchedule || currentSchedule.assignments.length === 0) {
      return null;
    }
    return Math.min(
      ...currentSchedule.assignments.map((a) => Date.parse(a.start_time)),
    );
  }, [currentSchedule]);

  const replanPrecedesStart = useMemo(() => {
    const iso = toUtcIso(replanTime);
    if (!iso || currentScheduleStartMs === null) return false;
    return Date.parse(iso) < currentScheduleStartMs;
  }, [replanTime, currentScheduleStartMs]);

  const handleOptimize = async () => {
    const iso = toUtcIso(startTime);
    if (!iso) {
      setActionError("Veuillez saisir une date/heure de début valide (UTC).");
      return;
    }
    setSubmitting(true);
    setActionError(null);
    setActionMessage(null);
    try {
      const result = await optimizeSchedule(iso);
      setSchedules((prev) => [...prev, result]);
      setLastSimulatedMachine(null);
      setActionMessage(`Planning généré : ${result.schedule_id}`);
    } catch (reason: unknown) {
      setActionError(
        reason instanceof Error ? reason.message : "Échec de l'optimisation.",
      );
    } finally {
      setSubmitting(false);
    }
  };

  const handleReplan = async () => {
    if (!incidentMachineId) return;
    const iso = toUtcIso(replanTime);
    if (!iso) {
      setActionError(
        "Veuillez saisir une date/heure d'incident valide (UTC).",
      );
      return;
    }
    setSubmitting(true);
    setActionError(null);
    setActionMessage(null);
    try {
      const result = await replanSchedule({
        incident_machine_id: incidentMachineId,
        completed_operation_ids: [],
        now: iso,
      });
      setSchedules((prev) => [...prev, result]);
      setLastSimulatedMachine(incidentMachineId);
      setActionMessage(
        `Simulation réussie (machine exclue temporairement : ${incidentMachineId}) : ${result.schedule_id}`,
      );
    } catch (reason: unknown) {
      setActionError(
        reason instanceof Error ? reason.message : "Échec de replanification.",
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <main className="container">
      <header className="header">
        <div>
          <h1>Smart Factory — Pilotage & Planning</h1>
          <p className="subtitle">
            Backend : {error ? "Indisponible" : "Connecté"} · WebSocket :{" "}
            <span className={`ws-badge ${socketStatus}`}>{socketStatus}</span>
          </p>
        </div>
        <button
          type="button"
          className="btn secondary"
          onClick={() => void loadAll()}
        >
          Actualiser
        </button>
      </header>

      {loading && <p role="status">Chargement des données...</p>}
      {error && (
        <div role="alert" className="banner error">
          {error}
        </div>
      )}
      {actionError && (
        <div role="alert" className="banner error">
          {actionError}
        </div>
      )}
      {actionMessage && (
        <div role="status" className="banner info">
          {actionMessage}
        </div>
      )}

      <section className="kpi-grid" aria-label="Indicateurs">
        <article className="kpi-card">
          <span className="kpi-label">Machines</span>
          <strong>{machines.length}</strong>
          <small>
            {stats.available} dispo · {stats.unavailable} indispo
          </small>
        </article>
        <article className="kpi-card">
          <span className="kpi-label">Ordres</span>
          <strong>{orders.length}</strong>
        </article>
        <article className="kpi-card">
          <span className="kpi-label">Opérations</span>
          <strong>{operations.length}</strong>
        </article>
        <article className="kpi-card">
          <span className="kpi-label">Retard total</span>
          <strong>
            {currentSchedule
              ? `${currentSchedule.total_delay_minutes.toFixed(0)} min`
              : "—"}
          </strong>
        </article>
        <article className="kpi-card">
          <span className="kpi-label">Anomalies</span>
          <strong>{anomalies.length}</strong>
        </article>
        <article className="kpi-card">
          <span className="kpi-label">Versions planning</span>
          <strong>{schedules.length}</strong>
        </article>
      </section>

      <section className="panel" aria-label="Actions de planification">
        <h2>Actions de planification</h2>
        <p className="muted simulation-note">
          Cette simulation exclut temporairement la machine du calcul de
          replanification, sans modifier son état réel ni créer une anomalie
          industrielle.
        </p>
        {replanPrecedesStart && (
          <div role="alert" className="banner warning">
            Attention : l'instant de replanification saisi précède le début du
            planning courant.
          </div>
        )}
        {lastSimulatedMachine && (
          <p className="muted">
            Dernière machine exclue pour simulation :{" "}
            <strong>{lastSimulatedMachine}</strong> (son état réel reste inchangé
            ci-dessous).
          </p>
        )}
        <div className="controls">
          <label>
            Début (UTC)
            <input
              type="datetime-local"
              value={startTime}
              onChange={(e) => setStartTime(e.target.value)}
            />
          </label>
          <button
            type="button"
            className="btn primary"
            disabled={submitting || orders.length === 0}
            onClick={() => void handleOptimize()}
          >
            Générer un planning CP-SAT
          </button>

          <label>
            Machine incident (simulation)
            <select
              value={incidentMachineId}
              onChange={(e) => setIncidentMachineId(e.target.value)}
            >
              {machines.map((m) => (
                <option key={m.machine_id} value={m.machine_id}>
                  {m.machine_id} — {m.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            Instant (UTC)
            <input
              type="datetime-local"
              value={replanTime}
              onChange={(e) => setReplanTime(e.target.value)}
            />
          </label>
          <button
            type="button"
            className="btn warning"
            disabled={submitting || !currentSchedule || !incidentMachineId}
            onClick={() => void handleReplan()}
          >
            Simuler incident & replanifier
          </button>
        </div>
      </section>

      <section className="panel">
        <h2>Planning de production (Gantt dynamique)</h2>
        <GanttChart
          schedule={currentSchedule}
          previousSchedule={previousSchedule}
        />
      </section>

      <section className="panel" aria-label="Machines">
        <h2>Machines ({machines.length})</h2>
        {!loading && machines.length === 0 ? (
          <p className="empty-state">Aucune machine enregistrée.</p>
        ) : (
          <div className="machine-grid">
            {machines.map((machine) => (
              <article className="machine-card" key={machine.machine_id}>
                <div className="machine-head">
                  <h3>{machine.name}</h3>
                  <span className={`status ${machine.status}`}>
                    {machine.status}
                  </span>
                </div>
                <p>
                  {machine.machine_id} · {machine.station}
                </p>
                <p className="muted">
                  Capacité : {machine.capacity} · Charge : {machine.workload}%
                </p>
                <p className="muted">
                  Opérations :{" "}
                  {machine.compatible_operations.join(", ") || "aucune"}
                </p>
              </article>
            ))}
          </div>
        )}
      </section>

      <div className="two-col">
        <section className="panel">
          <h2>Ordres ({orders.length})</h2>
          {orders.length === 0 ? (
            <p className="empty-state">Aucun ordre.</p>
          ) : (
            <table>
              <thead>
                <tr>
                  <th>ID</th>
                  <th>Produit</th>
                  <th>Qté</th>
                  <th>Priorité</th>
                  <th>Échéance</th>
                </tr>
              </thead>
              <tbody>
                {orders.map((o) => (
                  <tr key={o.order_id}>
                    <td>{o.order_id}</td>
                    <td>{o.product_type}</td>
                    <td>{o.quantity}</td>
                    <td>{o.priority}</td>
                    <td>{o.deadline.slice(0, 16).replace("T", " ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>

        <section className="panel">
          <h2>Opérations ({operations.length})</h2>
          {operations.length === 0 ? (
            <p className="empty-state">Aucune opération.</p>
          ) : (
            <table>
              <thead>
                <tr>
                  <th>ID</th>
                  <th>Ordre</th>
                  <th>Type</th>
                  <th>Durée</th>
                  <th>Machines</th>
                </tr>
              </thead>
              <tbody>
                {operations.map((op) => (
                  <tr key={op.operation_id}>
                    <td>{op.operation_id}</td>
                    <td>{op.order_id}</td>
                    <td>{op.operation_type}</td>
                    <td>{op.duration_minutes} min</td>
                    <td>{op.compatible_machine_ids.join(", ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      </div>

      <div className="two-col">
        <section className="panel">
          <h2>Anomalies ({anomalies.length})</h2>
          {anomalies.length === 0 ? (
            <p className="empty-state">Aucune anomalie enregistrée.</p>
          ) : (
            <ul className="item-list">
              {anomalies.map((a) => (
                <li key={a.alert_id}>
                  <strong>{a.machine_id}</strong>{" "}
                  <span className={`status ${a.severity}`}>{a.severity}</span> —{" "}
                  {a.description}
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="panel">
          <h2>Propositions ({proposals.length}) & Décisions ({decisions.length})</h2>
          {proposals.length === 0 && decisions.length === 0 ? (
            <p className="empty-state">Aucune proposition ni décision.</p>
          ) : (
            <ul className="item-list">
              {decisions.map((d) => (
                <li key={d.decision_id}>
                  <strong>Décision {d.decision_id}</strong> ({d.status}) —{" "}
                  {d.explanation}
                </li>
              ))}
              {proposals.map((p) => (
                <li key={p.proposal_id}>
                  <strong>Proposition {p.agent}</strong> ({p.status}) —{" "}
                  {p.explanation}
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </main>
  );
}
