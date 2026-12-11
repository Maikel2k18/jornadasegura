// Vista de encargados, administración y auditoría: fichajes de la empresa.
import { useEffect, useMemo, useState } from "react";
import { api, Empleado, Fichaje } from "../api";
import { Aviso, Cargando, EtiquetaTipo, fecha, fechaHora, hora, huellaCorta, Vacio } from "../comunes";

export function Equipo() {
  const [empleados, setEmpleados] = useState<Empleado[] | null>(null);
  const [fichajes, setFichajes] = useState<Fichaje[] | null>(null);
  const [filtro, setFiltro] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.get<Empleado[]>("/api/v1/empleados").then(setEmpleados).catch((e) => setError(e.message));
  }, []);

  useEffect(() => {
    setFichajes(null);
    const q = filtro ? `?empleado_id=${encodeURIComponent(filtro)}` : "";
    api.get<Fichaje[]>(`/api/v1/fichajes${q}`).then(setFichajes).catch((e) => setError(e.message));
  }, [filtro]);

  const nombres = useMemo(
    () => new Map((empleados ?? []).map((e) => [e.id, `${e.nombre} ${e.apellidos}`])),
    [empleados],
  );

  return (
    <>
      <header className="cabecera">
        <span className="mayus">Supervisión</span>
        <h1>Equipo</h1>
        <p>Fichajes de los últimos 7 días de tu empresa. Las correcciones aparecen como registros nuevos enlazados al original.</p>
      </header>
      {error && <Aviso tipo="error">{error}</Aviso>}

      <section className="tarjeta">
        <div className="tarjeta__cabecera">
          <span className="tarjeta__titulo">Registros</span>
          <label className="fila" style={{ gap: "var(--space-2)" }}>
            <span className="sutil oculto-movil" style={{ fontSize: "var(--text-xs)" }}>Empleado</span>
            <select className="entrada" value={filtro} onChange={(e) => setFiltro(e.target.value)} style={{ width: "auto" }}>
              <option value="">Todos</option>
              {(empleados ?? []).map((e) => (
                <option key={e.id} value={e.id}>{e.nombre} {e.apellidos}</option>
              ))}
            </select>
          </label>
        </div>
        {!fichajes ? (
          <Cargando filas={4} />
        ) : fichajes.length === 0 ? (
          <Vacio titulo="Sin fichajes" texto="No hay registros en los últimos 7 días para este filtro." />
        ) : (
          <div className="tabla-envoltura">
            <table className="tabla">
              <thead>
                <tr><th>Nº</th><th>Empleado</th><th>Día</th><th>Hora</th><th>Tipo</th><th className="oculto-movil">Huella</th></tr>
              </thead>
              <tbody>
                {fichajes.map((f) => (
                  <tr key={f.id}>
                    <td className="num sutil">{f.id}</td>
                    <td>{nombres.get(f.empleado_id) ?? "—"}</td>
                    <td>{fecha(f.momento)}</td>
                    <td className="num">{hora(f.momento)}</td>
                    <td>
                      <EtiquetaTipo tipo={f.tipo} />
                      {f.tipo === "correccion" && f.momento_corregido && (
                        <span className="sutil" style={{ fontSize: "var(--text-xs)", marginInlineStart: 8 }}>
                          corrige nº {f.corrige_a} → {fechaHora(f.momento_corregido)}
                        </span>
                      )}
                    </td>
                    <td className="mono oculto-movil" title={f.hash}>{huellaCorta(f.hash)}</td>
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
