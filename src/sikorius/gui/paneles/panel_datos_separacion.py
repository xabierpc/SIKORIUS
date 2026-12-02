"""Etapa "Datos y separación": la tabla, las columnas y la separación.

Junta en una sola pestaña lo que antes eran "Datos" y "Variables y
separación". Arriba va la tabla del dataset, en un desplegable abierto que
se puede plegar; debajo, la selección de columnas a la izquierda y el
porcentaje de test y la semilla a la derecha. Un solo botón confirma la
selección y separa a la vez (``Sesion.confirmar_y_separar``) y, si sale
bien, pasa a la etapa siguiente.
"""

from nicegui import ui

from sikorius.dominio.errores import ErrorSeleccion, ErrorSeparacion
from sikorius.gui.avisos import notificar_aviso, notificar_exito
from sikorius.gui.paneles.panel_columnas import PanelColumnas, texto_seleccion
from sikorius.gui.paneles.panel_dataset import PanelDataset
from sikorius.gui.paneles.panel_separacion import (
    PanelSeparacion,
    texto_resultado,
)

ETAPA = "datos"


class PanelDatosSeparacion:
    """Tabla del dataset + columnas + separación + botón de aplicar.

    No hereda de ``Panel``: cada parte (``PanelDataset``, ``PanelColumnas``
    y ``PanelSeparacion``) ya se suscribe a la sesión por su cuenta.

    Args:
        sesion: Sesión de trabajo.
        avanzar: Función que recibe el nombre de esta etapa ("datos") y
            lleva a la siguiente. Se llama solo si aplicar sale bien. Sin
            ella (por ejemplo, en los tests) el panel no navega.
    """

    def __init__(self, sesion, avanzar=None):
        self.sesion = sesion
        self._avanzar = avanzar
        with ui.column().classes("w-full gap-4"):
            self.expansion = (
                ui.expansion("Datos", icon="table_view", value=True)
                .props("dense header-class=text-lg")
                .classes("w-full")
            )
            with self.expansion:
                self.dataset = PanelDataset(sesion)
            # Columnas a la izquierda y separación a la derecha. "basis-0"
            # reparte el ancho a partes iguales sin depender del contenido,
            # "items-stretch" iguala la altura de las dos columnas y "*:grow"
            # hace que la tarjeta de cada panel la ocupe entera.
            with ui.row().classes("w-full items-stretch no-wrap gap-4"):
                with ui.column().classes("basis-0 grow min-w-0 *:grow"):
                    self.columnas = PanelColumnas(sesion)
                with ui.column().classes("basis-0 grow min-w-0 *:grow"):
                    self.separacion = PanelSeparacion(sesion)
            with ui.row().classes("w-full justify-end"):
                self.boton = ui.button(
                    "Confirmar y separar", on_click=self.aplicar
                ).props("icon-right=arrow_forward")

    def aplicar(self):
        """Confirma la selección y separa; si sale bien, avanza.

        Si algo no es válido (faltan columnas, el porcentaje no vale...) la
        sesión no cambia, se avisa y se queda en esta etapa.

        Returns:
            True si se ha aplicado.
        """
        features, target = self.columnas.obtener()
        porcentaje, semilla = self.separacion.obtener()
        try:
            self.sesion.confirmar_y_separar(
                features, target, porcentaje, semilla
            )
        except (ErrorSeleccion, ErrorSeparacion) as error:
            notificar_aviso(error)
            return False
        notificar_exito(
            texto_seleccion(self.sesion.seleccion)
            + ". "
            + texto_resultado(self.sesion.separacion)
        )
        if self._avanzar is not None:
            self._avanzar(ETAPA)
        return True
