#!/usr/bin/env python3
"""Eventos de agentes, nivel 1. Solo lectura.

Junta en una tabla:
  - el último bloque RESULTADO que escribió cada agente de la estación Revit
    (lo lee de su terminal con `orca terminal read`);
  - la bitácora de cada casa, casas/<clave>/BITACORA.md, desde GitHub (`gh api`).

El formato del bloque y de la bitácora lo define la skill `casa-revit` del repo
de modelado. Los nombres reales (entorno de Orca y repo) viven en
observabilidad/mac/.env: EVENTOS_ESTACION_REVIT y EVENTOS_REPO_REVIT.

Uso:
  python3 observabilidad/mac/eventos/eventos.py           # tabla en Markdown
  python3 observabilidad/mac/eventos/eventos.py --json    # para el nivel 2
"""
import argparse
import base64
import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ENV = Path(__file__).resolve().parents[1] / ".env"
CLAVES = ("estado", "hecho", "verificado", "sin verificar", "siguiente")
ESTADOS = ("completo", "bloqueado", "necesita-decisión", "falló")
CABECERA = re.compile(r"RESULTADO\s*·\s*(?P<casa>[^·]+?)\s*·\s*(?P<hora>\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2})")
FIN_BLOQUE = ("✻", "❯", "─", "●", "※")


def leer_env(clave, defecto=None):
    if ENV.exists():
        for linea in ENV.read_text(encoding="utf-8").splitlines():
            if linea.startswith(clave + "="):
                return linea.split("=", 1)[1].strip().strip("\"'")
    return defecto


def correr(args, timeout=90):
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return None
    return r.stdout if r.returncode == 0 else None


def agentes(estacion):
    salida = correr(["orca", "terminal", "list", "--environment", estacion, "--json"])
    if not salida:
        return None
    datos = json.loads(salida)
    lista = datos.get("result", datos)
    lista = lista.get("terminals", lista) if isinstance(lista, dict) else lista
    return [t for t in lista or [] if t.get("agentIdentity")]


def ultimo_resultado(estacion, handle):
    salida = correr(["orca", "terminal", "read", "--environment", estacion,
                     "--terminal", handle, "--json", "--limit", "3000"])
    if not salida:
        return None
    return resultado_en(json.loads(salida).get("result", {}).get("terminal", {}).get("tail", []))


def resultado_en(cola):
    """Último bloque RESULTADO dentro de las líneas de una terminal, o None."""
    lineas = [re.sub(r"^[\s│┃|>⎿]+", "", l).rstrip() for l in cola]
    inicio = None
    for i, linea in enumerate(lineas):
        if CABECERA.search(linea) and "<clave" not in linea:
            inicio = i
    if inicio is None:
        return None
    m = CABECERA.search(lineas[inicio])
    bloque = {"casa": m["casa"].strip(), "hora": m["hora"].replace("T", " ")}
    actual = None
    for linea in lineas[inicio + 1: inicio + 30]:
        if not linea:
            if "siguiente" in bloque:
                break
            continue
        if linea.startswith(FIN_BLOQUE) or linea.startswith("```") or CABECERA.search(linea):
            break
        clave = next((c for c in CLAVES if linea.lower().startswith(c + ":")), None)
        if clave:
            actual = clave
            bloque[clave] = linea.split(":", 1)[1].strip()
        elif actual:
            bloque[actual] += " " + linea.strip()
    if "|" in bloque.get("estado", "|"):
        return None  # es la plantilla, no un resultado real
    return bloque


def gh_json(ruta):
    salida = correr(["gh", "api", ruta])
    return json.loads(salida) if salida else None


def seccion(texto, titulo):
    dentro = False
    for linea in texto.splitlines():
        if linea.startswith("## "):
            dentro = linea[3:].strip().lower() == titulo.lower()
            continue
        if dentro and linea.strip() and not linea.startswith(">"):
            return linea.strip()
    return None


