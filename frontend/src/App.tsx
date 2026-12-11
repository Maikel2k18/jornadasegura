import { useEffect, useState } from "react";
import { aSesion, entrar, gestorUsuarios, iniciarSesion, Rol, salir, Sesion } from "./auth";
import { Aviso } from "./comunes";
import { Auditoria } from "./vistas/Auditoria";
import { Correcciones } from "./vistas/Correcciones";
import { Equipo } from "./vistas/Equipo";
import { Fichar } from "./vistas/Fichar";
import { Plantilla } from "./vistas/Plantilla";

type Vista = "fichar" | "equipo" | "correcciones" | "plantilla" | "auditoria";

// Qué pantallas ve cada rol. Es solo comodidad visual: los permisos reales
// los comprueba cada microservicio en el servidor.
const VISTAS: { id: Vista; nombre: string; roles: Rol[] }[] = [
  { id: "fichar", nombre: "Fichar", roles: ["empleado", "encargado"] },
  { id: "equipo", nombre: "Equipo", roles: ["encargado", "administrador", "auditor"] },
  { id: "correcciones", nombre: "Correcciones", roles: ["encargado", "administrador"] },
  { id: "plantilla", nombre: "Plantilla", roles: ["administrador"] },
  { id: "auditoria", nombre: "Auditoría", roles: ["administrador", "auditor"] },
];

const Logo = () => (
  <svg viewBox="0 0 512 512" aria-hidden="true">
    <rect width="512" height="512" rx="112" fill="#24345c" />
    <circle cx="256" cy="268" r="138" fill="none" stroke="#e8edf7" strokeWidth="34" />
    <path d="M256 190v84l56 40" fill="none" stroke="#7fd4b0" strokeWidth="34" strokeLinecap="round" strokeLinejoin="round" />
    <path d="M206 92h100" stroke="#e8edf7" strokeWidth="34" strokeLinecap="round" />
  </svg>
);

export function App() {
  const [sesion, setSesion] = useState<Sesion | null>(null);
  const [comprobando, setComprobando] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [vista, setVista] = useState<Vista>("fichar");

  useEffect(() => {
    iniciarSesion()
      .then((s) => s && setSesion(s))
      .catch((e) => setError(e.message))
      .finally(() => setComprobando(false));
    // Si el token se renueva, refrescamos la sesión; si caduca del todo, volvemos a la bienvenida.
    const renovado = (u: Parameters<Parameters<typeof gestorUsuarios.events.addUserLoaded>[0]>[0]) => setSesion(aSesion(u));
    const fuera = () => setSesion(null);
    gestorUsuarios.events.addUserLoaded(renovado);
    gestorUsuarios.events.addUserUnloaded(fuera);
    gestorUsuarios.events.addSilentRenewError(fuera);
    return () => {
      gestorUsuarios.events.removeUserLoaded(renovado);
      gestorUsuarios.events.removeUserUnloaded(fuera);
      gestorUsuarios.events.removeSilentRenewError(fuera);
    };
  }, []);

  const disponibles = sesion ? VISTAS.filter((v) => v.roles.some((r) => sesion.roles.includes(r))) : [];
  useEffect(() => {
    if (disponibles.length && !disponibles.some((v) => v.id === vista)) setVista(disponibles[0].id);
  }, [disponibles, vista]);

  if (comprobando) return null;

  if (!sesion) {
    return (
      <main className="bienvenida">
        <div className="tarjeta bienvenida__tarjeta">
          <Logo />
          <div className="cabecera">
            <h1>JornadaSegura</h1>
            <p>Registro de jornada a prueba de manipulaciones.</p>
          </div>
          {error && <Aviso tipo="error">{error}</Aviso>}
          <ul className="lista-seguridad">
            <li>Acceso con tu cuenta de empresa y doble factor para responsables</li>
            <li>La hora la pone el servidor, no tu móvil</li>
            <li>Cada fichaje queda encadenado y no se puede borrar</li>
          </ul>
          <button className="boton boton--primario boton--grande" onClick={() => entrar()}>Entrar</button>
        </div>
      </main>
    );
  }

  const actual = disponibles.find((v) => v.id === vista)?.id;

  return (
    <div className="app">
      <header className="barra">
        <div className="barra__dentro">
          <span className="marca"><Logo /><span className="oculto-movil">JornadaSegura</span></span>
          <nav className="navegacion" aria-label="Secciones">
            {disponibles.map((v) => (
              <button key={v.id} className="navegacion__boton" aria-current={v.id === actual ? "page" : undefined}
                      onClick={() => setVista(v.id)}>{v.nombre}</button>
            ))}
          </nav>
          <div className="usuario">
            <span className="oculto-movil">{sesion.nombre} · {sesion.roles.join(", ")}</span>
            <button className="boton boton--secundario boton--peq" onClick={() => salir()}>Salir</button>
          </div>
        </div>
      </header>
      <main className="contenido">
        {actual === "fichar" && <Fichar />}
        {actual === "equipo" && <Equipo />}
        {actual === "correcciones" && <Correcciones miId={sesion.id} />}
        {actual === "plantilla" && <Plantilla miId={sesion.id} />}
        {actual === "auditoria" && <Auditoria />}
        {!actual && <Aviso tipo="error">Tu usuario no tiene ningún rol asignado en la aplicación.</Aviso>}
      </main>
    </div>
  );
}
