"""Tests de la sesión: flujos de ejemplo, errores y casos concretos.

La cascada de pasos, las etapas, el avance, guardar y cargar, los cambios
sin guardar y los avisos los prueba la máquina de estados de
tests/propiedades/test_sesion_estados.py con secuencias aleatorias.

Recogen también las reglas que antes probaba tests/test_estado.py con el
estado antiguo (EstadoApp). La lectura de archivos ya no es de la sesión:
la prueban tests/datos/test_importador.py y tests/gui/test_panel_dataset.py.

    uv run pytest tests/aplicacion/test_sesion.py -v
"""

import json
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from sikorius.aplicacion.sesion import Sesion
from sikorius.dominio.errores import (
    AvisoPreprocesado,
    ErrorImportacion,
    ErrorModelo,
    ErrorPersistencia,
    ErrorPrediccion,
    ErrorPreprocesado,
    ErrorSeleccion,
    ErrorSeparacion,
)
from sikorius.dominio.modelo import metricas_modelo
from sikorius.dominio.preprocesado import ESTRATEGIAS

# =============================================================================
# Utilidades
# =============================================================================


def crear_train():
    """Entrenamiento con un NaN en 'x', una celda en blanco en 'y' y un NaN
    en 'otra', que no se selecciona nunca."""
    return pd.DataFrame(
        {
            "x": [1.0, np.nan, 3.0, 5.0],
            "y": [10.0, 20.0, "  ", 40.0],
            "otra": [np.nan, 1.0, 2.0, 3.0],
        },
        index=[10, 11, 12, 13],
    )


def crear_test():
    """Test con un NaN en 'x' y ninguno en 'y'."""
    return pd.DataFrame(
        {
            "x": [np.nan, 100.0],
            "y": [1.0, 2.0],
            "otra": [np.nan, np.nan],
        },
        index=[20, 21],
    )


def preparar(sesion, train, test, features=("x",), target="y"):
    """Carga train + test como dataset, selecciona y separa con ellos."""
    sesion.cargar_dataset(pd.concat([train, test]), "datos.csv")
    sesion.guardar_seleccion(list(features), target)
    sesion.guardar_separacion(train, test, 20, 42)
    return sesion


@pytest.fixture
def sesion_con_nulos(sesion):
    return preparar(sesion, crear_train(), crear_test())


@pytest.fixture
def sesion_sin_nulos(sesion):
    train = pd.DataFrame({"x": [1.0, 2.0, 3.0], "y": [2.0, 4.0, 6.0]})
    test = pd.DataFrame({"x": [4.0], "y": [8.0]})
    return preparar(sesion, train, test)


# =============================================================================
# Flujos completos (ejemplos)
#
# Las reglas generales (cambiar un paso borra los posteriores, etapas y
# avance entre ellas, guardar y cargar, cambios sin guardar, avisos) las
# prueba con secuencias aleatorias la máquina de estados de
# tests/propiedades/test_sesion_estados.py. Estos dos tests son ejemplos
# legibles del recorrido normal.
# =============================================================================


def test_flujo_completo_crear_guardar_cargar_y_predecir(
    sesion, datos, tmp_path
):
    sesion.cargar_dataset(datos, "datos.csv")
    assert sesion.etapas_disponibles() == ("inicio", "datos")

    sesion.confirmar_y_separar(["x1", "x2"], "y", "20", "42")
    # x1 tiene un valor inexistente: hay que preprocesar antes del modelo
    assert sesion.etapa_tras_aplicar("datos") == "preprocesado"
    assert not sesion.puede_crear_modelo()
    assert sesion.crear_modelo_si_falta() is None

    sesion.aplicar_preprocesado("media")
    assert sesion.etapa_tras_aplicar("preprocesado") == "modelo"
    modelo = sesion.crear_modelo_si_falta()
    assert sesion.crear_modelo_si_falta() is modelo  # no lo rehace
    sesion.guardar_descripcion("Mi modelo")
    assert sesion.hay_cambios_sin_guardar()

    ruta = sesion.guardar_modelo(tmp_path / "modelo.json")
    assert not sesion.hay_cambios_sin_guardar()

    otra = Sesion()
    cargado = otra.cargar_modelo(ruta)
    assert otra.etapas_disponibles() == ("inicio", "modelo")
    assert otra.dataset is None
    assert cargado.descripcion == "Mi modelo"
    assert otra.metricas_modelo() == sesion.metricas_modelo()
    valores = {"x1": "2,5", "x2": "1"}
    assert otra.predecir(valores) == sesion.predecir(valores)
    assert cargado.coeficientes == modelo.coeficientes


