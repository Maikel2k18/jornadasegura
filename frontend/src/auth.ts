// Autenticación OpenID Connect con Authorization Code + PKCE contra Keycloak.
import { InMemoryWebStorage, User, UserManager, WebStorageStateStore } from "oidc-client-ts";

const origen = window.location.origin;

export const gestorUsuarios = new UserManager({
  authority: `${origen}/auth/realms/jornadasegura`,
  client_id: "jornadasegura-web",
  redirect_uri: `${origen}/`,
  post_logout_redirect_uri: `${origen}/`,
  response_type: "code", // oidc-client-ts siempre añade PKCE (S256) a este flujo
  scope: "openid profile email",
  // Los tokens se guardan SOLO en memoria, nunca en localStorage: si un fallo XSS
  // ejecutara código en la página, no encontraría tokens guardados que robar.
  // Al recargar, la sesión de Keycloak (cookie HttpOnly) permite recuperarlos.
  userStore: new WebStorageStateStore({ store: new InMemoryWebStorage() }),
  // Renovación con refresh token (sin iframes ocultos).
  automaticSilentRenew: true,
  monitorSession: false,
  loadUserInfo: false,
});

export type Rol = "empleado" | "encargado" | "administrador" | "auditor";

export interface Sesion {
  usuario: User;
  roles: Rol[];
  nombre: string;
  id: string;
}

// Lee los roles del access token SOLO para decidir qué pantallas mostrar.
// La autorización de verdad la hace cada microservicio verificando la firma:
// cambiar esto en el navegador no da acceso a nada.
function rolesDelToken(token: string): Rol[] {
  try {
    const carga = token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
    const datos = JSON.parse(decodeURIComponent(escape(atob(carga))));
    const validos: Rol[] = ["empleado", "encargado", "administrador", "auditor"];
    return (datos?.realm_access?.roles ?? []).filter((r: string): r is Rol => validos.includes(r as Rol));
  } catch {
    return [];
  }
}

export function aSesion(usuario: User): Sesion {
  return {
    usuario,
    roles: rolesDelToken(usuario.access_token),
    nombre: (usuario.profile.given_name as string) ?? usuario.profile.preferred_username ?? "",
    id: usuario.profile.sub,
  };
}

// En desarrollo React ejecuta los efectos dos veces: guardamos la promesa para
// canjear el código de autorización una sola vez (es de un solo uso).
let enCurso: Promise<Sesion | null> | null = null;
export function iniciarSesion(): Promise<Sesion | null> {
  return (enCurso ??= procesarRetorno());
}

async function procesarRetorno(): Promise<Sesion | null> {
  const parametros = new URLSearchParams(window.location.search);
  if (parametros.has("code") && parametros.has("state")) {
    const usuario = await gestorUsuarios.signinRedirectCallback();
    // Quitamos el código de la barra de direcciones (no debe quedar en el historial).
    window.history.replaceState({}, document.title, "/");
    return aSesion(usuario);
  }
  if (parametros.has("error")) {
    window.history.replaceState({}, document.title, "/");
    throw new Error("No se pudo iniciar sesión");
  }
  return null;
}

export const entrar = () => gestorUsuarios.signinRedirect();
export const salir = () => gestorUsuarios.signoutRedirect();
