# Estructura del código

Este documento explica cómo está organizado el código de SIKORIUS, qué hace cada módulo y cómo se relaciona la lógica con la interfaz gráfica. Está pensado para quien llega nuevo al proyecto y quiere saber dónde tocar.

## 1. Arquitectura en capas

El paquete `src/sikorius/` se divide en cuatro capas. Cada una solo puede importar las que tiene por debajo:

```
gui  ──►  aplicacion  ──►  datos  ──►  dominio
```

| Capa | Responsabilidad | No puede importar |
|---|---|---|
| `dominio/` | Lógica pura: columnas, separación, preprocesado, modelo y predicción. Trabaja con DataFrames y números, sin archivos ni interfaz. | `nicegui`, `gui`, `aplicacion`, `datos` |
| `datos/` | Leer datasets de archivos y guardar y cargar modelos en JSON. | `nicegui`, `gui`, `aplicacion` |
| `aplicacion/` | La sesión: guarda el estado del flujo y ofrece a la GUI las operaciones de cada paso. | `nicegui`, `gui` |
| `gui/` | Interfaz con NiceGUI: pinta el estado de la sesión y le pasa lo que hace el usuario. | `datos` (los archivos se leen y escriben siempre a través de la sesión) |

La GUI sí puede usar del dominio tipos, constantes, errores y funciones de formato (por ejemplo, `dominio.errores` o `dominio.prediccion.texto_prediccion`).

`tests/test_arquitectura.py` comprueba estas reglas en cada ejecución de los tests:

```bash
uv run pytest tests/test_arquitectura.py -v
```

## 2. Módulos

### Punto de entrada

| Módulo | Qué hace |
|---|---|
| `app.py` | `main()`: crea una única `Sesion` y arranca NiceGUI con `ui.run()`. Es el comando `uv run sikorius` (definido en `[project.scripts]` del `pyproject.toml`). |
| `__main__.py` | Permite arrancar también con `uv run python -m sikorius`. |

### `dominio/`

| Módulo | Qué hace |
|---|---|
| `errores.py` | Excepciones esperadas (`ErrorImportacion`, `ErrorSeleccion`, `ErrorSeparacion`, `ErrorPreprocesado`, `ErrorModelo`, `ErrorPersistencia`, `ErrorPrediccion`). Todas heredan de `ErrorSikorius` y su mensaje se muestra tal cual al usuario. |
| `columnas.py` | Valida la selección de columnas de entrada y salida (`validar_seleccion`) y traduce los nombres del selector a las columnas reales. |
| `separacion.py` | Interpreta el porcentaje de test y la semilla y separa el dataset en entrenamiento y test. |
| `preprocesado.py` | Detecta los valores inexistentes y los trata: eliminar filas o rellenar con media, mediana o constante (calculadas con entrenamiento). |
| `modelo.py` | `ModeloLineal` (coeficientes calculados con numpy por mínimos cuadrados), métricas R² y ECM, fórmula y datos para el gráfico del ajuste. |
| `prediccion.py` | Interpreta los valores escritos por el usuario y calcula la predicción. |
| `texto.py` | Formato de números para mostrarlos. |

### `datos/`

| Módulo | Qué hace |
|---|---|
| `formatos.py` | Extensiones admitidas (`.csv`, `.xlsx`, `.xls`, `.sqlite`, `.db`). |
| `importador.py` | `importar_datos(ruta)`: lee CSV, Excel o SQLite y devuelve un DataFrame, o lanza `ErrorImportacion` con un mensaje claro. |
| `persistencia.py` | `guardar_modelo` y `cargar_modelo` en JSON (formato `sikorius-modelo`, extensión `.json`). Al cargar valida todo y nunca ejecuta código del archivo. |

### `aplicacion/`