def ultima_fila(texto, titulo):
    dentro, tabla = False, False
    for linea in texto.splitlines():
        if linea.startswith("## "):
            dentro = linea[3:].strip().lower() == titulo.lower()
            tabla = False
            continue
        if dentro and re.match(r"^\|\s*-", linea):
            tabla = True
            continue
        if dentro and tabla and linea.startswith("|"):
            celdas = [c.strip() for c in linea.strip("|").split("|")]
            if any(celdas):
                return " · ".join(c for c in celdas if c)
    return None


def hora_local(iso, zona):
    if not iso:
        return None
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(zona).strftime("%Y-%m-%d %H:%M")


def bitacoras(repo, zona):
    carpetas = gh_json(f"repos/{repo}/contents/casas")
    if carpetas is None:
        return None
    filas = []
    for c in carpetas:
        if c.get("type") != "dir" or c["name"].startswith("_"):
            continue
        ruta = f"casas/{c['name']}/BITACORA.md"
        archivo = gh_json(f"repos/{repo}/contents/{ruta}")
        if not archivo:
            continue
        texto = base64.b64decode(archivo["content"]).decode("utf-8", "replace")
        commits = gh_json(f"repos/{repo}/commits?path={ruta}&per_page=1") or [{}]
        fecha = commits[0].get("commit", {}).get("committer", {}).get("date")
        filas.append({
            "casa": c["name"],
            "actualizada": hora_local(fecha, zona),
            "siguiente": seccion(texto, "Siguiente paso"),
            "registro": ultima_fila(texto, "Registro"),
            "formato": "skill" if "## Registro" in texto else "anterior",
        })
    return filas


def celda(valor, largo=90):
    valor = (valor or "—").replace("|", "/")
    return valor if len(valor) <= largo else valor[: largo - 1] + "…"


def main():
    p = argparse.ArgumentParser(description="Eventos de agentes, nivel 1 (solo lectura)")
    p.add_argument("--json", action="store_true", help="salida en JSON")
    args = p.parse_args()

    estacion = leer_env("EVENTOS_ESTACION_REVIT")
    repo = leer_env("EVENTOS_REPO_REVIT")
    zona = ZoneInfo(leer_env("OBS_ZONA", "America/Merida"))
    if not estacion or not repo:
        sys.exit("Faltan EVENTOS_ESTACION_REVIT y EVENTOS_REPO_REVIT en observabilidad/mac/.env")

    lista = agentes(estacion)
    resultado = {"leido": datetime.now(zona).strftime("%Y-%m-%d %H:%M"), "agentes": [], "bitacoras": bitacoras(repo, zona)}
    for t in lista or []:
        resultado["agentes"].append({"chat": t.get("title"), "handle": t.get("handle"),
                                     "resultado": ultimo_resultado(estacion, t["handle"])})

    if args.json:
        print(json.dumps(resultado, ensure_ascii=False, indent=2))
        return

    print(f"Eventos de agentes · leído {resultado['leido']}\n")
    if lista is None:
        print("⚠️ No se pudo leer la estación en Orca.\n")
    print("| Chat | Casa | Estado | Hora | Hecho | Siguiente |\n|---|---|---|---|---|---|")
    for a in resultado["agentes"]:
        r = a["resultado"] or {}
        print(f"| {celda(a['chat'], 40)} | {celda(r.get('casa'), 20)} | {celda(r.get('estado') or 'sin bloque', 20)} "
              f"| {celda(r.get('hora'), 16)} | {celda(r.get('hecho'))} | {celda(r.get('siguiente'))} |")
    print("\n| Bitácora | Actualizada | Último registro | Siguiente paso |\n|---|---|---|---|")
    if resultado["bitacoras"] is None:
        print("| ⚠️ No se pudo leer el repo | | | |")
    for b in resultado["bitacoras"] or []:
        nota = "" if b["formato"] == "skill" else " (formato anterior)"
        print(f"| {b['casa']}{nota} | {celda(b['actualizada'], 16)} | {celda(b['registro'])} | {celda(b['siguiente'])} |")


if __name__ == "__main__":
    main()
