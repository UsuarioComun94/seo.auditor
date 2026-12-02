# GEO: visibilidad en buscadores con IA

GEO (Generative Engine Optimization) busca que ChatGPT, Perplexity, Gemini, Claude y los resúmenes con IA de Google
lean tu sitio y lo citen. Esta herramienta mide **solo lo que se puede comprobar en tu propio sitio**.

## Qué se analiza

| Regla | Qué detecta | Gravedad |
|---|---|---|
| GEO-001 | robots.txt bloquea a OAI-SearchBot, Claude-SearchBot o PerplexityBot (buscadores con IA) | baja |
| GEO-002 | El texto principal de la portada solo existe al ejecutar JavaScript (requiere renderizado activo para comparar) | media |
| GEO-003 | `nosnippet` o `max-snippet:0`: no se pueden mostrar extractos | baja |
| GEO-004 | Artículos (Article/BlogPosting/NewsArticle) sin author, datePublished o dateModified | baja |
| GEO-005 | Organization en la portada sin `sameAs` | baja |
| GEO-006 | Páginas de 600+ palabras sin H2/H3 | baja |

Además, el Dashboard y el panel muestran la **matriz de bots de IA** (permitido / bloqueado / parcial) con su rol:
buscador (te muestra con enlace), entrenamiento (uso para entrenar modelos) o usuario (lo dispara una persona).

- Bloquear bots de **entrenamiento** (GPTBot, ClaudeBot, Google-Extended, CCBot) es una decisión de negocio: se informa, no se marca como error.
- ChatGPT-User, Claude-User y Perplexity-User los dispara una persona; robots.txt puede no aplicarse.
- Solo corre en modo `own` o `client`. Las reglas GEO no entran en el puntaje comparable.

## Lo que NO hace, a propósito

- **No hay regla de llms.txt**: Google indica que no hace falta ni tiene efecto en su Búsqueda, y las otras empresas no documentan que lo usen.
- **No exige schema especial para IA**: Google dice que GEO es parte del SEO y que no requiere marcado especial.
- **No mide si una IA te cita**: eso exige APIs pagas, salvo una prueba opcional con una clave gratuita de Gemini (no incluida: las APIs cambian y no se puede validar sin tu clave).
- Las tácticas "citar fuentes, agregar estadísticas, frases citables" salen de estudios, no de documentación de los buscadores; por eso no son reglas.

Fuentes oficiales: guía de optimización para funciones de IA de Google Search, bots de OpenAI (OAI-SearchBot, GPTBot,
ChatGPT-User), Anthropic (Claude-SearchBot, Claude-User, ClaudeBot) y Perplexity (PerplexityBot, Perplexity-User).
Verificá siempre la documentación vigente: los nombres y comportamientos cambian.

## Cómo medir visibilidad a mano (gratis)

Cada mes, en ventana privada y sin sesión iniciada, probá 10 preguntas reales de tus clientes en ChatGPT (con búsqueda),
Perplexity, Gemini y Claude. Anotá en una planilla: pregunta, herramienta, si aparece tu marca, si hay enlace a tu sitio
y qué competidores aparecen. Tipos de pregunta útiles:

1. "¿Cuál es el mejor [producto/servicio] en [ciudad]?"
2. "[Marca] ¿es confiable? ¿qué opinan los clientes?"
3. "¿Cómo elegir [producto]? Recomendame opciones."
4. "[Marca] vs [competidor]"
5. Las preguntas frecuentes que ya te hacen por WhatsApp.

Las respuestas varían de una consulta a otra: evaluá la tendencia de 10 preguntas durante varios meses, no un solo resultado.
En Search Console, el tráfico desde funciones de IA de Google se suma al informe de Rendimiento (Búsqueda web).
