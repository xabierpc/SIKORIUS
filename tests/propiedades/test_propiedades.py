"""Tests de propiedades de la lógica de SIKORIUS (dominio y datos).

En vez de comprobar unos pocos ejemplos escritos a mano, cada test
describe una regla que se cumple para CUALQUIER entrada válida y deja que
Hypothesis genere cientos de entradas (y reduzca la que falle al caso más
pequeño posible).

    uv run pytest tests/propiedades -v
    uv run pytest tests/propiedades --hypothesis-profile=exhaustivo

Bloques:
    a) Separación en entrenamiento y test.
    b) Ciclo del modelo: entrenar, métricas, fórmula, guardar, cargar y
       predecir.
    c) Persistencia: guardar y cargar es la identidad.
    d) Importador: escribir un DataFrame en CSV, XLSX o SQLite y volver a
       importarlo da los mismos datos.
    e) Predicción: interpretar los valores escritos por el usuario.

La máquina de estados de la sesión está en test_sesion_estados.py.
"""

import csv
import json
import math
import sqlite3
import tempfile
from decimal import Decimal
from fractions import Fraction
from io import StringIO
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from hypothesis import assume, example, given
from hypothesis import strategies as st

from sikorius.datos.importador import importar_datos
from sikorius.datos.persistencia import (
    EXTENSION,
    cargar_modelo,
    guardar_modelo,
    ruta_con_extension,
)
from sikorius.dominio.errores import ErrorSeparacion
from sikorius.dominio.modelo import (
    ModeloLineal,
    entrenar_modelo,
    formula_texto,
    metricas_modelo,
)
from sikorius.dominio.prediccion import interpretar_valores, predecir
from sikorius.dominio.separacion import (
    PORCENTAJE_TEST_DEFECTO,
    SEMILLA_DEFECTO,
    calcular_tamanos,
    interpretar_porcentaje,
    interpretar_semilla,
    separar_datos,
)
from sikorius.dominio.texto import formatear_numero

# =============================================================================
# Estrategias comunes
# =============================================================================

# Caracteres que suelen dar problemas: tildes, ñ, espacios, comillas,
# separadores de CSV, símbolos y emojis. Se mezclan con cualquier carácter.
ESPECIALES = "áéíóúÁÉÍÓÚñÑüç €²ºª \"',;.:-+()[]{}#%&/\\😀🚀"
CARACTER = st.one_of(st.sampled_from(ESPECIALES), st.characters(codec="utf-8"))

# Nombre de columna: cualquier texto no vacío
NOMBRE_COLUMNA = st.text(CARACTER, min_size=1, max_size=12)

# Nombre válido de carpeta o de archivo en Linux y macOS: sin '/', sin el
# carácter nulo y distinto de '.' y '..'
CARACTER_RUTA = st.one_of(
    st.sampled_from(ESPECIALES.replace("/", "")),
    st.characters(codec="utf-8", exclude_characters="/\x00"),
)
NOMBRE_RUTA = st.text(CARACTER_RUTA, min_size=1, max_size=20).filter(
    lambda nombre: nombre not in (".", "..")
)

# Formas de escribir un número en un campo de texto
FORMAS_NUMERO = ("numero", "punto", "coma", "espacios", "coma_espacios")


def escribir_numero(valor, forma):
    """Escribe valor como lo haría el usuario en un campo de texto."""
    if forma == "numero":
        return valor
    texto = repr(valor)
    if forma in ("coma", "coma_espacios"):
        texto = texto.replace(".", ",")
    if forma in ("espacios", "coma_espacios"):
        texto = "  " + texto + " \t"
    return texto


def mismo_numero(a, b):
    """Igualdad de métricas en la que NaN es igual a NaN."""
    if a is None or b is None:
        return a is b
    if math.isnan(a) or math.isnan(b):
        return math.isnan(a) and math.isnan(b)
    return a == b


def mismas_metricas(a, b):
    for conjunto in ("entrenamiento", "test"):
        for nombre in ("r2", "ecm"):
            if not mismo_numero(a[conjunto][nombre], b[conjunto][nombre]):
                return False
    return True


# =============================================================================
# a) Separación
# =============================================================================


