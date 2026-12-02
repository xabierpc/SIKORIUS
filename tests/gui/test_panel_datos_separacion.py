"""Etapa "Datos y separación": tabla, columnas, separación y su botón.

El botón "Confirmar y separar" confirma la selección y separa a la vez y,
si sale bien, pide pasar a la etapa siguiente. Si algo no es válido avisa
(tipo "warning"), la sesión no cambia y no avanza. Qué etapa viene después
(con el salto de "Preprocesado") se prueba en test_pagina.py.

    uv run pytest tests/gui/test_panel_datos_separacion.py -v
"""

import inspect

import numpy as np
import pandas as pd
import pytest
from nicegui import ui

from sikorius.aplicacion.sesion import Sesion
from sikorius.dominio.separacion import separar_datos
from sikorius.gui.paneles.panel_datos_separacion import PanelDatosSeparacion


def crear_df(num_filas):
    """Dataset con una feature y un target, sin valores inexistentes."""
    return pd.DataFrame(
        {
            "x": np.arange(num_filas, dtype=float) * 1.5,
            "y": np.arange(num_filas, dtype=float) * 3.0 + 1.0,
        }
    )


@pytest.fixture
def avisos(monkeypatch):
    """Recoge los ui.notify (mensaje, tipo) en lugar de mostrarlos."""
    lista = []

    def anotar(mensaje, **kw):
        lista.append((mensaje, kw.get("type")))

    monkeypatch.setattr(ui, "notify", anotar)
    return lista


class Etapa:
    """El panel con una función de avanzar que apunta a qué se le pide."""

    def __init__(self, num_filas=100, elegir=True):
        self.sesion = Sesion()
        self.sesion.cargar_dataset(crear_df(num_filas), "datos.csv")
        self.avances = []
        self.panel = PanelDatosSeparacion(
            self.sesion, avanzar=self.avances.append
        )
        if elegir:
            self.elegir(["x"], "y")

    def elegir(self, features, target):
        self.panel.columnas.features.selector.set_value(features)
        self.panel.columnas.target.selector.set_value(target)

    def escribir(self, porcentaje=None, semilla=None):
        if porcentaje is not None:
            self.panel.separacion.entrada_porcentaje.set_value(porcentaje)
        if semilla is not None:
            self.panel.separacion.entrada_semilla.set_value(semilla)


# =============================================================================
# Lo que se ve
# =============================================================================


def test_la_tabla_va_en_un_desplegable_abierto(avisos):
    etapa = Etapa()
    assert etapa.panel.expansion.value is True
    assert etapa.panel.dataset.tabla.tabla in list(
        etapa.panel.expansion.descendants()
    )
    assert etapa.panel.dataset.contenido.visible
    # Se puede plegar
    etapa.panel.expansion.set_value(False)
    assert etapa.panel.expansion.value is False


def test_el_boton_lleva_flecha_y_los_campos_estan_activos(avisos):
    etapa = Etapa()
    assert etapa.panel.boton.text == "Confirmar y separar"
    assert etapa.panel.boton.props["icon-right"] == "arrow_forward"
    assert etapa.panel.separacion.entrada_porcentaje.enabled
    assert etapa.panel.separacion.entrada_semilla.enabled


# =============================================================================
# Aplicar con éxito: confirma, separa y avanza
# =============================================================================


def test_aplicar_confirma_separa_y_avanza(avisos):
    etapa = Etapa()

    assert etapa.panel.aplicar() is True

    sesion = etapa.sesion
    assert sesion.seleccion.features == ("x",)
    assert sesion.seleccion.target == "y"
    assert len(sesion.separacion.entrenamiento) == 80
    assert len(sesion.separacion.test) == 20
    assert sesion.separacion.porcentaje_test == 20.0
    assert sesion.separacion.semilla == 42
    mensaje, tipo = avisos[-1]
    assert tipo == "positive"
    assert "Entrada: x | Salida: y" in mensaje
    assert "80 filas" in mensaje and "20 filas" in mensaje
    assert (
        etapa.panel.separacion.etiqueta_resultado.text
        == "Entrenamiento: 80 filas | Test: 20 filas"
    )
    assert etapa.avances == ["datos"]


