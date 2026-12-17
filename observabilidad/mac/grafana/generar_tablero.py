#!/usr/bin/env python3
"""Genera el tablero UONDR de Grafana (dashboards/uondr.json).

Uso:
    python3 generar_tablero.py            # escribe dashboards/uondr.json, con roles
    python3 generar_tablero.py --probar   # además ejecuta cada consulta en Prometheus local
    python3 generar_tablero.py --instalar # además lo instala en Grafana con los nombres del .env

El repo es público: dashboards/uondr.json lleva roles ("Estación Revit"). Los nombres
que ve el coordinador (OBS_NOMBRE_REVIT y OBS_NOMBRE_MAX) viven solo en
observabilidad/mac/.env y se aplican al instalar. Solo cambia lo que se muestra: la
etiqueta estacion de Prometheus sigue igual y el historial no se parte.

El tablero se versiona en el repo y Grafana lo carga por provisioning.
"""
import json
import sys
import urllib.parse
import urllib.request
from pathlib import Path

DS = {"type": "prometheus", "uid": "prometheus-uondr"}

# Paleta validada (tema oscuro): el color sigue a la entidad, nunca al orden.
COLOR_ESTACION = {"Estación Revit": "#3987e5", "Estación 3ds Max": "#d95926"}
COLOR_PROGRAMA = {
    "Revit": "#3987e5",
    "3dsmax": "#d95926",
    "3dsmaxbatch": "#199e70",
    "claude": "#c98500",
    "rvt-mcp": "#d55181",
}
# La Mac coordinadora solo aparece en 10 · TOKENS: gris neutro, sin competir con las estaciones
COLOR_MAQUINA = {**COLOR_ESTACION, "Mac coordinadora": "#8f949b"}
ORDEN_MAQUINAS = ["Estación Revit", "Estación 3ds Max", "Mac coordinadora"]
# Familias de modelo en 10 · TOKENS: tonos que no usan las máquinas ni los umbrales
COLOR_MODELO = {"Opus": "#8a63d2", "Fable": "#d55181", "Sonnet": "#199e70", "Haiku": "#c98500", "Otro": "#6b7280"}
# Colores de estado: reservados para umbrales.
BUENO, AVISO, CRITICO = "#0ca30c", "#fab219", "#d03b3b"

NVIDIA = 'windows_gpu_info{name=~"NVIDIA.*"}'
EST = 'estacion=~"$estacion"'

Q = {
    "conexion": 'up{job="estaciones",%s}' % EST,
    "cpu": '1 - avg by (estacion) (rate(windows_cpu_time_seconds_total{mode="idle",%s}[$__rate_interval]))' % EST,
    "ram_pct": '1 - windows_memory_available_bytes{%s} / windows_memory_physical_total_bytes{%s}' % (EST, EST),
    "ram_usada": 'windows_memory_physical_total_bytes{%s} - windows_memory_available_bytes{%s}' % (EST, EST),
    "ram_total": 'windows_memory_physical_total_bytes{%s}' % EST,
    "revit_abiertos": 'count by (estacion) (windows_process_info{process="Revit",%s}) or (0 * group by (estacion) (up{job="estaciones",%s}))' % (EST, EST),
    "bakes": 'count by (estacion) (windows_process_info{process="3dsmaxbatch",%s}) or (0 * group by (estacion) (up{job="estaciones",%s}))' % (EST, EST),
    "cpu_temp": 'max by (estacion) (ohm_cpu_celsius{sensor="Core (Tctl/Tdie)",%s})' % EST,
    "gpu_temp": 'max by (estacion) (windows_gpu_temperature_celsius{%s} * on (instance, estacion, luid) group_left () %s)' % (EST, NVIDIA),
    "gpu_uso": 'max by (estacion) (sum by (estacion, instance, luid, engtype, eng) (rate(windows_gpu_engine_time_seconds_total{%s}[$__rate_interval])) * on (instance, estacion, luid) group_left () %s)' % (EST, NVIDIA),
    "gpu_vram": 'max by (estacion) (windows_gpu_adapter_memory_dedicated_bytes{%s} * on (instance, estacion, luid) group_left () %s)' % (EST, NVIDIA),
    "prog_ram": 'sum by (estacion, process) (windows_process_working_set_private_bytes{%s})' % EST,
    "prog_cpu": 'sum by (estacion, process) (rate(windows_process_cpu_time_seconds_total{%s}[$__rate_interval])) / on (estacion) group_left () count by (estacion) (windows_cpu_time_seconds_total{mode="idle",%s})' % (EST, EST),
    "prog_vram": 'sum by (estacion, process) ((windows_gpu_process_memory_dedicated_bytes{%s} * on (instance, estacion, luid) group_left () %s) * on (instance, estacion, process_id) group_left (process) windows_process_info{%s})' % (EST, NVIDIA, EST),
    "revit_ram": 'windows_process_working_set_private_bytes{process="Revit",estacion="Estación Revit"}',
    "revit_cpu": 'sum by (estacion, process_id) (rate(windows_process_cpu_time_seconds_total{process="Revit",estacion="Estación Revit"}[$__rate_interval])) / on (estacion) group_left () count by (estacion) (windows_cpu_time_seconds_total{mode="idle",estacion="Estación Revit"})',
    "disco": 'windows_logical_disk_free_bytes{volume=~"[A-Z]:",%s} / windows_logical_disk_size_bytes{volume=~"[A-Z]:",%s}' % (EST, EST),
    "red_rx": 'sum by (estacion) (rate(windows_net_bytes_received_total{%s}[$__rate_interval]))' % EST,
    "ram_modulos": 'ohm_ram_bytes{sensor="Capacity",%s}' % EST,
    # 08 · AGENTES y 09 · CASAS: los publica observabilidad/mac/eventos/exportador.py en la Mac
    "agentes": 'count(uondr_agente_info) or vector(0)',
    "agentes_trabajando": 'sum(uondr_agente_trabajando) or vector(0)',
    "agentes_esperan": 'count((uondr_agente_estado{estado=~"bloqueado|necesita-decisión"} '
                       'unless on (chat) (uondr_agente_trabajando == 1)) '
                       'or on (chat) (uondr_agente_pregunta == 1)) or vector(0)',
    "agentes_fallas": 'count(uondr_agente_estado{estado="falló"}) or vector(0)',
    "eventos_ok": 'uondr_eventos_lectura_ok',
    "agentes_estado": 'uondr_agente_estado',
    "agentes_ahora": 'sum by (chat) (uondr_agente_trabajando + 2 * uondr_agente_pregunta)',
    "agentes_hace": 'clamp_min(max by (chat) (time() - uondr_agente_resultado_hora), 0)',
    "bitacora_hace": 'max by (casa) (time() - uondr_casa_bitacora_hora)',
    "bitacora_falla": 'max by (casa) (uondr_casa_falla_reciente)',
    "casas_inicio": 'max by (nombre) (uondr_casa_inicio_hora) * 1000',
    "casas_desde": 'max by (nombre) (uondr_casa_dias_desde_inicio)',
    "casas_dias": 'max by (nombre) (uondr_casa_dias_trabajados)',
    # 10 · TOKENS: estaciones por windows_exporter (tokens.ps1), Mac por el exportador de eventos
    "tokens_hoy": 'sum by (estacion) (uondr_tokens_periodo{tipo="nuevos",periodo="hoy"}) / 1e6',
    "tokens_7d": 'sum by (estacion) (uondr_tokens_periodo{tipo="nuevos",periodo="7d"}) / 1e6',
    "tokens_modelo_7d": 'sum by (estacion, modelo) (uondr_tokens_modelo{tipo="nuevos",periodo="7d"}) / 1e6',
    "tokens_modelo_mes": 'sum by (estacion, modelo) (uondr_tokens_modelo{tipo="nuevos",periodo="mes"}) / 1e6',
    "tokens_esta_semana": 'sum by (estacion) (uondr_tokens_periodo{tipo="nuevos",periodo="semana"}) / 1e6',
    "tokens_este_mes": 'sum by (estacion) (uondr_tokens_periodo{tipo="nuevos",periodo="mes"}) / 1e6',
    "tokens_dia": 'sum by (estacion, dia) (uondr_tokens_dia{tipo="nuevos"}) / 1e6',
    "tokens_semana": 'sum by (estacion, semana) (uondr_tokens_semana{tipo="nuevos"}) / 1e6',
    "tokens_mes": 'sum by (estacion, mes) (uondr_tokens_mes{tipo="nuevos"} > 0) / 1e6',
    "red_tx": 'sum by (estacion) (rate(windows_net_bytes_sent_total{%s}[$__rate_interval]))' % EST,
}

