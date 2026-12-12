# Hoja de ruta

Meta: una app que se instala, audita en tu computadora, guarda el historial, muestra un panel tipo Looker Studio y baja informes en PDF. GitHub y Google pasan a ser opcionales.

| Etapa | Qué incluye | Estado |
|---|---|---|
| 1 | Pestaña **Dashboard** resumida en cada planilla (por gravedad, categoría, regla, peores páginas, velocidad) | Hecha |
| 2 | **Modo local**: carpeta en tu PC en vez de Sheets, con el mismo historial (nuevo / recurrente / resuelto) | Hecha |
| 3 | **Informe PDF** de cada sitio (local y desde cualquier libro con la misma forma) | Hecha |
| 4 | **App instalable** con el panel dentro (Windows y macOS), que audita en local, agrega sitios y baja el PDF | Hecha; falta probarla con tu uso real |
| 5 | **Programar auditorías** (semanal, solas, con la app cerrada): tarea programada de Windows / launchd en macOS | Hecha |
| 6 | Avisos: que la app te diga qué empeoró desde la corrida anterior (puntaje, nuevos críticos) | Hecha |
| 7 | JavaScript en la app instalada (botón que descarga el navegador de renderizado una vez) | Hecha; la descarga real solo se prueba en tu PC |
| 8 | Búsquedas reales (Search Console) en modo local, con tu propia cuenta de Google (OAuth de escritorio) | Hecha; falta probarla con Google real |
| 9 | Señales de riesgo y ataques (hackeo, SEO negativo, zona gris, buenas prácticas), solo detección | Hecha (v0.3.6); falta medir falsos positivos en sitios reales |
| 10 | **GEO**: matriz de bots de IA y reglas GEO-001..006 ([GEO.md](GEO.md)) | Hecha (v0.3.7) |
| 11 | **Conexiones**: panel de PageSpeed y Search Console con estado y prueba real | Hecha (v0.3.8); Google real sin probar |
| 12 | Calibrar el puntaje con casos reales y firmar los instaladores | Pendiente: necesita datos de más sitios y certificados de pago |
| 13 | **Palabras clave**: intención de cada consulta, oportunidades, canibalización e intención desalineada (KW-001/002), con sección en el PDF ([KEYWORDS.md](KEYWORDS.md)) | Hecha (v0.4.0 y 0.4.2); falta probarla con Search Console real |
| 16 | **Tablero «Búsqueda en Google» estilo Looker Studio**: tema oscuro, 6 pestañas, filtros, 16 meses de historia, Δ contra período anterior ([APP.md](APP.md)) | Hecha (v0.6.0); probada en navegador real con datos simulados, falta con Google real |
| 15 | **Tablero de Search Console** (primera versión, reemplazada por la etapa 16) (tarjetas con comparación, evolución diaria, tablas con barras, dispositivos, países y posiciones) ([APP.md](APP.md)) | Hecha (v0.5.0); probada en navegador real con datos simulados, falta con Google real |
| 14 | **Bing Webmaster Tools**: consultas de Bing con clave gratuita, en Conexiones | Hecha (v0.4.1); probada con un servidor simulado, falta una clave real |

Decisiones de diseño:
- Los dos modos (GitHub+Sheets y local) usan **el mismo motor y el mismo formato de datos**, así que un cambio de reglas vale para ambos.
- Las credenciales de Google nunca viven en la app: el modo local no las necesita.
- El panel es la misma pantalla para la app y para la vista en claude.ai.


## Camino a la versión estable

Las prioridades 1 a 4 definen si la versión es estable; 5 a 7, si se puede entregar a clientes. Casi ninguna se resuelve escribiendo código: necesitan datos reales y tu computadora.

| # | Qué falta | Criterio de terminado | Estado |
|---|---|---|---|
| 1 | Validar con 5 a 10 sitios reales contra Search Console o revisión manual | Falsos positivos medidos por regla; reglas ruidosas corregidas o bajadas de gravedad | Pendiente: faltan los sitios y saber cuáles son propios o de clientes |
| 2 | Calibrar el puntaje con esos casos | El puntaje ordena los sitios como lo haría un auditor humano | Pendiente (depende de 1) |
| 3 | Probar en Windows real: Edge, instalador, actualización, aviso de «resultados falsos» | «Probar navegador» en verde y una auditoría completa sin intervención | Pendiente: solo se puede probar en tu PC |
| 4 | Probar Google y Bing reales (Search Console con tu cuenta; clave de Bing) | Propiedades listadas y datos en el panel, incluida la tarjeta de palabras clave | Pendiente |
| 5 | Firmar el ejecutable | Instala sin advertencia de «editor desconocido» | Pendiente: certificado de pago |
| 6 | Robustez: sitios grandes, errores intermitentes, bloqueos, macOS real | Sin cuelgues; límites claros de tiempo y memoria | Parcial: ver medición abajo |
| 7 | Licencia con titular definido, guía para clientes, PDF entregable | Un cliente lo usa sin ayuda | Pendiente |
| 8 | Opcionales: prueba de visibilidad en IA con clave gratis de Gemini | Solo si hace falta | Sin empezar |

