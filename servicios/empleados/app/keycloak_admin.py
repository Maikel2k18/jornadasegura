"""Cliente mínimo de la API de administración de Keycloak.

El servicio se autentica con su propia cuenta de servicio (OAuth 2.0 Client
Credentials) que solo tiene permisos para gestionar usuarios del realm
jornadasegura: no puede tocar clientes, roles del realm ni otros realms.
"""
import os
import secrets
import string
import time

import httpx

from comun.configuracion import leer_secreto, obligatoria


class ErrorKeycloak(Exception):
    pass


class AdminKeycloak:
    def __init__(self) -> None:
        self._base = obligatoria("KEYCLOAK_URL_INTERNA").rstrip("/")
        self._realm = os.environ.get("KEYCLOAK_REALM", "jornadasegura")
        self._cliente = os.environ.get("KEYCLOAK_CLIENTE_SERVICIO", "svc-empleados")
        self._secreto = leer_secreto("KEYCLOAK_SECRETO_SERVICIO")
        self._token: str | None = None
        self._caduca = 0.0
        self._http = httpx.Client(timeout=10)

    def _token_servicio(self) -> str:
        # Reutilizamos el token hasta 30 s antes de que caduque.
        if self._token and time.time() < self._caduca - 30:
            return self._token
        respuesta = self._http.post(
            f"{self._base}/realms/{self._realm}/protocol/openid-connect/token",
            data={"grant_type": "client_credentials"},
            auth=(self._cliente, self._secreto),
        )
        if respuesta.status_code != 200:
            raise ErrorKeycloak("No se pudo obtener el token de servicio")
        datos = respuesta.json()
        self._token, self._caduca = datos["access_token"], time.time() + datos["expires_in"]
        return self._token

    def _peticion(self, metodo: str, ruta: str, **kwargs) -> httpx.Response:
        cabeceras = {"Authorization": f"Bearer {self._token_servicio()}"}
        return self._http.request(metodo, f"{self._base}/admin/realms/{self._realm}{ruta}",
                                  headers=cabeceras, **kwargs)

    def crear_usuario(self, *, email: str, nombre: str, apellidos: str, empresa_id: str,
                      rol: str, usuario: str | None = None,
                      clave_fija: str | None = None) -> tuple[str, str]:
        """Crea el usuario y devuelve (id, contraseña).

        Por defecto la contraseña es temporal y aleatoria. clave_fija solo la usa la
        siembra de datos de demostración (scripts/sembrar_demo.sh).
        """
        temporal = clave_fija or generar_clave_temporal()
        acciones = [] if clave_fija else ["UPDATE_PASSWORD"]
        respuesta = self._peticion("POST", "/users", json={
            "username": usuario or email, "email": email, "emailVerified": True, "enabled": True,
            "firstName": nombre, "lastName": apellidos,
            # El empresa_id solo lo puede escribir un administrador (perfil de usuario
            # de Keycloak): el empleado no puede cambiarse de empresa desde su cuenta.
            "attributes": {"empresa_id": [empresa_id]},
            # La contraseña temporal obliga a elegir una propia en el primer acceso.
            "credentials": [{"type": "password", "value": temporal, "temporary": not clave_fija}],
            "requiredActions": acciones,
        })
        if respuesta.status_code == 409:
            raise ErrorKeycloak("Ya existe un usuario con ese correo")
        if respuesta.status_code != 201:
            raise ErrorKeycloak(f"Keycloak rechazó el alta ({respuesta.status_code})")
        usuario_id = respuesta.headers["Location"].rsplit("/", 1)[-1]
        try:
            self._asignar_rol(usuario_id, rol)
        except ErrorKeycloak:
            # Sin rol el alta queda a medias: borramos la cuenta para no dejar usuarios huérfanos.
            self.eliminar_usuario(usuario_id)
            raise
        return usuario_id, temporal

    def _asignar_rol(self, usuario_id: str, rol: str) -> None:
        # Buscamos el rol entre los asignables a ese usuario: así la cuenta de servicio
        # no necesita permiso para leer la configuración del realm (view-realm).
        r = self._peticion("GET", f"/users/{usuario_id}/role-mappings/realm/available")
        encontrado = [x for x in r.json() if x.get("name") == rol] if r.status_code == 200 else []
        if not encontrado:
            raise ErrorKeycloak("No se pudo asignar el rol")
        r = self._peticion("POST", f"/users/{usuario_id}/role-mappings/realm", json=encontrado)
        if r.status_code != 204:
            raise ErrorKeycloak("No se pudo asignar el rol")

    def desactivar_y_cerrar_sesiones(self, usuario_id: str) -> None:
        """Baja: el usuario no puede volver a entrar y se cierran sus sesiones abiertas."""
        r = self._peticion("PUT", f"/users/{usuario_id}", json={"enabled": False})
        if r.status_code not in (204, 404):
            raise ErrorKeycloak("No se pudo desactivar el usuario")
        r = self._peticion("POST", f"/users/{usuario_id}/logout")
        if r.status_code not in (204, 404):
            raise ErrorKeycloak("No se pudieron cerrar las sesiones")

    def eliminar_usuario(self, usuario_id: str) -> None:
        # Solo se usa para deshacer un alta a medias (si falla la base de datos).
        self._peticion("DELETE", f"/users/{usuario_id}")


def generar_clave_temporal(longitud: int = 16) -> str:
    """Contraseña aleatoria con el módulo secrets (criptográficamente seguro)."""
    alfabeto = string.ascii_letters + string.digits + "-_.!"
    while True:
        clave = "".join(secrets.choice(alfabeto) for _ in range(longitud))
        if (any(c.islower() for c in clave) and any(c.isupper() for c in clave)
                and any(c.isdigit() for c in clave)):
            return clave
