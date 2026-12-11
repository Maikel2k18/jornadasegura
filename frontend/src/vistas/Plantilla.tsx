// Administración: alta de empleados por invitación y baja con corte inmediato.
import { FormEvent, useCallback, useEffect, useState } from "react";
import { api, Centro, Empleado } from "../api";
import { Aviso, Cargando, fecha } from "../comunes";

interface Alta {
  empleado: Empleado;
  clave_temporal: string;
  aviso: string;
}

const NOMBRE_ROL: Record<string, string> = {
  empleado: "Empleado", encargado: "Encargado", administrador: "Administrador", auditor: "Auditor",
};

export function Plantilla({ miId }: { miId: string }) {
  const [empleados, setEmpleados] = useState<Empleado[] | null>(null);
  const [centros, setCentros] = useState<Centro[]>([]);
  const [alta, setAlta] = useState<Alta | null>(null);
  const [mensaje, setMensaje] = useState<{ tipo: "ok" | "error"; texto: string } | null>(null);
  const [enviando, setEnviando] = useState(false);
  const [confirmando, setConfirmando] = useState<string | null>(null);
  const [form, setForm] = useState({ nombre: "", apellidos: "", email: "", dni: "", rol: "empleado", centro_id: "" });

  const cargar = useCallback(() => {
    api.get<Empleado[]>("/api/v1/empleados").then(setEmpleados).catch((e) => setMensaje({ tipo: "error", texto: e.message }));
  }, []);

  useEffect(() => {
    cargar();
    api.get<Centro[]>("/api/v1/centros").then(setCentros).catch(() => undefined);
  }, [cargar]);

  const cambiar = (campo: keyof typeof form) => (e: { target: { value: string } }) =>
    setForm({ ...form, [campo]: e.target.value });

  async function darDeAlta(e: FormEvent) {
    e.preventDefault();
    setEnviando(true);
    setMensaje(null);
    try {
      const r = await api.post<Alta>("/api/v1/empleados", {
        nombre: form.nombre.trim(), apellidos: form.apellidos.trim(), email: form.email.trim(), rol: form.rol,
        dni: form.dni.trim().toUpperCase() || null, centro_id: form.centro_id || null,
      });
      setAlta(r);
      setForm({ nombre: "", apellidos: "", email: "", dni: "", rol: "empleado", centro_id: "" });
      cargar();
    } catch (err) {
      setMensaje({ tipo: "error", texto: (err as Error).message });
    } finally {
      setEnviando(false);
    }
  }

  async function darDeBaja(id: string) {
    setMensaje(null);
    try {
      const e = await api.post<Empleado>(`/api/v1/empleados/${id}/baja`);
      setMensaje({ tipo: "ok", texto: `${e.nombre} ${e.apellidos} dado de baja. Su acceso se ha cortado en todos los servicios.` });
      cargar();
    } catch (err) {
      setMensaje({ tipo: "error", texto: (err as Error).message });
    } finally {
      setConfirmando(null);
    }
  }

  return (
    <>
      <header className="cabecera">
        <span className="mayus">Administración</span>
        <h1>Plantilla</h1>
      </header>
      {mensaje && <Aviso tipo={mensaje.tipo}>{mensaje.texto}</Aviso>}

      {alta && (
        <Aviso tipo="info">
          <strong>Alta de {alta.empleado.nombre} {alta.empleado.apellidos} completada.</strong>
          <span>Contraseña temporal (solo se muestra esta vez):</span>
          <span className="secreto">{alta.clave_temporal}</span>
          <span>{alta.aviso}</span>
          <button className="boton boton--secundario boton--peq" style={{ justifySelf: "start" }} onClick={() => setAlta(null)}>Hecho, ocultar</button>
        </Aviso>
      )}

      <section className="tarjeta">
        <div className="tarjeta__cabecera"><span className="tarjeta__titulo">Dar de alta</span></div>
        <form className="tarjeta__cuerpo formulario" onSubmit={darDeAlta}>
          <label className="campo"><span className="campo__etiqueta">Nombre</span>
            <input className="entrada" value={form.nombre} onChange={cambiar("nombre")} required maxLength={80} autoComplete="off" /></label>
          <label className="campo"><span className="campo__etiqueta">Apellidos</span>
            <input className="entrada" value={form.apellidos} onChange={cambiar("apellidos")} required maxLength={120} autoComplete="off" /></label>
          <label className="campo"><span className="campo__etiqueta">Correo</span>
            <input className="entrada" type="email" value={form.email} onChange={cambiar("email")} required autoComplete="off" /></label>
          <label className="campo"><span className="campo__etiqueta">DNI / NIE</span>
            <input className="entrada" value={form.dni} onChange={cambiar("dni")} pattern="[0-9XYZxyz][0-9]{7}[A-Za-z]" autoComplete="off" />
            <span className="campo__ayuda">Opcional. Se guarda cifrado.</span></label>
          <label className="campo"><span className="campo__etiqueta">Rol</span>
            <select className="entrada" value={form.rol} onChange={cambiar("rol")}>
              {Object.entries(NOMBRE_ROL).map(([v, n]) => <option key={v} value={v}>{n}</option>)}
            </select></label>
          <label className="campo"><span className="campo__etiqueta">Centro</span>
            <select className="entrada" value={form.centro_id} onChange={cambiar("centro_id")}>
              <option value="">Sin centro fijo</option>
              {centros.map((c) => <option key={c.id} value={c.id}>{c.nombre}</option>)}
            </select></label>
          <div className="formulario__acciones">
            <button className="boton boton--primario" disabled={enviando} aria-busy={enviando}>
              {enviando ? "Creando…" : "Dar de alta"}
            </button>
          </div>
        </form>
      </section>

      <section className="tarjeta">
        <div className="tarjeta__cabecera">
          <span className="tarjeta__titulo">Personas</span>
          <span className="sutil" style={{ fontSize: "var(--text-xs)" }}>{empleados?.filter((e) => e.activo).length ?? 0} activas</span>
        </div>
        {!empleados ? <Cargando filas={4} /> : (
          <div className="tabla-envoltura">
            <table className="tabla">
              <thead><tr><th>Nombre</th><th className="oculto-movil">Correo</th><th>Rol</th><th className="oculto-movil">Centro</th><th>Estado</th><th /></tr></thead>
              <tbody>
                {empleados.map((e) => (
                  <tr key={e.id}>
                    <td>{e.nombre} {e.apellidos}</td>
                    <td className="oculto-movil apagado">{e.email}</td>
                    <td>{NOMBRE_ROL[e.rol] ?? e.rol}</td>
                    <td className="oculto-movil">{e.centro ?? <span className="sutil">—</span>}</td>
                    <td>{e.activo
                      ? <span className="etiqueta etiqueta--ok">Activo</span>
                      : <span className="etiqueta etiqueta--neutra">Baja {e.baja_en ? fecha(e.baja_en) : ""}</span>}</td>
                    <td style={{ textAlign: "end" }}>
                      {e.activo && e.id !== miId && (confirmando === e.id ? (
                        <div className="fila" style={{ flexWrap: "nowrap", justifyContent: "flex-end" }}>
                          <button className="boton boton--fantasma boton--peq" onClick={() => setConfirmando(null)}>Cancelar</button>
                          <button className="boton boton--peligro boton--peq" onClick={() => darDeBaja(e.id)}>Confirmar baja</button>
                        </div>
                      ) : (
                        <button className="boton boton--secundario boton--peq" onClick={() => setConfirmando(e.id)}>Dar de baja</button>
                      ))}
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