| Módulo | Qué hace |
|---|---|
| `sesion.py` | Clase `Sesion`. Guarda el resultado de cada paso (`PASOS`: dataset, selección, separación, preprocesado, modelo) y, al cambiar uno, borra los que van detrás. Decide qué pestañas (`ETAPAS`: inicio, datos, preprocesado, modelo) están disponibles y a cuál se pasa al aplicar cada una (`etapa_tras_aplicar`, que se salta el preprocesado si no hay valores inexistentes). `confirmar_y_separar` hace la selección y la separación a la vez, y `crear_modelo_si_falta` crea el modelo al entrar en su pestaña. Avisa a la GUI de cada cambio. |
| `__init__.py` | Reexporta las constantes de formatos que necesita la GUI, para que no importe `datos/`. |

### `gui/`

| Módulo | Qué hace |
|---|---|
| `pagina.py` | Construye la página: la barra con las pestañas (la activa con fondo de color) y un panel por pestaña. `Pestanas.avanzar_desde` lleva a la etapa siguiente cuando el botón de una etapa sale bien; al entrar en **Modelo** se crea el modelo si falta y al salir de **Inicio** se quita su animación. |
| `paneles/base.py` | Clase `Panel`: se suscribe a la sesión y llama a `actualizar()` en cada cambio. |
| `paneles/panel_inicio.py` | Pestaña **Inicio**: logo y botones **Subir dataset** y **Cargar modelo**. La animación solo sale la primera vez por ejecución (indicador en memoria). |
| `paneles/panel_datos_separacion.py` | Pestaña **Datos y separacion**: junta los tres paneles siguientes y el botón **Confirmar y separar**, que confirma las columnas, separa y avanza. |
| `paneles/panel_dataset.py` | Desplegable **Datos**: ruta, tamaño y tabla del dataset; botón **Cargar otro**. |
| `paneles/panel_columnas.py` | **Columnas del modelo**: selectores de features y target. |
| `paneles/panel_separacion.py` | **Entrenamiento y test**: porcentaje, semilla y tamaños de los conjuntos. |
| `paneles/panel_preprocesado.py` | **Preprocesado**: tabla de valores inexistentes, estrategia y **Aplicar preprocesado** (crea el modelo y avanza). |
| `paneles/panel_modelo.py` | **Modelo**: fórmula, métricas (dos tarjetas en fila), gráfico a todo el ancho, descripción y **Guardar modelo**. `al_entrar` crea el modelo si falta. |
| `paneles/panel_prediccion.py` | **Prediccion**: un campo por entrada y **Realizar predicción**. |
| `componentes/` | Piezas reutilizables: explorador de archivos, diálogo de guardado, confirmación, tabla, selectores, fórmula, gráfico y la lógica de los botones de carga (`carga_dataset.py`, `carga_modelo.py`). |
| `avisos.py`, `tema.py`, `recursos/` | Notificaciones, colores, CSS, logo y fuente. |

## 3. Relación entre la lógica y la interfaz

La GUI nunca guarda estado propio ni llama directamente a `dominio/` o `datos/` para hacer un paso: todo pasa por la sesión.

```
  Usuario pulsa un botón
          │
          ▼
  gui/paneles/panel_X.py ── llama a ──► Sesion.<operación>()
                                            │
                                            ├─► dominio/… (cálculo)
                                            ├─► datos/…   (archivos)
                                            │
                                    guarda el resultado y
                                    borra los pasos siguientes
                                            │
                                            ▼
                                   Sesion._avisar()
                                            │
          ┌─────────────────────────────────┘
          ▼
  Cada Panel.actualizar() lee la sesión y se vuelve a pintar
```

- Si la operación falla, la sesión lanza un `ErrorSikorius`, **no cambia nada**, y el panel muestra el mensaje (con `avisos.notificar_aviso` en los botones que avanzan de etapa: así se ve que no se ha avanzado).
- Como el estado está en la sesión y no en los paneles, al recargar la página cada panel muestra lo que ya estaba hecho.
- Gracias a esta separación, `dominio/`, `datos/` y la sesión se prueban sin abrir la interfaz.

Ejemplo, confirmar las columnas y separar los datos:

1. `PanelDatosSeparacion` lee los selectores de `PanelColumnas` y los campos de `PanelSeparacion` y llama a `sesion.confirmar_y_separar(features, target, texto_porcentaje, texto_semilla)`.
2. La sesión valida todo, usa `dominio.separacion` para separar, guarda la selección y los conjuntos y borra el preprocesado y el modelo anteriores.
3. La sesión avisa; `PanelSeparacion` muestra los tamaños y `PanelPreprocesado` recalcula los valores inexistentes.
4. `PanelDatosSeparacion` llama a `Pestanas.avanzar_desde("datos")`, que pregunta a la sesión adónde ir (`etapa_tras_aplicar`): a **Preprocesado** si hay valores inexistentes y si no a **Modelo**, donde el modelo se crea al entrar.

## 4. Tests

`tests/` tiene la misma estructura que `src/sikorius/`: `tests/dominio/`, `tests/datos/`, `tests/aplicacion/` y `tests/gui/`. Los datos y sesiones comunes están en `tests/conftest.py`. Cómo ejecutarlos: [CONTRIBUTING.md](../CONTRIBUTING.md#comprobar-antes-de-fusionar).

### Tests de propiedades

`tests/propiedades/` prueba la lógica con [Hypothesis](https://hypothesis.readthedocs.io/): en vez de unos pocos ejemplos escritos a mano, cada test describe una regla que se cumple con cualquier entrada válida y Hypothesis genera cientos de entradas (y, si una falla, la reduce al caso más pequeño). `test_propiedades.py` cubre la separación (tamaños exactos, ninguna fila perdida ni repetida, misma semilla, misma separación), el ciclo del modelo (entrenar, métricas, fórmula, guardar, cargar y predecir), la persistencia (guardar y cargar es la identidad), el importador (escribir un DataFrame en CSV, XLSX o SQLite y volver a importarlo) y la lectura de los valores de la predicción. `test_sesion_estados.py` es una máquina de estados de la sesión: prueba secuencias aleatorias de pasos y comprueba después de cada uno que cambiar un paso borra los posteriores, que las pestañas abiertas corresponden a los pasos hechos, que guardar quita los cambios sin guardar, etc. Los tests de ejemplo de `tests/dominio`, `tests/datos` y `tests/aplicacion` quedan para los errores, los formatos exactos y los casos límite que las propiedades no generan; los casos que no se pueden probar por una limitación conocida están marcados con `LIMITACION` en el código de la propiedad.

Por defecto se usa el perfil `rapido` (pocos ejemplos, para que toda la suite tarde unos segundos). Antes de publicar una versión, o después de cambiar la lógica, conviene pasar el perfil `exhaustivo` (3000 ejemplos por propiedad, unos minutos):

```bash
uv run pytest tests/propiedades --hypothesis-profile=exhaustivo
```

Si Hypothesis encuentra un fallo, lo guarda en `.hypothesis/` y lo repite primero en la siguiente ejecución. Los perfiles están en `tests/conftest.py`.

La calidad de los tests de la lógica se puede medir con mutation testing (`uv run mutmut run`, configurado en `[tool.mutmut]` del `pyproject.toml`): mutmut cambia el código de `dominio/` y `datos/` (un `<` por `<=`, un número por otro...) y comprueba que algún test falla.

### Pruebas funcionales

`herramientas/` está fuera del paquete (`src/`) y no forma parte de la aplicación. Contiene las pruebas funcionales del plan de pruebas: `herramientas/funcionales/` (Playwright) y `herramientas/probador_llm/` (agente con un LLM). Sus dependencias están en el grupo `probador` del `pyproject.toml`, y sus propios tests en `tests/herramientas/`. Ver [`pruebas-funcionales.md`](pruebas-funcionales.md) y [`pruebas_con_llm.md`](pruebas_con_llm.md).

## 5. Dónde añadir una funcionalidad nueva

1. La lógica, en `dominio/` (o en `datos/` si lee o escribe archivos), con sus tests.
2. Una operación en `Sesion` que la use y guarde el resultado.
3. Un panel o componente en `gui/` que llame a esa operación y se pinte en `actualizar()`.