def test_flujo_cargar_otro_dataset_empieza_de_nuevo(sesion, datos, tmp_path):
    sesion.cargar_dataset(datos, "datos.csv")
    sesion.confirmar_seleccion(["x1"], "y")
    sesion.separar(30, 7)
    sesion.aplicar_preprocesado("eliminar")
    sesion.crear_modelo()
    sesion.guardar_modelo(tmp_path / "m.json")

    sesion.cargar_dataset(pd.DataFrame({"a": [1, 2]}), "otro.csv")

    assert sesion.seleccion is None
    assert sesion.separacion is None
    assert sesion.preprocesado is None
    assert sesion.modelo is None
    assert sesion.ruta_modelo is None
    assert sesion.etapas_disponibles() == ("inicio", "datos")


def test_sin_valores_faltantes_se_salta_el_preprocesado(sesion):
    """Si las columnas elegidas no tienen valores inexistentes, tras
    "datos" se va directo a "modelo" (aunque "preprocesado" sigue abierta).
    """
    datos = pd.DataFrame(
        {"x": [float(i) for i in range(10)], "y": [2.0 * i for i in range(10)]}
    )
    sesion.cargar_dataset(datos, "limpio.csv")
    assert sesion.etapa_tras_aplicar("datos") is None  # aún sin separar

    sesion.confirmar_y_separar(["x"], "y", 20, 42)

    assert sesion.etapa_tras_aplicar("datos") == "modelo"
    assert "preprocesado" in sesion.etapas_disponibles()


def test_el_salto_mira_solo_las_columnas_elegidas(sesion, datos):
    """x1 tiene un NaN; si no se elige, no hay nada que tratar."""
    sesion.cargar_dataset(datos, "datos.csv")
    sesion.confirmar_y_separar(["x2"], "y", 20, 42)
    assert sesion.etapa_tras_aplicar("datos") == "modelo"


def test_tras_aplicar_no_se_avanza_desde_la_ultima_ni_con_modelo_cargado(
    sesion, tmp_path
):
    sesion_lineal(sesion)
    sesion.crear_modelo()
    assert sesion.etapa_tras_aplicar("modelo") is None
    assert sesion.etapa_tras_aplicar("inicio") is None
    otra = Sesion()
    otra.cargar_modelo(sesion.guardar_modelo(tmp_path / "m.json"))
    assert otra.etapa_tras_aplicar("datos") is None


@pytest.mark.parametrize(
    ("features", "target", "porcentaje", "semilla", "error"),
    [
        ([], "y", "20", "42", ErrorSeleccion),
        (["x1"], None, "20", "42", ErrorSeleccion),
        (["x1"], "y", "abc", "42", ErrorSeparacion),
        (["x1"], "y", "20", "4.5", ErrorSeparacion),
        (["x1"], "y", "99", "42", ErrorSeparacion),  # entrenamiento vacío
    ],
)
def test_confirmar_y_separar_con_error_no_cambia_nada(
    sesion_separada, features, target, porcentaje, semilla, error
):
    seleccion = sesion_separada.seleccion
    separacion = sesion_separada.separacion
    avisos = []
    sesion_separada.al_cambiar(lambda: avisos.append("cambio"))

    with pytest.raises(error):
        sesion_separada.confirmar_y_separar(
            features, target, porcentaje, semilla
        )

    assert sesion_separada.seleccion is seleccion
    assert sesion_separada.separacion is separacion
    assert avisos == []


