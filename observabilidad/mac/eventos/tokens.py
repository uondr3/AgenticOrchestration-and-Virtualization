#!/usr/bin/env python3
"""Tokens de Claude Code usados en esta Mac, por día, semana y mes. Solo lectura.

Lee los registros de chat (~/.claude/projects y los perfiles de Orca), incluidos
los de subagentes (<sesión>/subagents/agent-*.jsonl). De cada respuesta toma solo
los números de uso (message.usage), nunca el contenido.

- Cada respuesta se cuenta una vez: clave (message.id, requestId).
- Lee solo lo nuevo de cada archivo: guarda hasta dónde leyó.
- Claude Code borra los registros a los 30 días. Para no perder la historia, los
  totales por día se guardan en ~/Library/Application Support/uondr-eventos/tokens-diarios.json
  y nunca bajan.

Por modelo: familia (Opus, Fable, Sonnet, Haiku), porque el modelo es lo que más
mueve el límite de la suscripción. Periodos: hoy, últimos 7 días, semana y mes.

Tipos:
  nuevos      = entrada + salida + escritura de caché (lo que mide el consumo)
  salida      = lo que escribió el modelo
  cache_leida = contexto releído de la caché (mucho volumen, cuesta una décima parte)

La estación Revit y la estación 3ds Max hacen lo mismo con observabilidad/windows/tokens.ps1.
"""
import json
from datetime import date, datetime, timedelta
from pathlib import Path

TIPOS = ("nuevos", "salida", "cache_leida")
RAICES = [Path.home() / ".claude" / "projects"]
PERFILES = Path.home() / "Library" / "Application Support" / "orca" / "claude-profiles"
ALMACEN = Path.home() / "Library" / "Application Support" / "uondr-eventos" / "tokens-diarios.json"
DIAS, SEMANAS, MESES = 35, 10, 12
FAMILIAS = ("opus", "fable", "sonnet", "haiku")


def familia(modelo):
    """claude-opus-5-5 -> Opus. Sin modelo o desconocido -> Otro."""
    m = (modelo or "").lower()
    return next((f.capitalize() for f in FAMILIAS if f in m), "Otro")


class Contador:
    def __init__(self, zona, almacen=ALMACEN):
        self.zona = zona
        self.almacen = almacen
        self.leido = {}     # archivo -> bytes ya leídos
        self.vistos = {}    # (id, requestId) -> (día, familia, [nuevos, salida, cache_leida])
        self.dias = {}      # día -> [nuevos, salida, cache_leida], de los registros que existen
        self.modelos = {}   # día -> {familia: [nuevos, salida, cache_leida]}
        self.guardado = {}
        if almacen.exists():
            try:
                self.guardado = json.loads(almacen.read_text(encoding="utf-8"))
            except ValueError:
                self.guardado = {}

    def archivos(self):
        raices = list(RAICES) + sorted(PERFILES.glob("*/home/projects"))
        for r in raices:
            if r.is_dir():
                yield from r.rglob("*.jsonl")

    def leer(self):
        for f in self.archivos():
            try:
                tam = f.stat().st_size
            except OSError:
                continue
            desde = self.leido.get(f, 0)
            if tam < desde:     # el archivo se reescribió
                desde = 0
            if tam == desde:
                continue
            with open(f, "rb") as h:
                h.seek(desde)
                datos = h.read()
            fin = datos.rfind(b"\n") + 1     # la última línea puede ir a medias
            for linea in datos[:fin].split(b"\n"):
                if b'"usage"' in linea:
                    self.sumar(linea)
            self.leido[f] = desde + fin
        self.guardar()

    def sumar(self, linea):
        try:
            e = json.loads(linea)
        except ValueError:
            return
        m = e.get("message") or {}
        u = m.get("usage")
        if e.get("type") != "assistant" or not isinstance(u, dict) or not e.get("timestamp") \
                or m.get("model") == "<synthetic>":
            return
        valores = [u.get("input_tokens", 0) + u.get("output_tokens", 0) + u.get("cache_creation_input_tokens", 0),
                   u.get("output_tokens", 0), u.get("cache_read_input_tokens", 0)]
        hora = datetime.fromisoformat(e["timestamp"].replace("Z", "+00:00")).astimezone(self.zona)
        self.aplicar((m.get("id"), e.get("requestId")), hora.date().isoformat(), valores, familia(m.get("model")))

    def aplicar(self, clave, dia, valores, fam="Otro"):
        # La misma respuesta aparece en varias líneas; la última trae la salida completa
        previo = self.vistos.get(clave)
        if previo:
            dia, fam, antes = previo
            nuevos = [max(a, b) for a, b in zip(antes, valores)]
            delta = [n - a for n, a in zip(nuevos, antes)]
        else:
            nuevos, delta = valores, valores
        self.vistos[clave] = (dia, fam, nuevos)
        total = self.dias.setdefault(dia, [0, 0, 0])
        del_modelo = self.modelos.setdefault(dia, {}).setdefault(fam, [0, 0, 0])
        for i, d in enumerate(delta):
            total[i] += d
            del_modelo[i] += d

    def guardar(self):
        cambio = False
        for dia, v in self.dias.items():
            antes = self.guardado.get(dia, {})
            junto = {t: max(antes.get(t, 0), v[i]) for i, t in enumerate(TIPOS)}
            modelos = dict(antes.get("modelos", {}))
            for fam, mv in self.modelos.get(dia, {}).items():
                previo = modelos.get(fam, [0, 0, 0])
                modelos[fam] = [max(a, b) for a, b in zip(previo, mv)]
            if modelos:
                junto["modelos"] = modelos
            if junto != antes:
                self.guardado[dia] = junto
                cambio = True
        if cambio:
            self.almacen.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.almacen.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.guardado, indent=1, sort_keys=True), encoding="utf-8")
            tmp.replace(self.almacen)

    def lineas(self, etiquetas_base=""):
        """Texto para Prometheus. etiquetas_base: 'estacion="…",' o vacío."""
        return metricas(self.guardado, datetime.now(self.zona).date(), etiquetas_base)


