import { useEffect, useMemo, useRef, useState } from "react";
import { getMachines, type Machine } from "./api";

const mockMachines: Machine[] = [
  {
    machine_id: "M-LOCAL",
    name: "Machine fictive",
    status: "available",
    station: "Démo locale",
  },
];

function createWebSocket(onEvent: (event: unknown) => void) {
  const url = import.meta.env.VITE_WS_URL ?? "ws://localhost:8000/ws/events";
  const socket = new WebSocket(url);

  socket.onmessage = (event) => onEvent(JSON.parse(event.data));
  socket.onclose = () => {
    window.setTimeout(() => createWebSocket(onEvent), 3000);
  };

  return socket;
}

export default function App() {
  const [machines, setMachines] = useState<Machine[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const socketRef = useRef<WebSocket | null>(null);

  useEffect(() => {
    let active = true;

    getMachines()
      .then((items) => {
        if (active) setMachines(items);
      })
      .catch((reason: unknown) => {
        if (active) {
          setError(
            reason instanceof Error
              ? reason.message
              : "Impossible de joindre l'API locale.",
          );
          setMachines(mockMachines);
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    socketRef.current = createWebSocket(() => undefined);

    return () => {
      active = false;
      socketRef.current?.close();
    };
  }, []);

  const sourceLabel = useMemo(
    () => (error ? "Données fictives locales" : "Backend local"),
    [error],
  );

  return (
    <main>
      <header>
        <h1>Smart Factory — Supervision locale</h1>
        <p>Source : {sourceLabel}</p>
      </header>

      {loading && <p role="status">Chargement...</p>}
      {error && <p role="alert">{error}</p>}

      {!loading && machines.length === 0 && <p>Aucune machine disponible.</p>}

      <section aria-label="Machines">
        {machines.map((machine) => (
          <article key={machine.machine_id}>
            <h2>{machine.name}</h2>
            <p>{machine.station}</p>
            <span className={`status ${machine.status}`}>
              {machine.status}
            </span>
          </article>
        ))}
      </section>

      <section aria-label="Planning Gantt fictif">
        <h2>Planning Gantt — aperçu local</h2>
        <div className="gantt">
          <span>08:00</span>
          <span className="bar">OP locale fictive</span>
          <span>09:00</span>
        </div>
      </section>
    </main>
  );
}
