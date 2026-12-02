"""Página principal de la interfaz gráfica de SIKORIUS."""

from nicegui import ui

from sikorius.aplicacion.sesion import ETAPAS
from sikorius.gui.paneles.base import Panel
from sikorius.gui.paneles.panel_datos_separacion import PanelDatosSeparacion
from sikorius.gui.paneles.panel_inicio import PanelInicio
from sikorius.gui.paneles.panel_modelo import PanelModelo
from sikorius.gui.paneles.panel_prediccion import PanelPrediccion
from sikorius.gui.paneles.panel_preprocesado import PanelPreprocesado
from sikorius.gui.tema import aplicar_tema

# Forque, la fuente de las pestañas, no tiene tildes (ver estilos.css)
TITULOS = {
    "inicio": "Inicio",
    "datos": "Datos y separacion",
    "preprocesado": "Preprocesado",
    "modelo": "Modelo",
}


class Pestanas(Panel):
    """Pestañas de arriba: cada etapa se abre al completar la anterior.

    Las pestañas no disponibles no se ven. El grupo va centrado en la
    barra, así que al abrirse una nueva todas se recolocan para seguir
    centradas (ver recursos/estilos.css). Si una etapa deja de estar
    disponible mientras el usuario la está viendo (por ejemplo, al cargar
    otro dataset estando en "Modelo"), se le lleva a la última etapa que sí
    lo está. La activa lleva fondo de color de acento.

    "Inicio" es la pantalla de arranque y está siempre. Al subir un
    dataset se lleva al usuario a "Datos y separación" para que lo vea. Al
    cargar un modelo de un archivo (historia #24) solo quedan "Inicio" y
    "Modelo", y se le lleva a "Modelo".

    No hay botón "Continuar": el último botón de cada etapa aplica lo que
    hay en ella y, si sale bien, llama a ``avanzar_desde``. Qué etapa viene
    después lo decide la sesión (``Sesion.etapa_tras_aplicar``), que se
    salta "Preprocesado" si no hay valores que tratar. Las pestañas siguen
    sirviendo para ir a cualquier etapa abierta.
    """

    def __init__(self, sesion):
        # Sin dataset se ve la pantalla de inicio y la barra no hace falta
        self.header = ui.header().classes("items-center")
        # Tres columnas: nombre, pestañas y acciones. Las de los lados miden
        # lo mismo, así que las pestañas quedan en el centro exacto de la
        # barra (ver estilos.css).
        with self.header, ui.element("div").classes("sk-barra"):
            ui.label("SIKORIUS").classes("text-xl font-bold")
            self.tabs = ui.tabs().props(
                "no-caps active-bg-color=accent active-color=dark"
                " indicator-color=transparent"
            )
            self.pestanas = {}
            with self.tabs:
                for etapa in ETAPAS:
                    self.pestanas[etapa] = ui.tab(
                        etapa, label=TITULOS[etapa]
                    ).classes("sk-pestana")
            self.acciones = ui.row().classes("items-center justify-end")
        # El contenido se coloca después, dentro de self.paneles
        # "my-auto" centra verticalmente el contenido de la pestaña en el
        # espacio que queda libre (ver recursos/estilos.css)
        self.paneles = ui.tab_panels(
            self.tabs, value="inicio", on_change=self._al_cambiar_pestana
        ).classes("w-full bg-transparent my-auto")
        # Etapa que se veía antes del último cambio de pestaña
        self._actual = "inicio"
        # Qué hacer al salir de "Inicio" y al entrar en "Modelo" (ver
        # ``conectar``)
        self._al_salir_de_inicio = None
        self._al_entrar_en_modelo = None
        # Último modelo cargado de un archivo al que ya se ha llevado al
        # usuario: solo se le lleva a "Modelo" una vez por cada carga.
        self._modelo_cargado = None
        # Lo mismo con el dataset: se lleva al usuario a "Datos" una vez
        # por cada dataset nuevo, no en cada aviso de la sesión
        self._dataset = None
        super().__init__(sesion)

    def conectar(self, al_salir_de_inicio=None, al_entrar_en_modelo=None):
        """Indica qué hacer al salir de "Inicio" (quitar la animación) y al
        entrar en "Modelo" (crear el modelo si falta).

        Se llama después de crear los paneles, así que se aplica ya a la
        etapa que se esté viendo (por ejemplo, al recargar la página).
        """
        self._al_salir_de_inicio = al_salir_de_inicio
        self._al_entrar_en_modelo = al_entrar_en_modelo
        self._al_cambiar_pestana()

    def actualizar(self):
        cargado = self.sesion.modelo_cargado
        self.header.set_value(self.sesion.dataset is not None or cargado)
        disponibles = self.sesion.etapas_disponibles()
        for etapa, pestana in self.pestanas.items():
            pestana.set_visibility(etapa in disponibles)
        dataset = self.sesion.dataset
        dataset_nuevo = dataset is not None and dataset is not self._dataset
        self._dataset = dataset
        if cargado and self.sesion.modelo is not self._modelo_cargado:
            self._modelo_cargado = self.sesion.modelo
            self.paneles.set_value("modelo")
        elif dataset_nuevo:
            self.paneles.set_value("datos")
        elif self.paneles.value not in disponibles:
            self.paneles.set_value(disponibles[-1])

    def _al_cambiar_pestana(self, _evento=None):
        actual = self.paneles.value
        if (
            actual != "inicio"
            and self._al_salir_de_inicio is not None
            and (self._actual == "inicio" or _evento is None)
        ):
            self._al_salir_de_inicio()
        if actual == "modelo" and self._al_entrar_en_modelo is not None:
            self._al_entrar_en_modelo()
        self._actual = actual

    def avanzar_desde(self, etapa):
        """Pasa a la etapa que sigue a ``etapa`` tras aplicarla, si la hay.

        Returns:
            La etapa a la que se ha pasado, o None si no se ha movido.
        """
        siguiente = self.sesion.etapa_tras_aplicar(etapa)
        if siguiente is not None:
            self.paneles.set_value(siguiente)
        return siguiente


def construir_pagina(sesion):
    """Coloca los paneles en la página, en el orden del flujo de trabajo.

    Cada panel se suscribe a la sesión y se actualiza solo: aquí no se
    conectan unos paneles con otros. Solo se les pasa cómo avanzar a la
    etapa siguiente, que es cosa de las pestañas.

    Returns:
        Las ``Pestanas`` de la página.
    """
    aplicar_tema()
    pestanas = Pestanas(sesion)
    avanzar = pestanas.avanzar_desde
    with pestanas.paneles:
        with ui.tab_panel("inicio"):
            inicio = PanelInicio(sesion)
        with ui.tab_panel("datos"):
            datos = PanelDatosSeparacion(sesion, avanzar=avanzar)
        with ui.tab_panel("preprocesado"):
            preprocesado = PanelPreprocesado(sesion, avanzar=avanzar)
        with ui.tab_panel("modelo"), ui.column().classes("w-full gap-4"):
            modelo = PanelModelo(sesion)
            PanelPrediccion(sesion)
    # El panel principal de cada etapa (para los tests)
    pestanas.paneles_etapa = {
        "inicio": inicio,
        "datos": datos,
        "preprocesado": preprocesado,
        "modelo": modelo,
    }
    pestanas.conectar(
        al_salir_de_inicio=inicio.quitar_animacion,
        al_entrar_en_modelo=modelo.al_entrar,
    )
    return pestanas
