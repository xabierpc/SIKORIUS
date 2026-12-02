"""Pruebas del panel de separación de la GUI, sin servidor (#41).

El panel ya no tiene botón: separar (junto con confirmar las columnas) se
prueba en test_panel_datos_separacion.py.

uv run pytest tests/gui/test_panel_separacion.py -v
"""

import numpy as np
import pandas as pd
import pytest
from nicegui import ui

from sikorius.aplicacion.sesion import Sesion
from sikorius.gui.paneles.panel_separacion import PanelSeparacion

# =============================================================================
# Utilidades
# =============================================================================


def crear_df(num_filas):
    """Dataset con una columna 'id' única por fila, una feature y un target."""
    return pd.DataFrame(
        {
            "id": list(range(num_filas)),
            "x": np.arange(num_filas, dtype=float) * 1.5,
            "y": np.arange(num_filas, dtype=float) * 3.0 + 1.0,
        }
    )


def ids(df):
    """Conjunto con los valores de la columna 'id'."""
    return set(df["id"].tolist())


def crear_sesion(num_filas, con_seleccion=True):
    """Sesión nueva con un dataset de num_filas filas y, si se pide, con la
    selección x -> y confirmada."""
    sesion = Sesion()
    sesion.cargar_dataset(crear_df(num_filas), "datos.csv")
    if con_seleccion:
        sesion.guardar_seleccion(["x"], "y")
    return sesion


@pytest.fixture
def sesion_100():
    return crear_sesion(100)


@pytest.fixture
def avisos(monkeypatch):
    """Recoge los ui.notify (mensaje, tipo) en lugar de mostrarlos."""
    lista = []

    def anotar(mensaje, **kw):
        lista.append((mensaje, kw.get("type")))

    monkeypatch.setattr(ui, "notify", anotar)
    return lista


# =============================================================================
# Estado inicial y habilitado
# =============================================================================


def test_panel_valores_por_defecto(sesion_100):
    panel = PanelSeparacion(sesion_100)
    assert panel.entrada_porcentaje.value == "20"
    assert panel.entrada_semilla.value == "42"
    assert panel.etiqueta_entrenamiento.text == "Entrenamiento: 80 %"
    assert panel.etiqueta_resultado.text == ""


def test_panel_deshabilitado_sin_dataset():
    panel = PanelSeparacion(Sesion())
    assert not panel.entrada_porcentaje.enabled
    assert not panel.entrada_semilla.enabled
    assert "Carga primero" in panel.aviso.text


def test_panel_se_habilita_al_cargar_un_dataset_sin_confirmar_columnas():
    """La separación se confirma junto con las columnas (en la etapa
    "Datos y separación"): los campos se pueden rellenar antes."""
    sesion = crear_sesion(50, con_seleccion=False)
    panel = PanelSeparacion(sesion)
    assert panel.entrada_porcentaje.enabled
    assert panel.entrada_semilla.enabled
    assert not panel.aviso.visible


def test_panel_obtener_devuelve_lo_escrito(sesion_100):
    panel = PanelSeparacion(sesion_100)
    panel.entrada_porcentaje.set_value("12,5")
    panel.entrada_semilla.set_value(" 7 ")
    assert panel.obtener() == ("12,5", " 7 ")


@pytest.mark.parametrize(
    "texto, esperado",
    [
        ("12,5", "Entrenamiento: 87.5 %"),
        ("abc", "Entrenamiento: -"),
    ],
)
def test_panel_entrenamiento_es_el_complementario(sesion_100, texto, esperado):
    """El panel muestra lo que calcula el dominio (el cálculo con
    cualquier porcentaje lo prueba tests/propiedades)."""
    panel = PanelSeparacion(sesion_100)
    panel.entrada_porcentaje.set_value(texto)
    assert panel.etiqueta_entrenamiento.text == esperado


# =============================================================================
# Separar
# =============================================================================


# =============================================================================
# Se actualiza solo con la sesión
# =============================================================================


def test_panel_otro_dataset_borra_resultado(sesion_100):
    panel = PanelSeparacion(sesion_100)
    sesion_100.separar("20", "42")
    assert panel.etiqueta_resultado.text != ""
    sesion_100.cargar_dataset(crear_df(100), "otro.csv")
    assert panel.etiqueta_resultado.text == ""


def test_otros_pasos_no_borran_lo_que_se_esta_escribiendo(
    sesion_separada,
):
    """Si otro panel cambia la sesión sin tocar la separación, los campos
    se quedan con lo que el usuario estaba escribiendo."""
    panel = PanelSeparacion(sesion_separada)
    panel.entrada_porcentaje.set_value("30")

    sesion_separada.aplicar_preprocesado("eliminar")

    assert panel.entrada_porcentaje.value == "30"
