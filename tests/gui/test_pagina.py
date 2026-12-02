"""Pruebas de los paneles trabajando juntos, sin servidor.

Los paneles no se llaman entre ellos: cada uno está suscrito a la sesión.
Estos tests montan todos los paneles sobre la misma sesión y comprueban
que, al cambiar un paso, los demás se actualizan solos (antes eso dependía
de callbacks como ``al_separar`` o ``al_aplicar``).

uv run pytest tests/gui/test_pagina.py -v
"""

import html
import re

import numpy as np
import pandas as pd
import pytest
from nicegui import ui

from sikorius.aplicacion.sesion import Sesion
from sikorius.dominio.separacion import separar_datos
from sikorius.gui.componentes.selectores import plantilla_chip
from sikorius.gui.componentes.tabla_datos import TablaDatos, dataframe_a_tabla
from sikorius.gui.pagina import TITULOS, Pestanas, construir_pagina
from sikorius.gui.paneles import panel_inicio
from sikorius.gui.paneles.panel_columnas import PanelColumnas
from sikorius.gui.paneles.panel_dataset import PanelDataset, alto_tabla
from sikorius.gui.paneles.panel_datos_separacion import PanelDatosSeparacion
from sikorius.gui.paneles.panel_inicio import PanelInicio
from sikorius.gui.paneles.panel_modelo import PanelModelo
from sikorius.gui.paneles.panel_prediccion import PanelPrediccion
from sikorius.gui.paneles.panel_preprocesado import PanelPreprocesado
from sikorius.gui.paneles.panel_separacion import PanelSeparacion
from sikorius.gui.tema import PALETA_COLUMNAS, colores_columnas, tinte


@pytest.fixture(autouse=True)
def sin_avisos(monkeypatch):
    """Los ui.notify no se muestran: solo interesan los paneles."""
    monkeypatch.setattr(ui, "notify", lambda *args, **kwargs: None)


class Pagina:
    """Los mismos paneles que coloca construir_pagina, a mano para poder
    mirarlos desde el test."""

    def __init__(self, sesion):
        self.datos = PanelDatosSeparacion(sesion)
        self.dataset = self.datos.dataset
        self.columnas = self.datos.columnas
        self.separacion = self.datos.separacion
        self.preprocesado = PanelPreprocesado(sesion)


def test_construir_pagina_deja_los_botones_sin_mayusculas(sesion_separada):
    construir_pagina(sesion_separada)
    assert ui.button("Prueba").props.get("no-caps") is True


def test_construir_pagina_no_falla_y_se_puede_repetir(sesion_separada):
    """Abrir dos pestañas (o recargar) sobre la misma sesión."""
    construir_pagina(sesion_separada)
    construir_pagina(sesion_separada)
    # La sesión avisa a los paneles de las dos páginas sin fallar
    sesion_separada.aplicar_preprocesado("media")
    assert sesion_separada.preprocesado.estrategia == "media"


def test_todo_el_flujo_sin_conectar_paneles(sesion, datos):
    pagina = Pagina(sesion)

    # Cargar: se llenan los selectores y se puede rellenar la separación
    sesion.cargar_dataset(datos, "datos.csv")
    assert pagina.columnas.features.columnas == ["x1", "x2", "y"]
    assert pagina.separacion.entrada_porcentaje.enabled
    assert not pagina.preprocesado.tabla.visible

    # Confirmar y separar: el preprocesado detecta los nulos sin que nadie
    # lo llame
    pagina.columnas.features.selector.set_value(["x1", "x2"])
    pagina.columnas.target.selector.set_value("y")
    pagina.datos.aplicar()
    assert pagina.preprocesado.tabla.visible
    assert pagina.preprocesado.controles.visible

    # Aplicar: ya se podría crear el modelo
    pagina.preprocesado.estrategia.set_value("media")
    pagina.preprocesado.aplicar()
    assert sesion.puede_crear_modelo()


# =============================================================================
# Pestañas con desbloqueo progresivo
# =============================================================================


def pestanas_activas(pestanas):
    return [e for e, p in pestanas.pestanas.items() if p.visible]


