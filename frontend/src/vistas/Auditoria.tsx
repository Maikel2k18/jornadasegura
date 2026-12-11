// Auditoría: comprobar que ningún registro de jornada se ha alterado.
import { useState } from "react";
import { api, Verificacion } from "../api";
import { Aviso, fechaHora } from "../comunes";

const IconoOk = () => (
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M12 3l7 3v6c0 4.5-3 7.5-7 9-4-1.5-7-4.5-7-9V6l7-3z" /><path d="M9 12l2 2 4-4" />
  </svg>
);
const IconoError = () => (
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M12 3l7 3v6c0 4.5-3 7.5-7 9-4-1.5-7-4.5-7-9V6l7-3z" /><path d="M12 8v5" /><path d="M12 16h.01" />
  </svg>
);

export function Auditoria() {
  const [resultado, setResultado] = useState<Verificacion | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [cargando, setCargando] = useState(false);

  async function verificar() {
    setCargando(true);
    setError(null);
    try {
      setResultado(await api.get<Verificacion>("/api/v1/auditoria/verificacion"));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setCargando(false);
    }
  }

  return (
    <>
      <header className="cabecera">
        <span className="mayus">Auditoría</span>
        <h1>Integridad del registro</h1>
        <p>Recalcula la huella HMAC-SHA256 de cada fichaje y comprueba que la cadena está completa. Si alguien hubiera cambiado o borrado un registro en la base de datos, aparecería aquí.</p>
      </header>
      <section className="tarjeta">
        <div className="tarjeta__cuerpo">
          {error && <Aviso tipo="error">{error}</Aviso>}
          {resultado && (
            <div className="resultado-auditoria" role="status">
              <span className={`resultado-auditoria__icono ${resultado.integra ? "icono-ok" : "icono-error"}`}>
                {resultado.integra ? <IconoOk /> : <IconoError />}
              </span>
              <div>
                <h2>{resultado.integra ? "Cadena íntegra" : "Se ha detectado una alteración"}</h2>
                <p className="apagado">
                  {resultado.integra
                    ? `${resultado.total_registros} registros verificados, ninguno alterado.`
                    : `Primer registro afectado: nº ${resultado.primer_registro_alterado}. ${resultado.motivo}.`}
                </p>
                <p className="sutil" style={{ fontSize: "var(--text-xs)" }}>Verificado el {fechaHora(resultado.verificado_en)}</p>
              </div>
            </div>
          )}
          <div>
            <button className="boton boton--primario" onClick={verificar} disabled={cargando} aria-busy={cargando}>
              {cargando ? "Verificando…" : resultado ? "Volver a verificar" : "Verificar ahora"}
            </button>
          </div>
        </div>
      </section>
    </>
  );
}
