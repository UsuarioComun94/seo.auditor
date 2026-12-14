# Roadmap secundario: conectores de pauta, métricas SEO/GEO avanzadas y apartado «Acciones»

Fecha de la revisión: 2026-12-13. Estado: **etapas B, E (v0.9.0) y A1 (v0.10.0) y A2 (v0.11.0) hechas; LinkedIn, GA4 y el PDF de acciones pendientes**. Ver la tabla de etapas al final.
Cada etapa se cierra con tests, prueba en navegador con servidores simulados y release, igual que el roadmap principal.

## 1. Verificación de los conectores que existen hoy

| Conector | Cómo se conecta | Qué se probó | Qué NO se probó |
|---|---|---|---|
| Google (Search Console, inspección de URL, IA) | OAuth local con el ID de cliente del usuario | Flujo completo contra un servidor simulado, guardado sin exponer secretos, desconexión, prueba de conexión | Nunca contra Google real; el alcance `webmasters.readonly` se cree suficiente para inspección de URL pero no está verificado |
| PageSpeed / CrUX | Clave de API | Llamadas y reintentos con servidor simulado, prueba de clave | Cuota real vigente |
| Bing Webmaster | Clave de API | Servidor simulado, prueba de clave | Clave real |
| Navegador (JS) | Playwright local | Instalación y prueba real en el sandbox | Windows/macOS reales |
| **Meta Ads, Google Ads, TikTok Ads, LinkedIn Ads, ChatGPT Ads** | **No existen** | — | **Hay que construirlos (etapa A)** |
| GA4 | No existe | — | Necesita acceso del usuario a cada propiedad (etapa D) |

Conclusión: los tres conectores existentes funcionan contra simulaciones, ninguno se probó con cuentas reales. Los de pauta no existen.

## 2. Qué dicen las fuentes oficiales sobre cada API de pauta

| Plataforma | Autenticación | Lectura de métricas | Acceso / fricción | Verificado en |
|---|---|---|---|---|
| ChatGPT Ads | Clave de API de anunciante, `Authorization: Bearer`, base `api.ads.openai.com` | `GET /v1/ad_account/insights` (y por campaña, grupo y anuncio); conversiones por `POST /v1/conversions/insights`. Impresiones, clics, gasto, CTR, CPC, CPM, conversiones, CPA, ROAS; cortes por país, dispositivo, plataforma y producto; hasta 365 días; 2.000 filas por informe | La página no aclara beta ni países. **No documenta reporte a nivel de prompt o consulta** (un medio especializado dice que OpenAI no planea hacerlo; no lo confirmé en fuente oficial) | developers.openai.com/ads/reporting (leída hoy) |
| Meta Ads | Token de usuario del sistema (system user, no vence) o token OAuth de larga duración (~60 días) con `ads_read` | Marketing API, endpoint Insights | Acceso estándar o avanzado a `ads_read`: la página de autenticación no lo explica, falta verificar en otra página | developers.facebook.com, autenticación (leída hoy) |
| Google Ads | OAuth. La página oficial de niveles de acceso dice que **los developer tokens se retiraron el 9/9/2026** y que el acceso se asigna por proyecto de Google Cloud: Test, Explorer (2.880 operaciones/día en producción, sin planificador de palabras clave), Basic (15.000, requiere verificación de marca) y Standard (ilimitado, auditoría de ~10 días hábiles) | Consultas GAQL (solo lectura) | Explorer alcanza para leer informes de pocas cuentas; el cambio de developer token a proyecto de Cloud es reciente: **hay que re-verificar el flujo exacto antes de programar** | developers.google.com/google-ads/api/docs/api-policy/access-levels (leída hoy) |
| LinkedIn Ads | OAuth 3 patas; permisos `r_ads` y `r_ads_reporting` | `GET /rest/adAnalytics` (gasto, impresiones, clics, a nivel de cuenta, campaña y creatividad) | Requiere aprobación del programa Advertising API; la página «Increasing Access» no se pudo abrir hoy, **sin verificar**. Versiones de API con retiro programado (202601 se retira el 15/1/2027) | learn.microsoft.com, reportes (leída hoy) |
| TikTok Ads | Token de acceso de una app de desarrollador; el ID de anunciante es opcional | Reportes integrados por anuncio, grupo, campaña y anunciante; audiencia por edad, género, país; latencia ~11 h; ventana de atribución por defecto 3 días | Hay que crear una app de desarrollador y pedir permisos; la documentación oficial no se pudo abrir hoy (solo un resumen de terceros), **sin verificar contra TikTok** | docs.airbyte.com (tercero) |