def test_pestanas_al_empezar_solo_inicio(sesion):
    pestanas = Pestanas(sesion)
    assert pestanas_activas(pestanas) == ["inicio"]
    assert pestanas.paneles.value == "inicio"


def test_las_pestanas_van_en_el_centro_de_la_barra(sesion):
    pestanas = Pestanas(sesion)
    barra = pestanas.tabs.parent_slot.parent
    assert "sk-barra" in barra.classes
    # nombre | pestañas | acciones: las pestañas son la columna del medio
    hijos = list(barra)
    assert len(hijos) == 3
    assert hijos[1] is pestanas.tabs
    assert hijos[2] is pestanas.acciones


def test_inicio_va_a_la_izquierda_de_datos():
    assert list(TITULOS)[:2] == ["inicio", "datos"]
    assert TITULOS["inicio"] == "Inicio"


def test_al_subir_un_dataset_se_pasa_a_datos(sesion, datos):
    pestanas = Pestanas(sesion)

    sesion.cargar_dataset(datos, "datos.csv")

    assert pestanas.paneles.value == "datos"


def test_el_usuario_puede_volver_al_inicio_con_dataset(sesion, datos):
    pestanas = Pestanas(sesion)
    sesion.cargar_dataset(datos, "datos.csv")
    pestanas.paneles.set_value("inicio")

    # Los pasos siguientes avisan a los paneles: no se vuelve a saltar
    sesion.guardar_seleccion(["x1", "x2"], "y")

    assert pestanas.paneles.value == "inicio"
    assert "inicio" in pestanas_activas(pestanas)


def test_las_pestanas_bloqueadas_no_se_ven_y_se_animan(sesion):
    pestanas = Pestanas(sesion)
    assert not pestanas.pestanas["modelo"].visible
    for pestana in pestanas.pestanas.values():
        assert "sk-pestana" in pestana.classes


def test_pestanas_se_desbloquean_con_el_flujo(sesion, datos):
    pestanas = Pestanas(sesion)
    sesion.cargar_dataset(datos, "datos.csv")
    assert pestanas_activas(pestanas) == ["inicio", "datos"]
    sesion.guardar_seleccion(["x1", "x2"], "y")
    entrenamiento, test = separar_datos(sesion.dataset.datos, 20, 42)
    sesion.guardar_separacion(entrenamiento, test, 20, 42)
    assert pestanas_activas(pestanas) == ["inicio", "datos", "preprocesado"]
    sesion.aplicar_preprocesado("media")
    assert pestanas_activas(pestanas) == list(TITULOS)


def test_pestanas_si_se_cierra_la_que_se_ve_se_va_a_la_ultima_abierta(
    sesion_separada,
):
    sesion_separada.aplicar_preprocesado("media")
    pestanas = Pestanas(sesion_separada)
    pestanas.paneles.set_value("modelo")

    # Otra selección borra la separación: se cierran preprocesado y modelo
    sesion_separada.guardar_seleccion(["x1"], "y")

    assert pestanas.paneles.value == "datos"


def test_pestanas_no_mueven_al_usuario_si_su_pestana_sigue_abierta(
    sesion_separada,
):
    pestanas = Pestanas(sesion_separada)
    pestanas.paneles.set_value("preprocesado")

    sesion_separada.aplicar_preprocesado("media")

    assert pestanas.paneles.value == "preprocesado"


# =============================================================================
# Pantalla de inicio
# =============================================================================


def test_el_inicio_tiene_subir_dataset(sesion):
    panel = PanelInicio(sesion)
    assert panel.boton_cargar.text == "Subir dataset"


def test_sin_dataset_la_tabla_no_se_ve(sesion):
    panel = PanelDataset(sesion)
    assert not panel.contenido.visible


def test_al_cargar_un_dataset_se_ve_la_tabla(sesion, datos):
    panel = PanelDataset(sesion)

    sesion.cargar_dataset(datos, "datos.csv")

    assert panel.contenido.visible
    assert panel.etiqueta_resumen.text == "10 filas y 3 columnas"
    assert len(panel.tabla.tabla.rows) == 10