def test_confirmar_y_separar_sin_dataset(sesion):
    with pytest.raises(ErrorSeleccion, match="Carga primero"):
        sesion.confirmar_y_separar(["x1"], "y", "20", "42")


def test_crear_modelo_si_falta_con_error_no_cambia_nada(sesion):
    sesion_lineal(sesion)
    constante = sesion.separacion.entrenamiento.assign(x1=1.0)
    sesion._separacion = replace(sesion.separacion, entrenamiento=constante)
    with pytest.raises(ErrorModelo, match="modelo único"):
        sesion.crear_modelo_si_falta()
    assert sesion.modelo is None


def test_sesion_nueva_vacia(sesion):
    assert sesion.dataset is None
    assert sesion.seleccion is None
    assert sesion.separacion is None
    assert sesion.preprocesado is None
    assert sesion.modelo is None


def test_guardar_separacion(sesion_con_seleccion):
    entrenamiento = pd.DataFrame({"x1": [1.0], "x2": [2.0], "y": [3.0]})
    test = pd.DataFrame({"x1": [4.0], "x2": [5.0], "y": [6.0]})
    sesion_con_seleccion.guardar_separacion(entrenamiento, test, 25, 7)
    separacion = sesion_con_seleccion.separacion
    assert separacion.entrenamiento is entrenamiento
    assert separacion.test is test
    assert separacion.porcentaje_test == 25
    assert separacion.semilla == 7


# =============================================================================
# Avisos a la interfaz
# =============================================================================


def test_avisa_en_cada_cambio_hasta_cancelar(sesion, datos):
    avisos = []
    cancelar = sesion.al_cambiar(lambda: avisos.append("cambio"))
    sesion.cargar_dataset(datos, "datos.csv")
    cancelar()
    sesion.cargar_dataset(datos, "datos.csv")
    assert len(avisos) == 1


# =============================================================================
# columnas_modelo
# =============================================================================


def test_columnas_entradas_y_salida_al_final(sesion, datos):
    sesion.cargar_dataset(datos, "datos.csv")
    sesion.guardar_seleccion(["x2", "x1"], "y")
    assert sesion.columnas_modelo() == ["x2", "x1", "y"]


def test_columnas_cabeceras_no_texto_usan_la_columna_real(sesion):
    sesion.cargar_dataset(
        pd.DataFrame({2020: [1.0, 2.0], "y": [3.0, 4.0]}), "datos.xlsx"
    )
    sesion.guardar_seleccion(["2020"], "y")
    assert sesion.columnas_modelo() == [2020, "y"]


# =============================================================================
# detectar_nulos
# =============================================================================


def test_detectar_sin_seleccion_ni_separacion(sesion, datos):
    assert sesion.detectar_nulos() is None
    sesion.cargar_dataset(datos, "datos.csv")
    sesion.guardar_seleccion(["x1"], "y")
    assert sesion.detectar_nulos() is None


def test_detectar_con_separacion(sesion_con_nulos):
    assert sesion_con_nulos.detectar_nulos() == {
        "train": {"x": 1, "y": 1},
        "test": {"x": 1, "y": 0},
    }


def test_detectar_revisa_los_conjuntos_preprocesados(sesion_con_nulos):
    sesion_con_nulos.aplicar_preprocesado("media")
    assert sesion_con_nulos.detectar_nulos() == {
        "train": {"x": 0, "y": 0},
        "test": {"x": 0, "y": 0},
    }


# =============================================================================
# aplicar_preprocesado
# =============================================================================


def test_aplicar_sin_seleccion(sesion, datos):
    sesion.cargar_dataset(datos, "datos.csv")
    with pytest.raises(ErrorPreprocesado, match="selección"):
        sesion.aplicar_preprocesado("media")


def test_aplicar_sin_separacion(sesion_con_seleccion):
    with pytest.raises(ErrorPreprocesado, match="Separa"):
        sesion_con_seleccion.aplicar_preprocesado("media")
    assert sesion_con_seleccion.preprocesado is None


