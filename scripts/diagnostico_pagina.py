"""Diagnóstico de una página renderizada: cuánto texto ve el navegador y dónde está.

Uso: python scripts/diagnostico_pagina.py <URL> [archivo_salida.html]
Sirve para entender por qué el rastreador cuenta pocas palabras (por ejemplo, en Google Sites).
"""
from __future__ import annotations

import re
import sys

JS = r"""
() => {
  const words = t => (t.match(/[\p{L}\p{N}]{2,}/gu) || []).length;
  const out = {};
  out.body_words = words(document.body.innerText || "");
  out.title = document.title;
  const sel = {main: "main, [role=main]", nav: "nav, [role=navigation]", header: "header, [role=banner]",
               footer: "footer, [role=contentinfo]", aside: "aside, [role=complementary]"};
  out.zonas = {};
  for (const [k, s] of Object.entries(sel)) {
    const els = [...document.querySelectorAll(s)];
    out.zonas[k] = {elementos: els.length, palabras: els.reduce((a, e) => a + words(e.innerText || ""), 0)};
  }
  out.h = {}; for (const n of [1, 2, 3]) out.h["h" + n] = document.querySelectorAll("h" + n).length;
  out.roles_heading = document.querySelectorAll("[role=heading]").length;
  out.enlaces = document.querySelectorAll("a[href]").length;
  out.iframes = document.querySelectorAll("iframe").length;
  out.marcos = [...document.querySelectorAll("iframe")].map(f => {
    const cadena = []; let e = f.parentElement;
    while (e && e !== document.body && cadena.length < 8) {
      const st = getComputedStyle(e);
      cadena.push(e.tagName.toLowerCase() + (e.getAttribute("hidden") !== null ? "[hidden]" : "") +
        (e.getAttribute("aria-hidden") ? "[aria-hidden=" + e.getAttribute("aria-hidden") + "]" : "") +
        (e.getAttribute("style") ? "[style=" + e.getAttribute("style").slice(0, 60) + "]" : "") +
        (st.display === "none" ? "{display:none}" : "") + (st.visibility === "hidden" ? "{visibility:hidden}" : ""));
      e = e.parentElement;
    }
    const r = f.getBoundingClientRect();
    return {src: (f.getAttribute("src") || "").slice(0, 120), ancho: Math.round(r.width), alto: Math.round(r.height),
            atributos: f.getAttribute("width") + "x" + f.getAttribute("height"), ancestros: cadena};
  });
  out.muestra = (document.body.innerText || "").replace(/\s+/g, " ").slice(0, 400);
  return out;
}
"""


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    from playwright.sync_api import sync_playwright
    from seo_auditor.render import Renderer
    url = sys.argv[1]
    with sync_playwright() as pw:
        br, motor = Renderer("seo-auditor-diagnostico")._launch(pw)   # Chromium, o Edge/Chrome si no está instalado
        print(f"Navegador usado: {motor}")
        page = br.new_page(viewport={"width": 1280, "height": 900})
        page.goto(url, wait_until="networkidle", timeout=45000)
        page.wait_for_timeout(2500)
        for _ in range(6):
            page.mouse.wheel(0, 1500)
            page.wait_for_timeout(400)
        info = page.evaluate(JS)
        html = page.content()
        br.close()
    print(f"Palabras visibles en toda la página: {info['body_words']}  (título: {info['title']!r})")
    for k, v in info["zonas"].items():
        print(f"  {k:7} elementos={v['elementos']:3} palabras={v['palabras']}")
    print(f"  encabezados: {info['h']}  role=heading: {info['roles_heading']}  enlaces: {info['enlaces']}  iframes: {info['iframes']}")
    for m in info["marcos"]:
        print(f"  iframe {m['ancho']}x{m['alto']} (atributos {m['atributos']}) src={m['src']}")
        print("    ancestros: " + " < ".join(m["ancestros"]))
    print(f"Muestra del texto: {info['muestra']}")
    if len(sys.argv) > 2:
        open(sys.argv[2], "w", encoding="utf-8").write(html)
        print(f"HTML renderizado guardado en {sys.argv[2]} ({len(html)} caracteres)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
