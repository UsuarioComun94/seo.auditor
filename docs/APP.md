# App de escritorio: guía paso a paso

## Qué hace
Es una ventana con el panel (puntaje, evolución, problemas, velocidad, comparativa) que **rastrea en tu computadora** y guarda todo en la carpeta **`SEO Auditor`** de tu usuario. No necesita GitHub ni Google, y no guarda ninguna clave.

- **+ Sitio**: agregás un sitio (propio, cliente con autorización o competencia).
- **Auditar / Auditar todos**: rastrea ahora y compara con la corrida anterior (nuevo / recurrente / resuelto).
- **Descargar PDF**: arma el informe del sitio y lo abre. Queda guardado en `SEO Auditor/informes/`.
- **Comparar**: pone los sitios lado a lado.

## Instalación
1. Descargá el archivo de tu sistema desde [Releases](https://github.com/UsuarioComun94/seo.auditor/releases): `seo-auditor-windows.zip` o `seo-auditor-macos.zip`. Descomprimilo.
2. **Windows:** doble clic en `seo-auditor.exe`. Como no está firmado, SmartScreen avisa «Windows protegió su PC»: *Más información* → *Ejecutar de todas formas*.
3. **macOS:** la primera vez, clic derecho sobre la app → *Abrir* → *Abrir*.

Las advertencias aparecen porque firmar apps cuesta dinero. El código es público y el instalador lo arma GitHub a la vista de todos.

## Dónde quedan tus datos
```
SEO Auditor/
  clientes.csv            los sitios (se puede abrir en Excel)
  panel.json              comparativa entre sitios
  sitios/<sitio>/libro.json   historial y detalle de cada sitio
  informes/               los PDF
  crudos/                 CSV completos de cada corrida
```
Para cambiar la carpeta, definí la variable de entorno `SEO_AUDITOR_HOME`. Para hacer copia de seguridad, copiá la carpeta.

## Ajustes (botón «Ajustes»)
- **Auditoría semanal automática:** elegís día y hora y la app crea una tarea del sistema (Windows: Programador de tareas; macOS: LaunchAgent; Linux: cron). Corre con la app cerrada, **solo si la computadora está prendida** a esa hora, deja el detalle en `registro.log` y te avisa con una notificación si algo empeoró.
- **Sitios con JavaScript:** usa el Microsoft Edge o Google Chrome que ya tenés instalados (no se baja nada). Solo si no hay ninguno, Ajustes ofrece bajar Chromium una vez. El botón **Probar navegador** de Ajustes abre el navegador de verdad y muestra el error exacto si falla (≈150 MB) a `SEO Auditor/navegador`.
- **Una sola instancia:** si abrís la app y ya hay una igual o más nueva, se trae esa al frente; si la abierta es más vieja (desde 0.3.3), se cierra y la nueva toma su lugar (salvo que esté auditando).
- **Actualización dentro de la app:** al abrir consulta GitHub Releases (desactivable en Ajustes). Si hay versión nueva aparece un aviso; con **Instalar y reiniciar** se baja, se verifica el SHA-256 de `SHA256SUMS.txt`, se reemplaza el ejecutable en la misma ruta y se reabre. Nunca actualiza sin tu clic. El hash protege de descargas dañadas, no reemplaza una firma de código. Las versiones anteriores a 0.3.3 no traen esto: se instala 0.3.3 a mano una vez (cerrando las viejas).
- **Velocidad (PageSpeed):** pegá tu clave gratuita de la API de PageSpeed. Se guarda solo en tu carpeta. Sin clave, Google corta las mediciones enseguida.
- **Search Console con tu cuenta de Google:**
  1. En [Google Cloud](https://console.cloud.google.com/) abrí tu proyecto y activá la **Search Console API**.
  2. *APIs y servicios → Pantalla de consentimiento*: tipo Externo, agregate como usuario de prueba.
  3. *Credenciales → Crear credenciales → ID de cliente de OAuth → Aplicación de escritorio*. Copiá el ID (y el secreto, si lo muestra).
  4. En la app: Conexiones → pegá los datos → **Conectar**. Se abre el navegador; aceptá el permiso de **solo lectura**.
  5. En cada sitio, completá «Propiedad de Search Console» (`sc-domain:ejemplo.com` o `https://ejemplo.com/`). Tu cuenta tiene que tener acceso a esa propiedad.

  Nota: no pude comprobar con Google si, con la app en modo «Prueba», el permiso vence a los pocos días. Si la conexión caduca, volvé a tocar Conectar.

## Qué avisa y cómo
Después de cada corrida el panel muestra «Qué cambió desde la corrida anterior»: caída de 3 o más puntos, problemas críticos o altos nuevos, y lo que se resolvió. Los sitios con algo para revisar llevan ⚠ en su pestaña, y el PDF incluye la misma sección.

## Límites de esta versión
- El instalador no está firmado (Windows y macOS muestran una advertencia la primera vez).
- La programación usa el planificador de tu sistema: si la compu está apagada a esa hora, esa semana no corre.
- Calibrar el puntaje con casos reales sigue pendiente: hoy es una estimación para seguir tu evolución, no una nota de Google.
- Si tu sistema no trae el motor de ventana, el panel se abre en tu navegador mientras la app queda abierta.

## Desde la línea de comandos (sin la app)
```
python -m seo_auditor --panel --local-dir "~/SEO Auditor"          # audita todos los sitios activos
python -m seo_auditor --panel --local-dir "~/SEO Auditor" --site vicsolutions
python -m seo_auditor --pdf vicsolutions --local-dir "~/SEO Auditor"
python -m seo_auditor_app --run-scheduled --home "~/SEO Auditor"     # lo que ejecuta la tarea semanal
```

## Modo GitHub (el anterior)
`seo-auditor --github` abre la ventana vieja que lanza auditorías en GitHub Actions con un token. Sigue sirviendo para correr sin tu computadora prendida.

## Para quien arma una versión nueva
En GitHub: Actions → *Construir la app de escritorio* → *Run workflow*. Para publicar un Release con descargas, escribí la versión (ej. `app-v0.2.0`) en el campo del formulario.

## Conexiones (botón «Conexiones» del panel)

Un solo lugar para las claves y cuentas opcionales: **PageSpeed** (clave de API), **Search Console** (tu cuenta de Google, solo lectura) y **Bing Webmaster Tools** (clave de API; ver `docs/KEYWORDS.md`).
Cada una muestra su estado (Sin conectar / Guardada, sin probar / Funciona / Falló la prueba), qué suma, cómo conseguirla y un botón **Probar**
que consulta al servicio de verdad (con Search Console lista las propiedades a las que tenés acceso; con Bing, los sitios verificados). Las claves quedan solo en tu carpeta
`SEO Auditor`, con permiso solo para tu usuario, y la interfaz nunca las vuelve a mostrar. La app no inicia sesión en sitios ajenos ni
audita páginas detrás de un login. Google Sheets y la cuenta de servicio solo existen en el modo GitHub Actions (Secrets del repositorio).


## Tablero de Search Console

Arriba de cada sitio hay dos vistas: «Auditoría del sitio» y «Búsqueda en Google». La segunda es un tablero oscuro inspirado en las
plantillas de Looker Studio, armado solo con lo que entrega Search Console. Pestañas:

| Pestaña | Qué muestra |
|---|---|
| Resumen | 6 tarjetas (clics, impresiones, CTR, consultas, páginas, posición) con cambio vs. los 28 días anteriores y mini-gráfico; gráfico diario con selector de métrica; consultas con Δ; últimos 16 meses; dispositivos (barras por mes + dona); consultas en Top 3 / 4–10 / 11–20 contra el período anterior |
| Consultas | Tabla completa con Δ e intención; consultas que mejoraron y empeoraron de posición |
| Páginas | Tabla con Δ; páginas que mejoraron y empeoraron; gráfico de burbujas de oportunidades (clics vs. impresiones) |
| Evolución | Clics e impresiones por mes; días de la semana con más clics e impresiones |
| Países | Los 5 países principales por mes y tabla con Δ |
| Filtros | Cada filtro de texto (consulta, página) tiene selector «Contiene» / «Igual a». En Consultas hay tres tablas: Top 3, posición 4–10 y 11–20 (tocar una consulta la filtra) |
| Evolución (consultas por posición) | Barras apiladas: cuántas consultas estuvieron en el Top 3, 4–10 y 11–20, por día (últimos 90 días) y promedio diario por mes. Pide a Google fecha × consulta (hasta 100.000 filas) |
| Países (mapa) | Treemap de clics por país, además de la tabla y las barras mensuales |
| Canibalización | Consultas donde compiten varias páginas tuyas |
| IA de Google | Clics, impresiones y CTR que Google registra en AI Overviews y AI Mode (desde 18/05/2026), con el % sobre tus clics totales y las páginas citadas. Google no entrega posición ni consulta de estas impresiones |
| Indexación | Resultado de la inspección de URL de Google para hasta 60 páginas del sitemap (las de más impresiones primero): indexada o no, motivo, canonical elegido por Google y último rastreo |

Período y comparación: se puede elegir los últimos 7, 28 o 90 días, o fechas a elección, y comparar contra el período anterior, el
mismo período del año anterior o nada. Los totales, el gráfico diario y los días de la semana siguen cualquier rango; las tablas de
consultas, páginas y países solo existen para las ventanas de 7, 28 y 90 días (Google las entrega ya cerradas por período), y con
fechas a elección siguen mostrando los últimos 28 días, con un aviso. El año anterior necesita más de un año de historia
(Google guarda unos 16 meses).

Filtros: texto en consulta, texto en página y «Solo marca / Sin marca» (la marca sale de la clasificación de intención). Tocar una
consulta o una página en una tabla la usa como filtro.

**Límites (a propósito):** Search Console no cruza todas las dimensiones, por eso con un filtro activo las tarjetas suman las filas
filtradas pero el gráfico diario y los meses no se filtran. No hay filtro por dispositivo o país; Google conserva unos 16 meses. Las consultas anónimas no se entregan, así que la suma de consultas puede ser menor que
el total de clics. Para ver los datos nuevos en un sitio ya auditado hay que volver a auditarlo con esta versión (pide más
datos a Google; si alguno falla, el resto sigue andando).

## Acciones y cambios (v0.9.0)

La vista **Acciones** (junto a «Auditoría del sitio» y «Búsqueda en Google») reúne:

- **Qué cambió contra el período anterior** (los 28 días anteriores, o el de la corrida anterior para problemas técnicos): clics, impresiones, CTR, posición, marca contra sin marca, IA de Google y países. Cada cambio trae una **causa probable que es una inferencia**, no una comprobación.
- **Acciones agrupadas por plataforma** (hoy SEO y GEO; Meta, Google, TikTok, LinkedIn y ChatGPT cuando estén los conectores) con prioridad **P0** (24-48 h: se pierde tráfico, hay riesgo o una caída fuerte de clics), **P1** (esta semana), **P2** (este mes) y **P3** (higiene).
- Cada acción muestra la **evidencia cruzada** (por ejemplo, impresiones y CTR de Search Console con el largo del título del rastreo y la consulta principal), la hipótesis marcada como hecho, inferencia u opinión, qué hacer, cómo medirlo y qué decidir según el resultado.
- Los problemas que no tienen un cruce propio se convierten igual en una acción por regla; su prioridad sube un nivel si las URLs afectadas concentran el 20% o más de los clics.

Los mismos datos se guardan en las pestañas «Acciones» y «Cambios» de la planilla.

## Pauta: Meta Ads y ChatGPT Ads (v0.10.0, solo lectura)

- **Conexiones** tiene dos tarjetas nuevas. Pegás el token de Meta (permiso `ads_read`, mejor de un usuario del sistema) o la clave de ChatGPT Ads, tocás Guardar y Probar. Se guardan solo en tu computadora y nunca vuelven a la pantalla.
- En cada sitio cargás el número de su cuenta de Meta y/o activás «Leer ChatGPT Ads». Al auditar, la app lee los últimos 28 días y los 28 anteriores.
- La pestaña «Pauta» de la planilla guarda cuenta y campañas. En **Acciones** aparecen los cambios (gasto, CPC, CPA) y las acciones de pauta, cruzadas con el sitio:
  - gasto con clics y cero conversiones: P0, validar el seguimiento antes de tocar nada;
  - clics sin conversión, más las alertas de velocidad del sitio;
  - costo por resultado en suba, frecuencia alta, escala sin retorno, campañas que gastan sin convertir, y ROAS sin margen.
- En GitHub Actions, las credenciales van como secretos `META_ADS_TOKEN` y `CHATGPT_ADS_KEY`.
- Sin verificar contra cuentas reales. Una sola clave de ChatGPT Ads por instalación.

## Pauta: TikTok Ads y Google Ads (v0.11.0, solo lectura)

- **TikTok**: pegás el token de acceso de tu app de TikTok for Business (permiso de reportes) y en cada sitio cargás el número de anunciante. Para probar, hace falta un anunciante cargado en algún sitio.
- **Google Ads**: reutiliza el ID de cliente de Google de Search Console. Habilitá «Google Ads API» en ese proyecto de Google Cloud, tocá Conectar y aceptá el permiso. Si tu cuenta usa developer token o entra por una cuenta administradora (MCC), cargalos en la tarjeta. En cada sitio cargás el ID de cliente (123-456-7890).
- Nuevas acciones de Google: impresiones de búsqueda perdidas por presupuesto (30% o más) o por ranking (40% o más), solo si hay conversiones registradas.
- En GitHub Actions: secretos `TIKTOK_ADS_TOKEN` y, para Google, `GOOGLE_ADS_CLIENT_ID`, `GOOGLE_ADS_CLIENT_SECRET`, `GOOGLE_ADS_REFRESH_TOKEN` (más `GOOGLE_ADS_DEVELOPER_TOKEN` y `GOOGLE_ADS_LOGIN_CUSTOMER_ID` si corresponde).
- **Sin verificar contra cuentas reales.** La forma de la respuesta de TikTok y la cabecera `Access-Token` salen de su SDK oficial, no de una prueba. La documentación de Google Ads se contradice sobre el developer token (dice que se retiró, pero lo sigue listando como cabecera); la app lo envía solo si lo cargás.

## Cuatro reglas nuevas de rastreo (v0.11.1)

- **TECH-019**: líneas de robots.txt que Google ignora (directivas desconocidas o «noindex:»).
- **TECH-020**: sitemap con 5 o más URLs y ninguna con `lastmod`.
- **INT-002** (media): páginas con hreflang que no se incluyen a sí mismas.
- **INT-003**: códigos de hreflang inválidos (por ejemplo `es_AR`).

## Variantes de URL y GEO del rastreo (v0.11.2)

- **TECH-021** (media): el host alternativo (con o sin www) responde 200 sin redirigir. Se hace 1 pedido extra.
- **TECH-022**: una página responde igual con y sin barra final, sin redirigir ni canonical. Se hace 1 pedido extra, sobre una sola página de muestra.
- **GEO-007** (inferencia): primer párrafo después del H1 de más de 90 palabras en páginas de 300 o más palabras.
- **GEO-008** (inferencia): nombre o teléfono de la empresa distintos entre páginas en el schema, o un nombre en el schema que ni el título, ni el H1 ni og:site_name mencionan.
- Pendiente de la etapa C: planilla mensual de muestreo de citaciones en IA (requiere carga manual de consultas).

## Guías de alta dentro de Conexiones (v0.11.3)

Cada conexión tiene su «Cómo conseguirlo» con un enlace directo a la página oficial donde se hace el trámite. LinkedIn Ads y Google Analytics 4 tienen su tarjeta con la guía para dejar el acceso listo, aunque la app todavía no los lea.
