# Análisis de los Excel actuales (RH y SSO, recibidos 11-oct-2026)

## Estructura común (misma plantilla)
- Hoja `Cronograma` (+ `Hoja1` oculta con la lista de responsables para el desplegable).
- Fila 3: título "CRONOGRAMA DE ACTIVIDADES DEPARTAMENTO …". Fila 4: FECHA ACTUAL (=HOY()), FECHA INICIO (J4), FECHA FIN (M4).
- Filas 5-8: contadores por status (tarjetas dibujadas como formas encima de la hoja).
- Fila 13: encabezados `# | Actividades | Evidencia esperada | Responsable | Fecha Inicio | Fecha Fin |
  Días restantes | Status | Avance Real % | Avance Esperado %` + 122 columnas diarias (L..EC), solo ~33 visibles.
- Fila 14: marcador "DEPARTAMENTO …" y totales. Datos desde la fila 15; formato preparado hasta la fila ~225.
- Enlace externo a `CRONOGRAMA DE ACTIVIDADES RSPO - PLANTA (2).xlsx`: existe un archivo maestro de planta.

## Fórmulas y reglas implícitas
| Columna | Fórmula | Observación |
|---|---|---|
| Fecha Inicio | `=$J$4` | todas las filas comparten el inicio del plan |
| Días restantes | `=IF(G>0,IF(J=1,"0",G-HOY()),"")` | devuelve texto "0" al completar |
| Status | lista: Sin Empezar / En Proceso / Atrasado / Completado | **manual** |
| Avance Real | `=IF(I="CompletadO",1,0)` | binario 0 % / 100 % |
| Avance Esperado | `1-((G-HOY())/(G-F))` acotado 0..1 | lineal en el tiempo |
| Gantt diario | formato condicional azul entre F y G; gris fines de semana | códigos PR/X/C (amarillo/rojo/verde) **sin uso** |

## Problemas detectados
1. **Estado vencido manual y desactualizado.** Al 11-oct-2026: SSO 9/23 vencidas figuran "Sin Empezar";
   RH #17 venció el 30-sep y figura "En Proceso". El contador "Atrasado" marca 0 en ambos.
2. **Columnas con significado distinto por departamento** (RH: hallazgo + acción; SSO: acción + evidencia).
3. **Lista de responsables copiada:** `Hoja1` de SSO tiene Responsable A (RH) y otros dos nombres, pero el responsable es
   Responsable B (SSO).
4. **FECHA FIN del encabezado como texto** (`'15-07-23'`), lo que deja en 0 el conteo de fines de semana (G8).
5. **Un único responsable por departamento** (Responsable A (RH), Responsable B (SSO)): ¿es el coordinador o el ejecutor?
6. **Sin campo de evidencia aportada, fecha real de cierre, observaciones ni tipo de hallazgo/cláusula.**
7. Volumen: RH 20 acciones (vencen entre 30-sep y 31-dic), SSO 23 (28-sep a 30-dic).

## Qué conserva la plataforma
Las mismas columnas, las tarjetas de conteo, el avance esperado y el Gantt. Agrega lo que falta:
condición automática, evidencia con aprobación, historial y consolidación entre departamentos.
