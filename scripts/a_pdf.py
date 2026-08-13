"""Convierte un informe HTML en PDF listo para compartir.

Uso: python scripts/a_pdf.py reportes/personal-CL16276.html

Envuelve el HTML del artifact en un documento completo con CSS de impresion
-- tema claro forzado, control de cortes de pagina, colores exactos -- y lo
renderiza con Chrome o Edge en modo headless.
"""
import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

NAVEGADORES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]

PRINT_CSS = """
<style>
  @page { size: A4; margin: 14mm 12mm 16mm; }
  @media print {
    html, body { background: #FFFFFF !important; }
    body {
      padding: 0 !important; font-size: 10.5pt;
      -webkit-print-color-adjust: exact; print-color-adjust: exact;
    }
    .wrap { max-width: 100%; }

    /* Nada de titulos huerfanos ni tarjetas partidas por la mitad */
    section { padding-top: 26px; }
    h1, h2, h3 { break-after: avoid; }
    .chips, .hero-stat, .spine { break-inside: avoid; }
    .card { break-inside: avoid; }
    .card:has(table) { break-inside: auto; }
    tr, .chip { break-inside: avoid; }
    thead { display: table-header-group; }
    .note, .fact, footer { break-inside: avoid; }
    header.top { padding-top: 0; }

    /* Comprimir un poco las tablas para que quepan enteras */
    th, td { padding: 5px 10px; }
    table { font-size: 9.2pt; }
    .matrix td { padding: 7px 5px; }

    .scroll { overflow: visible !important; }
    a { color: inherit; text-decoration: none; }
    a[href^="http"]::after { content: " (" attr(href) ")"; font-size: 0.82em; color: #6B8286; }
  }
</style>
"""


def navegador() -> str:
    for ruta in NAVEGADORES:
        if Path(ruta).exists():
            return ruta
    for nombre in ("google-chrome", "chromium", "chrome"):
        hallado = shutil.which(nombre)
        if hallado:
            return hallado
    sys.exit("no se encontro Chrome ni Edge para renderizar el PDF")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("html", type=Path, help="Informe HTML a convertir.")
    ap.add_argument("--out", type=Path, default=None,
                    help="PDF de salida (por defecto, el mismo nombre con .pdf).")
    args = ap.parse_args()
    if not args.html.exists():
        ap.error(f"no existe {args.html}")
    # Chrome resuelve --print-to-pdf contra su propio directorio de trabajo,
    # asi que la ruta tiene que ir absoluta.
    salida = (args.out or args.html.with_suffix(".pdf")).resolve()

    cuerpo = args.html.read_text(encoding="utf-8")
    doc = ('<!doctype html>\n<html lang="es" data-theme="light">\n<head>\n'
           '<meta charset="utf-8">\n'
           '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
           + PRINT_CSS + '</head>\n<body>\n' + cuerpo + '\n</body>\n</html>\n')

    with tempfile.TemporaryDirectory() as tmp:
        fuente = Path(tmp) / "print.html"
        fuente.write_text(doc, encoding="utf-8")
        subprocess.run([navegador(), "--headless", "--disable-gpu",
                        "--no-pdf-header-footer", f"--print-to-pdf={salida}",
                        "--virtual-time-budget=10000",
                        fuente.resolve().as_uri()],
                       check=False, capture_output=True, timeout=180)

    if not salida.exists():
        sys.exit("el navegador no genero el PDF")
    print(f"{salida} ({salida.stat().st_size / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