SIN_PROGRAMAS = "Nada abierto de Revit, 3ds Max, bakes ni agentes"

_id = 0


def nid():
    global _id
    _id += 1
    return _id


def target(expr, legend, ref="A", instant=False):
    t = {"datasource": DS, "expr": expr, "legendFormat": legend, "refId": ref, "range": not instant}
    if instant:
        t["instant"] = True
    return t


def colores(mapa):
    return [
        {"matcher": {"id": "byName", "options": k},
         "properties": [{"id": "color", "value": {"mode": "fixed", "fixedColor": v}}]}
        for k, v in mapa.items()
    ]


def umbrales(*pasos):
    s = [{"color": BUENO, "value": None}]
    for color, valor in pasos:
        s.append({"color": color, "value": valor})
    return {"mode": "absolute", "steps": s}


def fila(titulo, y, repetir=None):
    p = {"type": "row", "id": nid(), "title": titulo, "collapsed": False,
         "gridPos": {"h": 1, "w": 24, "x": 0, "y": y}, "panels": []}
    if repetir:
        p["repeat"] = repetir
    return p


# Orden fijo de las estaciones en los indicadores, igual que en las leyendas
ORDEN_ESTACIONES = ["Estación 3ds Max", "Estación Revit"]


def stat(titulo, expr, x, y, w, h=4, unidad="none", decimales=None, umbral=None,
         mapeos=None, descripcion="", tam_valor=30):
    # Una consulta por estación para que siempre salgan en el mismo orden
    objetivos = [target(f'({expr}) and on (estacion) up{{job="estaciones",estacion="{est}"}}',
                        "{{estacion}}", ref=chr(65 + i), instant=True)
                 for i, est in enumerate(ORDEN_ESTACIONES)]
    p = {
        "type": "stat", "id": nid(), "title": titulo, "description": descripcion, "datasource": DS,
        "gridPos": {"h": h, "w": w, "x": x, "y": y},
        "targets": objetivos,
        "options": {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
                    "colorMode": "background" if umbral or mapeos else "none",
                    "graphMode": "none", "justifyMode": "center", "textMode": "value_and_name",
                    "orientation": "vertical", "wideLayout": True,
                    "text": {"titleSize": 13, "valueSize": tam_valor}},
        "fieldConfig": {"defaults": {"unit": unidad, "color": {"mode": "thresholds"},
                                     "thresholds": umbral or {"mode": "absolute", "steps": [{"color": "text", "value": None}]},
                                     "mappings": mapeos or []},
                        "overrides": []},
    }
    if decimales is not None:
        p["fieldConfig"]["defaults"]["decimals"] = decimales
    return p


