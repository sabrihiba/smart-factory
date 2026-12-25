import type { ProductionSchedule, ScheduleAssignment } from "../api";

interface GanttChartProps {
  schedule: ProductionSchedule | null;
  previousSchedule?: ProductionSchedule | null;
}

export type AssignmentChangeKind = "unchanged" | "time-shifted" | "reassigned";

function formatTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toISOString().slice(11, 16);
}

function durationMinutes(assignment: ScheduleAssignment): number {
  return Math.max(
    1,
    Math.round(
      (Date.parse(assignment.end_time) - Date.parse(assignment.start_time)) /
        60000,
    ),
  );
}

export function classifyAssignmentChange(
  assignment: ScheduleAssignment,
  previous?: ScheduleAssignment,
): AssignmentChangeKind {
  if (!previous) return "unchanged";
  if (previous.machine_id !== assignment.machine_id) return "reassigned";

  const startChanged =
    Date.parse(previous.start_time) !== Date.parse(assignment.start_time);
  const endChanged =
    Date.parse(previous.end_time) !== Date.parse(assignment.end_time);

  return startChanged || endChanged ? "time-shifted" : "unchanged";
}

export function GanttChart({ schedule, previousSchedule }: GanttChartProps) {
  if (!schedule || schedule.assignments.length === 0) {
    return (
      <div className="empty-state">
        Aucun planning généré. Lancez une optimisation pour afficher le Gantt.
      </div>
    );
  }

  const starts = schedule.assignments.map((a) => Date.parse(a.start_time));
  const ends = schedule.assignments.map((a) => Date.parse(a.end_time));
  const minTime = Math.min(...starts);
  const maxTime = Math.max(...ends);
  const span = Math.max(60000, maxTime - minTime);

  const previousByOp = new Map(
    (previousSchedule?.assignments ?? []).map((a) => [a.operation_id, a]),
  );

  const byMachine = new Map<string, ScheduleAssignment[]>();
  for (const assignment of schedule.assignments) {
    const list = byMachine.get(assignment.machine_id) ?? [];
    list.push(assignment);
    byMachine.set(assignment.machine_id, list);
  }

  const machineIds = Array.from(byMachine.keys()).sort();

  return (
    <div className="gantt-wrapper" aria-label="Planning Gantt">
      <div className="gantt-meta">
        <span>
          ID : <strong>{schedule.schedule_id}</strong>
        </span>
        <span>
          Retard total :{" "}
          <strong>{schedule.total_delay_minutes.toFixed(0)} min</strong>
        </span>
        <span>
          Fenêtre : {formatTime(new Date(minTime).toISOString())} →{" "}
          {formatTime(new Date(maxTime).toISOString())} UTC
        </span>
      </div>

      <div className="gantt-legend" aria-label="Légende du Gantt">
        <span className="legend-item">
          <span className="legend-swatch unchanged" /> Inchangée
        </span>
        <span className="legend-item">
          <span className="legend-swatch time-shifted" /> Horaire modifié
        </span>
        <span className="legend-item">
          <span className="legend-swatch reassigned" /> Machine réaffectée
        </span>
      </div>

      <div className="gantt-grid">
        {machineIds.map((machineId) => {
          const items = byMachine.get(machineId) ?? [];
          return (
            <div className="gantt-row" key={machineId}>
              <div className="gantt-machine">{machineId}</div>
              <div className="gantt-track">
                {items.map((assignment) => {
                  const startMs = Date.parse(assignment.start_time);
                  const endMs = Date.parse(assignment.end_time);
                  const leftPct = ((startMs - minTime) / span) * 100;
                  const widthPct = ((endMs - startMs) / span) * 100;
                  const prev = previousByOp.get(assignment.operation_id);
                  const kind = classifyAssignmentChange(assignment, prev);
                  const dur = durationMinutes(assignment);
                  const label =
                    kind === "reassigned"
                      ? `réaffectée depuis ${prev?.machine_id ?? "?"}`
                      : kind === "time-shifted"
                        ? "horaire modifié"
                        : "inchangée";
                  const tooltip = `${assignment.operation_id} (${assignment.order_id}) — Machine ${assignment.machine_id} — ${formatTime(assignment.start_time)}→${formatTime(assignment.end_time)} UTC (${dur} min) — ${label}`;

                  return (
                    <div
                      key={assignment.operation_id}
                      className={`gantt-bar ${kind}`}
                      style={{
                        left: `${leftPct}%`,
                        width: `${Math.max(widthPct, 5)}%`,
                      }}
                      title={tooltip}
                      aria-label={tooltip}
                    >
                      <span>{assignment.operation_id}</span>
                      <small>{dur}m</small>
                    </div>
                  );
                })}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