def test_aplicar_guarda_el_resultado(sesion_con_nulos):
    resumen = sesion_con_nulos.aplicar_preprocesado("eliminar")
    preprocesado = sesion_con_nulos.preprocesado
    assert preprocesado.estrategia == "eliminar"
    assert preprocesado.resumen == resumen
    assert preprocesado.entrenamiento.index.tolist() == [10, 13]
    assert preprocesado.test.index.tolist() == [21]
    # La separación original no cambia
    assert len(sesion_con_nulos.separacion.entrenamiento) == 4


def test_aplicar_parte_siempre_de_la_separacion(sesion_con_nulos):
    sesion_con_nulos.aplicar_preprocesado("media")
    resumen = sesion_con_nulos.aplicar_preprocesado("eliminar")
    # Si partiera de los datos ya rellenados no eliminaría ninguna fila
    assert resumen["train"]["filas_eliminadas"] == 2
    assert sesion_con_nulos.preprocesado.estrategia == "eliminar"


def test_aplicar_error_conserva_lo_anterior(sesion_con_nulos):
    sesion_con_nulos.aplicar_preprocesado("media")
    anterior = sesion_con_nulos.preprocesado
    avisos = []
    sesion_con_nulos.al_cambiar(lambda: avisos.append("cambio"))
    with pytest.raises(ErrorPreprocesado):
        sesion_con_nulos.aplicar_preprocesado("constante", "abc")
    assert sesion_con_nulos.preprocesado is anterior
    assert avisos == []


def test_aplicar_aviso_no_aplica_nada(sesion):
    train = pd.DataFrame({"x": [np.nan, 2.0], "y": [1.0, np.nan]})
    test = pd.DataFrame({"x": [1.0], "y": [2.0]})
    preparar(sesion, train, test)
    with pytest.raises(AvisoPreprocesado):
        sesion.aplicar_preprocesado("eliminar")
    assert sesion.preprocesado is None


def test_aplicar_con_cabeceras_no_texto(sesion):
    train = pd.DataFrame({2020: [1.0, np.nan, 3.0], "y": [1.0, 2.0, 3.0]})
    test = pd.DataFrame({2020: [4.0], "y": [4.0]})
    preparar(sesion, train, test, features=("2020",))
    sesion.aplicar_preprocesado("media")
    assert sesion.preprocesado.entrenamiento[2020].tolist() == [1.0, 2.0, 3.0]
    assert sesion.puede_crear_modelo()


# =============================================================================
# crear_modelo
# =============================================================================


def datos_lineales(n=20):
    """y = 2*x1 - 3*x2 + 5, sin ruido (un coeficiente es negativo)."""
    x1 = np.arange(n, dtype=float)
    x2 = (np.arange(n, dtype=float) * 7) % 11
    return pd.DataFrame({"x1": x1, "x2": x2, "y": 2 * x1 - 3 * x2 + 5})


def sesion_lineal(sesion, features=("x1", "x2")):
    """Sesión con datos_lineales separados en 15 de entrenamiento y 5 de
    test."""
    df = datos_lineales()
    return preparar(sesion, df.iloc[:15], df.iloc[15:], features)


def test_crear_modelo_solo_usa_el_entrenamiento(sesion):
    df = datos_lineales()
    test = df.iloc[15:].copy()
    test["y"] = test["y"] + 1000  # un test muy distinto no debe influir
    preparar(sesion, df.iloc[:15], test, ("x1", "x2"))
    modelo = sesion.crear_modelo()
    assert modelo.coeficientes == pytest.approx((2.0, -3.0))
    assert modelo.termino_independiente == pytest.approx(5.0)


def test_crear_modelo_usa_el_entrenamiento_preprocesado(sesion_con_nulos):
    sesion_con_nulos.aplicar_preprocesado("eliminar")  # quedan 2 filas
    modelo = sesion_con_nulos.crear_modelo()
    # (1, 10) y (5, 40): pendiente 7.5 y término independiente 2.5
    assert modelo.coeficientes == pytest.approx((7.5,))
    assert modelo.termino_independiente == pytest.approx(2.5)
    # El entrenamiento original conserva su valor inexistente
    assert sesion_con_nulos.separacion.entrenamiento["x"].isna().sum() == 1


