"""Panel para crear y evaluar el modelo de regresión lineal.

Junta los botones de crear y guardar, la fórmula, las métricas, el gráfico
del ajuste y la descripción. La fórmula y el gráfico son componentes
(``componentes/formula.py`` y ``componentes/grafico_ajuste.py``).

También muestra un modelo cargado de un archivo: fórmula,
métricas y descripción, pero no el gráfico ni el botón de crear, porque
el archivo no tiene datos.
"""

import math
from pathlib import Path

from nicegui import ui

from sikorius.aplicacion import EXTENSION
from sikorius.dominio.errores import ErrorModelo, ErrorPersistencia
from sikorius.dominio.texto import formatear_numero
from sikorius.gui.avisos import (
    notificar_aviso,
    notificar_error,
    notificar_exito,
)
from sikorius.gui.componentes import dialogo_guardado
from sikorius.gui.componentes.formula import html_formula
from sikorius.gui.componentes.grafico_ajuste import opciones_grafico
from sikorius.gui.paneles.base import Panel
from sikorius.gui.tema import colores_columnas

DECIMALES_METRICAS = 4

AVISO_SIN_DESCRIPCION = (
    "El modelo no tiene descripción. Puedes guardarlo igualmente, pero "
    "después será más difícil saber para qué se creó."
)


def texto_metrica(valor):
    """Ejemplo: "0.9816". Si no se puede calcular, "no calculable"."""
    if math.isnan(valor):
        return "no calculable"
    return formatear_numero(valor, DECIMALES_METRICAS)


def destino_inicial(sesion):
    """Carpeta y nombre que propone el diálogo de guardado.

    - Si el modelo ya se guardó, el mismo archivo (para volver a
      guardarlo hay que confirmar que se sobrescribe).
    - Si no, la carpeta del dataset y "modelo_<nombre del dataset>.json".
    - Sin dataset, la carpeta personal y "modelo.json".

    Returns:
        Tupla (carpeta como ``Path``, nombre del archivo).
    """
    if sesion.ruta_modelo is not None:
        ruta = Path(sesion.ruta_modelo)
        return ruta.parent, ruta.name
    if sesion.dataset is not None:
        ruta = Path(sesion.dataset.ruta)
        return ruta.parent, "modelo_" + ruta.stem + EXTENSION
    return Path.home(), "modelo" + EXTENSION


def texto_estado_guardado(sesion):
    """Si el modelo actual está guardado y dónde, o "" si no hay modelo.

    Ejemplos: "Sin guardar", "Guardado en /ruta/modelo.json" o "Cambios
    sin guardar (guardado antes en /ruta/modelo.json)".
    """
    if sesion.modelo is None:
        return ""
    if sesion.ruta_modelo is None:
        return "Sin guardar"
    if sesion.modelo_sin_guardar:
        return (
            "Cambios sin guardar (guardado antes en %s)" % sesion.ruta_modelo
        )
    return "Guardado en " + sesion.ruta_modelo


def aviso_antes_de_guardar(mod):
    """Aviso del diálogo de guardado si falta la descripción, o None."""
    descripcion = mod.descripcion
    if descripcion is None or descripcion.strip() == "":
        return AVISO_SIN_DESCRIPCION
    return None


