"""Diálogo de confirmación con dos botones (componentes/confirmacion.py).

Los paneles reciben la función de preguntar y en sus tests se sustituye
por una respuesta fija; aquí se prueba el diálogo de verdad, pulsando sus
botones como en tests/gui/test_explorador_unidades.py.

    uv run pytest tests/gui/test_confirmacion.py -v
"""

import asyncio

import pytest
from nicegui import ui

from sikorius.gui.componentes.confirmacion import confirmar


def _botones(cliente, texto):
    return [
        e
        for e in cliente.elements.values()
        if isinstance(e, ui.button) and e.text == texto
    ]


def _etiquetas(cliente):
    return [
        e.text for e in cliente.elements.values() if isinstance(e, ui.label)
    ]


def _dialogos(cliente):
    return [e for e in cliente.elements.values() if isinstance(e, ui.dialog)]


def _pulsar(boton):
    for oyente in boton._event_listeners.values():
        if oyente.type == "click":
            oyente.handler(None)


def _preguntar(contenedor, responder):
    """Abre el diálogo en otra tarea, como hacen los paneles, deja que
    ``responder(cliente)`` conteste y devuelve lo que devuelve confirmar,
    lo que se veía mientras estaba abierto y los diálogos que quedan."""
    cliente = contenedor.client

    async def abrir():
        with contenedor:
            return await confirmar(
                "¿Cargar otro dataset?",
                "Se perderá el modelo sin guardar.",
                "Sí, cargar",
            )

    async def principal():
        with contenedor:
            antes = len(_dialogos(cliente))
            tarea = asyncio.ensure_future(abrir())
            await asyncio.sleep(0)
            visto = _etiquetas(cliente)
            responder(cliente)
            respuesta = await tarea
            return respuesta, visto, len(_dialogos(cliente)) - antes

    return asyncio.run(principal())


@pytest.mark.parametrize(
    ("boton", "esperado"), [("Sí, cargar", True), ("Cancelar", False)]
)
def test_aceptar_devuelve_true_y_cancelar_false(boton, esperado):
    contenedor = ui.column()

    def responder(cliente):
        _pulsar(_botones(cliente, boton)[-1])

    respuesta, visto, quedan = _preguntar(contenedor, responder)

    assert respuesta is esperado
    assert "¿Cargar otro dataset?" in visto
    assert "Se perderá el modelo sin guardar." in visto
    # El diálogo se borra al contestar
    assert quedan == 0


def test_cerrar_el_dialogo_es_cancelar():
    """Escape o clic fuera cierran el diálogo sin contestar."""
    contenedor = ui.column()

    def responder(cliente):
        _dialogos(cliente)[-1].close()

    respuesta, _, quedan = _preguntar(contenedor, responder)

    assert respuesta is False
    assert quedan == 0
