"""Pruebas de la separación en entrenamiento y test (historia #41).

    uv run pytest tests/dominio/test_separacion.py -v

Bloques:
    - interpretar_porcentaje: escrituras raras, límites (0, 1, 99, 100) y
      errores.
    - interpretar_semilla: errores.
    - calcular_tamanos: menos de 5 filas y conjuntos vacíos.
    - separar_datos: aleatoriedad, datasets grandes y errores.

Los tamaños, el redondeo exacto, que no se pierda ni se repita ninguna
fila, el orden, el índice y la reproducibilidad con la misma semilla los
prueban las propiedades de tests/propiedades/test_propiedades.py.
"""

import numpy as np
import pandas as pd
import pytest

from sikorius.dominio.separacion import (
    FILAS_MINIMAS,
    PORCENTAJE_TEST_DEFECTO,
    SEMILLA_DEFECTO,
    ErrorSeparacion,
    calcular_tamanos,
    interpretar_porcentaje,
    interpretar_semilla,
    separar_datos,
)

# =============================================================================
# Utilidades
# =============================================================================


def crear_df(num_filas):
    """Dataset con una columna 'id' única por fila, una feature y un target."""
    return pd.DataFrame(
        {
            "id": list(range(num_filas)),
            "x": np.arange(num_filas, dtype=float) * 1.5,
            "y": np.arange(num_filas, dtype=float) * 3.0 + 1.0,
        }
    )


def ids(df):
    """Conjunto con los valores de la columna 'id'."""
    return set(df["id"].tolist())


# =============================================================================
# interpretar_porcentaje
# =============================================================================


def test_valores_por_defecto():
    assert PORCENTAJE_TEST_DEFECTO == 20
    assert SEMILLA_DEFECTO == 42
    assert FILAS_MINIMAS == 5


@pytest.mark.parametrize(
    "valor, esperado",
    [
        # Las escrituras normales (enteros, decimales con punto o coma,
        # espacios) las prueba tests/propiedades; aquí van las raras
        (1, 1.0),
        ("99", 99.0),
        ("1e1", 10.0),
        (np.int64(25), 25.0),
        (np.float64(33.3), 33.3),
    ],
)
def test_porcentaje_valido(valor, esperado):
    assert interpretar_porcentaje(valor) == esperado


@pytest.mark.parametrize(
    "valor",
    [
        0,
        100,
        "0",
        "100",
        -5,
        "-1",
        0.99,
        99.01,
        "99.5",
        1000,
        "abc",
        "",
        "   ",
        None,
        "nan",
        "inf",
        "-inf",
        float("nan"),
        True,
        False,
        [20],
        "20%",
        "1,2,3",
        "12.5.1",
    ],
)
def test_porcentaje_no_valido(valor):
    with pytest.raises(ErrorSeparacion, match="entre 1 y 99"):
        interpretar_porcentaje(valor)


# =============================================================================
# interpretar_semilla
# =============================================================================


@pytest.mark.parametrize(
    "valor",
    [
        "4.5",
        4.5,
        "4.0",
        "-1",
        -1,
        "",
        "   ",
        None,
        "abc",
        "1e3",
        True,
        False,
        float("nan"),
        float("inf"),
        [1],
    ],
)
def test_semilla_no_valida(valor):
    with pytest.raises(ErrorSeparacion, match="entero"):
        interpretar_semilla(valor)


# =============================================================================
# calcular_tamanos
# =============================================================================


@pytest.mark.parametrize("num_filas", [0, 1, 2, 3, 4])
def test_menos_de_cinco_filas(num_filas):
    with pytest.raises(ErrorSeparacion, match="al menos 5"):
        calcular_tamanos(num_filas, 20)


@pytest.mark.parametrize("num_filas, porcentaje", [(5, 99), (10, 99), (5, 81)])
def test_entrenamiento_quedaria_vacio(num_filas, porcentaje):
    with pytest.raises(ErrorSeparacion, match="entrenamiento quedaría vacío"):
        calcular_tamanos(num_filas, porcentaje)


def test_mensaje_conjunto_vacio_explica_porcentaje_y_filas():
    with pytest.raises(ErrorSeparacion) as error:
        calcular_tamanos(20, 99)
    texto = str(error.value)
    assert "99 %" in texto
    assert "20 filas" in texto


def test_mensaje_con_porcentaje_decimal():
    with pytest.raises(ErrorSeparacion) as error:
        calcular_tamanos(10, 95.5)
    assert "95.5 %" in str(error.value)


# =============================================================================
# separar_datos
# =============================================================================


def test_distinta_semilla_distinta_separacion():
    df = crear_df(200)
    distintas = set()
    for semilla in range(10):
        distintas.add(frozenset(ids(separar_datos(df, 20, semilla)[1])))
    assert len(distintas) > 1


def test_la_separacion_es_aleatoria_no_las_ultimas_filas():
    df = crear_df(100)
    test = separar_datos(df, 20, 42)[1]
    assert ids(test) != set(range(80, 100))
    assert ids(test) != set(range(0, 20))


def test_dataset_grande():
    entrenamiento, test = separar_datos(crear_df(100000), 20, 42)
    assert len(test) == 20000
    assert len(entrenamiento) == 80000
    assert ids(entrenamiento) & ids(test) == set()


@pytest.mark.parametrize(
    "porcentaje, semilla, texto",
    [
        (0, 42, "entre 1 y 99"),
        (100, 42, "entre 1 y 99"),
        ("abc", 42, "entre 1 y 99"),
        (20, "4.5", "entero"),
        (20, "abc", "entero"),
        (20, -1, "entero"),
    ],
)
def test_errores_de_parametros(porcentaje, semilla, texto):
    with pytest.raises(ErrorSeparacion, match=texto):
        separar_datos(crear_df(50), porcentaje, semilla)


@pytest.mark.parametrize("num_filas", [0, 1, 4])
def test_error_menos_de_cinco_filas(num_filas):
    with pytest.raises(ErrorSeparacion, match="al menos 5"):
        separar_datos(crear_df(num_filas), 20, 42)


def test_error_conjunto_vacio():
    with pytest.raises(ErrorSeparacion, match="vacío"):
        separar_datos(crear_df(6), 99, 42)