def test_crear_modelo_con_cabeceras_no_texto(sesion):
    train = pd.DataFrame({2020: [1.0, 2.0, 3.0], "y": [3.0, 5.0, 7.0]})
    test = pd.DataFrame({2020: [4.0], "y": [9.0]})
    preparar(sesion, train, test, features=("2020",))
    modelo = sesion.crear_modelo()
    assert modelo.features == (2020,)
    assert modelo.coeficientes == pytest.approx((2.0,))


def test_crear_modelo_sin_seleccion(sesion, datos):
    sesion.cargar_dataset(datos, "datos.csv")
    with pytest.raises(ErrorModelo, match="selección"):
        sesion.crear_modelo()


def test_crear_modelo_sin_separacion(sesion_con_seleccion):
    with pytest.raises(ErrorModelo, match="Separa primero"):
        sesion_con_seleccion.crear_modelo()
    assert sesion_con_seleccion.modelo is None


def test_crear_modelo_con_nulos_pide_preprocesar(sesion_con_nulos):
    with pytest.raises(ErrorModelo, match="preprocesado"):
        sesion_con_nulos.crear_modelo()
    assert sesion_con_nulos.modelo is None


def test_crear_modelo_con_columna_de_texto(sesion):
    df = datos_lineales().assign(texto="a")
    preparar(sesion, df.iloc[:15], df.iloc[15:], ("x1", "texto"))
    with pytest.raises(ErrorModelo, match="'texto' no es numérica"):
        sesion.crear_modelo()
    assert sesion.modelo is None


def test_crear_modelo_error_conserva_el_anterior(sesion):
    sesion_lineal(sesion)
    anterior = sesion.crear_modelo()
    constante = sesion.separacion.entrenamiento.assign(x1=1.0)
    sesion._separacion = replace(sesion.separacion, entrenamiento=constante)
    avisos = []
    sesion.al_cambiar(lambda: avisos.append("cambio"))
    with pytest.raises(ErrorModelo, match="modelo único"):
        sesion.crear_modelo()
    assert sesion.modelo is anterior
    assert avisos == []


# =============================================================================
# motivo_no_crear_modelo
# =============================================================================


def test_motivo_segun_lo_que_falta(sesion, datos):
    assert "selección" in sesion.motivo_no_crear_modelo()
    sesion.cargar_dataset(datos, "datos.csv")
    sesion.guardar_seleccion(["x1"], "y")
    assert "Separa primero" in sesion.motivo_no_crear_modelo()


def test_motivo_pide_preprocesar_si_quedan_nulos(sesion_con_nulos):
    assert "inexistentes" in sesion_con_nulos.motivo_no_crear_modelo()
    sesion_con_nulos.aplicar_preprocesado("media")
    assert sesion_con_nulos.motivo_no_crear_modelo() is None


def test_motivo_es_none_si_se_puede_crear(sesion_sin_nulos):
    assert sesion_sin_nulos.motivo_no_crear_modelo() is None
    assert sesion_sin_nulos.puede_crear_modelo()


# =============================================================================
# guardar_descripcion
# =============================================================================


def test_guardar_descripcion_sin_modelo(sesion):
    sesion_lineal(sesion)
    with pytest.raises(ErrorModelo, match="Crea primero"):
        sesion.guardar_descripcion("texto")


def test_si_se_borra_el_modelo_no_se_puede_describir(sesion):
    sesion_lineal(sesion)
    sesion.crear_modelo()
    sesion.guardar_descripcion("texto")
    entrenamiento = sesion.separacion.entrenamiento
    test = sesion.separacion.test
    sesion.guardar_separacion(entrenamiento, test, 20, 1)  # borra el modelo
    with pytest.raises(ErrorModelo):
        sesion.guardar_descripcion("otro")
    assert sesion.modelo is None


# =============================================================================
# guardar_modelo (historia #21)
# =============================================================================


def leer_json(ruta):
    with open(ruta, encoding="utf-8") as archivo:
        return json.load(archivo)