def test_el_logo_se_incrusta_con_su_animacion(sesion):
    panel = PanelInicio(sesion)
    html = [e for e in panel.contenido if isinstance(e, ui.html)]
    assert len(html) == 1
    assert "<svg" in html[0].content
    assert "sk-morado" in html[0].content


# =============================================================================
# Barra superior y tamaño de la tabla
# =============================================================================


def test_la_barra_no_se_ve_en_la_pantalla_de_inicio(sesion, datos):
    pestanas = Pestanas(sesion)
    assert not pestanas.header.value

    sesion.cargar_dataset(datos, "datos.csv")

    assert pestanas.header.value


def test_la_tabla_pequena_no_deja_hueco_debajo():
    # 10 filas + cabecera: 11 * 28.5 = 313.5 px, más los bordes
    assert alto_tabla(10) == "min(70vh, 317px)"


def test_la_tabla_grande_se_limita_al_70_por_ciento_de_la_pantalla():
    assert alto_tabla(20000).startswith("min(70vh, ")


# =============================================================================
# Tabla visual: títulos de columna y alineación
# =============================================================================


def test_la_tabla_muestra_el_nombre_original_de_cada_columna():
    df = pd.DataFrame({"metros_cuadrados": [1.0], "precio": [2.0]})

    columnas, filas = dataframe_a_tabla(df)

    # La cabecera lleva el nombre tal cual viene en el dataset
    assert [c["label"] for c in columnas] == ["metros_cuadrados", "precio"]
    assert [c["real"] for c in columnas] == ["metros_cuadrados", "precio"]
    # Los datos siguen enlazados por la clave interna, no por el título
    assert filas[0]["c0"] == 1.0
    assert filas[0]["c1"] == 2.0


def test_los_datos_de_la_tabla_van_centrados():
    columnas, _ = dataframe_a_tabla(pd.DataFrame({"a": [1], "b": ["x"]}))
    assert [c["align"] for c in columnas] == ["center", "center"]


# =============================================================================
# Color por columna elegida
# =============================================================================


def test_cada_columna_tiene_su_color_segun_su_posicion():
    colores = colores_columnas(["a", "b", "c"])
    assert colores == {
        "a": PALETA_COLUMNAS[0],
        "b": PALETA_COLUMNAS[1],
        "c": PALETA_COLUMNAS[2],
    }


def test_si_hay_mas_columnas_que_colores_se_repiten():
    nombres = [str(i) for i in range(len(PALETA_COLUMNAS) + 1)]
    colores = colores_columnas(nombres)
    assert colores[nombres[-1]] == PALETA_COLUMNAS[0]


def test_la_paleta_no_repite_colores():
    assert len(set(PALETA_COLUMNAS)) == len(PALETA_COLUMNAS)


def test_el_chip_usa_el_color_de_su_columna_y_escapa_los_nombres():
    plantilla = plantilla_chip({'hab"s': "#38bdf8"}, True)
    assert "#38bdf8" in plantilla
    assert 'hab"s' not in plantilla  # las comillas van escapadas
    assert "removable" in plantilla


def test_tinte_pasa_de_hex_a_rgba():
    assert tinte("#38bdf8", 0.2) == "rgba(56, 189, 248, 0.2)"


def test_la_tabla_tine_solo_las_columnas_indicadas(datos):
    tabla = TablaDatos()
    tabla.mostrar(datos)
    tabla.colorear({"x2": "#38bdf8"})
    por_nombre = {c["real"]: c for c in tabla.tabla.columns}
    assert "rgba(56, 189, 248" in por_nombre["x2"]["style"]
    assert por_nombre["x2"]["color"] == "#38bdf8"
    assert "style" not in por_nombre["x1"]
    tabla.colorear({})
    assert all("style" not in c for c in tabla.tabla.columns)


def colores_de_la_tabla(panel):
    """{columna: color} de las columnas teñidas de la tabla de datos."""
    return {
        c["real"]: c["color"]
        for c in panel.tabla.tabla.columns
        if "color" in c
    }


