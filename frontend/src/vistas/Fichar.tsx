// Pantalla principal del empleado: fichar en segundos y ver sus registros.
import { FormEvent, useCallback, useEffect, useState } from "react";
import { api, EstadoJornada, Fichaje, Solicitud, TipoFichaje } from "../api";
import { Aviso, Cargando, EtiquetaTipo, fecha, fechaHora, hora, huellaCorta, NOMBRE_TIPO, Vacio } from "../comunes";

const ETIQUETA_BOTON: Record<TipoFichaje, string> = {
  entrada: "Fichar entrada",
  pausa: "Iniciar pausa",
  reanudacion: "Volver de la pausa",
  salida: "Fichar salida",
};

function useReloj() {
  const [ahora, setAhora] = useState(new Date());
  useEffect(() => {
    const t = setInterval(() => setAhora(new Date()), 1000);
    return () => clearInterval(t);
  }, []);
  return ahora;
}

export function Fichar() {
  const ahora = useReloj();
  const [estado, setEstado] = useState<EstadoJornada | null>(null);
  const [registros, setRegistros] = useState<Fichaje[] | null>(null);
  const [solicitudes, setSolicitudes] = useState<Solicitud[]>([]);
  const [enviando, setEnviando] = useState<TipoFichaje | null>(null);
  const [mensaje, setMensaje] = useState<{ tipo: "ok" | "error"; texto: string } | null>(null);
  const [corrigiendo, setCorrigiendo] = useState<Fichaje | null>(null);

  const cargar = useCallback(async () => {
    try {
      const [e, r, s] = await Promise.all([
        api.get<EstadoJornada>("/api/v1/fichajes/estado"),
        api.get<Fichaje[]>("/api/v1/fichajes/mios?dias=7"),
        api.get<Solicitud[]>("/api/v1/correcciones?estado=pendiente"),
      ]);
      setEstado(e);
      setRegistros(r);
      setSolicitudes(s);
    } catch (err) {
      setMensaje({ tipo: "error", texto: (err as Error).message });
    }
  }, []);

  useEffect(() => {
    cargar();
  }, [cargar]);

  async function fichar(tipo: TipoFichaje) {
    setEnviando(tipo);
    setMensaje(null);
    try {
      const nuevo = await api.post<Fichaje>("/api/v1/fichajes", { tipo });
      setMensaje({ tipo: "ok", texto: `${NOMBRE_TIPO[tipo]} registrada a las ${hora(nuevo.momento)} (hora del servidor).` });
      await cargar();
    } catch (err) {
      setMensaje({ tipo: "error", texto: (err as Error).message });
    } finally {
      setEnviando(null);
    }
  }

  const ultimo = estado?.ultimo?.tipo;
  const situacion =
    ultimo === "entrada" || ultimo === "reanudacion" ? { clase: "punto--activo", texto: "Trabajando" }
      : ultimo === "pausa" ? { clase: "punto--pausa", texto: "En pausa" }
      : { clase: "", texto: "Fuera de jornada" };
  const pendientes = new Set(solicitudes.map((s) => s.registro_id));

  return (
    <>
      <header className="cabecera">
        <span className="mayus">Registro de jornada</span>
        <h1>Fichar</h1>
      </header>

      <div className="rejilla">
        <section className="tarjeta" aria-labelledby="titulo-fichar">
          <div className="tarjeta__cabecera">
            <span className="tarjeta__titulo" id="titulo-fichar">Ahora</span>
            <span className="estado"><span className={`punto ${situacion.clase}`} />{situacion.texto}</span>
          </div>
          <div className="tarjeta__cuerpo">
            <div className="reloj">
              <span className="reloj__hora" aria-live="off">
                {ahora.toLocaleTimeString("es-ES", { hour: "2-digit", minute: "2-digit", second: "2-digit" })}
              </span>
              <span className="reloj__fecha">
                {ahora.toLocaleDateString("es-ES", { weekday: "long", day: "numeric", month: "long" })}
              </span>
            </div>
            {mensaje && <Aviso tipo={mensaje.tipo}>{mensaje.texto}</Aviso>}
            {!estado ? (
              <div className="esqueleto" style={{ height: 56 }} />
            ) : (
              <div className="acciones">
                {estado.acciones_permitidas.map((tipo, i) => (
                  <button
                    key={tipo}
                    className={`boton boton--grande ${i === 0 ? "boton--primario" : "boton--secundario"}`}
                    onClick={() => fichar(tipo)}
                    disabled={enviando !== null}
                    aria-busy={enviando === tipo}
                  >
                    {enviando === tipo ? "Registrando…" : ETIQUETA_BOTON[tipo]}
                  </button>
                ))}
              </div>
            )}
            <p className="sutil" style={{ fontSize: "var(--text-xs)" }}>
              La hora la pone el servidor y cada fichaje queda encadenado con el anterior: no se puede borrar ni cambiar.
            </p>
          </div>
        </section>

        {corrigiendo && (
          <FormularioCorreccion
            registro={corrigiendo}
            alTerminar={(ok) => {
              setCorrigiendo(null);
              if (ok) {
                setMensaje({ tipo: "ok", texto: "Solicitud de corrección enviada a tu encargado." });
                cargar();
              }
            }}
          />
        )}
      </div>

      <section className="tarjeta" aria-labelledby="titulo-registros">
        <div className="tarjeta__cabecera">
          <span className="tarjeta__titulo" id="titulo-registros">Mis fichajes · últimos 7 días</span>
          <span className="sutil" style={{ fontSize: "var(--text-xs)" }}>{registros?.length ?? 0} registros</span>
        </div>
        {!registros ? (
          <Cargando />
        ) : registros.length === 0 ? (
          <Vacio titulo="Todavía no has fichado" texto="Pulsa «Fichar entrada» cuando empieces tu turno." />
        ) : (
          <div className="tabla-envoltura">
            <table className="tabla">
              <thead>
                <tr><th>Día</th><th>Hora</th><th>Tipo</th><th className="oculto-movil">Huella</th><th /></tr>
              </thead>
              <tbody>
                {registros.map((r) => (
                  <tr key={r.id}>
                    <td>{fecha(r.momento)}</td>
                    <td className="num">{hora(r.momento)}</td>
                    <td>
                      <EtiquetaTipo tipo={r.tipo} />
                      {r.tipo === "correccion" && r.momento_corregido && (
                        <span className="sutil" style={{ fontSize: "var(--text-xs)", marginInlineStart: 8 }}>
                          nº {r.corrige_a} → {fechaHora(r.momento_corregido)}
                        </span>
                      )}
                    </td>
                    <td className="mono oculto-movil" title={r.hash}>{huellaCorta(r.hash)}</td>
                    <td style={{ textAlign: "end" }}>
                      {r.tipo !== "correccion" && (pendientes.has(r.id)
                        ? <span className="etiqueta etiqueta--aviso">Corrección pendiente</span>
                        : <button className="boton boton--fantasma boton--peq" onClick={() => setCorrigiendo(r)}>Pedir corrección</button>)}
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

// datetime-local trabaja en hora local sin zona; toISOString() daría la hora UTC.
function aLocal(d: Date): string {
  const copia = new Date(d);
  copia.setMinutes(copia.getMinutes() - copia.getTimezoneOffset());
  return copia.toISOString().slice(0, 16);
}

function FormularioCorreccion({ registro, alTerminar }: { registro: Fichaje; alTerminar: (ok: boolean) => void }) {
  const [momento, setMomento] = useState(aLocal(new Date(registro.momento)));
  const [motivo, setMotivo] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);

  async function enviar(e: FormEvent) {
    e.preventDefault();
    setEnviando(true);
    setError(null);
    try {
      await api.post("/api/v1/correcciones", {
        registro_id: registro.id,
        momento_propuesto: new Date(momento).toISOString(),
        motivo,
      });
      alTerminar(true);
    } catch (err) {
      setError((err as Error).message);
      setEnviando(false);
    }
  }

  return (
    <section className="tarjeta" aria-labelledby="titulo-correccion">
      <div className="tarjeta__cabecera">
        <span className="tarjeta__titulo" id="titulo-correccion">Pedir corrección</span>
        <EtiquetaTipo tipo={registro.tipo} />
      </div>
      <form className="tarjeta__cuerpo" onSubmit={enviar}>
        <p className="apagado" style={{ fontSize: "var(--text-sm)" }}>
          Fichaje nº {registro.id} del {fechaHora(registro.momento)}. El original no se borra: tu encargado verá ambos.
        </p>
        <label className="campo">
          <span className="campo__etiqueta">Hora correcta</span>
          <input className="entrada" type="datetime-local" value={momento} max={aLocal(new Date())}
                 onChange={(e) => setMomento(e.target.value)} required />
        </label>
        <label className="campo">
          <span className="campo__etiqueta">Motivo</span>
          <textarea className="entrada" value={motivo} onChange={(e) => setMotivo(e.target.value)}
                    minLength={5} maxLength={500} required placeholder="Ej.: olvidé fichar al llegar, entré a las 8:00" />
          <span className="campo__ayuda">{motivo.length}/500</span>
        </label>
        {error && <Aviso tipo="error">{error}</Aviso>}
        <div className="fila" style={{ justifyContent: "flex-end" }}>
          <button type="button" className="boton boton--fantasma" onClick={() => alTerminar(false)}>Cancelar</button>
          <button className="boton boton--primario" disabled={enviando} aria-busy={enviando}>
            {enviando ? "Enviando…" : "Enviar solicitud"}
          </button>
        </div>
      </form>
    </section>
  );
}