def test_guardar_usa_las_metricas_de_entrenamiento_y_test(sesion, tmp_path):
    sesion_lineal(sesion)
    sesion.crear_modelo()
    entrenamiento, test = sesion.conjuntos_actuales()
    esperadas = metricas_modelo(sesion.modelo, entrenamiento, test)

    datos = leer_json(sesion.guardar_modelo(tmp_path / "m.json"))

    assert datos["metricas"]["entrenamiento"]["ecm"] == pytest.approx(
        esperadas["entrenamiento"]["ecm"], abs=1e-12
    )
    assert datos["metricas"]["test"]["ecm"] == pytest.approx(
        esperadas["test"]["ecm"], abs=1e-12
    )


def test_guardar_sin_modelo(sesion, tmp_path):
    sesion_lineal(sesion)
    with pytest.raises(ErrorPersistencia, match="Crea primero"):
        sesion.guardar_modelo(tmp_path / "m.json")
    assert list(tmp_path.iterdir()) == []


def test_error_al_guardar_no_cambia_la_sesion(sesion, tmp_path):
    sesion_lineal(sesion)
    modelo = sesion.crear_modelo()
    sesion.guardar_modelo(tmp_path / "bueno.json")
    sesion.guardar_descripcion("cambio sin guardar")
    avisos = []
    sesion.al_cambiar(lambda: avisos.append("cambio"))

    with pytest.raises(ErrorPersistencia):
        sesion.guardar_modelo(tmp_path / "no_existe" / "m.json")

    assert sesion.modelo is modelo
    assert sesion.ruta_modelo == str(tmp_path / "bueno.json")
    assert sesion.modelo_sin_guardar
    assert avisos == []


def test_tras_un_error_se_puede_volver_a_guardar(sesion, tmp_path):
    sesion_lineal(sesion)
    sesion.crear_modelo()
    with pytest.raises(ErrorPersistencia):
        sesion.guardar_modelo(tmp_path / "no_existe" / "m.json")
    ruta = sesion.guardar_modelo(tmp_path / "m.json")
    assert ruta.exists()


# =============================================================================
# cargar_modelo (historia #24)
# =============================================================================


def guardar_un_modelo(tmp_path, nombre="modelo.json", descripcion="Mi modelo"):
    """Crea un modelo en otra sesión, lo guarda y devuelve (ruta, sesión)."""
    origen = Sesion()
    sesion_lineal(origen)
    origen.crear_modelo()
    origen.guardar_descripcion(descripcion)
    return origen.guardar_modelo(tmp_path / nombre), origen


def test_error_al_cargar_no_cambia_la_sesion(sesion, tmp_path):
    sesion_lineal(sesion)
    modelo = sesion.crear_modelo()
    dataset = sesion.dataset
    malo = tmp_path / "malo.json"
    malo.write_text("no es json", encoding="utf-8")
    avisos = []
    sesion.al_cambiar(lambda: avisos.append("cambio"))

    with pytest.raises(ErrorPersistencia):
        sesion.cargar_modelo(malo)

    assert sesion.modelo is modelo
    assert sesion.dataset is dataset
    assert sesion.modelo_sin_guardar
    assert not sesion.modelo_cargado
    assert avisos == []


def test_tras_un_error_se_puede_cargar_otro(sesion, tmp_path):
    ruta, _ = guardar_un_modelo(tmp_path)
    with pytest.raises(ErrorPersistencia):
        sesion.cargar_modelo(tmp_path / "no_existe.json")
    sesion.cargar_modelo(ruta)
    assert sesion.modelo_cargado


# =============================================================================
# Operaciones que la GUI delega en la sesión
# =============================================================================


def test_importar_dataset_lee_el_archivo(sesion, tmp_path):
    ruta = tmp_path / "datos.csv"
    ruta.write_text("x,y\n1,2\n3,4\n", encoding="utf-8")
    sesion.importar_dataset(ruta)
    assert list(sesion.dataset.datos.columns) == ["x", "y"]
    assert sesion.dataset.ruta == str(ruta.resolve())


