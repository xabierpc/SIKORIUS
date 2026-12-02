"""Pantalla de inicio: el logo y las dos formas de empezar.

Es la primera pestaña ("Inicio") y lo primero que se ve al abrir la
aplicación. Desde aquí se sube un dataset o se carga un modelo guardado
(historia #24). Llevar al usuario a "Datos" o a "Modelo" después no es
cosa de este panel: lo hace ``pagina.Pestanas`` al ver el cambio en la
sesión.
"""

from nicegui import ui

from sikorius.gui.componentes import carga_dataset, carga_modelo
from sikorius.gui.tema import CARPETA_RECURSOS

# El logo es un SVG con su animación dentro (ver recursos/logo.svg). Se
# incrusta como HTML y no con ui.image porque una imagen no deja que el CSS
# anime sus piezas.
RUTA_LOGO = CARPETA_RECURSOS / "logo.svg"

# Clase que quita las animaciones del logo y de los botones (estilos.css)
SIN_ANIMACION = "sk-sin-animacion"

# La animación lenta del inicio solo se ve una vez por ejecución de la
# aplicación: este indicador vive en memoria, así que al cerrar y volver a
# abrir la aplicación la animación sale otra vez. Es de la interfaz, no del
# trabajo del usuario, por eso no está en la sesión.
_animacion_vista = False


def animacion_vista():
    """True si la animación del inicio ya se ha visto en esta ejecución."""
    return _animacion_vista


def olvidar_animacion():
    """Vuelve al estado de recién abierta la aplicación (para los tests)."""
    global _animacion_vista
    _animacion_vista = False


class PanelInicio:
    """Logo, botón "Subir dataset" y botón "Cargar modelo".

    No hereda de ``Panel``: lo que muestra no depende de la sesión, así que
    no necesita suscribirse a ella.

    La primera vez que se ve en cada ejecución, el logo se escribe y los
    botones aparecen después. Al salir de "Inicio" (``quitar_animacion``,
    que llama ``pagina.Pestanas``) o si la página se vuelve a crear, se
    muestra quieto, como cualquier otra pestaña.
    """

    def __init__(self, sesion):
        self.sesion = sesion
        self.contenido = ui.column().classes("w-full items-center gap-6")
        if _animacion_vista:
            self.contenido.classes(SIN_ANIMACION)
        with self.contenido:
            logo = RUTA_LOGO.read_text(encoding="utf-8")
            # sanitize=False: el SVG es un archivo nuestro y lleva su <style>
            ui.html(logo, sanitize=False).classes("w-full max-w-3xl")
            with ui.row().classes("items-center justify-center gap-4"):
                self.boton_cargar = (
                    ui.button(
                        "Subir dataset",
                        icon="upload_file",
                        on_click=self.cargar,
                    )
                    .props("size=lg")
                    .classes("sk-aparecer")
                )
                self.boton_cargar_modelo = (
                    ui.button(
                        "Cargar modelo",
                        icon="file_open",
                        on_click=self.cargar_modelo,
                    )
                    .props("size=lg outline")
                    .classes("sk-aparecer")
                )
            ui.label("CSV, Excel o SQLite").classes(
                "text-sm opacity-70 sk-aparecer"
            )

    @property
    def animado(self):
        """True si el inicio se muestra con la animación."""
        return SIN_ANIMACION not in self.contenido.classes

    def quitar_animacion(self):
        """La animación ya se ha visto: a partir de ahora, sin ella."""
        global _animacion_vista
        _animacion_vista = True
        if self.animado:
            self.contenido.classes(SIN_ANIMACION)

    async def cargar(self):
        """Sube un dataset (ver ``componentes.carga_dataset``)."""
        await carga_dataset.cargar_dataset(self.sesion)

    async def cargar_modelo(self):
        """Recupera un modelo guardado (ver ``componentes.carga_modelo``)."""
        await carga_modelo.cargar_modelo(self.sesion)