@st.composite
def porcentajes(draw):
    """Porcentaje entre 1 y 99 escrito de cualquier forma válida.

    Devuelve ``(escrito, exacto)``: lo que escribiría el usuario y su valor
    exacto como ``Fraction``, calculado sin pasar por coma flotante.
    """
    decimales = draw(st.integers(0, 3))
    valor = draw(
        st.decimals(
            min_value=1,
            max_value=99,
            places=decimales,
            allow_nan=False,
            allow_infinity=False,
        )
    )
    texto = format(valor, "f")
    exacto = Fraction(texto)
    forma = draw(st.sampled_from(FORMAS_NUMERO))
    if forma == "numero":
        if exacto.denominator == 1:
            return int(exacto), exacto
        return float(texto), exacto
    if forma in ("coma", "coma_espacios"):
        texto = texto.replace(".", ",")
    if forma in ("espacios", "coma_espacios"):
        texto = " " + texto + "  "
    return texto, exacto


@st.composite
def semillas(draw):
    """Semilla entera >= 0 escrita como número, texto o tipo de numpy.

    Devuelve ``(valor, escrita)``.
    """
    valor = draw(st.integers(min_value=0, max_value=2**70))
    forma = draw(st.sampled_from(["int", "texto", "mas", "numpy", "float"]))
    if forma == "texto":
        return valor, "  " + str(valor) + " "
    if forma == "mas":
        return valor, "+" + str(valor)
    if forma == "numpy" and valor < 2**63:
        return valor, np.int64(valor)
    if forma == "float" and valor < 2**53:
        return valor, float(valor)
    return valor, valor


@st.composite
def datasets_para_separar(draw):
    """DataFrame de 5 a 150 filas con una columna 'pos' (posición de cada
    fila), valores con NaN y un índice que puede tener repetidos."""
    num_filas = draw(st.integers(5, 150))
    valores = draw(
        st.lists(
            st.one_of(st.floats(allow_infinity=False), st.just(np.nan)),
            min_size=num_filas,
            max_size=num_filas,
        )
    )
    df = pd.DataFrame({"pos": range(num_filas), "valor": valores})
    if draw(st.booleans()):
        # Índice con repetidos: la separación no puede fiarse de él
        df.index = draw(
            st.lists(st.integers(0, 5), min_size=num_filas, max_size=num_filas)
        )
    return df


def filas_test_exactas(num_filas, exacto):
    """Filas de test: techo de num_filas * porcentaje / 100, sin redondeos."""
    return math.ceil(num_filas * exacto / 100)


@given(
    num_filas=st.integers(min_value=5, max_value=10**6),
    porcentaje=porcentajes(),
)
@example(num_filas=250, porcentaje=("64.4", Fraction("64.4")))
@example(num_filas=101, porcentaje=(20, Fraction(20)))
@example(num_filas=5, porcentaje=(1, Fraction(1)))
@example(num_filas=375, porcentaje=("8,8", Fraction("8.8")))
@example(num_filas=625, porcentaje=("1.12", Fraction("1.12")))
@example(num_filas=1000, porcentaje=(12.3, Fraction("12.3")))
@example(num_filas=5, porcentaje=(81, Fraction(81)))
def test_tamanos_son_el_techo_exacto(num_filas, porcentaje):
    """Test = techo exacto, entrenamiento + test = total y ninguno vacío
    (o el error que lo explica)."""
    escrito, exacto = porcentaje
    valor = interpretar_porcentaje(escrito)
    filas_test = filas_test_exactas(num_filas, exacto)
    if filas_test == num_filas:
        with pytest.raises(ErrorSeparacion, match="entrenamiento quedaría"):
            calcular_tamanos(num_filas, valor)
        return
    entrenamiento, test = calcular_tamanos(num_filas, valor)
    assert test == filas_test
    assert entrenamiento + test == num_filas
    assert entrenamiento >= 1
    assert test >= 1