def test_importar_dataset_error_conserva_el_anterior(sesion, datos, tmp_path):
    sesion.cargar_dataset(datos, "datos.csv")
    anterior = sesion.dataset
    with pytest.raises(ErrorImportacion):
        sesion.importar_dataset(tmp_path / "no_existe.csv")
    assert sesion.dataset is anterior


def test_confirmar_seleccion_sin_dataset(sesion):
    with pytest.raises(ErrorSeleccion):
        sesion.confirmar_seleccion(["x1"], "y")


def test_confirmar_seleccion_invalida_no_cambia_nada(sesion_separada):
    seleccion = sesion_separada.seleccion
    separacion = sesion_separada.separacion
    with pytest.raises(ErrorSeleccion):
        sesion_separada.confirmar_seleccion([], "y")
    assert sesion_separada.seleccion is seleccion
    assert sesion_separada.separacion is separacion


def test_separar_sin_seleccion(sesion, datos):
    sesion.cargar_dataset(datos, "datos.csv")
    with pytest.raises(ErrorSeparacion):
        sesion.separar("20", "42")


def test_separar_porcentaje_invalido_no_cambia_nada(sesion_separada):
    separacion = sesion_separada.separacion
    with pytest.raises(ErrorSeparacion):
        sesion_separada.separar("abc", "42")
    assert sesion_separada.separacion is separacion


def test_nulos_originales_sin_separacion(sesion_con_seleccion):
    assert sesion_con_seleccion.detectar_nulos_originales() is None


def test_nulos_originales_no_cambian_al_preprocesar(sesion_con_nulos):
    antes = sesion_con_nulos.detectar_nulos_originales()
    sesion_con_nulos.aplicar_preprocesado(ESTRATEGIAS[0])
    assert sesion_con_nulos.detectar_nulos_originales() == antes
    assert sesion_con_nulos.detectar_nulos() != antes


def test_datos_ajuste_sin_modelo(sesion):
    assert sesion.datos_ajuste() is None


def test_datos_ajuste_del_modelo_actual(sesion):
    sesion_lineal(sesion)
    sesion.crear_modelo()
    datos = sesion.datos_ajuste()
    assert datos["tipo"] == "multiple"
    assert len(datos["entrenamiento"][0]) == 15
    assert len(datos["test"][0]) == 5


# =============================================================================
# Estado de solo lectura, preprocesar y crear, cambios sin guardar
# =============================================================================


@pytest.mark.parametrize(
    "atributo",
    [
        "dataset",
        "seleccion",
        "separacion",
        "preprocesado",
        "modelo",
        "ruta_modelo",
        "modelo_sin_guardar",
    ],
)
def test_el_estado_no_se_puede_cambiar_desde_fuera(sesion, atributo):
    with pytest.raises(AttributeError):
        setattr(sesion, atributo, None)


def test_borrar_desde_un_paso_que_no_existe(sesion):
    with pytest.raises(ValueError):
        sesion._borrar_desde("no_existe")


def test_preprocesar_y_crear_modelo(sesion_con_nulos):
    resumen, error = sesion_con_nulos.preprocesar_y_crear_modelo(
        ESTRATEGIAS[0]
    )
    assert error is None
    assert sesion_con_nulos.preprocesado.resumen == resumen
    assert sesion_con_nulos.modelo is not None


def test_preprocesar_y_crear_modelo_si_el_modelo_falla(sesion_con_nulos):
    """El preprocesado se conserva aunque el modelo no se pueda crear."""
    separacion = sesion_con_nulos.separacion
    constante = separacion.entrenamiento.assign(x=1.0)
    sesion_con_nulos._separacion = replace(separacion, entrenamiento=constante)
    _, error = sesion_con_nulos.preprocesar_y_crear_modelo("media")
    assert isinstance(error, ErrorModelo)
    assert sesion_con_nulos.preprocesado is not None
    assert sesion_con_nulos.modelo is None


# =============================================================================
# predecir
# =============================================================================


def test_predecir_sin_modelo(sesion):
    with pytest.raises(ErrorPrediccion, match="Crea o carga primero"):
        sesion.predecir({"x": "1"})
