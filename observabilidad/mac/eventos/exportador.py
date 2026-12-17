#!/usr/bin/env python3
"""Eventos de agentes, nivel 2: exportador para Prometheus en la Mac. Solo lectura.

Casi en vivo:
  - Cada 2 s pide a Orca la lista de terminales de la estación Revit. Una sola
    llamada trae todos los chats con el final de su pantalla: si dice
    "esc to interrupt" el chat está trabajando; si muestra una pregunta o un
    permiso, está esperando a una persona.
  - La pantalla completa del chat (Orca solo entrega lo visible, unas 30
    líneas) se lee en paralelo en cuanto el chat termina su turno, cada 20 s
    mientras trabaja y como mucho cada 15 s si cambió estando quieto. Como
    respaldo, cada 5 minutos.
  - El último bloque RESULTADO que vio se queda aunque salga de la pantalla, y
    se guarda en ~/Library/Application Support/uondr-eventos/bloques.json para
    no perderlo si el servicio se reinicia.
  - Cada 20 s revisa el último commit de casas/ en GitHub y solo vuelve a leer
    las bitácoras cuando cambió.
  - Cada 5 min, para las casas del método nuevo que lista privado/casas.json:
    fecha de inicio y días trabajados (días con commits en scripts/<clave>,
    más los días anotados a mano que git no tiene).
  - Cada 5 min, los tokens de Claude Code usados en esta Mac, subagentes
    incluidos (eventos/tokens.py). Solo los números de uso, nunca el contenido.

Publica todo en http://127.0.0.1:9188/metrics, solo dentro de la Mac. La
estación no manda nada: la Mac pasa a leer.

Lo arranca launchd (observabilidad/mac/instalar.sh instala el servicio).
Los nombres reales viven en observabilidad/mac/.env y solo llegan a Prometheus
de esta Mac, nunca al repo.
"""
import json
import re
import sys
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eventos  # noqa: E402
import tokens  # noqa: E402

PUERTO = 9188
CADA_LISTA = 2          # s: estado de todos los chats en una llamada
CADA_COMMIT = 20        # s: último commit de casas/ en GitHub
RESPALDO_BLOQUE = 300   # s: relee la pantalla aunque nada haya cambiado
RELECTURA_TRABAJANDO = 20  # s entre lecturas de pantalla de un chat que trabaja
ESPERA_RELECTURA = 15   # s entre lecturas de un chat quieto cuya pantalla cambió (alguien escribe)
GUARDADOS = Path.home() / "Library" / "Application Support" / "uondr-eventos" / "bloques.json"
CASAS = Path(__file__).resolve().parents[3] / "privado" / "casas.json"   # privado: nunca va al repo
CADA_CASAS = 300        # s: inicio y días trabajados de cada casa
CADA_TOKENS = 300       # s: tokens de Claude Code usados en esta Mac (eventos/tokens.py)
MAC = "Mac coordinadora"
GRACIA = 30             # s sin poder leer Orca antes de marcar la lectura como caída
LECTURAS_A_LA_VEZ = 3
ESTACION = "Estación Revit"   # rol; el tablero instalado lo cambia por el nombre del .env
ESTADOS = ("completo", "bloqueado", "necesita-decisión", "falló", "sin bloque")
TRABAJA = "esc to interrupt"
PREGUNTA = re.compile(r"Enter to select|Esc to cancel|Do you want to proceed", re.I)

_candado = threading.Lock()
_turnos = threading.Semaphore(LECTURAS_A_LA_VEZ)
_chats = {}          # handle -> estado del chat
_bitacoras = []      # filas de eventos.bitacoras()
_casas = []          # {clave, nombre, inicio (unix), dias}
_tokens = []         # líneas de uondr_tokens_* de la Mac (eventos/tokens.py)
_estado = {"lista_ok": 0.0, "lista_seg": 0.0, "bitacoras_ok": True, "sha": None}
_texto = "# sin lectura todavía\n"


