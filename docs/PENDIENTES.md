# Pendientes que necesitan a una persona

Todo lo demás está hecho y probado. Estos puntos no se pueden cerrar sin tu computadora, tus cuentas o una decisión tuya.
Se pueden hacer en cualquier orden y en cualquier momento: nada del resto depende de ellos.

| # | Qué | Tiempo | Qué hacer | Qué me pasás |
|---|---|---|---|---|
| 1 | Probar la app en Windows | 10 min | Instalar la última versión, Ajustes → Probar navegador, auditar vicsolutions.us | Captura o mensaje exacto si algo falla |
| 2 | Search Console real | 10 min | Conexiones → Search Console → Conectar → Probar; escribir la propiedad en el sitio y auditar | Qué dice «Probar» y si aparece la tarjeta de palabras clave |
| 3 | Bing Webmaster | 10 min | Verificar el sitio en Bing, generar la clave de API, pegarla en Conexiones → Probar | Qué dice «Probar» |
| 4 | Más sitios para calibrar el puntaje | 5 min | Decidir 5 a 10 sitios propios o de clientes autorizados | Las direcciones y si son propios o de clientes |
| 5 | Titular de la licencia | 1 min | Decidir qué nombre va como titular | El nombre |
| 6 | Firma del instalador | Costo | Es un certificado de pago; sin él Windows avisa «editor desconocido». Se puede dejar así mientras sea uso propio | Si querés avanzar, el presupuesto que tolerás |
| 7 | Sitio que no resuelve en el Panel | 2 min | La corrida programada del 7 de diciembre quedó en rojo porque el sitio 3 del Panel no resuelve por DNS (es el que pediste olvidar por ahora). Marcalo como inactivo en la planilla Panel, o decime y lo hago yo con tu aprobación | Si lo marco yo o lo hacés vos |

Ante cualquier fallo, copiá el mensaje tal como aparece: con eso se corrige sin adivinar.

## Para probar con datos reales (v0.8.0)

- Auditar un sitio con Search Console conectado y revisar las pestañas «IA de Google» e «Indexación» del tablero. Si Google rechaza el permiso de inspección de URL, la auditoría sigue sin esos datos y avisa en el log.
- Ver `docs/ROADMAP_ACCIONES.md` (conectores de pauta, métricas faltantes y apartado Acciones) y confirmar el plan.
- Marcar `activo=FALSE` en la hoja Panel para exterra.com.ar (no resuelve el DNS y hace fallar la corrida programada).

## Pauta (v0.10.0)

- Conectar un token real de Meta (permiso ads_read) y una clave real de ChatGPT Ads y probar. Si ChatGPT Ads responde con otra forma de datos, avisar para ajustar el lector.
- Decidir con cada cliente su CPA máximo y su margen: hoy las acciones de pauta no pueden juzgar rentabilidad sin ese dato.

## TikTok y Google Ads (v0.11.0)

- Probar con un token real de TikTok y con una conexión real de Google Ads. Si Google pide developer token o nivel de acceso (Explorer/Basic), avisar el mensaje exacto para ajustar.
- LinkedIn Ads necesita que solicites acceso a la Advertising API: sin eso no se puede construir.
