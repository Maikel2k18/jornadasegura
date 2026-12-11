"""Pruebas de validación de entrada del alta de empleados."""
import pytest
from pydantic import ValidationError

from app.keycloak_admin import generar_clave_temporal
from app.main import NuevoEmpleado

BASE = {"nombre": "Ana", "apellidos": "García López", "email": "ana@empresa-demo.es", "rol": "empleado"}


def test_alta_valida_con_dni_correcto():
    assert NuevoEmpleado(**BASE, dni="12345678Z").dni == "12345678Z"


@pytest.mark.parametrize("dni", ["12345678A", "1234567Z", "ABCDEFGHZ", "12345678z"])
def test_dni_incorrecto_se_rechaza(dni):
    with pytest.raises(ValidationError):
        NuevoEmpleado(**BASE, dni=dni)


def test_campos_extra_se_rechazan():
    # Un administrador no puede colar la empresa de otro cliente en el cuerpo de la petición.
    with pytest.raises(ValidationError):
        NuevoEmpleado(**BASE, empresa_id="7b1f3c2a-0000-4000-8000-000000000002")


@pytest.mark.parametrize("nombre", ["<script>alert(1)</script>", "Robert'); DROP TABLE empleados;--"])
def test_nombres_con_caracteres_peligrosos_se_rechazan(nombre):
    with pytest.raises(ValidationError):
        NuevoEmpleado(**{**BASE, "nombre": nombre})


def test_rol_inexistente_se_rechaza():
    with pytest.raises(ValidationError):
        NuevoEmpleado(**{**BASE, "rol": "superusuario"})


def test_clave_temporal_robusta_y_distinta():
    claves = {generar_clave_temporal() for _ in range(50)}
    assert len(claves) == 50
    assert all(len(c) == 16 and any(x.isdigit() for x in c) and any(x.isupper() for x in c) for c in claves)