@given(
    df=datasets_para_separar(), porcentaje=porcentajes(), semilla=semillas()
)
def test_separar_reparte_cada_fila_una_vez_y_en_orden(df, porcentaje, semilla):
    escrito, exacto = porcentaje
    valor_semilla, semilla_escrita = semilla
    num_filas = len(df)
    copia = df.copy()
    filas_test = filas_test_exactas(num_filas, exacto)
    if filas_test == num_filas:
        with pytest.raises(ErrorSeparacion, match="vacío"):
            separar_datos(df, escrito, semilla_escrita)
        return

    entrenamiento, test = separar_datos(df, escrito, semilla_escrita)

    assert len(test) == filas_test
    assert len(entrenamiento) == num_filas - filas_test
    # No se pierde ni se repite ninguna fila
    posiciones = entrenamiento["pos"].tolist() + test["pos"].tolist()
    assert sorted(posiciones) == list(range(num_filas))
    for conjunto in (entrenamiento, test):
        # Orden del original, y cada fila con sus valores y su índice
        assert conjunto["pos"].is_monotonic_increasing
        original = df.iloc[conjunto["pos"].to_numpy()]
        pd.testing.assert_frame_equal(conjunto, original)
    pd.testing.assert_frame_equal(df, copia)

    # Misma semilla -> misma separación, aunque se escriba de otra forma
    otra_vez = separar_datos(df.copy(), float(exacto), valor_semilla)
    pd.testing.assert_frame_equal(otra_vez[0], entrenamiento)
    pd.testing.assert_frame_equal(otra_vez[1], test)


@given(num_filas=st.integers(min_value=5, max_value=300))
def test_separar_por_defecto_es_20_y_42(num_filas):
    df = pd.DataFrame({"pos": range(num_filas)})
    entrenamiento, test = separar_datos(df)
    assert PORCENTAJE_TEST_DEFECTO == 20
    assert SEMILLA_DEFECTO == 42
    assert len(test) == math.ceil(num_filas * 20 / 100)
    otro_entrenamiento, otro_test = separar_datos(df, "20", "42")
    pd.testing.assert_frame_equal(entrenamiento, otro_entrenamiento)
    pd.testing.assert_frame_equal(test, otro_test)


@given(
    porcentaje=st.decimals(
        min_value=1, max_value=99, places=2, allow_nan=False
    )
)
@example(porcentaje=Decimal("33.33"))
def test_porcentaje_de_entrenamiento_sin_errores_de_redondeo(porcentaje):
    """El panel de separación muestra 100 - test con hasta 2 decimales:
    66.67 y no 66.67000000000002, y 80 y no 80.0."""
    texto = formatear_numero(100 - float(porcentaje), 2)
    esperado = (100 - porcentaje).normalize()
    assert texto == format(esperado, "f")


@given(
    valor=st.floats(min_value=1, max_value=99),
    forma=st.sampled_from(FORMAS_NUMERO),
)
@example(valor=1.0, forma="punto")
@example(valor=99.0, forma="numero")
def test_interpretar_porcentaje_acepta_cualquier_escritura(valor, forma):
    resultado = interpretar_porcentaje(escribir_numero(valor, forma))
    assert resultado == valor
    assert type(resultado) is float


@given(
    valor=st.one_of(
        st.floats(max_value=1, exclude_max=True),
        st.floats(min_value=99, exclude_min=True),
        st.just(math.nan),
    ),
    forma=st.sampled_from(FORMAS_NUMERO),
)
def test_interpretar_porcentaje_fuera_de_rango(valor, forma):
    with pytest.raises(ErrorSeparacion, match="entre 1 y 99"):
        interpretar_porcentaje(escribir_numero(valor, forma))


@given(semilla=semillas())
def test_interpretar_semilla_acepta_cualquier_entero(semilla):
    valor, escrita = semilla
    resultado = interpretar_semilla(escrita)
    assert resultado == valor
    assert type(resultado) is int


@given(
    valor=st.one_of(
        st.integers(max_value=-1),
        st.integers(max_value=-1).map(str),
        st.floats().filter(lambda x: not x.is_integer()),
    )
)
def test_interpretar_semilla_no_valida(valor):
    with pytest.raises(ErrorSeparacion, match="entero"):
        interpretar_semilla(valor)


# =============================================================================
# b) Ciclo del modelo
# =============================================================================


def formula_esperada(target, nombres, coeficientes, independiente):
    """Fórmula de un modelo con coeficientes enteros, escrita a mano."""
    terminos = []
    for coeficiente, nombre in zip(coeficientes, nombres, strict=True):
        cuerpo = str(abs(coeficiente)) + ".0000 * " + str(nombre)
        terminos.append((coeficiente, cuerpo))
    terminos.append((independiente, str(abs(independiente)) + ".0000"))
    texto = str(target) + " ="
    for posicion, (valor, cuerpo) in enumerate(terminos):
        if posicion == 0:
            if valor < 0:
                texto += " -" + cuerpo
            else:
                texto += " " + cuerpo
        elif valor < 0:
            texto += " - " + cuerpo
        else:
            texto += " + " + cuerpo
    return texto


