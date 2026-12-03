# SIKORIUS v1.0.2

Versión de mantenimiento de SIKORIUS, una aplicación en Python para crear y
visualizar modelos de regresión lineal simple y múltiple a partir de datos en
CSV, Excel y SQLite, hacer predicciones y guardar los modelos, todo desde una
interfaz gráfica que se abre en el navegador (NiceGUI).

**Estado del proyecto:** estable. Esta versión completa el plan de pruebas
funcionales y corrige las pruebas automáticas de Playwright. No hay cambios en
la aplicación ni en el formato de los modelos guardados: los archivos JSON de
las versiones 1.0.x se siguen pudiendo cargar.

## Cambios desde la versión 1.0.1

Desde la versión anterior no se ha fusionado en `dev` ninguna rama `feature/`.
Los cambios de esta versión van en la rama `fix/completar-plan-pruebas`.

### Pruebas

- Plan de pruebas funcionales completado y primera ejecución registrada
  (historia #29) sobre `dev` @ `3d9b531`: 87 de 87 casos correctos, CP-64 y
  CP-85 pendientes de probar a mano, y CP-89 a CP-92 no aplican porque el
  asistente con LLM no está en esta versión.
- Pruebas de Playwright corregidas para que coincidan con el plan:
  - **CP-57:** comprueba "Guardar modelo" con el flujo actual (el modelo se
    crea solo al confirmar y separar).
  - **CP-84:** vuelve a poner el porcentaje de test a 20 antes de crear el
    modelo.
  - **CP-87:** ya no falla de forma intermitente si un botón se redibuja
    mientras se mide.
  - **CP-93:** comprueba los mensajes de éxito de cada paso y el resultado de
    la predicción, que no tiene mensaje de éxito.

### Documentación

- `docs/plan_pruebas.md` con los casos CP-57 y CP-93 corregidos y el registro
  de la primera ejecución.
- `docs/pruebas_funcionales.md` con los cambios de las pruebas.
- README con la versión actual (indicaba aún la 1.0.0).

## Limitaciones conocidas

- Solo se lee una hoja de Excel y una tabla de SQLite; si hay más, la
  aplicación avisa.
- Solo se pueden usar columnas numéricas como entrada y salida.
- Columnas cuyo nombre solo se distingue por el tipo (por ejemplo, `1`
  numérico y `"1"` texto) aparecen repetidas en los selectores y no se pueden
  elegir por separado.
- La aplicación está pensada para usarse en local por una persona.
- Un modelo cargado no muestra el gráfico del ajuste, porque el archivo no
  guarda los datos.

## Instalación y uso

Consulta el [README de esta versión](https://github.com/xabierpc/SIKORIUS/blob/v1.0.2/README.md).