### Robustez: medición con un sitio simulado (2026-12-02)

Sitio local con páginas de ~700 palabras, 15 enlaces internos cada una, sin pausa entre pedidos, en el entorno de pruebas:

| Páginas | Rastreo | Reglas | Memoria máxima | Incidencias |
|---|---|---|---|---|
| 500 | 22 s | 0,4 s | 45 MB | 76 |
| 3 000 | 133 s | 7,9 s | 75 MB | 433 |

- El rastreo escala de forma lineal (~44 ms por página) y la memoria es baja.
- El cuello de botella eran las comparaciones de páginas casi idénticas dentro de una carpeta (todas contra todas). Se aceleró sin cambiar resultados (se prueba contra la versión lenta): 3 000 páginas bajaron de ~8–10 s a ~6 s. Sigue siendo cuadrático en el peor caso.
- Las reglas crecen más que lineal (6 veces más páginas, ~20 veces más tiempo). Con 10 000 páginas se estiman ~90 s: aceptable, pero conviene revisar qué regla domina antes de prometer sitios muy grandes.
- En un sitio real pesa más la pausa de cortesía entre pedidos (`delay_seconds`) que el cómputo: con 1 s por pedido, 3 000 páginas son ~50 minutos.
- Medido solo en un servidor local: no incluye latencia real, errores intermitentes ni bloqueos.

### Validación en sitios reales (2026-12-02, GitHub Actions)

Se auditaron 3 sitios reales (2 propios y 1 de competencia) con el workflow `Validación en sitios reales`
(`validacion/sitios.txt`, `scripts/validacion.py`). Resultado:

| Hallazgo de la validación | Qué era | Qué se hizo |
|---|---|---|
| ONP-006 «imagen sin alt» en 12 páginas | **Falso positivo**: un píxel de Facebook dentro de `<noscript>` | Los píxeles de seguimiento y las imágenes de 1x1 o dentro de `<noscript>` ya no cuentan |
| Puntaje 15 y 13,5 en sitios sin problemas altos ni críticos | **Calibración mala**: la suma lineal por página contaba un mismo problema decenas de veces | Puntaje v2: cada regla cuesta como máximo su peso. Los mismos sitios quedan en ~63 y ~67 (provisorio) |
| Página casi sin texto con un iframe | Hallazgo **real** que no existía como regla | Nueva ONP-007 (baja); excluye videos, mapas, reservas conocidas y los marcos internos de Google Sites |
| ONP-007 en la portada de Google Sites | **Falso positivo** propio: el iframe era `gstatic.com`, infraestructura de Google | Se excluyó `gstatic.com` |
| Títulos repetidos entre `/` y `/en/` | **Real**: la versión en inglés copia el título en español | Sin cambio de regla; ya no infla el puntaje |

Quedan abiertos: confirmar WHT-002 (portada sin datos estructurados) y la ausencia de H1 en archivos de WordPress
con más sitios, y repetir la validación con 5 a 10 sitios antes de dar el puntaje por calibrado.

## Etapa 17 · Datos de IA, indexación real y calidad on-page (v0.8.0)

- Search Console: se piden los datos de IA generativa (`scope=generativeAi`) y la inspección de URL (60 páginas por auditoría, tope por cuota de Google). Nueva pestaña «Indexación» en la planilla y dos pestañas nuevas en el tablero.
- Reglas nuevas: ONP-008 a ONP-012 (largo de título y descripción, descripciones repetidas, saltos de encabezado, imágenes sin dimensiones), SCH-002 (Product/LocalBusiness incompletos), PERF-006 (Core Web Vitals en «necesita mejorar»), GSC-004 (página del sitemap no indexada) y GSC-005 (Google eligió otro canonical).
- Los puntajes pueden bajar unos puntos por las reglas nuevas (todas de severidad baja o media).
- Sin verificar contra Google real: el parámetro de IA y la inspección de URL se probaron con datos simulados.
