// Piezas reutilizables: formateo, avisos y estados de carga/vacío.
import { ReactNode } from "react";

const zona = "Europe/Madrid";

export const hora = (iso: string) =>
  new Date(iso).toLocaleTimeString("es-ES", { hour: "2-digit", minute: "2-digit", second: "2-digit", timeZone: zona });
export const fecha = (iso: string) =>
  new Date(iso).toLocaleDateString("es-ES", { weekday: "short", day: "2-digit", month: "short", timeZone: zona });
export const fechaHora = (iso: string) => `${fecha(iso)} · ${hora(iso)}`;

export const NOMBRE_TIPO: Record<string, string> = {
  entrada: "Entrada",
  pausa: "Pausa",
  reanudacion: "Vuelta de pausa",
  salida: "Salida",
  correccion: "Corrección",
};

export function EtiquetaTipo({ tipo }: { tipo: string }) {
  const clase =
    tipo === "entrada" || tipo === "reanudacion" ? "etiqueta--ok"
      : tipo === "pausa" ? "etiqueta--aviso"
      : tipo === "correccion" ? "" : "etiqueta--neutra";
  return <span className={`etiqueta ${clase}`}>{NOMBRE_TIPO[tipo] ?? tipo}</span>;
}

export function Aviso({ tipo, children }: { tipo: "error" | "ok" | "info"; children: ReactNode }) {
  return (
    <div className={`aviso aviso--${tipo}`} role={tipo === "error" ? "alert" : "status"}>
      {children}
    </div>
  );
}

export function Cargando({ filas = 3 }: { filas?: number }) {
  return (
    <div className="tarjeta__cuerpo" aria-busy="true" aria-label="Cargando">
      {Array.from({ length: filas }, (_, i) => (
        <div key={i} className="esqueleto" style={{ width: `${90 - i * 18}%` }} />
      ))}
    </div>
  );
}

export function Vacio({ titulo, texto, accion }: { titulo: string; texto: string; accion?: ReactNode }) {
  return (
    <div className="vacio">
      <span className="vacio__titulo">{titulo}</span>
      <span>{texto}</span>
      {accion}
    </div>
  );
}

export const huellaCorta = (h: string) => `${h.slice(0, 8)}…${h.slice(-4)}`;