def test_aplicar_con_otros_valores(avisos):
    etapa = Etapa()
    etapa.escribir("35", "7")
    etapa.panel.aplicar()
    separacion = etapa.sesion.separacion
    assert len(separacion.test) == 35
    esperado = separar_datos(etapa.sesion.dataset.datos, 35, 7)[1]
    pd.testing.assert_frame_equal(separacion.test, esperado)


def test_repetir_descarta_el_preprocesado_y_el_modelo(avisos):
    etapa = Etapa()
    etapa.panel.aplicar()
    etapa.sesion.crear_modelo()
    etapa.escribir(semilla="1")

    etapa.panel.aplicar()

    assert etapa.sesion.modelo is None
    assert etapa.sesion.preprocesado is None
    assert etapa.sesion.separacion.semilla == 1


# =============================================================================
# Si algo no es válido: aviso, la sesión no cambia y no se avanza
# =============================================================================


def comprobar_no_avanza(etapa, avisos, texto):
    mensaje, tipo = avisos[-1]
    assert tipo == "warning"
    assert texto in mensaje
    assert etapa.avances == []


@pytest.mark.parametrize(
    ("features", "target", "texto"),
    [
        ([], None, "Falta seleccionar"),
        (["x"], None, "Falta seleccionar"),
        (["y"], "y", "no puede ser entrada y salida a la vez"),
    ],
)
def test_seleccion_no_valida_no_avanza(avisos, features, target, texto):
    etapa = Etapa(elegir=False)
    etapa.elegir(features, target)

    assert etapa.panel.aplicar() is False

    comprobar_no_avanza(etapa, avisos, texto)
    assert etapa.sesion.seleccion is None
    assert etapa.sesion.separacion is None


@pytest.mark.parametrize("porcentaje", ["0", "100", "abc", "", "-5", "150"])
def test_porcentaje_no_valido_no_avanza(avisos, porcentaje):
    etapa = Etapa()
    etapa.escribir(porcentaje=porcentaje)

    assert etapa.panel.aplicar() is False

    comprobar_no_avanza(etapa, avisos, "entre 1 y 99")
    # Tampoco se confirma la selección: se valida todo antes de cambiar
    assert etapa.sesion.seleccion is None
    assert etapa.sesion.separacion is None


@pytest.mark.parametrize("semilla", ["4.5", "abc", "", "-1"])
def test_semilla_no_valida_no_avanza(avisos, semilla):
    etapa = Etapa()
    etapa.escribir(semilla=semilla)
    assert etapa.panel.aplicar() is False
    comprobar_no_avanza(etapa, avisos, "entero")
    assert etapa.sesion.separacion is None


def test_dataset_con_pocas_filas_no_avanza(avisos):
    etapa = Etapa(num_filas=4)
    assert etapa.panel.aplicar() is False
    comprobar_no_avanza(etapa, avisos, "al menos 5")


def test_conjunto_vacio_no_avanza(avisos):
    etapa = Etapa(num_filas=5)
    etapa.escribir(porcentaje="99")
    assert etapa.panel.aplicar() is False
    comprobar_no_avanza(etapa, avisos, "vacío")


def test_un_error_conserva_lo_anterior(avisos):
    etapa = Etapa()
    etapa.panel.aplicar()
    seleccion = etapa.sesion.seleccion
    separacion = etapa.sesion.separacion
    etapa.escribir(porcentaje="100")

    assert etapa.panel.aplicar() is False

    assert etapa.sesion.seleccion is seleccion
    assert etapa.sesion.separacion is separacion
    assert etapa.avances == ["datos"]  # solo el primer aplicar


def test_sin_funcion_de_avanzar_solo_aplica(avisos):
    """Fuera de la página (sin pestañas) el panel no navega."""
    sesion = Sesion()
    sesion.cargar_dataset(crear_df(20), "datos.csv")
    panel = PanelDatosSeparacion(sesion)
    panel.columnas.features.selector.set_value(["x"])
    panel.columnas.target.selector.set_value("y")
    assert panel.aplicar() is True
    assert sesion.separacion is not None


def test_no_contiene_logica_de_separacion():
    """La GUI delega en la sesión; no baraja filas por su cuenta."""
    import sikorius.gui.paneles.panel_datos_separacion as panel

    codigo = inspect.getsource(panel)
    assert "sesion.confirmar_y_separar(" in codigo
    assert "permutation" not in codigo
    assert "sample(" not in codigo