@st.composite
def problemas_lineales(draw, ruido):
    """Datos que cumplen y = sum(c_i * x_i) + b (más ruido si se pide).

    Las primeras filas de entrenamiento (una fila de ceros y una por
    entrada con solo esa entrada distinta de cero) garantizan que el
    modelo tiene solución única. Devuelve un diccionario con las
    columnas, los coeficientes enteros y los conjuntos.
    """
    entradas = draw(st.integers(1, 4))
    nombres = draw(
        st.lists(
            NOMBRE_COLUMNA,
            min_size=entradas + 1,
            max_size=entradas + 1,
            unique=True,
        )
    )
    *features, target = nombres
    coeficientes = draw(
        st.lists(st.integers(-20, 20), min_size=entradas, max_size=entradas)
    )
    assume(any(c != 0 for c in coeficientes))
    independiente = draw(st.integers(-100, 100))

    filas = [[0] * entradas]
    for posicion in range(entradas):
        fila = [0] * entradas
        fila[posicion] = draw(st.integers(1, 50))
        filas.append(fila)
    fila_entrada = st.lists(
        st.integers(-50, 50), min_size=entradas, max_size=entradas
    )
    filas += draw(st.lists(fila_entrada, max_size=8))
    num_entrenamiento = len(filas)
    filas += draw(st.lists(fila_entrada, min_size=1, max_size=6))

    x = np.array(filas, dtype=float)
    y = x @ np.array(coeficientes, dtype=float) + independiente
    if ruido:
        y = y + np.array(
            draw(
                st.lists(st.floats(-10, 10), min_size=len(y), max_size=len(y))
            )
        )
    df = pd.DataFrame(x, columns=features)
    df[target] = y
    orden = draw(st.permutations(range(num_entrenamiento)))
    entrenamiento = df.iloc[list(orden)].reset_index(drop=True)
    test = df.iloc[num_entrenamiento:].reset_index(drop=True)
    return {
        "features": features,
        "target": target,
        "coeficientes": coeficientes,
        "independiente": independiente,
        "entrenamiento": entrenamiento,
        "test": test,
    }


@st.composite
def valores_escritos(draw, features):
    """Un valor por entrada, escrito con punto o coma y con espacios.

    Devuelve ``(numeros, textos)``.
    """
    numeros = {}
    textos = {}
    for columna in features:
        valor = draw(
            st.decimals(
                min_value=-1000,
                max_value=1000,
                places=3,
                allow_nan=False,
                allow_infinity=False,
            )
        )
        texto = format(valor, "f")
        numeros[columna] = float(Decimal(texto))
        if draw(st.booleans()):
            texto = texto.replace(".", ",")
        if draw(st.booleans()):
            texto = " " + texto + "  "
        textos[columna] = texto
    return numeros, textos


def a_mano(modelo, numeros):
    """Valor de la fórmula: suma de coeficiente * valor + independiente."""
    total = modelo.termino_independiente
    for coeficiente, columna in zip(
        modelo.coeficientes, modelo.features, strict=True
    ):
        total += coeficiente * numeros[columna]
    return total


def guardar_y_cargar(modelo, metricas):
    """Guarda en una carpeta temporal y vuelve a cargar."""
    with tempfile.TemporaryDirectory() as carpeta:
        ruta = guardar_modelo(modelo, metricas, Path(carpeta) / "m.json")
        return cargar_modelo(ruta)