class PanelModelo(Panel):
    """Fórmula, métricas, gráfico de ajuste, descripción y guardado.

    No hay botón de crear: el modelo se crea solo al entrar en la etapa
    (``al_entrar``, que llama ``pagina.Pestanas``). Si después cambia un
    paso anterior, la sesión borra el modelo y se vuelve a crear la
    próxima vez que se entra.
    """

    def __init__(self, sesion):
        with ui.card().classes("w-full"):
            ui.label("Modelo").classes("text-lg font-semibold")
            self.aviso = ui.label("").classes("text-sm opacity-70")
            with ui.row().classes("items-center gap-2"):
                self.boton_guardar = ui.button(
                    "Guardar modelo", icon="save", on_click=self.guardar
                ).props("outline")
                self.estado_guardado = ui.label("").classes(
                    "text-sm opacity-70 break-all"
                )

            self.resultados = ui.column().classes("w-full mt-4 gap-6")
            with self.resultados:
                # La fórmula ocupa todo el ancho para que quepa en una línea
                self.formula = ui.html("", sanitize=False).classes(
                    "text-xl text-center w-full break-words"
                )
                # Las métricas en dos tarjetas compactas, una al lado de la
                # otra (Entrenamiento | Test), y debajo el gráfico a todo el
                # ancho. {"entrenamiento": (R², ECM), ...}
                self.metricas = {}
                with ui.row().classes("w-full justify-center no-wrap gap-4"):
                    for clave, titulo in (
                        ("entrenamiento", "Entrenamiento"),
                        ("test", "Test"),
                    ):
                        self.metricas[clave] = self._tarjeta(titulo)
                self.grafico = ui.echart(
                    {"xAxis": {}, "yAxis": {}, "series": []}
                ).classes("w-full h-[600px]")

                self.descripcion = ui.textarea(
                    label="Descripción (opcional)",
                    placeholder="En qué consiste el modelo y para qué se creó",
                    on_change=self._cambiar_descripcion,
                ).classes("w-full")
                self.descripcion.props("autogrow")

        # Modelo que se ve ahora. La sesión avisa también por cambios que
        # no son del modelo (por ejemplo, al guardarlo), y redibujar el
        # gráfico en cada aviso sería lento y no cambiaría nada.
        self._mostrado = None
        # True mientras el diálogo de guardado está abierto: un segundo clic
        # en "Guardar modelo" no abre otro diálogo encima.
        self._guardando = False
        super().__init__(sesion)

    @staticmethod
    def _tarjeta(titulo):
        """Tarjeta con las métricas de un conjunto.

        Returns:
            Tupla (etiqueta del R², etiqueta del ECM) para rellenarlas.
        """
        with (
            ui.card()
            .props("flat bordered")
            .classes(
                "basis-0 grow max-w-xs min-w-0 gap-1 px-4 py-2 bg-white/5"
            )
        ):
            ui.label(titulo).classes("text-base font-semibold text-secondary")
            r2 = PanelModelo._fila_metrica("R²")
            ecm = PanelModelo._fila_metrica("ECM")
        return r2, ecm

    @staticmethod
    def _fila_metrica(nombre):
        """Fila "nombre: valor", compacta.

        Returns:
            La etiqueta del valor, para rellenarla.
        """
        with ui.row().classes("items-baseline no-wrap gap-2 text-lg"):
            ui.label(nombre + ":").classes("font-semibold")
            # break-all: un ECM muy largo parte la línea en vez de salirse
            return ui.label("").classes("font-bold break-all min-w-0")

    def actualizar(self):
        """Explica qué falta si no hay modelo y muestra el que hay."""
        # Con un modelo cargado no hay datos: no falta nada
        motivo = self.sesion.motivo_no_crear_modelo()
        if self.sesion.modelo is None and motivo is not None:
            self.aviso.set_text(motivo)
            self.aviso.set_visibility(True)
        else:
            self.aviso.set_visibility(False)

        if self.sesion.modelo is not None:
            if self.sesion.modelo is not self._mostrado:
                self._mostrar_resultados()
                self._mostrado = self.sesion.modelo
            self.resultados.set_visibility(True)
        else:
            self._mostrado = None
            self.resultados.set_visibility(False)

        if self.sesion.modelo is not None and not self._guardando:
            self.boton_guardar.enable()
        else:
            self.boton_guardar.disable()
        self._mostrar_estado_guardado()

    def _mostrar_estado_guardado(self):
        texto = texto_estado_guardado(self.sesion)
        self.estado_guardado.set_text(texto)
        self.estado_guardado.set_visibility(texto != "")

    def _mostrar_resultados(self):
        """Escribe la fórmula y las métricas y dibuja el gráfico.

        De un modelo cargado no hay gráfico: el archivo no tiene datos.
        """
        mod = self.sesion.modelo
        cargado = self.sesion.modelo_cargado

        # Cada columna con el color que tiene en los selectores y la tabla.
        # Un modelo cargado no tiene dataset: se usan sus propias columnas.
        if cargado:
            columnas = list(mod.features) + [mod.target]
        else:
            columnas = self.sesion.dataset.datos.columns
        colores = colores_columnas(columnas)
        self.formula.set_content(html_formula(mod, colores))

        metricas = self.sesion.metricas_modelo()
        for clave, (r2, ecm) in self.metricas.items():
            r2.set_text(texto_metrica(metricas[clave]["r2"]))
            ecm.set_text(texto_metrica(metricas[clave]["ecm"]))

        # La descripción es del modelo, no del campo: al cambiar de modelo
        # (o al recargar la página) el campo muestra la del modelo actual.
        if self.descripcion.value != mod.descripcion:
            self.descripcion.set_value(mod.descripcion)

        self.grafico.set_visibility(not cargado)
        if cargado:
            return
        datos = self.sesion.datos_ajuste()
        self.grafico.options.update(opciones_grafico(datos))
        self.grafico.update()

    def _cambiar_descripcion(self, evento):
        """Cada cambio del campo se guarda en la descripción del modelo."""
        mod = self.sesion.modelo
        if mod is None or evento.value == mod.descripcion:
            return
        self.sesion.guardar_descripcion(evento.value)
        # La sesión no avisa por la descripción (se escribe letra a letra):
        # el estado de guardado se actualiza aquí.
        self._mostrar_estado_guardado()

    def al_entrar(self):
        """Crea el modelo si todavía no lo hay (``pagina.Pestanas`` lo llama
        cada vez que se entra en la etapa "Modelo").

        Si no se puede ajustar (por ejemplo, una columna de entrada es
        constante), la sesión no cambia y se avisa.

        Returns:
            True si hay modelo al terminar.
        """
        anterior = self.sesion.modelo
        try:
            modelo = self.sesion.crear_modelo_si_falta()
        except ErrorModelo as error:
            notificar_aviso(error)
            return False
        if modelo is not None and modelo is not anterior:
            notificar_exito("Modelo creado correctamente.")
        return modelo is not None

    async def guardar(self):
        """Pide la ruta con el diálogo y guarda el modelo en ella.

        Si el usuario cierra el diálogo no pasa nada. Si el guardado falla
        se muestra el error y se puede volver a intentar.
        """
        if self._guardando:
            return  # ya hay un diálogo de guardado abierto
        mod = self.sesion.modelo
        if mod is None:
            notificar_error("Crea primero el modelo para poder guardarlo.")
            return
        self._guardando = True
        self.boton_guardar.disable()
        try:
            carpeta, nombre = destino_inicial(self.sesion)
            ruta = await dialogo_guardado.elegir_ruta_guardado(
                carpeta, nombre, aviso_antes_de_guardar(mod)
            )
        finally:
            self._guardando = False
            self.actualizar()
        if ruta is None:
            return  # el usuario cerró el diálogo: no se guarda nada
        if self.sesion.modelo is not mod:
            # Desde otra pestaña se puede cambiar o borrar el modelo con el
            # diálogo abierto: no se guarda uno distinto del que se veía.
            notificar_error(
                "El modelo ha cambiado mientras elegías el archivo. "
                "Revísalo y vuelve a guardarlo."
            )
            return
        try:
            guardada = self.sesion.guardar_modelo(ruta)
        except ErrorPersistencia as error:
            notificar_error(error)
            return
        notificar_exito("Modelo guardado en " + str(guardada))