Decisión de diseño que sale de esto: **todos los conectores de pauta son de solo lectura** y guardan las credenciales solo en la carpeta local del usuario, como hoy `bing.key`. La clave nunca vuelve a la interfaz ni a los logs. Los tokens de Meta y la clave de ChatGPT Ads se pegan; Google, LinkedIn y TikTok necesitan registrar una app y se guían paso a paso.

## 3. Métricas SEO: qué toma hoy y qué falta

Hoy: 73 reglas (técnico 14, on-page 13, rendimiento 7, schema 3, hreflang 1, riesgo 22, Search Console 5, GEO 6, palabras clave 2) más Search Console (consultas, páginas, países, dispositivos, historia de 16 meses, IA de Google, inspección de URL), PageSpeed/CrUX y Bing.

Faltan, ordenadas por valor para el diagnóstico (hecho: no existen hoy; opinión: la prioridad):

| Prioridad | Métrica que falta | Por qué importa | De dónde sale |
|---|---|---|---|
| Alta | Profundidad de clics y reparto de enlaces internos (páginas importantes a 4+ clics, texto ancla genérico) | Define qué páginas Google descubre y pondera | Crawl propio |
| Alta | Contenido casi duplicado y contenido flaco por página (palabras, ratio texto/HTML) | Hoy solo hay flaco «a escala» y duplicados de título | Crawl propio |
| Alta | Cabeceras: `X-Robots-Tag`, HSTS, compresión, caché, peso de página y de imágenes, formato moderno | Indexación accidental y rendimiento | Crawl propio |
| Alta | Sesiones orgánicas, conversiones y rebote por página de entrada | Sin esto no se cruza SEO con negocio | GA4 (necesita acceso) |
| Media | Open Graph / Twitter Cards, favicon, breadcrumbs, FAQ/Review elegibles | Vista previa y resultados enriquecidos | Crawl propio |
| Media | Robots.txt: validación de sintaxis y reglas contradictorias; `lastmod` del sitemap inválido; variantes www/sin www, barra final | Duplicación de URLs | Crawl propio |
| Media | Hreflang completo (x-default, idioma inválido, canonical cruzado) | Hoy solo hay una regla | Crawl propio |
| Media | Vencimiento del certificado HTTPS | Caída de confianza y tráfico | Conexión TLS directa |
| Media | Alineación palabra clave–título–H1 por página con consultas reales | Oportunidades de CTR y posición | Search Console + crawl |
| Baja | Backlinks y dominios de referencia | Autoridad | APIs de pago o Bing (API de enlaces no confirmada) |
| Baja | Acciones manuales y problemas de seguridad | Penalizaciones | **No hay API pública**; se pide revisión humana |

Métricas GEO que faltan (hecho: hoy hay bots de IA, `nosnippet`, autor/fecha, `sameAs`, subtítulos y la IA de Google):

| Prioridad | Métrica GEO | Fuente | Nota |
|---|---|---|---|
| Alta | Visitas desde ChatGPT, Perplexity, Gemini, Copilot y Claude (referrers) | GA4 | Etapa D |
| Alta | Rastreos de bots de IA al sitio | Registros del servidor o CDN | Solo si el cliente da acceso; no es automático |
| Media | Presencia de marca en respuestas (muestreo mensual de 10 preguntas, manual) | Planilla de muestreo | Las respuestas varían; se mide tendencia |
| Media | Páginas con respuesta directa al inicio (párrafo de respuesta tras el título) | Crawl propio | Asociación observada en un estudio, no regla oficial |
| Media | Consistencia de entidad: nombre, dirección y teléfono iguales entre portada, contacto y schema | Crawl propio | |
| Baja | Citas y temas en Bing AI Performance | Panel de Bing | Sin API confirmada |
| Baja | Anuncios en ChatGPT: impresiones y clics por producto | ChatGPT Ads API | Etapa A, paga |

## 4. Apartado «Acciones»: diseño

