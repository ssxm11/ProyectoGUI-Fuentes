# MinPol - interfaz Pygame

## Ejecución

1. Instala Python 3.10 o posterior y MiniZinc con el solver Gecode.
2. Desde esta carpeta, instala la dependencia de la interfaz:

   ```powershell
   python -m pip install -r requirements.txt
   ```

3. Coloca el modelo `Proyecto.mzn` en la carpeta raíz del proyecto (un nivel
   arriba de `ProyectoGUIFuentes`); también se acepta en esta misma carpeta.
   El adaptador acepta la salida de texto del modelo actual y salida JSON con
   polarización, matriz `x` y costo consumido.
4. Ejecuta:

   ```powershell
   python gui_app.py
   ```

   `python app.py` sigue disponible como lanzador compatible.

5. Ejecuta las pruebas unitarias y de integración desde esta carpeta:

   ```powershell
   python -m unittest discover -v
   ```

   Las pruebas de integración resuelven el ejemplo de
   `DatosProyecto/ejemplo_enunciado.mpl` y las cinco instancias de `MisInstancias/`
   usando MiniZinc y Gecode. Cada instancia del resumen usa un límite de 15
   segundos; se valida la factibilidad, pero ese límite no certifica optimalidad.

El selector `.mpl` y la resolución MiniZinc se ejecutan en hilos secundarios.
Cada resolución de la interfaz tiene un límite de MiniZinc de 2 minutos y una
salvaguarda de 125 segundos en Python. Si el solver devuelve una solución
factible al alcanzar el límite, la interfaz la muestra con el aviso
`Solución Factible (Timeout 2 min)`; los errores de formato, configuración o
ejecución se muestran como errores.
La matriz de movimientos mantiene fijos los encabezados y permite desplazarse
en ambos ejes con la rueda del ratón (usa Shift para el eje horizontal); las
celdas con movimientos muestran su detalle al pasar el cursor.
El programa busca primero `Proyecto.mzn` en la carpeta raíz y guarda allí
`DatosProyecto.dzn`, junto al modelo. Si no está, busca ambos en la carpeta GUI.

## Formato de entrada

El archivo `.mpl` debe tener exactamente `m + 7` líneas: `n`, `m`, los
vectores `p`, `v` y `ce`, las `m` filas de la matriz `c`, `ct` y `MaxMovs`.
Los vectores y filas de la matriz usan comas como separador. `n` debe ser
positivo, `p` debe sumar `n`, y los valores `v_i` deben estar ordenados dentro
del rango `[0, 1]`. Los costos y límites deben ser no negativos.
