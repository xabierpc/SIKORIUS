# SIKORIUS v1.0.1

Versión de mantenimiento de SIKORIUS, una aplicación en Python para crear y
visualizar modelos de regresión lineal simple y múltiple a partir de datos en
CSV, Excel y SQLite, hacer predicciones y guardar los modelos, todo desde una
interfaz gráfica que se abre en el navegador (NiceGUI).

**Estado del proyecto:** estable. Esta versión mejora el flujo de la interfaz
y amplía las pruebas, sin cambiar el formato de los modelos guardados: los
archivos JSON de la versión 1.0.0 se siguen pudiendo cargar.

## Cambios desde la versión 1.0.0

Agrupados según las ramas `feature/` y `fix/` fusionadas en `dev` desde la
versión anterior.

### Funcionalidades

- Mejoras de la interfaz (tarea 174):
  - Las pestañas **Datos** y **Variables y separacion** se juntan en
    **Datos y separacion**. La tabla del dataset va en un desplegable que se
    puede plegar, y un solo botón, **Confirmar y separar**, confirma las
    columnas y separa los datos a la vez.
  - Desaparecen los botones **Continuar** y **Crear modelo**. El último botón
    de cada pestaña aplica lo que hay en ella y, si todo es correcto, pasa a
    la siguiente; si algo no es válido, avisa y se queda en la misma pestaña.
  - Si las columnas elegidas no tienen valores inexistentes, se pasa
    directamente a **Modelo** (Preprocesado sigue disponible).
  - El modelo se crea solo al entrar en **Modelo** y se vuelve a crear si
    cambian los datos, las columnas o la separación.
  - Las métricas de entrenamiento y de test se muestran en dos tarjetas, una
    al lado de la otra, y la pestaña activa se marca con fondo de color.
  - La animación del logo de **Inicio** solo se ve la primera vez que se abre
    la aplicación.

### Pruebas

- Pruebas basadas en propiedades con Hypothesis (`tests/propiedades/`).
- Configuración de mutation testing con mutmut para la lógica
  (`uv run mutmut run`).
- Pruebas unitarias, de interfaz y funcionales adaptadas al nuevo flujo de
  pestañas y botones (ver `docs/pruebas_funcionales.md`).

### Documentación

- README con la guía de uso actualizada al nuevo flujo.
- Plan de pruebas, pruebas funcionales y estructura del código actualizados.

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

Consulta el [README de esta versión](https://github.com/xabierpc/SIKORIUS/blob/v1.0.1/README.md).