Una pestaña nueva en el tablero (y en la planilla) con **una fila por acción**, agrupada por:

1. **Plataforma/canal**: SEO · GEO · Pauta → Meta · Google · TikTok · LinkedIn · ChatGPT.
2. Cada acción lleva: prioridad (por impacto y certeza), evidencia (las métricas cruzadas con sus valores), diagnóstico (causa probable, marcada como hecho, inferencia u opinión), qué hacer, cómo se mide, y criterio de decisión (qué hacer si mejora, empeora o queda igual).

Las acciones salen de **reglas de cruce** en un archivo `rules/actions.yaml` (sin IA, como las demás), que miran más de una métrica a la vez. Ejemplos:

| Cruce | Acción |
|---|---|
| Página con muchas impresiones y CTR bajo (Search Console) + título largo o duplicado (crawl) | Reescribir título y descripción; medir CTR a 28 días |
| Página con clics y no indexada de forma estable (inspección) + canonical distinto | Corregir canonical y pedir reindexación |
| Anuncio con CTR alto y conversión baja (pauta) + página de destino lenta o con CWV pobre (PageSpeed) | Arreglar velocidad antes de subir presupuesto |
| Gasto creciente con CPA sobre el máximo y frecuencia alta (Meta) | Renovar creatividades; no tocar la puja |
| Búsqueda de marca baja en Search Console + gasto en Google Ads sobre marca | Revisar canibalización de marca pagada y orgánica |
| Clics desde IA en Search Console cayendo + GPTBot/OAI-SearchBot bloqueados en robots | Revisar el bloqueo (decisión de negocio) |
| Anuncios en ChatGPT con clics y sin conversiones + página sin evento de conversión | Revisar el seguimiento antes de seguir pagando |

Las acciones de pauta no se proponen si no hay seguimiento de conversiones validado (regla dura de las preferencias del usuario). Las reglas de cruce respetan la misma regla: sin dato suficiente, la acción dice «datos insuficientes» y no una conclusión.

## 5. Etapas (cada una se publica sola)

| Etapa | Contenido | Depende de | Estado |
|---|---|---|---|
| A1 | Base común de conectores de pauta (credenciales locales, prueba de conexión en «Conexiones», errores sin filtrar secretos) + **ChatGPT Ads** y **Meta Ads** (por token pegado) | Nada | **Hecha en v0.10.0**, probada solo con servidores simulados. ChatGPT Ads: la forma de la respuesta y la ruta para listar cuentas no figuran en la documentación que se pudo leer; el lector es tolerante y hay que confirmarlo con una cuenta real. Limitación: una sola clave de ChatGPT Ads por instalación |
| A2 | **TikTok Ads** y **Google Ads** (guía de alta de la app y OAuth) | Verificar documentación oficial de ambos | **Hecha en v0.11.0** (sin verificar contra cuentas reales) |
| A3 | **LinkedIn Ads** | Aprobación del programa de LinkedIn (del usuario) | Pendiente |
| B | Métricas SEO nuevas de crawl y cabeceras | Nada | **Hecha en v0.9.0**: ONP-013 a 016, TECH-013 a 018 (contenido flaco, casi duplicado, Open Graph, texto ancla genérico, profundidad, compresión, peso, HSTS, vencimiento del certificado, sitemap en robots.txt). Falta: sintaxis de robots.txt, `lastmod`, www y barra final, hreflang completo, relevancia título–consulta |
| C | Métricas GEO nuevas de crawl (respuesta directa, entidad) + planilla de muestreo | Nada | Pendiente |
| D | GA4 (sesiones, conversiones y visitas desde IA) | Acceso de lectura del usuario | Pendiente |
| E | Motor de acciones por cruce de métricas + pestañas «Acciones» y «Cambios» (SEO y GEO primero; pauta cuando haya datos) | B, C | **Hecha en v0.9.0** para SEO y GEO: prioridades P0 a P3, cambio contra el período anterior con causa probable (inferencia) |
| F | Acciones de pauta por plataforma + informe PDF de acciones | A, D, E | Pendiente |

Lo que sale de las etapas A–D solo se prueba con servidores simulados hasta que el usuario conecte cuentas reales. Esa prueba real es una tarea suya y va a `docs/PENDIENTES.md`.