def test_la_tabla_de_datos_tine_las_columnas_confirmadas(sesion, datos):
    panel = PanelDataset(sesion)
    sesion.cargar_dataset(datos, "datos.csv")
    assert colores_de_la_tabla(panel) == {}

    sesion.guardar_seleccion(["x1", "x2"], "y")

    colores = colores_columnas(datos.columns)
    assert colores_de_la_tabla(panel) == colores


def test_la_tabla_de_datos_solo_tine_lo_elegido(sesion, datos):
    panel = PanelDataset(sesion)
    sesion.cargar_dataset(datos, "datos.csv")
    sesion.guardar_seleccion(["x2"], "y")
    assert set(colores_de_la_tabla(panel)) == {"x2", "y"}


def test_la_tabla_no_se_vuelve_a_enviar_si_los_colores_no_cambian(
    sesion, datos
):
    panel = PanelDataset(sesion)
    sesion.cargar_dataset(datos, "datos.csv")
    sesion.guardar_seleccion(["x1"], "y")
    columnas = panel.tabla.tabla.columns

    sesion._avisar()  # un aviso cualquiera de la sesión

    assert panel.tabla.tabla.columns is columnas


# =============================================================================
# Modelo cargado de un archivo (historia #24)
# =============================================================================


def guardar_modelo_de(sesion_separada, ruta):
    sesion_separada.aplicar_preprocesado("media")
    sesion_separada.crear_modelo()
    return sesion_separada.guardar_modelo(ruta)


def test_al_cargar_un_modelo_solo_quedan_inicio_y_modelo(
    sesion, sesion_separada, tmp_path
):
    ruta = guardar_modelo_de(sesion_separada, tmp_path / "m.json")
    pestanas = Pestanas(sesion)

    sesion.cargar_modelo(ruta)

    assert pestanas_activas(pestanas) == ["inicio", "modelo"]
    assert pestanas.paneles.value == "modelo"
    assert pestanas.header.value


def test_con_datos_cargar_un_modelo_oculta_las_secciones_de_datos(
    sesion_separada, tmp_path
):
    ruta = guardar_modelo_de(sesion_separada, tmp_path / "m.json")
    pestanas = Pestanas(sesion_separada)
    pestanas.paneles.set_value("datos")

    sesion_separada.cargar_modelo(ruta)

    assert pestanas_activas(pestanas) == ["inicio", "modelo"]
    assert pestanas.paneles.value == "modelo"


def test_tras_cargar_el_usuario_puede_volver_al_inicio(
    sesion, sesion_separada, tmp_path
):
    ruta = guardar_modelo_de(sesion_separada, tmp_path / "m.json")
    pestanas = Pestanas(sesion)
    sesion.cargar_modelo(ruta)
    pestanas.paneles.set_value("inicio")

    # Guardar el modelo avisa a los paneles: no se vuelve a saltar
    sesion.guardar_modelo(tmp_path / "copia.json")

    assert pestanas.paneles.value == "inicio"


def test_cargar_un_dataset_vuelve_a_mostrar_las_secciones(
    sesion, sesion_separada, tmp_path, datos
):
    sesion.cargar_modelo(
        guardar_modelo_de(sesion_separada, tmp_path / "m.json")
    )
    pestanas = Pestanas(sesion)
    panel = PanelDataset(sesion)

    sesion.cargar_dataset(datos, "datos.csv")

    assert pestanas_activas(pestanas) == ["inicio", "datos"]
    assert pestanas.paneles.value == "datos"
    assert panel.contenido.visible


def test_construir_pagina_con_modelo_cargado(
    sesion, sesion_separada, tmp_path
):
    sesion.cargar_modelo(
        guardar_modelo_de(sesion_separada, tmp_path / "m.json")
    )
    construir_pagina(sesion)
    sesion.guardar_descripcion("Otra")
    assert sesion.modelo_sin_guardar


# =============================================================================
# Navegación: el último botón de cada etapa aplica y avanza (sin
# "Continuar"); "Preprocesado" se salta si no hay nada que tratar; el
# modelo se crea solo al entrar en "Modelo"
# =============================================================================


