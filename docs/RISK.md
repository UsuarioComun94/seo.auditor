# Señales de riesgo, ataques al sitio y buenas prácticas

La herramienta **solo detecta**. No ejecuta ninguna técnica grey ni black hat, ni siquiera para probarla. Cada regla es una señal con evidencia y una recomendación, no un veredicto: lee los umbrales y las contrapartes legítimas antes de actuar.

## Tres niveles

| Prefijo | Qué es | Cuenta en el puntaje | Modos |
|---|---|---|---|
| `WHT-*`, `TECH-012` | **White hat**: buenas prácticas que mejoran el sitio (confianza, datos estructurados, idioma, viewport móvil, HTTPS, 404 reales) | Sí, pero solo en `own` y `client`; no entran al puntaje comparable | own, client |
| `GRY-*` | **Zona gris**: prácticas que Google puede mirar mal. Cada una trae la alternativa segura | No (señal) | según regla |
| `ATK-*` | **Compromiso o ataque al sitio** (hackeo, SEO negativo, sabotaje) | No (señal), pero dispara aviso de atención | según regla |
| `RSK-*` | Señales clásicas grey/black hat de la fase 5 (texto y enlaces ocultos, cloaking, spam, páginas clonadas) | No (señal) | según regla |

## Qué detecta contra un ataque (ATK)

| Regla | Patrón | Contraparte legítima que NO debe dispararla |
|---|---|---|
| ATK-001 | Title/meta con términos de spam (farmacia, casino, adultos, réplicas) o 3 o más de esas palabras en el texto | Una palabra suelta en un texto; sitios de ese rubro (se marcan igual: es una señal) |
| ATK-002 | 30% o más del texto en caracteres japoneses/chinos/coreanos en un sitio que no está en esos idiomas | Sitios en esos idiomas; páginas con muy poco texto |
| ATK-003 | Redirección HTTP, meta refresh o script a un dominio externo no confiable | Redirecciones internas, www/apex, subdominios propios, WhatsApp, Mercado Pago, etc. |
| ATK-004 | Visita con Referer de buscador redirigida a otro sitio, o script que redirige según `document.referrer` | Redirecciones iguales para todos los visitantes |
| ATK-005 | Scripts en línea con `eval(atob())`, código empaquetado, `fromCharCode` largo, `document.write(unescape())`, cadenas hex largas | Scripts minificados normales |
| ATK-006 | Iframe oculto o de 0–2 px hacia un dominio externo | Google Tag Manager y otros dominios conocidos |
| ATK-007 | `robots.txt` con `Disallow: /` para todos los bots | `Disallow` de carpetas; bloqueo solo a bots específicos |
| ATK-008 / 009 | Portada con `noindex` / 30% o más de las páginas con `noindex` | Pocas páginas con `noindex` (carrito, gracias) |
| ATK-010 | `canonical` hacia otro dominio | `canonical` a la propia versión www/apex |
| ATK-011 | Salto de URLs nuevas frente a la corrida anterior (20 o más y 30% o más) | Crecimiento normal por publicar contenido |
| ATK-012 | Cambió el title de 30% o más de las páginas frente a la corrida anterior | Edición de unas pocas páginas |
| ATK-013 | 20% o más de las páginas que respondían 200 ahora devuelven 404 o error de servidor | Pocos errores aislados |

Las reglas 011–013 comparan con la corrida anterior (pestaña `Crawl`), solo en sitios propios o autorizados, y se omiten con un rastreo truncado o sin historial suficiente (menos de 10 páginas).

## Qué cuida el propio rastreo

- Los sondeos (`ATK-004` por Referer, `TECH-012` por URL inexistente) solo corren en sitios **propios o autorizados**. En competencia no se hace ninguna solicitud extra.
- La prueba de visita desde buscador manda un `Referer` de Google con un user-agent de navegador. **No se falsifica Googlebot.**
- Si el `robots.txt` de un sitio propio bloquea todo, se rastrea igual (queda anotado y aparece `ATK-007`): una auditoría que no ve nada daría un puntaje engañoso. Con rastreo vacío no se marca nada como «resuelto».

## Lo que NO se puede ver desde un rastreo público

Estas cosas requieren Search Console u otras herramientas, y esta herramienta **no las detecta**:

- **Enlaces entrantes tóxicos** (ataque con backlinks spam). Revisá Search Console → Enlaces, y usá el archivo de desautorización solo ante una acción manual o un patrón claro, no por rutina.
- **Contenido copiado** en otros sitios.
- **Acciones manuales** y **Problemas de seguridad** de Google (Search Console).
- Inyecciones que solo se ven para ciertos usuarios o dispositivos, o que el sitio oculta a quien no entra desde un buscador y no se pudo reproducir.

## Qué hacer si hay señales de compromiso

1. No borres nada todavía: guardá una copia y capturas.
2. Cambiá contraseñas (hosting, CMS, FTP, base de datos) y revisá usuarios administradores nuevos.
3. Actualizá el CMS, el tema y los plugins; quitá los que no uses.
4. Restaurá desde un backup limpio o limpiá los archivos y la base de datos.
5. Corregí `.htaccess`, `robots.txt` y el sitemap.
6. En Search Console, revisá Problemas de seguridad y pedí revisión; volvé a auditar y confirmá que las señales desaparecen.

Referencias oficiales de Google: [políticas de spam](https://developers.google.com/search/docs/essentials/spam-policies) y [guía para sitios hackeados](https://web.dev/articles/faq-for-hacked-sites), [enlaces patrocinados](https://developers.google.com/search/docs/crawling-indexing/qualify-outbound-links) y [reseñas propias](https://developers.google.com/search/docs/appearance/structured-data/review-snippet).