def metricas(diarios, hoy, base=""):
    semanas, meses = {}, {}
    for dia, v in diarios.items():
        d = date.fromisoformat(dia)
        for grupo, llave in ((semanas, (d - timedelta(days=d.weekday())).isoformat()), (meses, dia[:7])):
            g = grupo.setdefault(llave, dict.fromkeys(TIPOS, 0))
            for t in TIPOS:
                g[t] += v.get(t, 0)
    lunes = hoy - timedelta(days=hoy.weekday())
    lim_dia = (hoy - timedelta(days=DIAS - 1)).isoformat()
    lim_sem = (lunes - timedelta(weeks=SEMANAS - 1)).isoformat()
    lim_mes = f"{hoy.year - (1 if hoy.month <= MESES - 1 else 0)}-{(hoy.month - MESES) % 12 + 1:02d}"
    # Días, semanas y meses sin uso salen en 0 para que la gráfica no tenga huecos
    for i in range(DIAS):
        diarios.setdefault((hoy - timedelta(days=i)).isoformat(), {})
    for i in range(SEMANAS):
        semanas.setdefault((lunes - timedelta(weeks=i)).isoformat(), dict.fromkeys(TIPOS, 0))
    salida = [
        "# HELP uondr_tokens_dia Tokens de Claude Code por dia (nuevos = entrada + salida + escritura de cache).",
        "# TYPE uondr_tokens_dia gauge",
    ]
    salida += [f'uondr_tokens_dia{{{base}tipo="{t}",dia="{d}"}} {v.get(t, 0)}'
               for d, v in sorted(diarios.items()) if d >= lim_dia for t in TIPOS]
    salida += ["# HELP uondr_tokens_semana Tokens de Claude Code por semana; semana = su lunes.",
               "# TYPE uondr_tokens_semana gauge"]
    salida += [f'uondr_tokens_semana{{{base}tipo="{t}",semana="{s}"}} {v[t]}'
               for s, v in sorted(semanas.items()) if s >= lim_sem for t in TIPOS]
    salida += ["# HELP uondr_tokens_mes Tokens de Claude Code por mes.", "# TYPE uondr_tokens_mes gauge"]
    salida += [f'uondr_tokens_mes{{{base}tipo="{t}",mes="{m}"}} {v[t]}'
               for m, v in sorted(meses.items()) if m >= lim_mes for t in TIPOS]
    # Periodos en curso; 7d = hoy y los 6 días anteriores (ventana móvil)
    rangos = {"hoy": (hoy, hoy), "7d": (hoy - timedelta(days=6), hoy), "semana": (lunes, hoy),
              "mes": (hoy.replace(day=1), hoy)}
    salida += ["# HELP uondr_tokens_periodo Tokens de Claude Code de hoy, de los ultimos 7 dias, de la semana y del mes.",
               "# TYPE uondr_tokens_periodo gauge"]
    salida += ["# HELP uondr_tokens_modelo Tokens de Claude Code por familia de modelo y periodo.",
               "# TYPE uondr_tokens_modelo gauge"]
    por_modelo = []
    for p, (desde, hasta) in rangos.items():
        tot, mods = dict.fromkeys(TIPOS, 0), {}
        for dia, v in diarios.items():
            if desde.isoformat() <= dia <= hasta.isoformat():
                for i, t in enumerate(TIPOS):
                    tot[t] += v.get(t, 0)
                for fam, mv in v.get("modelos", {}).items():
                    acum = mods.setdefault(fam, [0, 0, 0])
                    for i in range(3):
                        acum[i] += mv[i]
        salida += [f'uondr_tokens_periodo{{{base}tipo="{t}",periodo="{p}"}} {tot[t]}' for t in TIPOS]
        if p != "hoy":
            por_modelo += [f'uondr_tokens_modelo{{{base}tipo="{t}",modelo="{fam}",periodo="{p}"}} {mv[i]}'
                           for fam, mv in sorted(mods.items()) for i, t in enumerate(TIPOS)]
    return salida + por_modelo


if __name__ == "__main__":
    import sys
    import time
    from zoneinfo import ZoneInfo
    t0 = time.time()
    c = Contador(ZoneInfo("America/Merida"), Path(sys.argv[1]) if len(sys.argv) > 1 else ALMACEN)
    c.leer()
    print(f"{len(c.leido)} archivos, {len(c.vistos)} respuestas, {time.time() - t0:.1f} s")
    print("\n".join(l for l in c.lineas('estacion="Mac coordinadora",') if "semana" in l and "nuevos" in l))