@pytest.fixture
def avisos(monkeypatch):
    """Recoge los ui.notify (mensaje, tipo) en lugar de mostrarlos."""
    lista = []

    def anotar(mensaje, **kw):
        lista.append((mensaje, kw.get("type")))

    monkeypatch.setattr(ui, "notify", anotar)
    return lista


def botones(pestanas, texto):
    """Botones con ese texto dentro de las pestañas de la página."""
    return [
        e
        for e in pestanas.paneles.descendants()
        if isinstance(e, ui.button) and e.text == texto
    ]


def pulsar(pestanas, etapa):
    """Pulsa el último botón de la etapa, como haría el usuario."""
    boton = pestanas.paneles_etapa[etapa].boton
    for oyente in boton._event_listeners.values():
        if oyente.type == "click":
            oyente.handler(None)


def elegir_columnas(pestanas, features, target):
    """Marca las columnas en los selectores de la etapa de datos."""
    columnas = pestanas.paneles_etapa["datos"].columnas
    columnas.features.selector.set_value(features)
    columnas.target.selector.set_value(target)


def sin_nulos():
    return pd.DataFrame(
        {"x": [float(i) for i in range(10)], "y": [2.0 * i for i in range(10)]}
    )


def test_no_hay_boton_continuar(sesion, datos):
    sesion.cargar_dataset(datos, "datos.csv")
    pestanas = construir_pagina(sesion)
    assert botones(pestanas, "Continuar") == []
    assert botones(pestanas, "Crear modelo") == []
    assert not hasattr(pestanas, "boton_continuar")


def test_sin_valores_faltantes_se_salta_preprocesado(sesion, avisos):
    """Al aplicar "Datos y separación" sin valores que tratar se va directo
    a "Modelo" y el modelo ya está creado al entrar."""
    sesion.cargar_dataset(sin_nulos(), "limpio.csv")
    pestanas = construir_pagina(sesion)
    elegir_columnas(pestanas, ["x"], "y")

    pulsar(pestanas, "datos")

    assert pestanas.paneles.value == "modelo"
    assert sesion.modelo is not None
    assert ("Modelo creado correctamente.", "positive") in avisos
    # "Preprocesado" se salta, pero sigue abierta y se puede entrar a mano
    assert pestanas.pestanas["preprocesado"].visible
    pestanas.paneles.set_value("preprocesado")
    assert pestanas.paneles.value == "preprocesado"


def test_con_valores_faltantes_se_pasa_por_preprocesado(sesion, datos, avisos):
    sesion.cargar_dataset(datos, "datos.csv")  # x1 tiene un NaN
    pestanas = construir_pagina(sesion)
    elegir_columnas(pestanas, ["x1", "x2"], "y")

    pulsar(pestanas, "datos")

    assert pestanas.paneles.value == "preprocesado"
    assert sesion.modelo is None

    pulsar(pestanas, "preprocesado")

    assert pestanas.paneles.value == "modelo"
    assert sesion.modelo is not None


def test_si_la_accion_falla_no_se_avanza(sesion, datos, avisos):
    sesion.cargar_dataset(datos, "datos.csv")
    pestanas = construir_pagina(sesion)
    elegir_columnas(pestanas, [], None)  # sin columnas

    pulsar(pestanas, "datos")

    assert pestanas.paneles.value == "datos"
    mensaje, tipo = avisos[-1]
    assert tipo == "warning"
    assert "Falta seleccionar" in mensaje
    assert sesion.seleccion is None


def test_si_el_preprocesado_falla_no_se_avanza(sesion, datos, avisos):
    sesion.cargar_dataset(datos, "datos.csv")
    pestanas = construir_pagina(sesion)
    elegir_columnas(pestanas, ["x1", "x2"], "y")
    pulsar(pestanas, "datos")
    # Constante sin escribir el valor
    pestanas.paneles_etapa["preprocesado"].estrategia.set_value("constante")

    pulsar(pestanas, "preprocesado")

    assert pestanas.paneles.value == "preprocesado"
    assert avisos[-1][1] == "warning"
    assert sesion.modelo is None


