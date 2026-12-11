// Cliente de la API REST: todas las llamadas son asíncronas (fetch) y llevan el JWT.
import { gestorUsuarios } from "./auth";

export class ErrorApi extends Error {
  constructor(public estado: number, mensaje: string) {
    super(mensaje);
  }
}

async function peticion<T>(metodo: string, ruta: string, cuerpo?: unknown): Promise<T> {
  const usuario = await gestorUsuarios.getUser();
  if (!usuario || usuario.expired) {
    await gestorUsuarios.signinRedirect();
    throw new ErrorApi(401, "Sesión caducada");
  }
  const respuesta = await fetch(ruta, {
    method: metodo,
    headers: {
      Authorization: `Bearer ${usuario.access_token}`,
      ...(cuerpo ? { "Content-Type": "application/json" } : {}),
    },
    body: cuerpo ? JSON.stringify(cuerpo) : undefined,
    // Las cookies no hacen falta en la API: así no hay superficie para CSRF.
    credentials: "omit",
    cache: "no-store",
  });
  if (respuesta.status === 401) {
    // Token revocado (baja) o caducado: volvemos al login.
    await gestorUsuarios.removeUser();
    throw new ErrorApi(401, "Tu sesión ya no es válida. Vuelve a entrar.");
  }
  const datos = await respuesta.json().catch(() => ({}));
  if (!respuesta.ok) {
    const detalle = typeof datos?.detail === "string" ? datos.detail : "No se pudo completar la acción";
    throw new ErrorApi(respuesta.status, detalle);
  }
  return datos as T;
}

export const api = {
  get: <T,>(ruta: string) => peticion<T>("GET", ruta),
  post: <T,>(ruta: string, cuerpo?: unknown) => peticion<T>("POST", ruta, cuerpo ?? {}),
};

// ---- Tipos de la API ----
export type TipoFichaje = "entrada" | "pausa" | "reanudacion" | "salida";

export interface Fichaje {
  id: number;
  empleado_id: string;
  tipo: TipoFichaje | "correccion";
  momento: string;
  corrige_a: number | null;
  momento_corregido: string | null;
  motivo: string | null;
  registrado_por: string;
  hash: string;
}

export interface EstadoJornada {
  ultimo: Fichaje | null;
  acciones_permitidas: TipoFichaje[];
}

export interface Empleado {
  id: string;
  nombre: string;
  apellidos: string;
  email: string;
  rol: string;
  centro_id: string | null;
  centro: string | null;
  activo: boolean;
  alta_en: string;
  baja_en: string | null;
}

export interface Perfil extends Empleado {
  empresa: string;
  dni: string | null;
}

export interface Centro {
  id: string;
  nombre: string;
  direccion: string | null;
}

export interface Solicitud {
  id: number;
  registro_id: number;
  empleado_id: string;
  momento_propuesto: string;
  motivo: string;
  estado: string;
  creada_en: string;
  tipo_original: string | null;
  momento_original: string | null;
}

export interface Verificacion {
  integra: boolean;
  total_registros: number;
  primer_registro_alterado: number | null;
  motivo: string | null;
  verificado_en: string;
}
