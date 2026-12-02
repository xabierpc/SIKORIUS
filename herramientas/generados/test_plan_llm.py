"""Pruebas funcionales del plan generadas por un LLM.

Generado por: openai/gpt-oss-120b (razonamiento low)
Fecha: 2026-11-26 18:16
Commit de la aplicación: 7bc9782

Cada test es un caso del plan de pruebas (docs/plan_pruebas.md) con las
acciones que hizo el LLM y las comprobaciones de las evidencias que citó.
Se ejecuta sin LLM:

    uv run --group probador pytest herramientas/generados -v

Los tests van en orden y son aditivos: cada uno parte de lo que dejó el
anterior. Ejecútalos todos juntos y en este orden.

No edites este archivo a mano: se vuelve a generar con
herramientas/generar_script.py.
"""

import pytest


def test_cp_47(sikorius):
    """CP-47. Modelo con resultado exacto (regresión múltiple)

    Veredicto del LLM: Correcto. La pantalla muestra la fórmula exacta con 4 decimales, coeficiente de x2 restado, y ambas tarjetas de métricas con R²=1 y ECM=0, coincidiendo con lo esperado."""
    sikorius.empezar("CP-47", True)
    sikorius.pulsar("Subir dataset")
    sikorius.pulsar("pruebas")
    sikorius.pulsar("lineal.csv")
    sikorius.pulsar("Continuar")
    sikorius.elegir("Features (selección múltiple)", ["x1", "x2"])
    sikorius.elegir("Target (columna de salida)", ["y"])
    sikorius.pulsar("Confirmar selección")
    sikorius.pulsar("Separar datos")
    sikorius.pulsar("Continuar")
    sikorius.pulsar("Continuar")
    sikorius.pulsar("Crear modelo")
    sikorius.comprobar("y = 2.0000 · x1 − 3.0000 · x2 + 5.0000")
    sikorius.comprobar("Entrenamiento R²: 1 ECM: 0")
    sikorius.comprobar("Test R²: 1 ECM: 0")
    sikorius.comprobar("ÉXITO: Modelo creado correctamente.")
    sikorius.comprobar("Sin guardar y = 2.0000 · x1 − 3.0000 · x2 + 5.0000 Entrenamiento R²: 1 ECM: 0 Test R²: 1 ECM: 0")
