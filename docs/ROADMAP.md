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
| 9 | Calibrar el puntaje con casos reales y firmar los instaladores | Pendiente: necesita datos de más sitios y certificados de pago |

Decisiones de diseño:
- Los dos modos (GitHub+Sheets y local) usan **el mismo motor y el mismo formato de datos**, así que un cambio de reglas vale para ambos.
- Las credenciales de Google nunca viven en la app: el modo local no las necesita.
- El panel es la misma pantalla para la app y para la vista en claude.ai.
