"""Historia #41: separación en entrenamiento y test (CP-22 a CP-34)."""

import pytest

from funcionales.sikorius_ui import E1, E2, PESTANA_DATOS, S


def preparar(ui):
    """Carga D-1 y elige las columnas, sin pulsar todavía el botón."""
    ui.cargar_d1()
    ui.seleccionar([E1], S, confirmar=False)


def test_cp22_separar_sin_columnas(d1):
    """CP-22. "Confirmar y separar" sin columnas elegidas avisa y no
    separa ni avanza."""
    d1.cargar_d1()
    d1.aplicar_datos()
    assert d1.avisos(), "Se esperaba un aviso"
    assert d1.resultado_separacion() is None
    assert d1.pestana_actual() == PESTANA_DATOS
    assert "Preprocesado" not in d1.pestanas()
    assert not d1.puede_crear_modelo()


def test_cp23_valores_por_defecto(d1):
    """CP-23. Separación con valores por defecto (20 % y semilla 42)."""
    d1.reiniciar()
    preparar(d1)
    assert d1.campo("Porcentaje de test (%)").input_value() == "20"
    assert d1.campo("Semilla").input_value() == "42"
    d1.aplicar_datos()
    assert d1.exitos(), "Se esperaba un mensaje de confirmación"
    assert d1.resultado_separacion() == (
        "Entrenamiento: 16512 filas | Test: 4128 filas"
    )


@pytest.mark.parametrize("porcentaje", ["0", "100"])
def test_cp24_cp27_porcentaje_fuera_de_rango(d1, porcentaje):
    """CP-24 y CP-27. Porcentajes 0 y 100 (valores límite no válidos)."""
    preparar(d1)
    d1.separar(porcentaje)
    errores = " ".join(d1.avisos())
    assert "1" in errores and "99" in errores, errores
    assert d1.resultado_separacion() is None
    assert not d1.puede_crear_modelo()


@pytest.mark.parametrize(
    ("porcentaje", "esperado"),
    [
        ("1", "Entrenamiento: 20433 filas | Test: 207 filas"),
        ("99", "Entrenamiento: 206 filas | Test: 20434 filas"),
    ],
)
def test_cp25_cp26_porcentaje_limite_valido(d1, porcentaje, esperado):
    """CP-25 y CP-26. Porcentajes 1 y 99 (valores límite válidos)."""
    preparar(d1)
    d1.separar(porcentaje)
    assert d1.exitos(), "Se esperaba un mensaje de confirmación"
    assert d1.resultado_separacion() == esperado


@pytest.mark.parametrize("porcentaje", ["abc", "-5", ""])
def test_cp28_porcentaje_no_valido(d1, porcentaje):
    """CP-28. Porcentaje no numérico, negativo o vacío."""
    preparar(d1)
    d1.separar(porcentaje)
    errores = " ".join(d1.avisos()).lower()
    assert "porcentaje" in errores, errores
    assert d1.resultado_separacion() is None


@pytest.mark.parametrize("semilla", ["3.5", "abc"])
def test_cp29_semilla_no_entera(d1, semilla):
    """CP-29. Semilla no entera."""
    preparar(d1)
    d1.separar("20", semilla)
    errores = " ".join(d1.avisos()).lower()
    assert "semilla" in errores and "entero" in errores, errores


def test_cp30_misma_semilla_misma_separacion(ui):
    """CP-30. Misma semilla, misma separación."""
    ui.cargar("lineal.csv", ["pruebas"])
    ui.seleccionar(["x1", "x2"], "y")
    ui.separar("20", "7")
    primera = ui.resultado_separacion()
    ui.crear_modelo()
    formula = ui.formula()
    metricas = ui.metricas()
    ui.separar("20", "7")
    assert ui.resultado_separacion() == primera
    ui.crear_modelo()
    assert ui.formula() == formula
    assert ui.metricas() == metricas


def test_cp31_menos_de_5_filas(ui):
    """CP-31. Dataset con menos de 5 filas."""
    ui.cargar("cuatro_filas.csv", ["pruebas"])
    ui.seleccionar(["x"], "y")
    ui.separar()
    errores = " ".join(ui.avisos())
    assert "5" in errores, errores
    assert ui.resultado_separacion() is None


def test_cp32_conjunto_vacio(ui):
    """CP-32. Un porcentaje que deja vacío el entrenamiento."""
    ui.cargar("cinco_filas.csv", ["pruebas"])
    ui.seleccionar(["x"], "y", confirmar=False)
    ui.separar("99")
    errores = " ".join(ui.avisos()).lower()
    assert "vac" in errores, errores
    assert ui.resultado_separacion() is None


def test_cp33_repetir_separacion_rehace_el_modelo(d1):
    """CP-33. Repetir la separación descarta el modelo anterior: al volver
    a "Modelo" se crea otro con los conjuntos nuevos."""
    preparar(d1)
    d1.separar()
    d1.crear_modelo()
    assert d1.hay_modelo()
    antes = d1.metricas()
    d1.separar("30")
    d1.crear_modelo()
    assert d1.hay_modelo()
    assert d1.metricas() != antes


def test_cp34_cambiar_columnas_rehace_separacion_y_modelo(d1):
    """CP-34. Cambiar las columnas y volver a aplicar separa de nuevo y
    el modelo se rehace con las columnas nuevas."""
    preparar(d1)
    d1.separar()
    d1.crear_modelo()
    d1.seleccionar([E1, E2], S)
    d1.crear_modelo()
    assert E2 in d1.formula()
