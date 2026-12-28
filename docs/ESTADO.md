# Estado del proyecto (28 de diciembre de 2026)

Para retomar en un chat nuevo. Leé este archivo y `docs/ROADMAP_ACCIONES.md` antes de tocar nada.

## Versión publicada
- Última: **app-v0.11.7** (compilación y pruebas verdes; 350 pruebas). Repositorio `UsuarioComun94/seo.auditor`.
- Motor Python en `src/seo_auditor`, app local en `src/seo_auditor_app` (panel en `web/index.html`), reglas en `rules/rules.yaml`.

## Qué existe
- Auditoría con reglas determinísticas, puntaje v2, comparación contra la corrida anterior, señales de riesgo (solo detección), PageSpeed/CrUX, Search Console (8 pestañas), Bing, GEO y palabras clave.
- **Acciones y cambios** (v0.9.0): compara 28 días contra los 28 anteriores con causa probable (inferencia) y cruza métricas en acciones P0–P3, separadas por plataforma.
- **Pauta, solo lectura** (v0.10.0–0.11.0): Meta, ChatGPT, TikTok y Google Ads. Nada verificado contra cuentas reales.
- Reglas del rastreo agregadas en 0.11.x: TECH-019..022, INT-002/003, GEO-007/008.
- Guías de alta con enlaces en Conexiones, incluidas tarjetas informativas de LinkedIn Ads y GA4 (esos conectores no existen todavía).
- `docs/GUIA_PRUEBAS.md`: qué debe probar Giovanni con sus cuentas reales.
- `scripts/diagnostico_pagina.py`: mide el texto de una página renderizada y muestra sus iframes.

## Problema abierto: sitio de Google Sites de Giovanni (probablemente resuelto, falta confirmar)
Sitio `https://sites.google.com/view/juanponzio/home`, config local `clients/misitio.yaml`, modo `own`. Su texto está en un iframe de código incrustado (`gstatic.com/atari/embeds/.../intermediate-frame-minified.html`, visible, 1280x843), así que la página propia tiene solo 15-20 palabras y ningún encabezado.
- Causa probable (inferencia): Sites inserta el iframe después de `networkidle`; el rastreador leía el HTML antes. Corregido en **0.11.7** (`Renderer.render` espera 1,5 s y baja la página una vez). Con una página local con iframe diferido, ahora lo ve.
- Resultado real tras 0.11.7 (28/12): 1 medio y **9 bajos** (antes 8). El hallazgo de más podría ser ONP-007, pero **no se vio la lista**: confirmarlo con `Import-Csv` sobre `issues.csv` de la última carpeta de `salida\juanponzio`.
- Si ONP-007 aparece: explicarle cómo pasar su contenido a bloques de texto y títulos del editor de Sites (usar el estilo de título para tener H1, escribir un título de página que diga qué hace) y volver a auditar para comparar.
- Si no aparece: pedir el resultado de `python scripts/diagnostico_pagina.py <url> 2>&1 | clip` (con el entorno `(.venv)` activo) y revisar si el parser descarta el iframe (`_MEDIA_EMBED_RE` en `checks.py`, marca `#sites-embed` en `parser.py`).
- Los demás hallazgos de ese sitio (HSTS, robots sin Sitemap, HTML de 1,4 MB, datos estructurados, meta description y Open Graph) son de la plataforma o probablemente no editables.

## Pendientes
- Conector de LinkedIn Ads: espera la aprobación de su Advertising API (guía en Conexiones).
- Conector de GA4: espera el rol Lector en cada propiedad.
- Planilla mensual de citaciones en IA (etapa C): necesita que defina las consultas a medir.
- Pruebas con cuentas reales de Meta, ChatGPT, TikTok y Google Ads. Sin verificar: la forma de la respuesta de TikTok y la situación del developer token de Google.
- CPA máximo y margen por cliente, para las acciones de pauta.
- `exterra.com.ar`: marcar `activo=FALSE` en su hoja Panel.
- Informe PDF de acciones y reglas que crucen pauta con SEO (etapa F).

## Cómo trabajar con Giovanni
- Respuestas de consultor en español rioplatense, distinguiendo Hecho, Inferencia y Opinión.
- Comandos de PowerShell: cada uno en su propio bloque y terminando en `2>&1 | clip`, para que pegue la salida en el chat. Él abre PowerShell en `C:\Windows\System32`: empezar siempre con `cd $HOME\seo.auditor`.
- Google Drive y Calendar: no tocarlos sin que él lo pida y confirme.
- No pegar enlaces de artefactos. Las claves y tokens no se muestran ni se registran.
- Plan gratuito: sin control de navegador ni de la computadora.
- Probar a fondo antes de pedirle que pruebe.

## Publicar una versión
1. Subir `__version__` en `src/seo_auditor_app/__init__.py`, correr `python -m pytest -q`, commit con las líneas de atribución, `git push origin HEAD:main`.
2. `gh api -X POST repos/UsuarioComun94/seo.auditor/actions/workflows/app.yml/dispatches -f ref=main -f 'inputs[release_tag]=app-vX.Y.Z'`
3. Esperar con `sleep` de hasta 2 minutos por vez. Estado: `gh api 'repos/UsuarioComun94/seo.auditor/actions/runs?per_page=3' -q '.workflow_runs[]|"\(.name) \(.status) \(.conclusion)"'`. Archivos: `gh api repos/UsuarioComun94/seo.auditor/releases/tags/app-vX.Y.Z -q '.assets[].name'`.
