"""Pruebas de la validación de JWT del módulo común (sin Keycloak ni Redis reales)."""
import time
import uuid

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException

from comun import seguridad

EMISOR = "https://localhost/auth/realms/jornadasegura"
CLAVE_BUENA = rsa.generate_private_key(public_exponent=65537, key_size=2048)
CLAVE_ATACANTE = rsa.generate_private_key(public_exponent=65537, key_size=2048)


class ClaveFalsa:
    key = CLAVE_BUENA.public_key()


class JWKSFalso:
    def get_signing_key_from_jwt(self, token):
        return ClaveFalsa()


class RedisFalso:
    def __init__(self, revocados=()):
        self.revocados = set(revocados)

    def exists(self, clave):
        return int(clave.split(":", 1)[1] in self.revocados)


@pytest.fixture
def verificador(monkeypatch):
    v = object.__new__(seguridad.VerificadorJWT)
    v._jwks, v._emisor, v._audiencia, v._redis = JWKSFalso(), EMISOR, "jornadasegura-api", RedisFalso()
    monkeypatch.setattr(seguridad, "_verificador", v)
    return v


def crear_token(clave=CLAVE_BUENA, algoritmo="RS256", **cambios):
    ahora = int(time.time())
    datos = {"iss": EMISOR, "aud": "jornadasegura-api", "sub": str(uuid.uuid4()), "iat": ahora,
             "exp": ahora + 600, "empresa_id": str(uuid.uuid4()),
             "realm_access": {"roles": ["empleado", "offline_access"]}}
    datos.update(cambios)
    return jwt.encode(datos, clave, algorithm=algoritmo)


class PeticionFalsa:
    def __init__(self, token):
        self.headers = {"Authorization": f"Bearer {token}"} if token else {}


def test_token_valido_devuelve_usuario_con_roles_filtrados(verificador):
    usuario = seguridad.usuario_actual(PeticionFalsa(crear_token()))
    # Los roles internos de Keycloak (offline_access) no llegan a la aplicación.
    assert usuario.roles == {"empleado"}


@pytest.mark.parametrize("token", [
    crear_token(clave=CLAVE_ATACANTE),                      # firmado por otro
    crear_token(aud="otra-api"),                            # audiencia equivocada
    crear_token(iss="https://atacante.example/realms/x"),   # emisor falso
    crear_token(exp=int(time.time()) - 60),                 # caducado
    jwt.encode({"sub": "x", "aud": "jornadasegura-api", "iss": EMISOR}, None, algorithm="none"),  # alg none
], ids=["firma", "audiencia", "emisor", "caducado", "alg-none"])
def test_tokens_manipulados_se_rechazan(verificador, token):
    with pytest.raises(HTTPException) as error:
        seguridad.usuario_actual(PeticionFalsa(token))
    assert error.value.status_code == 401


def test_sin_token_401(verificador):
    with pytest.raises(HTTPException) as error:
        seguridad.usuario_actual(PeticionFalsa(None))
    assert error.value.status_code == 401


def test_usuario_revocado_401(verificador):
    sub = str(uuid.uuid4())
    verificador._redis = RedisFalso({sub})
    with pytest.raises(HTTPException) as error:
        seguridad.usuario_actual(PeticionFalsa(crear_token(sub=sub)))
    assert error.value.status_code == 401


def test_rol_insuficiente_403(verificador):
    usuario = seguridad.usuario_actual(PeticionFalsa(crear_token()))
    with pytest.raises(HTTPException) as error:
        seguridad.requiere_roles("administrador")(usuario)
    assert error.value.status_code == 403