@given(problema=problemas_lineales(ruido=False), datos=st.data())
def test_ciclo_modelo_exacto(problema, datos):
    features = problema["features"]
    target = problema["target"]
    entrenamiento = problema["entrenamiento"]
    test = problema["test"]
    copia = entrenamiento.copy()

    modelo = entrenar_modelo(entrenamiento, features, target)

    # Recupera los coeficientes con los que se generaron los datos
    pd.testing.assert_frame_equal(entrenamiento, copia)
    assert modelo.features == tuple(features)
    assert modelo.target == target
    assert modelo.descripcion == ""
    assert modelo.coeficientes == pytest.approx(
        problema["coeficientes"], abs=1e-6
    )
    assert modelo.termino_independiente == pytest.approx(
        problema["independiente"], abs=1e-6
    )
    assert all(type(c) is float for c in modelo.coeficientes)
    assert type(modelo.termino_independiente) is float

    # Ajuste perfecto: R² = 1 y ECM = 0 en los dos conjuntos (R² no se
    # puede calcular si la salida del test es constante)
    metricas = metricas_modelo(modelo, entrenamiento, test)
    for nombre, df in (("entrenamiento", entrenamiento), ("test", test)):
        assert metricas[nombre]["ecm"] == pytest.approx(0, abs=1e-6)
        if df[target].nunique() > 1:
            assert metricas[nombre]["r2"] == pytest.approx(1, abs=1e-9)
        else:
            assert math.isnan(metricas[nombre]["r2"])

    # La fórmula tiene todas las columnas y resta en vez de sumar negativos
    formula = formula_texto(modelo)
    assert formula == formula_esperada(
        target, features, problema["coeficientes"], problema["independiente"]
    )
    neutro = ModeloLineal(
        tuple("x" + str(i) for i in range(len(features))),
        "y",
        modelo.coeficientes,
        modelo.termino_independiente,
    )
    assert "+ -" not in formula_texto(neutro)

    # Guardar y cargar devuelve lo mismo
    modelo.descripcion = datos.draw(st.text(CARACTER), label="descripcion")
    cargado, metricas_cargadas = guardar_y_cargar(modelo, metricas)
    assert cargado.features == modelo.features
    assert cargado.target == modelo.target
    assert cargado.coeficientes == modelo.coeficientes
    assert cargado.termino_independiente == modelo.termino_independiente
    assert cargado.descripcion == modelo.descripcion
    assert formula_texto(cargado) == formula
    assert mismas_metricas(metricas_cargadas, metricas)

    # Predecir: igual con el creado, con el cargado y a mano
    numeros, textos = datos.draw(valores_escritos(features), label="valores")
    prediccion = predecir(modelo, textos)
    assert type(prediccion) is float
    assert predecir(cargado, textos) == prediccion
    assert predecir(modelo, numeros) == prediccion
    assert prediccion == pytest.approx(a_mano(modelo, numeros), rel=1e-9)
    real = problema["independiente"]
    for coeficiente, columna in zip(
        problema["coeficientes"], features, strict=True
    ):
        real += coeficiente * numeros[columna]
    assert prediccion == pytest.approx(real, abs=1e-3)


def ecm_a_mano(real, predicho):
    errores = [(r - p) ** 2 for r, p in zip(real, predicho, strict=True)]
    return math.fsum(errores) / len(errores)


def r2_a_mano(real, predicho):
    media = math.fsum(real) / len(real)
    total = math.fsum((r - media) ** 2 for r in real)
    if total == 0:
        return math.nan
    residuos = [(r - p) ** 2 for r, p in zip(real, predicho, strict=True)]
    return 1 - math.fsum(residuos) / total


@given(problema=problemas_lineales(ruido=True))
def test_ciclo_modelo_con_ruido(problema):
    features = problema["features"]
    target = problema["target"]
    entrenamiento = problema["entrenamiento"]
    test = problema["test"]

    modelo = entrenar_modelo(entrenamiento, features, target)
    metricas = metricas_modelo(modelo, entrenamiento, test)

    for nombre, df in (("entrenamiento", entrenamiento), ("test", test)):
        real = df[target].tolist()
        predicho = modelo.predecir(df).tolist()
        r2 = metricas[nombre]["r2"]
        ecm = metricas[nombre]["ecm"]
        assert ecm >= 0
        assert ecm == pytest.approx(
            ecm_a_mano(real, predicho), rel=1e-9, abs=1e-12
        )
        if math.isnan(r2_a_mano(real, predicho)):
            assert math.isnan(r2)
        else:
            assert r2 <= 1
            assert r2 == pytest.approx(
                r2_a_mano(real, predicho), rel=1e-6, abs=1e-9
            )
    # Con término independiente, en entrenamiento R² está entre 0 y 1
    assert metricas["entrenamiento"]["r2"] >= -1e-9

    _, metricas_cargadas = guardar_y_cargar(modelo, metricas)
    assert mismas_metricas(metricas_cargadas, metricas)


# =============================================================================
# c) Persistencia
# =============================================================================

NUMERO_FINITO = st.floats(allow_nan=False, allow_infinity=False)
METRICA = st.one_of(st.floats(), st.none(), st.integers(-(10**6), 10**6))