def serie(titulo, objetivos, x, y, w, h=9, unidad="none", apilar=False, max_=None,
          sobreescribir=None, descripcion="", umbral=None, tope=None, sin_datos=None):
    d = {"unit": unidad, "color": {"mode": "palette-classic-by-name"},
         "custom": {"lineWidth": 0 if apilar else 2, "fillOpacity": 70 if apilar else 8, "showPoints": "never",
                    "stacking": {"mode": "normal" if apilar else "none", "group": "A"},
                    "spanNulls": 60000, "axisSoftMin": 0,
                    "thresholdsStyle": {"mode": "dashed" if umbral else "off"}}}
    if max_ is not None:
        d["max"] = max_
    if tope is not None:
        d["custom"]["axisSoftMax"] = tope
    if umbral:
        d["thresholds"] = umbral
    if sin_datos:
        d["noValue"] = sin_datos
    return {
        "type": "timeseries", "id": nid(), "title": titulo, "description": descripcion, "datasource": DS,
        "gridPos": {"h": h, "w": w, "x": x, "y": y},
        "targets": objetivos,
        "options": {"legend": {"displayMode": "table", "placement": "bottom", "calcs": ["lastNotNull", "max"]},
                    "tooltip": {"mode": "multi", "sort": "desc"}},
        "fieldConfig": {"defaults": d, "overrides": sobreescribir or []},
    }


def red_colores():
    o = []
    for est, color in COLOR_ESTACION.items():
        o.append({"matcher": {"id": "byName", "options": f"{est} · recibido"},
                  "properties": [{"id": "color", "value": {"mode": "fixed", "fixedColor": color}}]})
        o.append({"matcher": {"id": "byName", "options": f"{est} · enviado"},
                  "properties": [{"id": "color", "value": {"mode": "fixed", "fixedColor": color}},
                                 {"id": "custom.lineStyle", "value": {"fill": "dash", "dash": [6, 4]}}]})
    return o


# Ficha técnica de cada estación. Actualizar cuando cambie el hardware
# (se obtiene con observabilidad/windows/ficha-tecnica.ps1).
FICHA_FECHA = "2026-11-20"
FICHA = {
    "Estación Revit": [
        ("Procesador", "AMD Ryzen 9 9900X · 12 núcleos / 24 hilos"),
        ("Placa", "Gigabyte B850 AORUS ELITE WIFI7 ICE · BIOS F11"),
        ("RAM", "**32 GB** DDR5 · 2 × 16 GB · 2 de 4 ranuras · **4800 MT/s**"),
        ("Módulos", "G.Skill F5-6000J3636F16G, kit de 2 × 16 GB"),
        ("Tarjeta de video", "NVIDIA GeForce RTX 5080 · AMD Radeon integrada"),
        ("Disco", "Kingston NV3 1 TB NVMe"),
        ("Sistema", "Windows 11 Pro · build 26200"),
        ("Nota", "Bajó de 64 a 32 GB el 2026-11-19. Con un solo kit subió de 3600 a 4800 MT/s"),
    ],
    "Estación 3ds Max": [
        ("Procesador", "AMD Ryzen 9 9950X · 16 núcleos / 32 hilos"),
        ("Placa", "ASUS ProArt B850-CREATOR WIFI NEO · BIOS 0239"),
        ("RAM", "**64 GB** DDR5 · 2 × 32 GB · 2 de 4 ranuras · **3600 MT/s**"),
        ("Módulos", "Corsair CMK64GX5M2D6000C40, kit de 2 × 32 GB"),
        ("Tarjeta de video", "NVIDIA GeForce RTX 5070 · AMD Radeon integrada"),
        ("Discos", "Kingston NV3 1 TB NVMe interno · ADATA HV620S 1 TB USB · Transcend StoreJet 1 TB USB"),
        ("Sistema", "Windows 11 Pro · build 26200"),
        ("Nota", "Kit de 6000 MT/s a 3600; el 2026-11-14 iba a 4800. EXPO apagado"),
    ],
}


def ficha(nombre, x, y):
    filas = "\n".join(f"| **{k}** | {v} |" for k, v in FICHA[nombre])
    contenido = f"| | |\n|---|---|\n{filas}\n\n<small>Actualizada el {FICHA_FECHA}</small>"
    return {"type": "text", "id": nid(), "title": nombre, "gridPos": {"h": 14, "w": 12, "x": x, "y": y},
            "options": {"mode": "markdown", "content": contenido}}


def modulos(x, y, w):
    """Tabla en vivo de los módulos de RAM que lee OhmGraphite en cada estación."""
    return {
        "type": "table", "id": nid(), "title": "Módulos de RAM · en vivo", "datasource": DS,
        "description": "Cada módulo instalado, leído por OhmGraphite. Se actualiza solo cuando se mueve la RAM",
        "gridPos": {"h": 7, "w": w, "x": x, "y": y},
        "targets": [dict(target(Q["ram_modulos"], "", instant=True), format="table")],
        "transformations": [{"id": "organize", "options": {
            "excludeByName": {"Time": True, "__name__": True, "instance": True, "job": True,
                              "sensor": True, "hw_instance": True},
            "indexByName": {"estacion": 0, "hardware": 1, "Value": 2},
            "renameByName": {"estacion": "Estación", "hardware": "Módulo", "Value": "Capacidad"}}},
            {"id": "sortBy", "options": {"sort": [{"field": "Estación"}]}}],
        "options": {"showHeader": True, "cellHeight": "sm"},
        "fieldConfig": {"defaults": {"unit": "bytes", "decimals": 0}, "overrides": [
            {"matcher": {"id": "byName", "options": "Capacidad"},
             "properties": [{"id": "custom.width", "value": 90}]},
            {"matcher": {"id": "byName", "options": "Estación"},
             "properties": [{"id": "custom.width", "value": 130}]}]},
    }


def indicador(titulo, expr, x, y, w, umbral=None, mapeos=None, descripcion=""):
    """Un solo número, sin estaciones: para la sección 08 · AGENTES."""
    return {
        "type": "stat", "id": nid(), "title": titulo, "description": descripcion, "datasource": DS,
        "gridPos": {"h": 4, "w": w, "x": x, "y": y},
        "targets": [target(expr, "", instant=True)],
        "options": {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
                    "colorMode": "background" if umbral or mapeos else "none",
                    "graphMode": "none", "justifyMode": "center", "textMode": "value",
                    "orientation": "vertical", "text": {"valueSize": 30}},
        "fieldConfig": {"defaults": {"decimals": 0, "color": {"mode": "thresholds"},
                                     "thresholds": umbral or {"mode": "absolute", "steps": [{"color": "text", "value": None}]},
                                     "mappings": mapeos or [], "noValue": "Sin lectura"},
                        "overrides": []},
    }


