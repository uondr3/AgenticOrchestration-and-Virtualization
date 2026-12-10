#!/usr/bin/env python3
"""Eventos de agentes, nivel 2: exportador para Prometheus en la Mac. Solo lectura.

Cada minuto lee los chats de agente de la estación Revit por Orca (si están
trabajando y su último bloque RESULTADO). Cada 5 minutos lee las bitácoras por
casa desde GitHub. Publica todo en http://127.0.0.1:9188/metrics, solo dentro
de la Mac. La estación no manda nada: la Mac pasa a leer.

Lo arranca launchd (observabilidad/mac/instalar.sh instala el servicio).
Los nombres reales viven en observabilidad/mac/.env y solo llegan a Prometheus
de esta Mac, nunca al repo.
"""
import sys
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eventos  # noqa: E402

PUERTO = 9188
CADA_CHATS = 60
CADA_BITACORAS = 300
ESTACION = "Estación Revit"   # rol; el tablero instalado lo cambia por el nombre del .env
ESTADOS = ("completo", "bloqueado", "necesita-decisión", "falló", "sin bloque")

_texto = "# sin lectura todavía\n"
_candado = threading.Lock()


def esc(valor):
    return str(valor or "").replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


def etiquetas(**kw):
    return "{" + ",".join(f'{k}="{esc(v)}"' for k, v in kw.items()) + "}"


def trabajando(estacion, handle):
    salida = eventos.correr(["orca", "terminal", "read", "--environment", estacion,
                             "--terminal", handle, "--screen"], timeout=30)
    return 1 if salida and "esc to interrupt" in salida else 0


def segundos(texto, zona):
    if not texto:
        return None
    try:
        return datetime.strptime(texto, "%Y-%m-%d %H:%M").replace(tzinfo=zona).timestamp()
    except ValueError:
        return None


def fallas_seguidas(texto_registro):
    # La bitácora pone lo más reciente arriba; el lector solo trae la primera fila.
    return 1 if texto_registro and "falló" in texto_registro else 0


def leer(estacion, repo, zona, bitacoras_previas):
    inicio = time.time()
    lineas = []
    chats = eventos.agentes(estacion)
    ok = chats is not None
    for t in chats or []:
        r = eventos.ultimo_resultado(estacion, t["handle"]) or {}
        casa = r.get("casa") or ""
        base = dict(estacion=ESTACION, chat=t.get("title") or t["handle"], casa=casa)
        estado = r.get("estado", "sin bloque").split()[0] if r.get("estado") else "sin bloque"
        if estado not in ESTADOS:
            estado = "sin bloque"
        lineas.append(f"uondr_agente_info{etiquetas(**base)} 1")
        lineas.append(f"uondr_agente_trabajando{etiquetas(**base)} {trabajando(estacion, t['handle'])}")
        lineas.append(f"uondr_agente_estado{etiquetas(**base, estado=estado)} 1")
        hora = segundos(r.get("hora"), zona)
        if hora:
            lineas.append(f"uondr_agente_resultado_hora{etiquetas(**base)} {hora:.0f}")

    bitacoras = bitacoras_previas
    if bitacoras is None or time.time() - bitacoras[0] >= CADA_BITACORAS:
        filas = eventos.bitacoras(repo, zona)
        bitacoras = (time.time(), filas) if filas is not None else bitacoras
        ok = ok and filas is not None
    for b in (bitacoras[1] if bitacoras else None) or []:
        base = dict(estacion=ESTACION, casa=b["casa"])
        hora = segundos(b["actualizada"], zona)
        if hora:
            lineas.append(f"uondr_casa_bitacora_hora{etiquetas(**base)} {hora:.0f}")
        lineas.append(f"uondr_casa_falla_reciente{etiquetas(**base)} {fallas_seguidas(b['registro'])}")

    lineas += [f"uondr_eventos_lectura_ok {1 if ok else 0}",
               f"uondr_eventos_lectura_hora {time.time():.0f}",
               f"uondr_eventos_lectura_segundos {time.time() - inicio:.1f}"]
    encabezado = [
        "# HELP uondr_agente_info Chat de agente abierto en la estación (1 por chat).",
        "# HELP uondr_agente_trabajando 1 si el chat está trabajando, 0 si espera.",
        "# HELP uondr_agente_estado Estado del último bloque RESULTADO del chat.",
        "# HELP uondr_agente_resultado_hora Hora (unix) del último bloque RESULTADO.",
        "# HELP uondr_casa_bitacora_hora Hora (unix) del último commit de la bitácora de la casa.",
        "# HELP uondr_casa_falla_reciente 1 si la fila más reciente del registro de la bitácora dice falló.",
    ]
    return "\n".join(encabezado + lineas) + "\n", bitacoras


def ciclo():
    global _texto
    estacion = eventos.leer_env("EVENTOS_ESTACION_REVIT")
    repo = eventos.leer_env("EVENTOS_REPO_REVIT")
    zona = ZoneInfo(eventos.leer_env("OBS_ZONA", "America/Merida"))
    bitacoras = None
    while True:
        try:
            texto, bitacoras = leer(estacion, repo, zona, bitacoras)
        except Exception as ex:  # noqa: BLE001 — el servicio no debe caerse por una lectura
            texto = f"# error: {esc(ex)}\nuondr_eventos_lectura_ok 0\nuondr_eventos_lectura_hora {time.time():.0f}\n"
            print(f"{datetime.now():%Y-%m-%d %H:%M:%S} error {ex}", flush=True)
        with _candado:
            _texto = texto
        time.sleep(CADA_CHATS)


class Metricas(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        if self.path.rstrip("/") != "/metrics":
            self.send_error(404)
            return
        with _candado:
            cuerpo = _texto.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    if not eventos.leer_env("EVENTOS_ESTACION_REVIT") or not eventos.leer_env("EVENTOS_REPO_REVIT"):
        sys.exit("Faltan EVENTOS_ESTACION_REVIT y EVENTOS_REPO_REVIT en observabilidad/mac/.env")
    threading.Thread(target=ciclo, daemon=True).start()
    print(f"exportador de eventos en http://127.0.0.1:{PUERTO}/metrics", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PUERTO), Metricas).serve_forever()
