# Estado del proyecto (28 de diciembre de 2026)

Para retomar en un chat nuevo. Leé este archivo y `docs/ROADMAP_ACCIONES.md` antes de tocar nada.

## Versión publicada
- Última: **app-v0.11.6** (compilación y pruebas verdes; 350 pruebas). Repositorio `UsuarioComun94/seo.auditor`.
- Motor Python en `src/seo_auditor`, app local en `src/seo_auditor_app` (panel en `web/index.html`), reglas en `rules/rules.yaml`.

## Qué existe
- Auditoría con reglas determinísticas, puntaje v2, comparación contra la corrida anterior, señales de riesgo (solo detección), PageSpeed/CrUX, Search Console (8 pestañas), Bing, GEO y palabras clave.
- **Acciones y cambios** (v0.9.0): compara 28 días contra los 28 anteriores con causa probable (inferencia) y cruza métricas en acciones P0–P3, separadas por plataforma.
- **Pauta, solo lectura** (v0.10.0–0.11.0): Meta, ChatGPT, TikTok y Google Ads. Nada verificado contra cuentas reales.
- Reglas del rastreo agregadas en 0.11.x: TECH-019..022, INT-002/003, GEO-007/008.
- Guías de alta con enlaces en Conexiones, incluidas tarjetas informativas de LinkedIn Ads y GA4 (esos conectores no existen todavía).
- `docs/GUIA_PRUEBAS.md`: qué debe probar Giovanni con sus cuentas reales.
- `scripts/diagnostico_pagina.py`: mide el texto de una página renderizada y muestra sus iframes.

## Problema abierto (prioridad)
El sitio de Google Sites de Giovanni (`https://sites.google.com/view/juanponzio/home`, config local `clients/misitio.yaml`, modo `own`) sale con 20 palabras, sin H1 y sin la regla ONP-007.
- Hecho: el navegador ve 15 palabras, 0 encabezados y 1 iframe con `title="Elemento insertado personalizado"` y `src` en `https://www.gstatic.com/atari/embeds/...`. El contenido que él ve está dentro de ese iframe.
- Corrección hecha en 0.11.6: el parser marca ese iframe con `#sites-embed` cuando su etiqueta indica código incrustado, y la regla ONP-007 deja de tratarlo como video o mapa. Probado con HTML armado: funciona.
- Con la versión corregida el resultado real **siguió igual**, sin ONP-007. No está confirmado que haya hecho `git pull`.
- Siguiente paso: pedirle que corra `git pull` y el diagnóstico (`python scripts/diagnostico_pagina.py <url> 2>&1 | clip`). El diagnóstico ahora imprime tamaño y contenedores de cada iframe. Hipótesis: el iframe cuenta como oculto por un contenedor con `aria-hidden` o `style`, o el rastreador lee otra versión del HTML.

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
