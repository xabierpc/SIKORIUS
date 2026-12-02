"""Máquina de estados de la sesión (aplicacion/sesion.py).

Hypothesis prueba secuencias aleatorias de lo que puede hacer el usuario
(cargar un dataset, confirmar columnas, separar, preprocesar, crear,
describir, guardar y cargar modelos, predecir) y, después de cada paso,
comprueba las reglas que siempre se tienen que cumplir:

- Cambiar un paso borra todos los posteriores (y el modelo).
- Sin modelo no hay archivo ni cambios sin guardar.
- Las etapas (pestañas) abiertas corresponden a los pasos hechos y el
  botón de cada etapa nunca lleva a una cerrada (y se salta
  "Preprocesado" si no hay nada que tratar).
- Un modelo cargado no tiene dataset ni pasos.
- Guardar quita los cambios sin guardar y cambiar la descripción los pone.
- Cada cambio avisa a los oyentes una vez; lo que no cambia nada, o falla,
  no avisa.

    uv run pytest tests/propiedades/test_sesion_estados.py -v
"""

import json
import math
import shutil
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd
from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import (
    RuleBasedStateMachine,
    initialize,
    invariant,
    precondition,
    rule,
)

from sikorius.aplicacion.sesion import ETAPAS, PASOS, Seleccion, Sesion
from sikorius.datos import persistencia
from sikorius.dominio import preprocesado as dominio_preprocesado
from sikorius.dominio.errores import (
    ErrorModelo,
    ErrorPersistencia,
    ErrorPreprocesado,
    ErrorSeleccion,
    ErrorSeparacion,
)
from sikorius.dominio.modelo import entrenar_modelo, formula_texto
from sikorius.dominio.separacion import (
    interpretar_porcentaje,
    interpretar_semilla,
    separar_datos,
)

# =============================================================================
# Datos con los que juega la máquina
# =============================================================================


def _dataset_dos_entradas():
    """y = 2*x1 - 3*x2 + 5 con valores inexistentes en x1 e y."""
    x1 = [1.0, 2.0, np.nan, 4.0, 5.0, 6.0, 7.0, np.nan, 9.0, 10.0, 11.0, 12.0]
    x2 = [3.0, 1.0, 4.0, 1.0, 5.0, 9.0, 2.0, 6.0, 5.0, 3.0, 5.0, 8.0]
    y = []
    for a, b in zip(x1, x2, strict=True):
        if math.isnan(a):
            y.append(1.0)
        else:
            y.append(2 * a - 3 * b + 5)
    y[5] = np.nan
    return pd.DataFrame({"x1": x1, "x2": x2, "y": y})


def _dataset_sin_nulos():
    x = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0]
    return pd.DataFrame({"x": x, "y": [3 * v - 1 for v in x]})


def _dataset_cabecera_numerica():
    """Cabecera 2020 (número, como en un Excel) con un valor inexistente."""
    valores = [1.0, 2.0, 3.0, np.nan, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0]
    return pd.DataFrame({2020: valores, "y": [2.0 + v for v in range(10)]})


DATASETS = (
    _dataset_dos_entradas(),
    _dataset_sin_nulos(),
    _dataset_cabecera_numerica(),
)
# Selecciones válidas de cada dataset, como las escribe la interfaz (texto)
SELECCIONES = (
    ((["x1", "x2"], "y"), (["x1"], "y"), (["x2"], "x1")),
    ((["x"], "y"),),
    ((["2020"], "y"),),
)
PORCENTAJES = (20, "30", "12,5", " 50 ", 33.3)
ESTRATEGIAS = dominio_preprocesado.ESTRATEGIAS
DESCRIPCIONES = st.one_of(st.none(), st.text(max_size=20))


def _avisos_ok(maquina, esperados):
    assert maquina.avisos == esperados, maquina.avisos