def test_al_volver_a_modelo_tras_cambiar_datos_se_rehace(sesion, avisos):
    sesion.cargar_dataset(sin_nulos(), "limpio.csv")
    pestanas = construir_pagina(sesion)
    elegir_columnas(pestanas, ["x"], "y")
    pulsar(pestanas, "datos")
    anterior = sesion.modelo

    # Otra separación: el modelo anterior ya no vale
    pestanas.paneles.set_value("datos")
    sesion.separar("30", "1")
    assert sesion.modelo is None

    pestanas.paneles.set_value("modelo")

    assert sesion.modelo is not None
    assert sesion.modelo is not anterior


def test_entrar_en_modelo_sin_cambios_no_lo_rehace(sesion, avisos):
    sesion.cargar_dataset(sin_nulos(), "limpio.csv")
    pestanas = construir_pagina(sesion)
    elegir_columnas(pestanas, ["x"], "y")
    pulsar(pestanas, "datos")
    modelo = sesion.modelo

    pestanas.paneles.set_value("datos")
    pestanas.paneles.set_value("modelo")

    assert sesion.modelo is modelo


def test_si_el_modelo_no_se_puede_crear_al_entrar_avisa(sesion, avisos):
    """Con una entrada constante no hay modelo único: se avisa y no hay
    resultados."""
    datos = sin_nulos().assign(x=1.0)
    sesion.cargar_dataset(datos, "constante.csv")
    pestanas = construir_pagina(sesion)
    elegir_columnas(pestanas, ["x"], "y")

    pulsar(pestanas, "datos")

    assert sesion.modelo is None
    mensaje, tipo = avisos[-1]
    assert tipo == "warning"
    assert "modelo único" in mensaje


def test_la_pestana_activa_lleva_fondo_de_acento(sesion):
    pestanas = Pestanas(sesion)
    assert pestanas.tabs.props["active-bg-color"] == "accent"
    assert pestanas.tabs.props["indicator-color"] == "transparent"
    assert pestanas.tabs.props["active-color"] == "dark"


def test_la_etapa_datos_junta_datos_y_separacion():
    assert TITULOS["datos"] == "Datos y separacion"
    assert "variables" not in TITULOS


# =============================================================================
# Animación del inicio: solo la primera vez por ejecución
# =============================================================================


@pytest.fixture
def ejecucion_nueva():
    """Como si la aplicación se acabara de abrir (y al terminar, igual)."""
    panel_inicio.olvidar_animacion()
    yield
    panel_inicio.olvidar_animacion()


def test_la_primera_vez_el_inicio_sale_animado(sesion, ejecucion_nueva):
    inicio = PanelInicio(sesion)
    assert inicio.animado
    assert not panel_inicio.animacion_vista()


def test_al_volver_al_inicio_ya_no_sale_animado(
    sesion, datos, ejecucion_nueva
):
    pestanas = construir_pagina(sesion)
    assert pestanas.paneles.value == "inicio"
    assert pestanas.paneles_etapa["inicio"].animado
    assert not panel_inicio.animacion_vista()

    sesion.cargar_dataset(datos, "datos.csv")  # se pasa a "datos"
    pestanas.paneles.set_value("inicio")  # y se vuelve

    assert panel_inicio.animacion_vista()
    assert not pestanas.paneles_etapa["inicio"].animado


def test_al_recargar_la_pagina_el_inicio_no_se_anima(sesion, ejecucion_nueva):
    primera = PanelInicio(sesion)
    primera.quitar_animacion()  # el usuario ya ha salido del inicio

    despues = PanelInicio(Sesion())  # F5 u otra pestaña, misma ejecución

    assert not despues.animado


def test_al_abrir_otra_vez_la_aplicacion_se_anima(sesion, ejecucion_nueva):
    PanelInicio(sesion).quitar_animacion()
    panel_inicio.olvidar_animacion()  # se cierra y se vuelve a abrir
    assert PanelInicio(Sesion()).animado


def test_el_css_quita_la_animacion_con_la_clase():
    from sikorius.gui.tema import CARPETA_RECURSOS

    css = (CARPETA_RECURSOS / "estilos.css").read_text(encoding="utf-8")
    for regla in (
        ".sk-sin-animacion .sk-aparecer",
        ".sk-sin-animacion .sk-letra",
        ".sk-sin-animacion .sk-cursor",
    ):
        assert regla in css


