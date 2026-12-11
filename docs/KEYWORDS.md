# Palabras clave: qué hace la herramienta y qué no

## De dónde salen los datos (todo gratis)

| Dato | Fuente | Estado |
|---|---|---|
| Por qué palabras te ven en Google: clics, impresiones, CTR, posición | Search Console de **tu** sitio (API oficial gratuita) | Hecho |
| Qué página recibe cada búsqueda | Search Console (consulta + página) | Hecho |
| Qué intención cubre cada página de tu sitio | El rastreo: title y ruta de cada página | Hecho |
| Intención de cada búsqueda | Reglas por palabras en español e inglés (abajo) | Hecho |
| Consultas de Bing | Bing Webmaster Tools (clave de API gratuita; método `GetQueryStats`) | Hecho (0.4.1). Probado contra un servidor que imita el formato documentado; falta probarlo con una clave real |

## Cómo se clasifica la intención

Cada consulta se pasa a minúsculas y sin acentos, y se busca la primera señal en este orden:

| Orden | Intención | Señales (ejemplos) |
|---|---|---|
| 1 | Navegacional | La marca como palabra entera (etiqueta principal del dominio y nombre del cliente), `login`, `sitio oficial` |
| 2 | Local | `cerca de mi`, `near me`, `horarios`, `dirección`, `abierto ahora` |
| 3 | Transaccional | `comprar`, `precio`, `cotizar`, `presupuesto`, `contratar`, `cuánto cuesta`, `buy`, `price` |
| 4 | Comercial (investiga antes de comprar) | `mejor`, `vs`, `comparativa`, `opiniones`, `alternativas`, `review` |
| 5 | Transaccional débil (busca proveedor) | `servicio de`, `agencia`, `empresa de`, `consultoría`, `tienda` |
| 6 | Informacional | `qué es`, `cómo`, `por qué`, `guía`, `tutorial`, `ejemplos`, `what is`, `how to` |
| — | Sin clasificar | No coincide ninguna señal |

Las coincidencias son por palabra entera («top» no se activa dentro de «topografía»). Cada fila muestra la **señal** que
la disparó. Es una heurística transparente, no una verdad: sirve para ordenar y detectar desajustes. Se equivoca con
consultas ambiguas (por ejemplo «cómo comprar» queda como transaccional) y no entiende marcas ni productos que no conoce.
Medición: con 53 búsquedas que etiqueté yo (por eso no es una prueba independiente) acierta 52; la que falla es ambigua a propósito. Con tus búsquedas reales puede variar.
Las páginas se clasifican igual por su title y su ruta (`/blog/` cuenta como informacional).

## Bing Webmaster Tools (opcional)

1. En Bing Webmaster Tools agregá y verificá tu sitio (se puede importar desde Search Console).
2. Configuración → Acceso a la API → Generar clave de API (una por usuario; sirve para todos tus sitios).
3. En la app: Conexiones → Bing Webmaster Tools → pegar, Guardar, Probar.

La clave se guarda solo en tu computadora (`bing.key`) y nunca vuelve a mostrarse. En cada auditoría de un sitio propio o
de cliente, si el dominio está verificado en tu cuenta de Bing, se traen sus consultas de los últimos 28 días, se clasifican
con las mismas reglas y salen en la pestaña «Palabras clave» (tipo `consulta_bing`) y en el panel. Límites: Bing actualiza
los datos por semana, no entrega la página que recibe cada consulta (por eso no hay canibalización ni desalineación para
Bing) y no genera reglas ni puntaje: es una lista de trabajo. Si el sitio no está verificado, la auditoría sigue sin esos datos.

## Qué detecta

| Hallazgo | Regla | Cuándo |
|---|---|---|
| Oportunidad | — | Posición 4 a 15 con 20 o más impresiones en 28 días |
| Lejos | — | Posición mayor a 15 con 40 o más impresiones |
| CTR bajo | — | 100 o más impresiones en posiciones 1 a 10 con CTR menor a la mitad de lo esperable |
| Canibalización | KW-001 | Dos páginas tuyas se reparten una búsqueda: la segunda tiene 25% o más y 10 o más impresiones (30 o más en total) |
| Intención desalineada | KW-002 | Búsqueda transaccional con 30 o más impresiones que llega a una página informativa |
| Marca | — | Búsquedas de tu marca: se separan para no mezclarlas con oportunidades |

Solo KW-001 y KW-002 son problemas (gravedad baja, sitios propios y de clientes) y entran en el puntaje. Las oportunidades
son una lista de trabajo y no lo afectan. `/a` y `/a/` se cuentan como la misma página.

## Qué NO hace (y por qué)

- **No da volumen de búsqueda de palabras que todavía no te traen impresiones.** Ese dato no existe gratis: lo venden las
  herramientas pagas, o se obtiene del Planificador de palabras clave de Google Ads, cuya API exige una cuenta de Google Ads
  y un token de desarrollador con aprobación ([niveles de acceso](https://developers.google.com/google-ads/api/docs/api-policy/access-levels)).
- **No sugiere ni mide la dificultad de palabras nuevas.** La dificultad se calcula con backlinks y datos de los resultados,
  que tampoco son gratuitos.
- **No usa los datos de la competencia.** Las herramientas que los muestran son pagas o su API lo es (por ejemplo, la API de
  Ahrefs [no está en el plan gratuito](https://ahrefs.com/seo-api)).
- Con pocas impresiones, las consultas son ruido: por eso hay umbrales mínimos. En un sitio chico verás pocos hallazgos.