@st.composite
def modelos_validos(draw):
    """Cualquier modelo que se puede guardar, con sus métricas."""
    entradas = draw(st.integers(1, 5))
    nombre = st.one_of(NOMBRE_COLUMNA, st.integers(-(10**6), 10**6))
    nombres = draw(
        st.lists(
            nombre, min_size=entradas + 1, max_size=entradas + 1, unique=True
        )
    )
    *features, target = nombres
    modelo = ModeloLineal(
        features=features,
        target=target,
        coeficientes=draw(
            st.lists(NUMERO_FINITO, min_size=entradas, max_size=entradas)
        ),
        termino_independiente=draw(NUMERO_FINITO),
        descripcion=draw(st.one_of(st.text(CARACTER), st.none())),
    )
    metricas = {}
    for conjunto in ("entrenamiento", "test"):
        metricas[conjunto] = {"r2": draw(METRICA), "ecm": draw(METRICA)}
    return modelo, metricas


def metrica_esperada(valor):
    """NaN, infinito y None vuelven como NaN; el resto, como float."""
    if valor is None or not math.isfinite(valor):
        return math.nan
    return float(valor)


@given(
    guardados=st.lists(modelos_validos(), min_size=1, max_size=2),
    carpeta=st.lists(NOMBRE_RUTA, min_size=1, max_size=2),
    nombre=NOMBRE_RUTA,
    con_extension=st.booleans(),
    como_texto=st.booleans(),
)
def test_guardar_y_cargar_es_la_identidad(
    guardados, carpeta, nombre, con_extension, como_texto
):
    """Con dos modelos, el segundo sobrescribe al primero."""
    with tempfile.TemporaryDirectory() as raiz:
        destino = Path(raiz).joinpath(*carpeta)
        destino.mkdir(parents=True)
        ruta = destino / nombre
        if con_extension:
            ruta = ruta_con_extension(ruta)
        if como_texto:
            ruta = str(ruta)
        for modelo, metricas in guardados:
            guardada = guardar_modelo(modelo, metricas, ruta)
        texto = guardada.read_text(encoding="utf-8")
        cargado, metricas_cargadas = cargar_modelo(ruta)
        # Sin temporales: solo queda el archivo guardado
        assert [p.name for p in destino.iterdir()] == [guardada.name]

    assert guardada == Path(ruta).absolute()
    modelo, metricas = guardados[-1]
    descripcion = modelo.descripcion
    if descripcion is None:
        descripcion = ""

    # Lo que hay en el archivo
    datos = json.loads(texto)
    assert datos["formula"] == formula_texto(modelo)
    assert datos["descripcion"] == descripcion
    assert datos["modelo"] == {
        "features": list(modelo.features),
        "target": modelo.target,
        "coeficientes": list(modelo.coeficientes),
        "termino_independiente": modelo.termino_independiente,
    }
    # Las tildes, la ñ y los emojis se ven tal cual (sin ñ)
    assert json.dumps(descripcion, ensure_ascii=False) in texto
    for conjunto in ("entrenamiento", "test"):
        for nombre_metrica in ("r2", "ecm"):
            guardado = datos["metricas"][conjunto][nombre_metrica]
            esperado = metrica_esperada(metricas[conjunto][nombre_metrica])
            if math.isnan(esperado):
                assert guardado is None
            else:
                assert guardado == esperado

    # Lo que se carga
    assert cargado.features == modelo.features
    assert cargado.target == modelo.target
    assert cargado.coeficientes == modelo.coeficientes
    assert cargado.termino_independiente == modelo.termino_independiente
    assert cargado.descripcion == descripcion
    assert formula_texto(cargado) == formula_texto(modelo)
    for conjunto in ("entrenamiento", "test"):
        for nombre_metrica in ("r2", "ecm"):
            assert mismo_numero(
                metricas_cargadas[conjunto][nombre_metrica],
                metrica_esperada(metricas[conjunto][nombre_metrica]),
            )


