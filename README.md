# MinPol - interfaz Pygame

## Ejecución

1. Instala Python 3.10 o posterior y MiniZinc con el solver Gecode.
2. Desde esta carpeta, instala la dependencia de la interfaz:

   ```powershell
   python -m pip install -r requirements.txt
   ```

3. Coloca el modelo `Proyecto.mzn` en esta misma carpeta. El modelo debe
   aceptar `DatosProyecto.dzn` y emitir una solución JSON que incluya
   `polarization_final`, la matriz `x` y `budget_used`. También puede emitir `p_final`
   y `moves_total`. Se aceptan las variantes españolas indicadas
   por el adaptador de resultados.
4. Ejecuta:

   ```powershell
   python app.py
   ```

El selector `.mpl` y la resolución MiniZinc se ejecutan en hilos secundarios.
Los errores de formato, configuración o ejecución se muestran en la interfaz.
El archivo `DatosProyecto.dzn` se crea en esta carpeta al iniciar la resolución.

## Formato de entrada

El archivo `.mpl` debe tener exactamente `m + 7` líneas: `n`, `m`, los
vectores `p`, `v` y `ce`, las `m` filas de la matriz `c`, `ct` y `MaxMovs`.
Los vectores y filas de la matriz usan comas como separador. `p` debe sumar
`n`; `v_i` se valida dentro del rango `[0, 5]`; los costos y límites deben ser
no negativos.