# =============================================================================
# Al recargar la página (F5), cada panel muestra lo que ya hay en la sesión
#
# Recargar crea los paneles de nuevo sobre la misma sesión: cada caso hace
# unos pasos en la sesión, crea el panel después y mira lo que enseña.
# =============================================================================


def datos_lineales():
    """y = 2*x1 - 3*x2 + 5, sin ruido, con un valor inexistente en x1."""
    x1 = np.arange(20, dtype=float)
    x2 = (np.arange(20, dtype=float) * 7) % 11
    df = pd.DataFrame({"x1": x1, "x2": x2, "y": 2 * x1 - 3 * x2 + 5})
    df.loc[3, "x1"] = np.nan
    return df


def sesion_con_modelo(sesion):
    """Todos los pasos hechos; eliminar la fila con el hueco deja el ajuste
    exacto."""
    sesion.cargar_dataset(datos_lineales(), "datos.csv")
    sesion.confirmar_seleccion(["x1", "x2"], "y")
    sesion.separar("20", "42")
    sesion.aplicar_preprocesado("eliminar")
    sesion.crear_modelo()
    return sesion


def formula_visible(panel):
    """Fórmula del panel sin las etiquetas HTML y con espacios normales."""
    texto = re.sub("<[^>]+>", "", panel.formula.content)
    return html.unescape(texto).replace("\u00a0", " ")


def recargar_dataset(sesion, datos, tmp_path):
    sesion.cargar_dataset(datos, "datos.csv")
    sesion.guardar_seleccion(["x1"], "y")
    panel = PanelDataset(sesion)
    assert panel.contenido.visible
    assert panel.etiqueta_resumen.text == "10 filas y 3 columnas"
    assert len(panel.tabla.tabla.rows) == 10
    # La tabla ya sale teñida con las columnas elegidas
    assert set(colores_de_la_tabla(panel)) == {"x1", "y"}


def recargar_pestanas_con_dataset(sesion, datos, tmp_path):
    sesion.cargar_dataset(datos, "datos.csv")
    assert Pestanas(sesion).paneles.value == "datos"


def recargar_columnas(sesion, datos, tmp_path):
    sesion.cargar_dataset(datos, "datos.csv")
    sesion.confirmar_seleccion(["x1", "x2"], "y")
    panel = PanelColumnas(sesion)
    assert panel.features.obtener_seleccion() == ["x1", "x2"]
    assert panel.target.obtener_seleccion() == "y"
    assert panel.etiqueta_seleccion.text == "Entrada: x1, x2 | Salida: y"
    # El selector de la salida sigue sin las columnas de entrada
    assert panel.target.selector.options == ["y"]


def recargar_separacion(sesion, datos, tmp_path):
    sesion.cargar_dataset(datos, "datos.csv")
    sesion.confirmar_seleccion(["x1"], "y")
    sesion.separar("35", "7")
    panel = PanelSeparacion(sesion)
    assert panel.entrada_porcentaje.value == "35"
    assert panel.entrada_semilla.value == "7"
    assert panel.etiqueta_entrenamiento.text == "Entrenamiento: 65 %"
    assert (
        panel.etiqueta_resultado.text
        == "Entrenamiento: 6 filas | Test: 4 filas"
    )


def recargar_separacion_con_decimales(sesion, datos, tmp_path):
    sesion.cargar_dataset(datos, "datos.csv")
    sesion.confirmar_seleccion(["x1"], "y")
    sesion.separar("12,5", "3")
    panel = PanelSeparacion(sesion)
    assert panel.entrada_porcentaje.value == "12.5"
    assert panel.etiqueta_entrenamiento.text == "Entrenamiento: 87.5 %"


def recargar_preprocesado(sesion, datos, tmp_path):
    sesion.cargar_dataset(datos, "datos.csv")
    sesion.confirmar_seleccion(["x1"], "y")
    sesion.separar("20", "42")
    sesion.aplicar_preprocesado("mediana")
    panel = PanelPreprocesado(sesion)
    assert panel.estrategia.value == "mediana"
    assert panel.aplicado.text == (
        "Aplicado: Rellenar con la mediana (de entrenamiento)"
    )


