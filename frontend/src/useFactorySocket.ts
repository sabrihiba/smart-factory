import { useEffect, useRef, useState } from "react";
import { WS_URL, type WsEvent } from "./api";

export type SocketStatus = "connecting" | "connected" | "disconnected";

export function useFactorySocket(
  onEvent: (event: WsEvent) => void,
  reconnectDelayMs = 3000,
): SocketStatus {
  const [status, setStatus] = useState<SocketStatus>("connecting");
  const handlerRef = useRef(onEvent);

  useEffect(() => {
    handlerRef.current = onEvent;
  }, [onEvent]);

  useEffect(() => {
    let unmounted = false;
    let timer: number | undefined;
    let socket: WebSocket | null = null;

    const connect = () => {
      if (unmounted) return;
      setStatus("connecting");

      try {
        socket = new WebSocket(WS_URL);
      } catch {
        setStatus("disconnected");
        timer = window.setTimeout(connect, reconnectDelayMs);
        return;
      }

      socket.onopen = () => {
        if (!unmounted) setStatus("connected");
      };

      socket.onmessage = (message) => {
        if (unmounted) return;
        try {
          const parsed = JSON.parse(String(message.data)) as WsEvent;
          if (parsed && typeof parsed.event === "string") {
            handlerRef.current(parsed);
          }
        } catch {
          // Ignore malformed payloads instead of crashing the dashboard.
        }
      };

      socket.onerror = () => {
        if (!unmounted) setStatus("disconnected");
      };

      socket.onclose = () => {
        if (unmounted) return;
        setStatus("disconnected");
        timer = window.setTimeout(connect, reconnectDelayMs);
      };
    };

    connect();

    return () => {
      unmounted = true;
      if (timer !== undefined) window.clearTimeout(timer);
      if (socket) {
        socket.onopen = null;
        socket.onmessage = null;
        socket.onerror = null;
        socket.onclose = null;
        socket.close();
      }
    };
  }, [reconnectDelayMs]);

  return status;
}