class MaquinaSesion(RuleBasedStateMachine):
    """Usuario que hace cualquier cosa que la interfaz le deja hacer."""

    def __init__(self):
        super().__init__()
        self.sesion = Sesion()
        self.avisos = 0
        self.sesion.al_cambiar(self._contar_aviso)
        self.carpeta = Path(tempfile.mkdtemp())
        self.guardados = []
        self.numero_archivo = 0
        self.indice_dataset = None

    def teardown(self):
        shutil.rmtree(self.carpeta, ignore_errors=True)

    def _contar_aviso(self):
        self.avisos += 1

    def _foto(self):
        """Todo el estado de la sesión, para ver si algo ha cambiado."""
        s = self.sesion
        return (
            s.dataset,
            s.seleccion,
            s.separacion,
            s.preprocesado,
            s.modelo,
            s.ruta_modelo,
            s.modelo_sin_guardar,
        )

    def _sin_cambios(self, foto, avisos):
        """La operación falló o solo consulta: la sesión sigue igual y no
        avisa."""
        despues = self._foto()
        for antes, ahora in zip(foto, despues, strict=True):
            assert antes is ahora or antes == ahora
        _avisos_ok(self, avisos)

    # --- Reglas: pasos del flujo ---

    @initialize(
        hasta=st.integers(0, 6),
        indice=st.integers(0, len(DATASETS) - 1),
        eleccion=st.integers(0, 2),
        semilla=st.integers(0, 10**6),
    )
    def empezar(self, hasta, indice, eleccion, semilla):
        """Empieza con los primeros pasos ya hechos (de ninguno a todos,
        hasta guardar el modelo): así las secuencias llegan antes a los
        pasos del final. Cada paso se hace con su regla, con las mismas
        comprobaciones."""
        pasos = [
            lambda: self.cargar_dataset(indice),
            lambda: self.confirmar_seleccion(eleccion),
            lambda: self.separar(20, semilla),
            lambda: self.aplicar_preprocesado("media", "0"),
            self.crear_modelo,
            lambda: self.guardar(True),
        ]
        for paso in pasos[:hasta]:
            if (
                paso is self.crear_modelo
                and not self.sesion.puede_crear_modelo()
            ):
                return
            if paso is pasos[-1] and self.sesion.modelo is None:
                return
            paso()

    @rule(indice=st.integers(0, len(DATASETS) - 1))
    def cargar_dataset(self, indice):
        datos = DATASETS[indice].copy()
        avisos = self.avisos
        self.sesion.cargar_dataset(datos, "datos " + str(indice) + ".csv")

        assert self.sesion.dataset.datos is datos
        ruta = Path(self.sesion.dataset.ruta)
        assert isinstance(self.sesion.dataset.ruta, str)
        assert ruta.is_absolute()
        assert ruta.name == "datos " + str(indice) + ".csv"
        self.indice_dataset = indice
        for paso in PASOS[1:]:
            assert getattr(self.sesion, paso) is None
        _avisos_ok(self, avisos + 1)

    @precondition(lambda self: self.sesion.dataset is not None)
    @rule(eleccion=st.integers(0, 2))
    def confirmar_seleccion(self, eleccion):
        opciones = SELECCIONES[self.indice_dataset]
        features, target = opciones[eleccion % len(opciones)]
        dataset = self.sesion.dataset
        avisos = self.avisos

        self.sesion.confirmar_seleccion(features, target)

        assert self.sesion.seleccion == Seleccion(tuple(features), target)
        assert self.sesion.dataset is dataset
        for paso in PASOS[2:]:
            assert getattr(self.sesion, paso) is None
        _avisos_ok(self, avisos + 1)

    @precondition(lambda self: self.sesion.dataset is not None)
    @rule(
        eleccion=st.integers(0, 2),
        porcentaje=st.sampled_from(PORCENTAJES + ("abc", "100")),
        semilla=st.one_of(st.integers(0, 10**6), st.just("4,5")),
    )
    def confirmar_y_separar(self, eleccion, porcentaje, semilla):
        """El botón de "Datos y separación": todo o nada."""
        opciones = SELECCIONES[self.indice_dataset]
        features, target = opciones[eleccion % len(opciones)]
        foto = self._foto()
        dataset = self.sesion.dataset
        avisos = self.avisos
        try:
            self.sesion.confirmar_y_separar(
                features, target, porcentaje, semilla
            )
        except (ErrorSeleccion, ErrorSeparacion):
            self._sin_cambios(foto, avisos)
            return

        assert self.sesion.seleccion == Seleccion(tuple(features), target)
        entrenamiento, test = separar_datos(dataset.datos, porcentaje, semilla)
        pd.testing.assert_frame_equal(
            self.sesion.separacion.entrenamiento, entrenamiento
        )
        assert self.sesion.dataset is dataset
        assert self.sesion.preprocesado is None
        assert self.sesion.modelo is None
        _avisos_ok(self, avisos + 1)

    @rule()
    def crear_modelo_si_falta(self):
        """Entrar en la etapa "Modelo": nunca deja uno desfasado."""
        foto = self._foto()
        anterior = self.sesion.modelo
        podia = self.sesion.puede_crear_modelo()
        avisos = self.avisos
        try:
            modelo = self.sesion.crear_modelo_si_falta()
        except ErrorModelo:
            self._sin_cambios(foto, avisos)
            return
        if anterior is not None:
            assert modelo is anterior
            self._sin_cambios(foto, avisos)
        elif podia:
            assert modelo is self.sesion.modelo is not None
            _avisos_ok(self, avisos + 1)
        else:
            assert modelo is None
            self._sin_cambios(foto, avisos)

    @precondition(lambda self: self.sesion.seleccion is not None)
    @rule(
        porcentaje=st.sampled_from(PORCENTAJES),
        semilla=st.one_of(st.integers(0, 10**6), st.just(" 7 ")),
    )
    def separar(self, porcentaje, semilla):
        dataset = self.sesion.dataset
        seleccion = self.sesion.seleccion
        avisos = self.avisos

        self.sesion.separar(porcentaje, semilla)

        separacion = self.sesion.separacion
        assert separacion.porcentaje_test == interpretar_porcentaje(porcentaje)
        assert separacion.semilla == interpretar_semilla(semilla)
        entrenamiento, test = separar_datos(dataset.datos, porcentaje, semilla)
        pd.testing.assert_frame_equal(separacion.entrenamiento, entrenamiento)
        pd.testing.assert_frame_equal(separacion.test, test)
        assert self.sesion.dataset is dataset
        assert self.sesion.seleccion is seleccion
        assert self.sesion.preprocesado is None
        assert self.sesion.modelo is None
        _avisos_ok(self, avisos + 1)

    @precondition(lambda self: self.sesion.separacion is not None)
    @rule(
        estrategia=st.sampled_from(ESTRATEGIAS),
        constante=st.sampled_from(["0", "2,5", -1.0]),
    )
    def aplicar_preprocesado(self, estrategia, constante):
        foto = self._foto()
        avisos = self.avisos
        separacion = self.sesion.separacion
        try:
            resumen = self.sesion.aplicar_preprocesado(estrategia, constante)
        except ErrorPreprocesado:
            self._sin_cambios(foto, avisos)
            return

        preprocesado = self.sesion.preprocesado
        assert preprocesado.estrategia == estrategia
        assert preprocesado.resumen == resumen
        # Siempre parte de la separación, no del preprocesado anterior
        assert self.sesion.separacion is separacion
        entrenamiento, test, _ = dominio_preprocesado.aplicar_preprocesado(
            separacion.entrenamiento,
            separacion.test,
            self.sesion.columnas_modelo(),
            estrategia,
            constante,
        )
        pd.testing.assert_frame_equal(
            preprocesado.entrenamiento, entrenamiento
        )
        pd.testing.assert_frame_equal(preprocesado.test, test)
        assert self.sesion.modelo is None
        _avisos_ok(self, avisos + 1)

    @precondition(lambda self: self.sesion.puede_crear_modelo())
    @rule()
    def crear_modelo(self):
        foto = self._foto()
        anterior = self.sesion.modelo
        avisos = self.avisos
        try:
            modelo = self.sesion.crear_modelo()
        except ErrorModelo:
            self._sin_cambios(foto, avisos)
            return

        assert self.sesion.modelo is modelo
        assert modelo is not anterior
        assert modelo.descripcion == ""
        # Solo usa el conjunto de entrenamiento más reciente
        entrenamiento, _ = self.sesion.conjuntos_actuales()
        *features, target = self.sesion.columnas_modelo()
        esperado = entrenar_modelo(entrenamiento, features, target)
        assert modelo.features == esperado.features
        assert modelo.target == esperado.target
        assert modelo.coeficientes == esperado.coeficientes
        assert self.sesion.ruta_modelo is None
        assert self.sesion.modelo_sin_guardar
        assert not self.sesion.modelo_cargado
        _avisos_ok(self, avisos + 1)

    # --- Reglas: modelo (descripción, guardar, cargar, predecir) ---

    @precondition(lambda self: self.sesion.modelo is not None)
    @rule(texto=DESCRIPCIONES)
    def cambiar_descripcion(self, texto):
        antes = self.sesion.modelo.descripcion
        sin_guardar = self.sesion.modelo_sin_guardar
        ruta = self.sesion.ruta_modelo
        avisos = self.avisos

        self.sesion.guardar_descripcion(texto)

        esperado = ""
        if texto is not None:
            esperado = texto
        assert self.sesion.modelo.descripcion == esperado
        if esperado != antes:
            assert self.sesion.modelo_sin_guardar
        else:
            assert self.sesion.modelo_sin_guardar == sin_guardar
        assert self.sesion.ruta_modelo == ruta
        _avisos_ok(self, avisos)

    @precondition(lambda self: self.sesion.modelo is not None)
    @rule(otro_archivo=st.booleans())
    def guardar(self, otro_archivo):
        if otro_archivo or self.sesion.ruta_modelo is None:
            self.numero_archivo += 1
            ruta = self.carpeta / ("modelo ñ " + str(self.numero_archivo))
            ruta = persistencia.ruta_con_extension(ruta)
        else:
            ruta = Path(self.sesion.ruta_modelo)
        modelo = self.sesion.modelo
        metricas = self.sesion.metricas_modelo()
        cargado = self.sesion.modelo_cargado
        avisos = self.avisos

        guardada = self.sesion.guardar_modelo(ruta)

        assert self.sesion.ruta_modelo == str(guardada)
        assert Path(self.sesion.ruta_modelo).is_absolute()
        assert not self.sesion.modelo_sin_guardar
        assert self.sesion.modelo is modelo
        # Guardar un modelo cargado no lo convierte en creado (ni al revés)
        assert self.sesion.modelo_cargado == cargado
        with open(guardada, encoding="utf-8") as archivo:
            datos = json.load(archivo)
        esperado = persistencia.modelo_a_diccionario(modelo, metricas)
        assert datos == esperado
        assert datos["descripcion"] == modelo.descripcion
        assert datos["formula"] == formula_texto(modelo)
        if guardada not in self.guardados:
            self.guardados.append(guardada)
        _avisos_ok(self, avisos + 1)

    @precondition(lambda self: self.sesion.modelo is not None)
    @rule()
    def guardar_en_carpeta_que_no_existe(self):
        foto = self._foto()
        avisos = self.avisos
        try:
            self.sesion.guardar_modelo(self.carpeta / "no existe" / "m.json")
        except ErrorPersistencia:
            self._sin_cambios(foto, avisos)
            return
        raise AssertionError("Guardar en una carpeta que no existe no falló")

    @precondition(lambda self: self.guardados)
    @rule(eleccion=st.integers(0, 10))
    def cargar_modelo(self, eleccion):
        ruta = self.guardados[eleccion % len(self.guardados)]
        with open(ruta, encoding="utf-8") as archivo:
            datos = json.load(archivo)
        avisos = self.avisos

        cargado = self.sesion.cargar_modelo(ruta)

        assert self.sesion.modelo is cargado
        assert self.sesion.modelo_cargado
        assert self.sesion.ruta_modelo == str(ruta.resolve())
        assert not self.sesion.modelo_sin_guardar
        # Lo cargado es lo que hay en el archivo, métricas incluidas
        metricas = self.sesion.metricas_modelo()
        assert persistencia.modelo_a_diccionario(cargado, metricas) == datos
        # Las métricas no se pueden estropear desde fuera
        metricas["test"]["r2"] = 12345.0
        assert self.sesion.metricas_modelo()["test"]["r2"] != 12345.0
        _avisos_ok(self, avisos + 1)

    @precondition(lambda self: self.sesion.modelo is not None)
    @rule(valores=st.lists(st.integers(-100, 100), min_size=2, max_size=2))
    def predecir(self, valores):
        modelo = self.sesion.modelo
        escritos = {}
        a_mano = modelo.termino_independiente
        for posicion, columna in enumerate(modelo.features):
            valor = valores[posicion % len(valores)] / 4
            escritos[columna] = str(valor).replace(".", ",")
            a_mano += modelo.coeficientes[posicion] * valor
        foto = self._foto()
        avisos = self.avisos

        resultado = self.sesion.predecir(escritos)

        assert math.isclose(resultado, a_mano, rel_tol=1e-9, abs_tol=1e-9)
        self._sin_cambios(foto, avisos)

    # --- Invariantes: se comprueban después de cada paso ---

    @invariant()
    def cambiar_un_paso_borra_los_posteriores(self):
        if self.sesion.modelo_cargado:
            # Un modelo cargado no tiene datos
            for paso in PASOS[:-1]:
                assert getattr(self.sesion, paso) is None
            assert self.sesion.datos_ajuste() is None
            assert self.sesion.detectar_nulos() is None
            return
        hay_anterior = True
        for paso in PASOS:
            hay = getattr(self.sesion, paso) is not None
            if not hay_anterior:
                assert not hay, paso
            if paso != "preprocesado":
                # El preprocesado es opcional: sin él se puede crear el
                # modelo con la separación
                hay_anterior = hay
        if self.sesion.modelo is not None:
            assert self.sesion.datos_ajuste() is not None

    @invariant()
    def sin_modelo_no_hay_archivo(self):
        s = self.sesion
        if s.modelo is None:
            assert s.ruta_modelo is None
            assert not s.modelo_sin_guardar
            assert s.metricas_modelo() is None
            assert not s.modelo_cargado
        assert s.hay_cambios_sin_guardar() == (
            s.modelo is not None and s.modelo_sin_guardar
        )

    @invariant()
    def etapas_coherentes_con_los_pasos(self):
        s = self.sesion
        disponibles = s.etapas_disponibles()
        if s.modelo_cargado:
            esperadas = ("inicio", "modelo")
        else:
            esperadas = ["inicio"]
            if s.dataset is not None:
                esperadas.append("datos")
            if s.separacion is not None:
                esperadas.append("preprocesado")
                entrenamiento, test = s.conjuntos_actuales()
                columnas = s.columnas_modelo()
                nulos = (
                    entrenamiento[columnas].isna().to_numpy().any()
                    or test[columnas].isna().to_numpy().any()
                )
                if not nulos:
                    esperadas.append("modelo")
            esperadas = tuple(esperadas)
        assert disponibles == esperadas
        assert (s.motivo_no_crear_modelo() is None) == s.puede_crear_modelo()

    @invariant()
    def avanzar_nunca_lleva_a_una_etapa_cerrada(self):
        """El botón de cada etapa lleva a una etapa abierta: tras "datos",
        a "preprocesado" si quedan valores por tratar y si no a "modelo";
        tras "preprocesado", a "modelo" cuando ya se puede crear."""
        s = self.sesion
        disponibles = s.etapas_disponibles()
        for etapa in ETAPAS:
            siguiente = s.etapa_tras_aplicar(etapa)
            if siguiente is not None:
                assert siguiente in disponibles
                assert ETAPAS.index(siguiente) > ETAPAS.index(etapa)
            if s.modelo_cargado or etapa not in ("datos", "preprocesado"):
                assert siguiente is None
            elif etapa == "datos" and s.separacion is not None:
                if s.puede_crear_modelo():
                    assert siguiente == "modelo"
                else:
                    assert siguiente == "preprocesado"
            elif etapa == "preprocesado" and s.puede_crear_modelo():
                assert siguiente == "modelo"
            else:
                assert siguiente is None


# La máquina necesita más ejemplos que una propiedad simple para llegar a
# guardar y cargar modelos: como mínimo 100, o los del perfil si son más
MaquinaSesion.TestCase.settings = settings(
    max_examples=max(settings().max_examples, 100), stateful_step_count=15
)
TestSesionEstados = MaquinaSesion.TestCase