def recargar_modelo(sesion, datos, tmp_path):
    sesion_con_modelo(sesion)
    sesion.guardar_descripcion("Descripción guardada")
    panel = PanelModelo(sesion)
    assert panel.resultados.visible
    assert formula_visible(panel) == "y = 2.0000 · x1 − 3.0000 · x2 + 5.0000"
    assert panel.descripcion.value == "Descripción guardada"
    assert panel.boton_guardar.enabled


def recargar_prediccion(sesion, datos, tmp_path):
    sesion_con_modelo(sesion)
    PanelPrediccion(sesion)
    despues = PanelPrediccion(sesion)
    assert despues.tarjeta.visible
    assert list(despues.campos) == ["x1", "x2"]


def recargar_pestanas_con_modelo_cargado(sesion, datos, tmp_path):
    origen = sesion_con_modelo(type(sesion)())
    sesion.cargar_modelo(origen.guardar_modelo(tmp_path / "m.json"))
    pestanas = Pestanas(sesion)
    assert pestanas.paneles.value == "modelo"
    assert pestanas.header.value


@pytest.mark.parametrize(
    "recargar",
    [
        recargar_dataset,
        recargar_pestanas_con_dataset,
        recargar_columnas,
        recargar_separacion,
        recargar_separacion_con_decimales,
        recargar_preprocesado,
        recargar_modelo,
        recargar_prediccion,
        recargar_pestanas_con_modelo_cargado,
    ],
    ids=lambda funcion: funcion.__name__.removeprefix("recargar_"),
)
def test_al_recargar_la_pagina_cada_panel_muestra_la_sesion(
    sesion, datos, tmp_path, recargar
):
    recargar(sesion, datos, tmp_path)


# =============================================================================
# Al cargar otro dataset, cada panel se vacía (la sesión ya ha borrado los
# pasos: la máquina de estados de tests/propiedades lo comprueba)
# =============================================================================

OTRO = pd.DataFrame({"a": [1.0, 3.0], "b": [2.0, 4.0]})


def otro_dataset_en_la_tabla(panel):
    assert panel.contenido.visible
    assert panel.boton_otro.text == "Cargar otro"
    assert panel.etiqueta_resumen.text == "2 filas y 2 columnas"
    assert colores_de_la_tabla(panel) == {}


def otro_dataset_en_columnas(panel):
    assert panel.features.selector.options == ["a", "b"]
    assert panel.features.obtener_seleccion() == []
    assert panel.target.obtener_seleccion() is None
    assert panel.etiqueta_seleccion.text == ""


def otro_dataset_en_separacion(panel):
    assert panel.etiqueta_resultado.text == ""
    # Los campos se quedan listos para separar el dataset nuevo
    assert panel.entrada_porcentaje.enabled


def otro_dataset_en_preprocesado(panel):
    assert "Separa primero" in panel.aviso.text
    assert not panel.tabla.visible
    assert not panel.controles.visible


def otro_dataset_en_modelo(panel):
    assert not panel.resultados.visible
    assert "selección" in panel.aviso.text


def otro_dataset_en_prediccion(panel):
    assert not panel.tarjeta.visible
    assert panel.campos == {}


@pytest.mark.parametrize(
    ("clase", "comprobar"),
    [
        (PanelDataset, otro_dataset_en_la_tabla),
        (PanelColumnas, otro_dataset_en_columnas),
        (PanelSeparacion, otro_dataset_en_separacion),
        (PanelPreprocesado, otro_dataset_en_preprocesado),
        (PanelModelo, otro_dataset_en_modelo),
        (PanelPrediccion, otro_dataset_en_prediccion),
    ],
    ids=lambda valor: getattr(valor, "__name__", ""),
)
def test_al_cargar_otro_dataset_cada_panel_se_vacia(sesion, clase, comprobar):
    sesion_con_modelo(sesion)
    panel = clase(sesion)

    sesion.cargar_dataset(OTRO.copy(), "otro.csv")

    comprobar(panel)