def texto_color(valores):
    """Mapeos de texto con color para una columna de tabla."""
    return [{"type": "value", "options": {k: {"text": t, "color": c, "index": i}
                                          for i, (k, (t, c)) in enumerate(valores.items())}}]


def columna(nombre, *propiedades):
    return {"matcher": {"id": "byName", "options": nombre},
            "properties": [{"id": k, "value": v} for k, v in propiedades]}


def tabla_chats(x, y, w):
    return {
        "type": "table", "id": nid(), "title": "Chats de agente", "datasource": DS,
        "description": "Un renglón por chat abierto. Ahora: trabajando, esperando o con una pregunta en pantalla "
                       "(se lee cada 2 s). Último resultado: el último bloque RESULTADO que escribió el agente "
                       "(skill casa-revit), releído en cuanto termina su turno. Solo lectura por Orca",
        "gridPos": {"h": 8, "w": w, "x": x, "y": y},
        "targets": [dict(target(Q["agentes_estado"], "", "A", instant=True), format="table"),
                    dict(target(Q["agentes_ahora"], "", "B", instant=True), format="table"),
                    dict(target(Q["agentes_hace"], "", "C", instant=True), format="table")],
        "transformations": [
            {"id": "joinByField", "options": {"byField": "chat", "mode": "outer"}},
            {"id": "filterFieldsByName", "options": {"include": {"pattern": "^(chat|casa|estado|Value #B|Value #C)$"}}},
            {"id": "organize", "options": {
                "indexByName": {"chat": 0, "casa": 1, "Value #B": 2, "estado": 3, "Value #C": 4},
                "renameByName": {"chat": "Chat", "casa": "Casa", "Value #B": "Ahora", "estado": "Último resultado",
                                 "Value #C": "Hace"}}},
            {"id": "sortBy", "options": {"sort": [{"field": "Chat"}]}}],
        "options": {"showHeader": True, "cellHeight": "sm"},
        "fieldConfig": {"defaults": {"noValue": "—"}, "overrides": [
            columna("Ahora", ("mappings", texto_color({"1": ("Trabajando", "text"), "0": ("Esperando", "text"),
                                                       "2": ("Pregunta", AVISO)})),
                    ("custom.cellOptions", {"type": "color-text"}), ("custom.width", 110)),
            columna("Último resultado", ("mappings", texto_color({
                "completo": ("completo", BUENO), "necesita-decisión": ("necesita decisión", AVISO),
                "bloqueado": ("bloqueado", CRITICO), "falló": ("falló", CRITICO), "sin bloque": ("sin bloque", "text")})),
                    ("custom.cellOptions", {"type": "color-text"}), ("custom.width", 160)),
            columna("Hace", ("unit", "s"), ("decimals", 0), ("custom.width", 90)),
            columna("Casa", ("custom.width", 90))]},
    }


def tabla_bitacoras(x, y, w):
    return {
        "type": "table", "id": nid(), "title": "Bitácoras por casa", "datasource": DS,
        "description": "casas/<clave>/BITACORA.md en el repo de modelado. Hace: tiempo desde su último commit. "
                       "Revisa GitHub cada 20 s y relee en cuanto hay un commit nuevo",
        "gridPos": {"h": 7, "w": w, "x": x, "y": y},
        "targets": [dict(target(Q["bitacora_hace"], "", "A", instant=True), format="table"),
                    dict(target(Q["bitacora_falla"], "", "B", instant=True), format="table")],
        "transformations": [
            {"id": "joinByField", "options": {"byField": "casa", "mode": "outer"}},
            {"id": "filterFieldsByName", "options": {"include": {"pattern": "^(casa|Value #A|Value #B)$"}}},
            {"id": "organize", "options": {
                "indexByName": {"casa": 0, "Value #A": 1, "Value #B": 2},
                "renameByName": {"casa": "Casa", "Value #A": "Actualizada hace", "Value #B": "Último registro"}}},
            {"id": "sortBy", "options": {"sort": [{"field": "Actualizada hace"}]}}],
        "options": {"showHeader": True, "cellHeight": "sm"},
        "fieldConfig": {"defaults": {"noValue": "—"}, "overrides": [
            columna("Actualizada hace", ("unit", "s"), ("decimals", 0), ("custom.width", 150)),
            columna("Último registro", ("mappings", texto_color({"0": ("sin falla", "text"), "1": ("falló", CRITICO)})),
                    ("custom.cellOptions", {"type": "color-text"}))]},
    }


def tabla_casas(x, y, w):
    return {
        "type": "table", "id": nid(), "title": "Casas del método nuevo", "datasource": DS,
        "description": "Inicio: fecha de creación del .rvt de la casa, anotada en privado/casas.json de la Mac. "
                       "Días desde el inicio: días de calendario. Días trabajados: días con commits en "
                       "scripts/<casa> del repo de modelado, más los días anotados a mano que git no tiene. "
                       "Si la diferencia entre los dos crece, la casa está parada. Se recalcula cada 5 min",
        "gridPos": {"h": 7, "w": w, "x": x, "y": y},
        "targets": [dict(target(Q["casas_inicio"], "", "A", instant=True), format="table"),
                    dict(target(Q["casas_desde"], "", "B", instant=True), format="table"),
                    dict(target(Q["casas_dias"], "", "C", instant=True), format="table")],
        "transformations": [
            {"id": "joinByField", "options": {"byField": "nombre", "mode": "outer"}},
            {"id": "filterFieldsByName", "options": {"include": {"pattern": "^(nombre|Value #A|Value #B|Value #C)$"}}},
            {"id": "organize", "options": {
                "indexByName": {"nombre": 0, "Value #A": 1, "Value #B": 2, "Value #C": 3},
                "renameByName": {"nombre": "Casa", "Value #A": "Inicio", "Value #B": "Días desde el inicio",
                                 "Value #C": "Días trabajados"}}},
            {"id": "sortBy", "options": {"sort": [{"field": "Inicio"}]}}],
        "options": {"showHeader": True, "cellHeight": "sm"},
        "fieldConfig": {"defaults": {"noValue": "—", "decimals": 0}, "overrides": [
            columna("Inicio", ("unit", "time:DD/MM/YYYY"))]},
    }


