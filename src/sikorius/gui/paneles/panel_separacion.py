"""Separación del dataset en entrenamiento y test.

El panel solo recoge el porcentaje de test y la semilla y muestra el
resultado. No tiene botón: separar se hace junto con la selección de
columnas con el botón de ``PanelDatosSeparacion``, que lee los campos con
``obtener``. Toda la lógica de la separación está fuera de la GUI.
"""

from nicegui import ui

from sikorius.dominio.separacion import (
    PORCENTAJE_TEST_DEFECTO,
    SEMILLA_DEFECTO,
    ErrorSeparacion,
    interpretar_porcentaje,
)
from sikorius.dominio.texto import formatear_numero
from sikorius.gui.paneles.base import Panel


def texto_resultado(separacion):
    """Texto como "Entrenamiento: 80 filas | Test: 20 filas"."""
    return (
        "Entrenamiento: "
        + str(len(separacion.entrenamiento))
        + " filas | Test: "
        + str(len(separacion.test))
        + " filas"
    )


class PanelSeparacion(Panel):
    """Porcentaje de test + semilla + resultado.

    Los campos están disponibles en cuanto hay un dataset cargado.
    """

    def __init__(self, sesion):
        with ui.card().classes("w-full"):
            ui.label("Entrenamiento y test").classes("text-lg font-semibold")
            self.aviso = ui.label("").classes("text-sm text-secondary")

            # Pensado para la columna estrecha de la derecha: los dos campos
            # en una fila, repartiéndose el ancho, y debajo el resultado.
            with ui.row().classes("w-full no-wrap gap-4"):
                self.entrada_porcentaje = (
                    ui.input(
                        "Porcentaje de test (%)",
                        value=str(PORCENTAJE_TEST_DEFECTO),
                        on_change=self._mostrar_entrenamiento,
                    )
                    .props("dense")
                    .classes("basis-0 grow min-w-0")
                )
                self.entrada_semilla = (
                    ui.input("Semilla", value=str(SEMILLA_DEFECTO))
                    .props("dense")
                    .classes("basis-0 grow min-w-0")
                )
            with ui.column().classes("gap-0 min-w-0"):
                self.etiqueta_entrenamiento = ui.label("").classes("text-sm")
                self.etiqueta_resultado = ui.label("").classes("text-sm")

        # Separación cuyos valores se ven ahora en los campos. Solo se
        # escriben al cambiar la separación: si se escribieran en cada aviso
        # de la sesión, se perdería lo que el usuario estuviera tecleando.
        self._separacion = None
        self._mostrar_entrenamiento()
        super().__init__(sesion)

    def _mostrar_entrenamiento(self, _evento=None):
        """Muestra el porcentaje de entrenamiento (complementario del de
        test)."""
        try:
            porcentaje = interpretar_porcentaje(self.entrada_porcentaje.value)
        except ErrorSeparacion:
            self.etiqueta_entrenamiento.set_text("Entrenamiento: -")
            return
        self.etiqueta_entrenamiento.set_text(
            "Entrenamiento: " + formatear_numero(100 - porcentaje, 2) + " %"
        )

    def _mostrar_valores_usados(self, separacion):
        """Pone en los campos el porcentaje y la semilla con los que se
        separó (por ejemplo, al recargar la página)."""
        self.entrada_porcentaje.set_value(
            formatear_numero(separacion.porcentaje_test)
        )
        self.entrada_semilla.set_value(str(separacion.semilla))

    def actualizar(self):
        """Habilita los campos si hay dataset y muestra el resultado de la
        separación actual, si la hay."""
        if self.sesion.dataset is None:
            self.aviso.set_text("Carga primero un dataset.")
            self.aviso.set_visibility(True)
            self.entrada_porcentaje.disable()
            self.entrada_semilla.disable()
        else:
            self.aviso.set_text("")
            # Oculto no deja hueco en la tarjeta
            self.aviso.set_visibility(False)
            self.entrada_porcentaje.enable()
            self.entrada_semilla.enable()

        separacion = self.sesion.separacion
        if separacion is None:
            self.etiqueta_resultado.set_text("")
        else:
            self.etiqueta_resultado.set_text(texto_resultado(separacion))
            if separacion is not self._separacion:
                self._mostrar_valores_usados(separacion)
        self._separacion = separacion

    def obtener(self):
        """Porcentaje de test y semilla escritos, tal cual (sin validar).

        Returns:
            Tupla ``(porcentaje, semilla)`` con los textos de los campos.
        """
        return self.entrada_porcentaje.value, self.entrada_semilla.value