@given(carpeta=NOMBRE_RUTA, nombre=NOMBRE_RUTA, como_texto=st.booleans())
@example(carpeta="a", nombre="modelo", como_texto=False)
@example(carpeta="a", nombre="modelo.JSON", como_texto=False)
@example(carpeta="a", nombre="modelo.Json", como_texto=True)
@example(carpeta="a", nombre="modelo.v2", como_texto=False)
@example(carpeta="a", nombre="modelo.txt", como_texto=False)
@example(carpeta="canción", nombre="mi modelo ñ", como_texto=True)
@example(carpeta="a", nombre=".json", como_texto=False)
def test_ruta_con_extension(carpeta, nombre, como_texto):
    ruta = Path(carpeta) / nombre
    if como_texto:
        ruta = str(ruta)
    resultado = ruta_con_extension(ruta)
    assert isinstance(resultado, Path)
    assert resultado.parent == Path(carpeta)
    if Path(nombre).suffix.lower() == EXTENSION:
        assert resultado.name == nombre
    else:
        assert resultado.name == nombre + EXTENSION
    assert resultado.suffix.lower() == EXTENSION
    assert ruta_con_extension(resultado) == resultado


# =============================================================================
# d) Importador: escribir y volver a importar
# =============================================================================

# Los nombres de columna de un archivo no llevan caracteres de control
# (saltos de línea, tabuladores...): ni Excel ni openpyxl los admiten
CARACTER_CABECERA = st.one_of(
    st.sampled_from(ESPECIALES),
    st.characters(codec="utf-8", exclude_categories=("Cs", "Cc")),
)
NOMBRE_CABECERA = st.text(CARACTER_CABECERA, min_size=1, max_size=10)

FINES_DE_LINEA = ("\n", "\r\n")
SEPARADORES = (",", ";", "\t")
CODIFICACIONES = ("utf-8", "utf-8-sig", "cp1252")
EXTENSIONES = {
    "csv": (".csv", ".CSV", ".Csv"),
    "xlsx": (".xlsx", ".XLSX", ".Xlsx"),
    "sqlite": (".sqlite", ".SQLITE", ".db", ".DB"),
}


@st.composite
def tablas(draw):
    """DataFrame de números (con algunos NaN) y nombres de columna
    arbitrarios. Ninguna fila está vacía del todo."""
    num_columnas = draw(st.integers(1, 4))
    nombres = draw(
        st.lists(
            NOMBRE_CABECERA,
            min_size=num_columnas,
            max_size=num_columnas,
            # SQLite no distingue mayúsculas en los nombres de columna
            unique_by=str.casefold,
        )
    )
    numero = st.one_of(
        st.floats(-1e6, 1e6),
        st.integers(-(10**6), 10**6).map(float),
        st.just(math.nan),
    )
    fila = st.lists(
        numero, min_size=num_columnas, max_size=num_columnas
    ).filter(lambda valores: not all(math.isnan(v) for v in valores))
    filas = draw(st.lists(fila, min_size=1, max_size=8))
    return pd.DataFrame(filas, columns=nombres)


def texto_csv(df, separador, fin_de_linea):
    """CSV escrito a mano: con ';' el decimal es la coma, como en Excel en
    español. Los NaN son celdas vacías."""
    salida = StringIO()
    escritor = csv.writer(
        salida, delimiter=separador, lineterminator=fin_de_linea
    )
    escritor.writerow(df.columns)
    for fila in df.itertuples(index=False):
        celdas = []
        for valor in fila:
            if math.isnan(valor):
                celdas.append("")
            elif separador == ";":
                celdas.append(repr(valor).replace(".", ","))
            else:
                celdas.append(repr(valor))
        escritor.writerow(celdas)
    return salida.getvalue()


def comprobar_importado(importado, df):
    assert list(importado.columns) == list(df.columns)
    np.testing.assert_allclose(
        importado.to_numpy(dtype=float),
        df.to_numpy(dtype=float),
        rtol=1e-12,
        equal_nan=True,
    )


@st.composite
def destinos(draw, formato):
    """Carpeta y nombre de archivo arbitrarios con una extensión del
    formato (en mayúsculas o minúsculas)."""
    carpeta = draw(NOMBRE_RUTA)
    nombre = draw(NOMBRE_RUTA) + draw(st.sampled_from(EXTENSIONES[formato]))
    return carpeta, nombre


def crear_ruta(raiz, destino):
    carpeta, nombre = destino
    (Path(raiz) / carpeta).mkdir()
    return Path(raiz) / carpeta / nombre


def importar(ruta, como_texto):
    if como_texto:
        return importar_datos(str(ruta))
    return importar_datos(ruta)