def por_maquina(titulo, expr, x, y, w, descripcion=""):
    """Un número por máquina, en orden fijo: Estación Revit, Estación 3ds Max, Mac."""
    objetivos = [target(f'({expr}) and on (estacion) label_replace(vector(1), "estacion", "{m}", "", "")',
                        "Mac" if m == "Mac coordinadora" else "{{estacion}}", ref=chr(65 + i), instant=True)
                 for i, m in enumerate(ORDEN_MAQUINAS)]   # "Mac" corto: cabe a 900 px
    return {
        "type": "stat", "id": nid(), "title": titulo, "description": descripcion, "datasource": DS,
        "gridPos": {"h": 4, "w": w, "x": x, "y": y},
        "targets": objetivos,
        "options": {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
                    "colorMode": "none", "graphMode": "none", "justifyMode": "center",
                    "textMode": "value_and_name", "orientation": "vertical", "wideLayout": True,
                    "text": {"titleSize": 13, "valueSize": 26}},
        "fieldConfig": {"defaults": {"unit": "suffix: M", "decimals": 1, "color": {"mode": "fixed", "fixedColor": "text"},
                                     "noValue": "—"},
                        "overrides": []},
    }


def total(titulo, expr, x, y, w=5, descripcion=""):
    """Suma de las tres máquinas: la cuenta compartida."""
    return {
        "type": "stat", "id": nid(), "title": titulo, "description": descripcion, "datasource": DS,
        "gridPos": {"h": 4, "w": w, "x": x, "y": y},
        "targets": [target(f"sum({expr})", "Total", instant=True)],
        "options": {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
                    "colorMode": "none", "graphMode": "none", "justifyMode": "center", "textMode": "value",
                    "orientation": "vertical", "text": {"valueSize": 40}},
        "fieldConfig": {"defaults": {"unit": "suffix: M", "decimals": 1, "color": {"mode": "fixed", "fixedColor": "text"},
                                     "noValue": "—"},
                        "overrides": []},
    }


def por_modelo(titulo, expr, x, y, w, descripcion=""):
    """Barras horizontales: una por máquina, apiladas por familia de modelo."""
    return {
        "type": "barchart", "id": nid(), "title": titulo, "description": descripcion, "datasource": DS,
        "gridPos": {"h": 7, "w": w, "x": x, "y": y},
        "targets": [dict(target(expr, "", instant=True), format="table")],
        "transformations": [
            {"id": "groupingToMatrix", "options": {"columnField": "modelo", "rowField": "estacion",
                                                    "valueField": "Value", "emptyValue": "zero"}},
            {"id": "organize", "options": {"renameByName": {"estacion\\modelo": "estacion"},
                                           "indexByName": {"estacion\\modelo": 0,
                                                           **{m: i + 1 for i, m in enumerate(COLOR_MODELO)}}}},
            {"id": "sortBy", "options": {"sort": [{"field": "estacion"}]}}],
        "options": {"xField": "estacion", "orientation": "horizontal", "stacking": "normal",
                    "barWidth": 0.7, "groupWidth": 0.7, "barRadius": 0.1, "showValue": "never",
                    "xTickLabelRotation": 0, "xTickLabelSpacing": 0,
                    "legend": {"displayMode": "list", "placement": "bottom", "showLegend": True},
                    "tooltip": {"mode": "multi", "sort": "desc"}},
        "fieldConfig": {"defaults": {"unit": "suffix: M", "decimals": 1, "color": {"mode": "palette-classic-by-name"},
                                     "custom": {"lineWidth": 0, "fillOpacity": 85, "axisSoftMin": 0,
                                                "gradientMode": "none"}},
                        "overrides": colores(COLOR_MODELO) + [
                            {"matcher": {"id": "byName", "options": "estacion"},
                             "properties": [{"id": "mappings", "value": []}]}]},
    }


def barras(titulo, expr, campo, x, y, w, h=9, apilar=False, descripcion=""):
    """Barras por día, semana o mes; un color por máquina."""
    return {
        "type": "barchart", "id": nid(), "title": titulo, "description": descripcion, "datasource": DS,
        "gridPos": {"h": h, "w": w, "x": x, "y": y},
        "targets": [dict(target(expr, "", instant=True), format="table")],
        "transformations": [
            {"id": "groupingToMatrix", "options": {"columnField": "estacion", "rowField": campo,
                                                    "valueField": "Value", "emptyValue": "zero"}},
            {"id": "organize", "options": {"renameByName": {f"{campo}\\estacion": campo},
                                           "indexByName": {f"{campo}\\estacion": 0,
                                                           **{m: i + 1 for i, m in enumerate(ORDEN_MAQUINAS)}}}},
            {"id": "sortBy", "options": {"sort": [{"field": campo}]}}],
        "options": {"xField": campo, "orientation": "vertical", "stacking": "normal" if apilar else "none",
                    "barWidth": 0.8, "groupWidth": 0.75, "barRadius": 0.1, "showValue": "never",
                    "xTickLabelRotation": 0 if campo == "mes" else -45, "xTickLabelSpacing": 0,
                    "legend": {"displayMode": "list", "placement": "bottom", "showLegend": True},
                    "tooltip": {"mode": "multi", "sort": "desc"}},
        "fieldConfig": {"defaults": {"unit": "suffix: M", "decimals": 1, "color": {"mode": "palette-classic-by-name"},
                                     "custom": {"lineWidth": 0, "fillOpacity": 85, "axisSoftMin": 0,
                                                "gradientMode": "none"}},
                        "overrides": colores(COLOR_MAQUINA)},
    }


