// Encargados: aprobar o rechazar las correcciones que piden los empleados.
import { useCallback, useEffect, useState } from "react";
import { api, Empleado, Solicitud } from "../api";
import { Aviso, Cargando, EtiquetaTipo, fechaHora, Vacio } from "../comunes";

export function Correcciones({ miId }: { miId: string }) {
  const [solicitudes, setSolicitudes] = useState<Solicitud[] | null>(null);
  const [nombres, setNombres] = useState<Map<string, string>>(new Map());
  const [mensaje, setMensaje] = useState<{ tipo: "ok" | "error"; texto: string } | null>(null);
  const [ocupada, setOcupada] = useState<number | null>(null);

  const cargar = useCallback(() => {
    api.get<Solicitud[]>("/api/v1/correcciones?estado=pendiente").then(setSolicitudes)
      .catch((e) => setMensaje({ tipo: "error", texto: e.message }));
  }, []);

  useEffect(() => {
    cargar();
    api.get<Empleado[]>("/api/v1/empleados")
      .then((es) => setNombres(new Map(es.map((e) => [e.id, `${e.nombre} ${e.apellidos}`]))))
      .catch(() => undefined);
  }, [cargar]);

  async function resolver(s: Solicitud, aprobar: boolean) {
    setOcupada(s.id);
    setMensaje(null);
    try {
      await api.post(`/api/v1/correcciones/${s.id}/resolver`, { aprobar });
      setMensaje({ tipo: "ok", texto: aprobar ? "Corrección aprobada: se ha añadido un registro nuevo enlazado al original." : "Corrección rechazada." });
      cargar();
    } catch (e) {
      setMensaje({ tipo: "error", texto: (e as Error).message });
    } finally {
      setOcupada(null);
    }
  }

  return (
    <>
      <header className="cabecera">
        <span className="mayus">Supervisión</span>
        <h1>Correcciones</h1>
        <p>Aprobar una corrección no cambia el fichaje original: añade un registro de corrección firmado en la cadena.</p>
      </header>
      {mensaje && <Aviso tipo={mensaje.tipo}>{mensaje.texto}</Aviso>}
      <section className="tarjeta">
        <div className="tarjeta__cabecera">
          <span className="tarjeta__titulo">Pendientes</span>
          <span className="etiqueta">{solicitudes?.length ?? 0}</span>
        </div>
        {!solicitudes ? (
          <Cargando />
        ) : solicitudes.length === 0 ? (
          <Vacio titulo="Todo al día" texto="No hay correcciones pendientes de revisar." />
        ) : (
          <div className="tabla-envoltura">
            <table className="tabla">
              <thead>
                <tr><th>Empleado</th><th>Fichaje original</th><th>Hora propuesta</th><th>Motivo</th><th /></tr>
              </thead>
              <tbody>
                {solicitudes.map((s) => (
                  <tr key={s.id}>
                    <td>{nombres.get(s.empleado_id) ?? "—"}</td>
                    <td>
                      {s.tipo_original && <EtiquetaTipo tipo={s.tipo_original} />}{" "}
                      <span className="num">{s.momento_original ? fechaHora(s.momento_original) : ""}</span>
                    </td>
                    <td className="num">{fechaHora(s.momento_propuesto)}</td>
                    <td style={{ maxWidth: "32ch" }}>{s.motivo}</td>
                    <td>
                      {s.empleado_id === miId ? (
                        <span className="sutil" style={{ fontSize: "var(--text-xs)" }}>La resuelve otro responsable</span>
                      ) : (
                        <div className="fila" style={{ flexWrap: "nowrap" }}>
                          <button className="boton boton--secundario boton--peq" disabled={ocupada !== null} onClick={() => resolver(s, false)}>Rechazar</button>
                          <button className="boton boton--primario boton--peq" disabled={ocupada !== null} aria-busy={ocupada === s.id} onClick={() => resolver(s, true)}>Aprobar</button>
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}