def cargar_guardados():
    try:
        return json.loads(GUARDADOS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def guardar_bloques():
    """Se llama con _candado tomado. Solo los chats abiertos."""
    datos = {h: c["resultado"] for h, c in _chats.items() if c["resultado"]}
    try:
        GUARDADOS.parent.mkdir(parents=True, exist_ok=True)
        GUARDADOS.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
    except OSError as ex:
        registrar(f"no se pudo guardar {GUARDADOS.name}: {ex}")


_guardados = cargar_guardados()


def esc(valor):
    return str(valor or "").replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


def etiquetas(**kw):
    return "{" + ",".join(f'{k}="{esc(v)}"' for k, v in kw.items()) + "}"


def segundos(texto, zona):
    if not texto:
        return None
    try:
        return datetime.strptime(texto, "%Y-%m-%d %H:%M").replace(tzinfo=zona).timestamp()
    except ValueError:
        return None


def falla_reciente(texto_registro):
    # La bitácora pone lo más reciente arriba; el lector solo trae la primera fila.
    return 1 if texto_registro and "falló" in texto_registro else 0


def registrar(texto):
    print(f"{datetime.now():%Y-%m-%d %H:%M:%S} {texto}", flush=True)


# ---------- lectura del bloque RESULTADO de un chat (larga, en su propio hilo) ----------

def leer_bloque(estacion, handle, salida_vista):
    with _turnos:
        crudo = eventos.correr(["orca", "terminal", "read", "--environment", estacion,
                                "--terminal", handle, "--json", "--limit", "3000"], timeout=60)
    with _candado:
        chat = _chats.get(handle)
        if chat is None:
            return
        chat["leyendo"] = False
        if crudo is None:
            return  # se reintenta en la siguiente vuelta; se queda el bloque anterior
        try:
            cola = json.loads(crudo).get("result", {}).get("terminal", {}).get("tail", [])
        except ValueError:
            return
        chat["salida_leida"] = salida_vista
        chat["leido_en"] = time.time()
        nuevo = eventos.resultado_en(cola)
        if nuevo and nuevo != chat["resultado"]:
            chat["resultado"] = nuevo   # si el bloque ya salió de la pantalla, se queda el anterior
            guardar_bloques()


# ---------- vuelta rápida: una llamada a Orca para todos los chats ----------

def vuelta_chats(estacion):
    inicio = time.time()
    lista = eventos.agentes(estacion)
    if lista is None:
        return
    ahora = time.time()
    lanzar = []
    with _candado:
        _estado["lista_ok"] = ahora
        _estado["lista_seg"] = ahora - inicio
        vistos = set()
        for t in lista:
            h = t["handle"]
            vistos.add(h)
            vista = t.get("preview") or ""
            chat = _chats.setdefault(h, {"resultado": _guardados.get(h), "salida_leida": None, "leido_en": 0.0,
                                         "leyendo": False, "trabajando": 0})
            antes = chat["trabajando"]
            chat["titulo"] = t.get("title") or h
            chat["trabajando"] = 1 if TRABAJA in vista else 0
            chat["pregunta"] = 1 if not chat["trabajando"] and PREGUNTA.search(vista) else 0
            salida = t.get("lastOutputAt")
            hace = ahora - chat["leido_en"]
            if chat["trabajando"]:
                toca = hace >= RELECTURA_TRABAJANDO
            else:
                termino = antes == 1                                   # acaba de terminar su turno
                toca = termino or (salida != chat["salida_leida"] and hace >= ESPERA_RELECTURA)
            if not chat["leyendo"] and (toca or hace >= RESPALDO_BLOQUE):
                chat["leyendo"] = True
                lanzar.append((h, salida))
        for h in set(_chats) - vistos:
            del _chats[h]
    for h, salida in lanzar:
        threading.Thread(target=leer_bloque, args=(estacion, h, salida), daemon=True).start()


def bucle_chats(estacion, zona):
    while True:
        inicio = time.time()
        try:
            vuelta_chats(estacion)
        except Exception as ex:  # noqa: BLE001 — el servicio no debe caerse por una lectura
            registrar(f"error chats {ex}")
        publicar(zona)
        time.sleep(max(0.2, CADA_LISTA - (time.time() - inicio)))


# ---------- bitácoras: solo cuando cambia el último commit de casas/ ----------

def bucle_bitacoras(repo, zona):
    global _bitacoras
    while True:
        try:
            commits = eventos.gh_json(f"repos/{repo}/commits?path=casas&per_page=1")
            sha = commits[0].get("sha") if commits else None
            ok = commits is not None
            if ok and sha != _estado["sha"]:
                filas = eventos.bitacoras(repo, zona)
                ok = filas is not None
                if ok:
                    with _candado:
                        _bitacoras = filas
                        _estado["sha"] = sha
            with _candado:
                _estado["bitacoras_ok"] = ok
        except Exception as ex:  # noqa: BLE001
            registrar(f"error bitácoras {ex}")
            with _candado:
                _estado["bitacoras_ok"] = False
        publicar(zona)
        time.sleep(CADA_COMMIT)


# ---------- casas del método nuevo: inicio y días trabajados ----------

def dias_con_commits(repo, carpeta, desde_iso, zona):
    """Días locales (AAAA-MM-DD) con algún commit en la carpeta desde la fecha dada. None si falla."""
    dias, pagina = set(), 1
    while pagina <= 20:
        lote = eventos.gh_json(f"repos/{repo}/commits?path={carpeta}&since={desde_iso}&per_page=100&page={pagina}")
        if lote is None:
            return None
        for c in lote:
            fecha = c.get("commit", {}).get("committer", {}).get("date")
            if fecha:
                dias.add(eventos.hora_local(fecha, zona)[:10])
        if len(lote) < 100:
            return dias
        pagina += 1
    return dias


def leer_casas(repo, zona):
    lista = json.loads(CASAS.read_text(encoding="utf-8")).get("casas", [])
    filas = []
    for c in lista:
        inicio = datetime.strptime(c["inicio"], "%Y-%m-%d %H:%M").replace(tzinfo=zona)
        desde = inicio.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ")
        dias = set(c.get("dias_extra", []))
        for carpeta in c.get("carpetas", [f"scripts/{c['clave']}"]):
            encontrados = dias_con_commits(repo, carpeta, desde, zona)
            if encontrados is None:
                return None
            dias |= encontrados
        primero = inicio.strftime("%Y-%m-%d")
        filas.append({"clave": c["clave"], "nombre": c.get("nombre", c["clave"]),
                      "inicio": inicio.timestamp(), "dias": len({d for d in dias if d >= primero})})
    return filas


def bucle_casas(repo, zona):
    global _casas
    while True:
        try:
            if CASAS.exists():
                filas = leer_casas(repo, zona)
                if filas is not None:
                    with _candado:
                        _casas = filas
        except Exception as ex:  # noqa: BLE001
            registrar(f"error casas {ex}")
        publicar(zona)
        time.sleep(CADA_CASAS)


def bucle_tokens(zona):
    global _tokens
    contador = tokens.Contador(zona)
    while True:
        try:
            contador.leer()
            lineas = contador.lineas(f'estacion="{MAC}",')
            with _candado:
                _tokens = lineas
        except Exception as ex:  # noqa: BLE001
            registrar(f"error tokens {ex}")
        publicar(zona)
        time.sleep(CADA_TOKENS)


# ---------- texto para Prometheus ----------

def publicar(zona):
    global _texto
    lineas = [
        "# HELP uondr_agente_info Chat de agente abierto en la estación (1 por chat).",
        "# HELP uondr_agente_trabajando 1 si el chat está trabajando, 0 si espera.",
        "# HELP uondr_agente_pregunta 1 si el chat muestra una pregunta o un permiso y espera a una persona.",
        "# HELP uondr_agente_estado Estado del último bloque RESULTADO del chat.",
        "# HELP uondr_agente_resultado_hora Hora (unix) del último bloque RESULTADO.",
        "# HELP uondr_casa_bitacora_hora Hora (unix) del último commit de la bitácora de la casa.",
        "# HELP uondr_casa_falla_reciente 1 si la fila más reciente del registro de la bitácora dice falló.",
        "# HELP uondr_eventos_lectura_hora Hora (unix) de la última lectura buena de Orca.",
        "# HELP uondr_casa_inicio_hora Hora (unix) en que empezó la casa (privado/casas.json).",
        "# HELP uondr_casa_dias_trabajados Días con trabajo en la casa desde su inicio.",
        "# HELP uondr_casa_dias_desde_inicio Días de calendario desde el día de inicio (0 el mismo día).",
    ]
    with _candado:
        for chat in _chats.values():
            r = chat["resultado"] or {}
            base = dict(estacion=ESTACION, chat=chat["titulo"], casa=r.get("casa") or "")
            estado = r["estado"].split()[0] if r.get("estado") else "sin bloque"
            if estado not in ESTADOS:
                estado = "sin bloque"
            lineas.append(f"uondr_agente_info{etiquetas(**base)} 1")
            lineas.append(f"uondr_agente_trabajando{etiquetas(**base)} {chat['trabajando']}")
            lineas.append(f"uondr_agente_pregunta{etiquetas(**base)} {chat['pregunta']}")
            lineas.append(f"uondr_agente_estado{etiquetas(**base, estado=estado)} 1")
            hora = segundos(r.get("hora"), zona)
            if hora:
                lineas.append(f"uondr_agente_resultado_hora{etiquetas(**base)} {hora:.0f}")
        for b in _bitacoras:
            base = dict(estacion=ESTACION, casa=b["casa"])
            hora = segundos(b["actualizada"], zona)
            if hora:
                lineas.append(f"uondr_casa_bitacora_hora{etiquetas(**base)} {hora:.0f}")
            lineas.append(f"uondr_casa_falla_reciente{etiquetas(**base)} {falla_reciente(b['registro'])}")
        for c in _casas:
            base = dict(estacion=ESTACION, casa=c["clave"], nombre=c["nombre"])
            lineas.append(f"uondr_casa_inicio_hora{etiquetas(**base)} {c['inicio']:.0f}")
            lineas.append(f"uondr_casa_dias_trabajados{etiquetas(**base)} {c['dias']}")
            hoy = datetime.now(zona).date()
            desde = (hoy - datetime.fromtimestamp(c["inicio"], zona).date()).days
            lineas.append(f"uondr_casa_dias_desde_inicio{etiquetas(**base)} {desde}")
        ok = time.time() - _estado["lista_ok"] < GRACIA and _estado["bitacoras_ok"]
        lineas += [f"uondr_eventos_lectura_ok {1 if ok else 0}",
                   f"uondr_eventos_lectura_hora {_estado['lista_ok']:.0f}",
                   f"uondr_eventos_lectura_segundos {_estado['lista_seg']:.1f}"]
        lineas += _tokens
        _texto = "\n".join(lineas) + "\n"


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
    estacion = eventos.leer_env("EVENTOS_ESTACION_REVIT")
    repo = eventos.leer_env("EVENTOS_REPO_REVIT")
    if not estacion or not repo:
        sys.exit("Faltan EVENTOS_ESTACION_REVIT y EVENTOS_REPO_REVIT en observabilidad/mac/.env")
    zona = ZoneInfo(eventos.leer_env("OBS_ZONA", "America/Merida"))
    threading.Thread(target=bucle_chats, args=(estacion, zona), daemon=True).start()
    threading.Thread(target=bucle_bitacoras, args=(repo, zona), daemon=True).start()
    threading.Thread(target=bucle_casas, args=(repo, zona), daemon=True).start()
    threading.Thread(target=bucle_tokens, args=(zona,), daemon=True).start()
    registrar(f"exportador de eventos en http://127.0.0.1:{PUERTO}/metrics · chats cada {CADA_LISTA} s")
    ThreadingHTTPServer(("127.0.0.1", PUERTO), Metricas).serve_forever()
