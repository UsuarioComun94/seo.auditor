# Guía de pruebas: qué probar vos y cómo

Todo lo de esta lista lo probé con servidores simulados, no con tus cuentas reales. Lo que falta es ver que funcione con datos reales. Marcá cada casilla a medida que avances. Si algo falla, copiá el mensaje que aparece en pantalla y pasámelo.

Antes de empezar: bajá la última versión (app-v0.11.4 o la que esté) desde la página de Releases del repositorio, descomprimila y abrila. Si ya la tenías, tocá **Actualizar**.

## 1. Primer arranque (5 min)
- [ ] Se abre el panel y muestra «Datos de tu computadora».
- [ ] **+ Sitio**: agregá un sitio tuyo (dominio, modo «propio»). Aparece en la barra de arriba.
- [ ] **Auditar**: termina sin error y aparece el puntaje y la lista de problemas.
- [ ] **Descargar PDF**: se descarga y se abre.

## 2. Conexiones de Google (15 min)
Se hace en **Conexiones**. Cada tarjeta tiene su «Cómo conseguirlo» con el enlace a la página oficial.
- [ ] **PageSpeed**: pegá la clave, Guardar, Probar. Debe decir que funciona.
- [ ] **Search Console**: pegá el ID de cliente de OAuth, Conectar, aceptá en el navegador, Probar. En el sitio cargá la propiedad (`sc-domain:tudominio.com`) y auditá. Aparece la pestaña **Búsqueda en Google**.
- [ ] **Bing**: clave de la API, Guardar, Probar.

Qué mirar en Búsqueda en Google (8 pestañas): Resumen, Consultas, Páginas, Evolución, Países, Canibalización, IA de Google e Indexación.
- [ ] Los números de Clics e Impresiones coinciden con los de Search Console para el mismo período (puede haber diferencias chicas por la fecha de corte).
- [ ] Los filtros «Contiene / Igual a» de Consulta y Página cambian las tablas.
- [ ] En Evolución, el gráfico de consultas por posición muestra hasta 90 días (Google no da más).
- [ ] En Indexación aparecen las páginas no indexadas primero.

## 3. Pauta (cada plataforma por separado)
Solo lectura: la app nunca cambia nada en tus cuentas. Para cada una: Conexiones → seguir «Cómo conseguirlo» → Guardar/Conectar → Probar → en el sitio cargar el ID de la cuenta → Auditar.

| Plataforma | Qué cargás | Cómo saber que anda |
|---|---|---|
| Meta Ads | Token con permiso `ads_read` (usuario del sistema) y el número de cuenta publicitaria del sitio | «Probar» lista tus cuentas |
| ChatGPT Ads | Clave de API del anunciante y activar «Leer ChatGPT Ads» en el sitio | «Probar» responde con datos de ayer |
| TikTok Ads | Token de acceso y el número de anunciante en el sitio | «Probar» responde para ese anunciante |
| Google Ads | Conectar (reusa el ID de cliente de Google), opcional developer token y cuenta administradora, ID de cuenta en el sitio | «Probar» lista las cuentas a las que llega |

Para cada una:
- [ ] El gasto y las conversiones de la pestaña **Pauta** coinciden con el administrador de anuncios del mismo período.
- [ ] Si falla, el mensaje no muestra tu token ni tu clave (revisá que no aparezcan).
- [ ] **Sin verificar con cuentas reales**: la respuesta de TikTok y la situación del developer token de Google. Si fallan, esos mensajes son los que necesito.

## 4. Acciones y cambios (10 min)
En la vista **Acciones**:
- [ ] Los contadores P0, P1, P2 y P3 coinciden con la cantidad de tarjetas.
- [ ] «Qué cambió contra el período anterior» muestra la variación y una causa probable. La causa es una inferencia, no un hecho.
- [ ] Cada acción trae evidencia, hipótesis (con su etiqueta Hecho / Inferencia / Opinión), qué hacer, cómo medir y qué decidir.
- [ ] Los filtros de prioridad y plataforma funcionan.
- [ ] **Chequeo de criterio**: elegí 3 acciones P0 o P1 y decime si las harías. Si alguna te parece mal priorizada, es el dato más útil que me podés dar.

## 5. Reglas nuevas del rastreo
Probalas contra un sitio real que conozcas:
- [ ] robots.txt con una línea `Noindex:` → aparece TECH-019.
- [ ] Un sitio cuyo sitemap no tenga `lastmod` → TECH-020.
- [ ] Un sitio que responda igual en `www` y sin `www` → TECH-021.
- [ ] Hreflang sin autorreferencia o con `es_AR` → INT-002 / INT-003.
- [ ] Primer párrafo largo → GEO-007. Nombre de empresa distinto entre páginas → GEO-008.

## 6. Ajustes finos
- [ ] **Auditar todos** con 2 o 3 sitios.
- [ ] Marcá `exterra.com.ar` con `activo=FALSE` en la hoja Panel y verificá que ya no figure como error.
- [ ] Programación y alertas: agendá una auditoría y confirmá que corre sola.

## Lo que todavía no existe
- LinkedIn Ads: falta que LinkedIn apruebe tu solicitud (guía en Conexiones).
- GA4: falta el rol Lector en la propiedad de cada cliente (guía en Conexiones).
- Planilla mensual de citaciones en IA: pendiente de que definas las consultas a medir.
