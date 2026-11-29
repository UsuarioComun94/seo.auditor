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

## Límites de esta versión
- **Sitios que necesitan JavaScript** (Google Sites, apps de una sola página): la app instalada no trae el navegador de renderizado, así que los resultados pueden ser parciales. Esos sitios se siguen auditando bien con el modo GitHub.
- **Search Console** necesita credenciales de Google: solo en el modo GitHub/Sheets.
- **Programar auditorías** (que corra sola cada semana): todavía no está en la app; ver `docs/ROADMAP.md`.
- Si tu sistema no trae el motor de ventana, el panel se abre en tu navegador mientras la app queda abierta.

## Desde la línea de comandos (sin la app)
```
python -m seo_auditor --panel --local-dir "~/SEO Auditor"          # audita todos los sitios activos
python -m seo_auditor --panel --local-dir "~/SEO Auditor" --site vicsolutions
python -m seo_auditor --pdf vicsolutions --local-dir "~/SEO Auditor"
```

## Modo GitHub (el anterior)
`seo-auditor --github` abre la ventana vieja que lanza auditorías en GitHub Actions con un token. Sigue sirviendo para correr sin tu computadora prendida.

## Para quien arma una versión nueva
En GitHub: Actions → *Construir la app de escritorio* → *Run workflow*. Para publicar un Release con descargas, escribí la versión (ej. `app-v0.2.0`) en el campo del formulario.