@given(
    df=tablas(),
    separador=st.sampled_from(SEPARADORES),
    codificacion=st.sampled_from(CODIFICACIONES),
    fin_de_linea=st.sampled_from(FINES_DE_LINEA),
    destino=destinos("csv"),
    como_texto=st.booleans(),
)
def test_importar_csv_devuelve_lo_escrito(
    df, separador, codificacion, fin_de_linea, destino, como_texto
):
    # LIMITACION: el separador se adivina con csv.Sniffer, así que una
    # cabecera con OTRO separador (',' en un CSV con ';') lo puede confundir
    # en archivos muy pequeños. El separador propio sí se admite: va entre
    # comillas
    nombres = [str(nombre) for nombre in df.columns]
    otros = [s for s in SEPARADORES if s != separador]
    assume(not any(s in nombre for nombre in nombres for s in otros))
    if len(nombres) == 1:
        # LIMITACION: con una sola columna el separador no se puede
        # adivinar (con ';' la coma decimal de '1,5' parece un separador)
        # y una cabecera de solo espacios es una línea en blanco
        assume(separador == ",")
        assume("," not in nombres[0] and nombres[0].strip() != "")
    texto = texto_csv(df, separador, fin_de_linea)
    try:
        contenido = texto.encode(codificacion)
    except UnicodeEncodeError:
        contenido = None
    assume(contenido is not None)  # cp1252 no puede escribir esos nombres
    if codificacion == "cp1252":
        # LIMITACION: si los bytes en cp1252 también son UTF-8 válido, se
        # leen como UTF-8 (no hay forma de distinguirlos)
        try:
            assume(contenido.decode("utf-8") == texto)
        except UnicodeDecodeError:
            pass
    with tempfile.TemporaryDirectory() as raiz:
        ruta = crear_ruta(raiz, destino)
        ruta.write_bytes(contenido)
        comprobar_importado(importar(ruta, como_texto), df)


@given(df=tablas(), destino=destinos("xlsx"), como_texto=st.booleans())
def test_importar_xlsx_devuelve_lo_escrito(df, destino, como_texto):
    # openpyxl escribe como fórmula un texto que empieza por '=' (al
    # leerlo no tiene valor): es un límite del escritor, no del importador
    assume(not any(str(nombre).startswith("=") for nombre in df.columns))
    with tempfile.TemporaryDirectory() as raiz:
        ruta = crear_ruta(raiz, destino)
        df.to_excel(ruta, index=False)
        comprobar_importado(importar(ruta, como_texto), df)


@given(
    df=tablas(),
    tabla=NOMBRE_CABECERA.filter(
        # Los nombres 'sqlite_...' están reservados por SQLite
        lambda nombre: not nombre.lower().startswith("sqlite_")
    ),
    destino=destinos("sqlite"),
    como_texto=st.booleans(),
)
@example(
    df=pd.DataFrame({"a": [7.0]}),
    tabla='mi"tabla',
    destino=("a", "a.db"),
    como_texto=False,
)
@example(
    df=pd.DataFrame({"a": [7.0]}),
    tabla="%_raro_%",
    destino=("a", "a.db"),
    como_texto=False,
)
@example(
    df=pd.DataFrame({"a": [7.0]}),
    tabla="sqlite1datos",
    destino=("a", "a.db"),
    como_texto=False,
)
@example(
    df=pd.DataFrame({"a": [7.0]}),
    tabla="tabla; DROP TABLE x",
    destino=("a", "a.db"),
    como_texto=False,
)
def test_importar_sqlite_devuelve_lo_escrito(df, tabla, destino, como_texto):
    with tempfile.TemporaryDirectory() as raiz:
        ruta = crear_ruta(raiz, destino)
        conexion = sqlite3.connect(ruta)
        try:
            df.to_sql(tabla, conexion, index=False)
        finally:
            conexion.close()
        comprobar_importado(importar(ruta, como_texto), df)


# =============================================================================
# e) Predicción: interpretar_valores
# =============================================================================


@given(
    valor=st.floats(allow_nan=False, allow_infinity=False),
    forma=st.sampled_from(FORMAS_NUMERO),
    columna=st.one_of(NOMBRE_COLUMNA, st.integers()),
)
def test_interpretar_valores_acepta_cualquier_numero(valor, forma, columna):
    resultado = interpretar_valores(
        [columna], {columna: escribir_numero(valor, forma)}
    )
    assert resultado == {columna: valor}
    assert type(resultado[columna]) is float