def construir():
    panels = []
    y = 0
    panels.append(fila("01 · EN VIVO · Estado actual de cada estación", y)); y += 1
    panels += [
        stat("Conexión", Q["conexion"], 0, y, 6,
             mapeos=[{"type": "value", "options": {"1": {"text": "En línea", "color": BUENO},
                                                   "0": {"text": "Sin datos", "color": CRITICO}}}],
             umbral=umbrales((BUENO, 1)), descripcion="Prometheus lee el medidor de la estación",
             tam_valor=18),
        stat("Procesador", Q["cpu"], 6, y, 6, unidad="percentunit", decimales=0,
             umbral=umbrales((AVISO, 0.75), (CRITICO, 0.9))),
        stat("RAM usada", Q["ram_pct"], 12, y, 6, unidad="percentunit", decimales=0,
             umbral=umbrales((AVISO, 0.75), (CRITICO, 0.9))),
        stat("Revit abiertos", Q["revit_abiertos"], 18, y, 6, decimales=0,
             descripcion="Cada casa debe ir en su propio Revit"),
    ]
    y += 4
    panels += [
        stat("Bakes", Q["bakes"], 0, y, 8, decimales=0,
             descripcion="Procesos 3dsmaxbatch activos"),
        stat("Temp. procesador", Q["cpu_temp"], 8, y, 8, unidad="celsius", decimales=0,
             umbral=umbrales((AVISO, 80), (CRITICO, 90)),
             descripcion="Sensor Tctl/Tdie del Ryzen, leído por OhmGraphite. Aviso a 80 °C, crítico a 90 °C"),
        stat("Temp. NVIDIA", Q["gpu_temp"], 16, y, 8, unidad="celsius", decimales=0,
             umbral=umbrales((AVISO, 75), (CRITICO, 85)),
             descripcion="Tarjeta de video NVIDIA. Aviso a 75 °C, crítico a 85 °C"),
    ]
    y += 4

    panels.append(fila("02 · TENDENCIA · Procesador y memoria en el tiempo", y)); y += 1
    panels += [
        serie("Procesador", [target(Q["cpu"], "{{estacion}}")], 0, y, 12, unidad="percentunit", max_=1,
              sobreescribir=colores(COLOR_ESTACION)),
        serie("RAM usada", [target(Q["ram_usada"], "{{estacion}}")], 12, y, 12, unidad="bytes",
              sobreescribir=colores(COLOR_ESTACION),
              descripcion="La RAM instalada de cada estación está en 11 · FICHA TÉCNICA"),
    ]
    y += 9

    panels.append(fila("03 · POR PROGRAMA · $estacion", y, repetir="estacion")); y += 1
    # Solo se miden Revit, 3dsmax, 3dsmaxbatch, claude y rvt-mcp: sin ellos abiertos, no hay datos
    panels += [
        serie("RAM", [target(Q["prog_ram"], "{{process}}")], 0, y, 8, unidad="bytes",
              apilar=True, sobreescribir=colores(COLOR_PROGRAMA), h=10, sin_datos=SIN_PROGRAMAS),
        serie("Procesador", [target(Q["prog_cpu"], "{{process}}")], 8, y, 8,
              unidad="percentunit", sobreescribir=colores(COLOR_PROGRAMA), h=10, sin_datos=SIN_PROGRAMAS,
              descripcion="Porcentaje de toda la máquina"),
        serie("Memoria de video", [target(Q["prog_vram"], "{{process}}")], 16, y, 8,
              unidad="bytes", apilar=True, sobreescribir=colores(COLOR_PROGRAMA), h=10, sin_datos=SIN_PROGRAMAS,
              descripcion="Solo la tarjeta NVIDIA. Sin datos si ningún programa usa la NVIDIA"),
    ]
    y += 10

    panels.append(fila("04 · REVIT POR INSTANCIA · Una línea por casa abierta", y)); y += 1
    panels += [
        serie("RAM de cada Revit", [target(Q["revit_ram"], "Revit pid {{process_id}}")], 0, y, 12,
              unidad="bytes", descripcion="Una línea por Revit abierto. Cada casa va en su propio Revit",
              sin_datos="Ningún Revit abierto"),
        serie("Procesador de cada Revit", [target(Q["revit_cpu"], "Revit pid {{process_id}}")], 12, y, 12,
              unidad="percentunit", descripcion="Porcentaje de toda la máquina",
              sin_datos="Ningún Revit abierto"),
    ]
    y += 9

    panels.append(fila("05 · TEMPERATURA · Procesador y tarjeta de video", y)); y += 1
    panels += [
        serie("Procesador", [target(Q["cpu_temp"], "{{estacion}}")], 0, y, 12, unidad="celsius",
              sobreescribir=colores(COLOR_ESTACION), umbral=umbrales((AVISO, 80), (CRITICO, 90)),
              descripcion="Sensor Tctl/Tdie del Ryzen. Aviso a 80 °C, crítico a 90 °C", tope=95),
        serie("Tarjeta NVIDIA", [target(Q["gpu_temp"], "{{estacion}}")], 12, y, 12, unidad="celsius",
              sobreescribir=colores(COLOR_ESTACION), umbral=umbrales((AVISO, 75), (CRITICO, 85)),
              descripcion="Aviso a 75 °C, crítico a 85 °C", tope=95),
    ]
    y += 9

    panels.append(fila("06 · TARJETA DE VIDEO · Uso y memoria de la NVIDIA", y)); y += 1
    panels += [
        serie("Uso", [target(Q["gpu_uso"], "{{estacion}}")], 0, y, 12, unidad="percentunit", max_=1,
              sobreescribir=colores(COLOR_ESTACION)),
        serie("Memoria de video usada", [target(Q["gpu_vram"], "{{estacion}}")], 12, y, 12, unidad="bytes",
              sobreescribir=colores(COLOR_ESTACION)),
    ]
    y += 9

    panels.append(fila("07 · DISCO Y RED · Espacio libre y tráfico", y)); y += 1
    disco = {
        "type": "bargauge", "id": nid(), "title": "Espacio libre por disco", "datasource": DS,
        "gridPos": {"h": 10, "w": 12, "x": 0, "y": y},
        "targets": [target(Q["disco"], "{{estacion}} · {{volume}}", instant=True)],
        "options": {"orientation": "horizontal", "displayMode": "basic", "showUnfilled": True,
                    "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False}},
        "fieldConfig": {"defaults": {"unit": "percentunit", "min": 0, "max": 1, "decimals": 0,
                                     "color": {"mode": "thresholds"},
                                     "thresholds": {"mode": "absolute", "steps": [
                                         {"color": CRITICO, "value": None}, {"color": AVISO, "value": 0.1},
                                         {"color": BUENO, "value": 0.2}]}},
                        "overrides": []},
    }
    panels += [
        disco,
        serie("Red", [target(Q["red_rx"], "{{estacion}} · recibido", "A"),
                      target(Q["red_tx"], "{{estacion}} · enviado", "B")], 12, y, 12, unidad="Bps", h=10,
              sobreescribir=red_colores()),
    ]
    y += 10

    panels.append(fila("08 · AGENTES · Estación Revit · Chats y bitácoras por casa", y)); y += 1
    panels += [
        indicador("Chats", Q["agentes"], 0, y, 4, descripcion="Chats de agente abiertos en la estación"),
        indicador("Trabajando", Q["agentes_trabajando"], 4, y, 5, descripcion="Chats que están trabajando ahora"),
        indicador("Esperan", Q["agentes_esperan"], 9, y, 5, umbral=umbrales((AVISO, 1)),
                  descripcion="Esperan al arquitecto: chats con una pregunta en pantalla, o quietos y con un último "
                              "resultado que dice bloqueado o necesita decisión"),
        indicador("Fallaron", Q["agentes_fallas"], 14, y, 5, umbral=umbrales((CRITICO, 1)),
                  descripcion="Chats cuyo último resultado dice falló"),
        indicador("Lectura", Q["eventos_ok"], 19, y, 5, umbral=umbrales((BUENO, 1)),
                  mapeos=[{"type": "value", "options": {"1": {"text": "Al día", "color": BUENO},
                                                        "0": {"text": "Falló", "color": CRITICO}}}],
                  descripcion="El exportador de la Mac leyó Orca en los últimos 30 s y GitHub en su última vuelta"),
    ]
    y += 4
    panels.append(tabla_chats(0, y, 24)); y += 8
    panels.append(tabla_bitacoras(0, y, 24)); y += 7

    panels.append(fila("09 · CASAS · Estación Revit · Inicio y días de trabajo", y)); y += 1
    panels.append(tabla_casas(0, y, 24)); y += 7

    panels.append(fila("10 · TOKENS · Consumo de Claude Code por máquina", y)); y += 1
    nota = ("En millones (M). Tokens nuevos: entrada + salida + escritura de caché, de todos los chats de la máquina, subagentes "
            "incluidos. No incluye la caché releída, que es mucho volumen y cuesta una décima parte")
    siete = (". Ventana móvil: hoy y los 6 días anteriores. Es la medida más cercana al límite semanal de la "
             "cuenta compartida, que no necesariamente empieza el lunes. Los tokens no dan el % del límite: "
             "el modelo y la caché también pesan")
    panels += [
        total("7 días", Q["tokens_7d"], 0, y, descripcion="Las tres máquinas juntas. " + nota + siete),
        por_maquina("7 días · máquinas", Q["tokens_7d"], 5, y, 7, descripcion=nota + siete),
        total("Hoy", Q["tokens_hoy"], 12, y, descripcion="Las tres máquinas juntas. " + nota),
        por_maquina("Hoy · máquinas", Q["tokens_hoy"], 17, y, 7, descripcion=nota),
    ]
    y += 4
    panels += [
        total("Semana", Q["tokens_esta_semana"], 0, y,
              descripcion="Las tres máquinas juntas, desde el lunes. " + nota),
        por_maquina("Semana · máquinas", Q["tokens_esta_semana"], 5, y, 7, descripcion=nota + ". La semana empieza el lunes"),
        total("Mes", Q["tokens_este_mes"], 12, y, descripcion="Las tres máquinas juntas. " + nota),
        por_maquina("Mes · máquinas", Q["tokens_este_mes"], 17, y, 7, descripcion=nota),
    ]
    y += 4
    panels.append(barras("Tokens nuevos por día · últimos 35 días", Q["tokens_dia"], "dia", 0, y, 24, apilar=True,
                         descripcion=nota + ". Barras apiladas: la altura total es lo de las tres máquinas juntas"))
    y += 9
    panels += [
        barras("Por semana · últimas 10", Q["tokens_semana"], "semana", 0, y, 12,
               descripcion=nota + ". Cada semana lleva la fecha de su lunes"),
        barras("Por mes", Q["tokens_mes"], "mes", 12, y, 12,
               descripcion=nota + ". Claude Code borra sus registros a los 30 días; los totales por día se guardan "
                                  "aparte en cada máquina y no se pierden"),
    ]
    y += 9
    modelos = (". Por familia de modelo: Opus gasta más límite por token que Fable, Sonnet o Haiku, así que "
               "la mezcla importa tanto como el total")
    panels += [
        por_modelo("Por modelo · últimos 7 días", Q["tokens_modelo_7d"], 0, y, 12, descripcion=nota + modelos),
        por_modelo("Por modelo · este mes", Q["tokens_modelo_mes"], 12, y, 12, descripcion=nota + modelos),
    ]
    y += 7

    panels.append(fila("11 · FICHA TÉCNICA · Hardware de cada estación", y)); y += 1
    panels += [
        stat("RAM instalada", Q["ram_total"], 0, y, 8, h=7, unidad="bytes", decimales=0,
             descripcion="En vivo, la que reporta Windows. 64 GB se ven como unos 61 GiB"),
        modulos(8, y, 16),
    ]
    y += 7
    panels += [ficha("Estación Revit", 0, y), ficha("Estación 3ds Max", 12, y)]
    y += 14

    return {
        "uid": "uondr-estaciones",
        "title": "UONDR · Estaciones",
        "description": "Recursos de las estaciones Revit y 3ds Max. Generado por generar_tablero.py",
        "tags": ["uondr", "estaciones"],
        "timezone": "browser",
        "refresh": "5s",
        "time": {"from": "now-6h", "to": "now"},
        "schemaVersion": 41,
        "version": 1,
        "editable": True,
        "graphTooltip": 1,
        "templating": {"list": [{
            "type": "query", "name": "estacion", "label": "Estación", "datasource": DS,
            "query": {"query": 'label_values(up{job="estaciones"}, estacion)', "refId": "estaciones"},
            "definition": 'label_values(up{job="estaciones"}, estacion)',
            "refresh": 1, "multi": True, "includeAll": True, "regex": "/^Estación .*/", "allValue": "Estación .*",
            "current": {"selected": True, "text": ["All"], "value": ["$__all"]},
            "sort": 1,
        }]},
        "panels": panels,
        "annotations": {"list": [{"builtIn": 1, "datasource": {"type": "grafana", "uid": "-- Grafana --"},
                                  "enable": True, "hide": True, "iconColor": "rgba(0, 211, 255, 1)",
                                  "name": "Annotations & Alerts", "type": "dashboard"}]},
    }


def leer_nombres():
    """Nombres a mostrar, tomados de observabilidad/mac/.env. Vacío si no están."""
    env = Path(__file__).resolve().parent.parent / ".env"
    claves = {"OBS_NOMBRE_REVIT": "Estación Revit", "OBS_NOMBRE_MAX": "Estación 3ds Max"}
    nombres = {}
    if env.exists():
        for linea in env.read_text(encoding="utf-8").splitlines():
            k, _, v = linea.partition("=")
            v = v.split("#")[0].strip().strip('"').strip("'")
            if k.strip() in claves and v:
                nombres[claves[k.strip()]] = v
    return nombres


def con_nombres(tablero, nombres):
    """Cambia solo lo que se ve: leyendas, colores, tabla, títulos y el selector."""
    if not nombres:
        return tablero
    renombrar = [{"id": "renameByRegex", "options": {"regex": f"^{rol}(.*)$", "renamePattern": f"{nombre}$1"}}
                 for rol, nombre in nombres.items()]

    def mostrar(texto):
        for rol, nombre in nombres.items():
            texto = texto.replace(rol, nombre)
        return texto

    for p in tablero["panels"]:
        if p["type"] in ("timeseries", "stat", "bargauge", "barchart"):
            p["transformations"] = p.get("transformations", []) + renombrar
        if p["type"] in ("text", "row"):
            p["title"] = mostrar(p["title"])
        fc = p.get("fieldConfig", {})
        for o in fc.get("overrides", []):
            if o["matcher"]["id"] == "byName":
                o["matcher"]["options"] = mostrar(o["matcher"]["options"])
        if p["type"] == "barchart" and p["options"].get("xField") == "estacion":
            for o in fc["overrides"]:
                if o["matcher"]["options"] == "estacion":
                    o["properties"] = [{"id": "mappings", "value": [{"type": "value", "options": {
                        rol: {"text": nombre} for rol, nombre in nombres.items()}}]}]
        if p["type"] == "table":
            fc["overrides"].append({"matcher": {"id": "byName", "options": "Estación"}, "properties": [
                {"id": "mappings", "value": [{"type": "value", "options": {
                    rol: {"text": nombre} for rol, nombre in nombres.items()}}]}]})
    var = tablero["templating"]["list"][0]
    opciones = ", ".join(f"{nombres.get(r, r)} : {r}" for r in sorted(COLOR_ESTACION))
    var.update({"type": "custom", "query": opciones, "regex": ""})
    for k in ("datasource", "definition", "refresh", "sort"):
        var.pop(k, None)
    return tablero


def probar():
    errores = 0
    for nombre, expr in Q.items():
        e = (expr.replace('=~"$estacion"', '=~".*"').replace("$__rate_interval", "2m"))
        url = "http://127.0.0.1:9090/api/v1/query?" + urllib.parse.urlencode({"query": e})
        try:
            d = json.load(urllib.request.urlopen(url, timeout=10))
            res = d["data"]["result"]
            muestra = "; ".join(
                f'{r["metric"].get("estacion", r["metric"].get("process", r["metric"].get("process_id", "")))}'
                f'{" " + r["metric"].get("volume", "") if "volume" in r["metric"] else ""}'
                f'={float(r["value"][1]):.3g}' for r in res[:6])
            print(f"OK   {nombre:15} {len(res):3} series  {muestra}")
            if not res:
                errores += 1
        except Exception as ex:  # noqa: BLE001
            errores += 1
            print(f"FALLA {nombre:15} {ex}")
    return errores


if __name__ == "__main__":
    salida = Path(__file__).parent / "dashboards" / "uondr.json"
    salida.write_text(json.dumps(construir(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"escrito {salida}")
    if "--instalar" in sys.argv:
        i = sys.argv.index("--instalar")
        carpeta = sys.argv[i + 1] if len(sys.argv) > i + 1 and not sys.argv[i + 1].startswith("--") \
            else "/opt/homebrew/etc/grafana/dashboards"
        destino = Path(carpeta) / "uondr.json"
        nombres = leer_nombres()
        destino.write_text(json.dumps(con_nombres(construir(), nombres), ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8")
        print(f"instalado {destino} · {len(nombres)} nombres del .env")
    if "--probar" in sys.argv:
        sys.exit(1 if probar() else 0)
