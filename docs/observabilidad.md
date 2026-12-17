# 📈 Observabilidad

Historial de procesador, RAM, disco, red, tarjeta de video y consumo **por programa** de cada estación, para medir pruebas, decidir compras y entender qué pasó cuando algo falla.

## Componentes

```mermaid
flowchart LR
    subgraph REVIT["🏗️ Estación Revit"]
        WE1["windows_exporter :9182<br/>CPU · RAM · disco · red · GPU<br/>Revit · claude · rvt-mcp"]
    end
    subgraph MAX["🎨 Estación 3ds Max"]
        WE2["windows_exporter :9182<br/>CPU · RAM · disco · red · GPU<br/>3dsmax · 3dsmaxbatch · claude"]
    end
    subgraph MAC["💻 Mac coordinadora"]
        PROM["📊 Prometheus :9090<br/>recoge cada 15 s<br/>guarda 90 días"]
        GRAF["📈 Grafana :3000<br/>tableros y alertas"]
        EV["📡 Exportador de eventos :9188<br/>chats por Orca · bitácoras por GitHub"]
    end
    PROM -- "Tailscale" --> WE1
    PROM -- "Tailscale" --> WE2
    PROM -- "cada 2 s" --> EV
    GRAF --> PROM
```

| Pieza | Dónde | Qué hace | Puerto |
|---|---|---|---|
| windows_exporter 0.32.1 | Cada estación, como servicio | Publica las métricas del sistema, de la tarjeta de video y de los programas elegidos | 9182 |
| Prometheus | Mac coordinadora | Pasa cada 15 s por las estaciones y cada 2 s por los eventos de agentes, y guarda 90 días | 9090, solo local |
| Grafana | Mac coordinadora | Tableros, alertas y marcas de eventos | 3000, solo local |
| Exportador de eventos | Mac coordinadora, servicio de launchd `com.uondr.eventos` | Lee los chats de agente por Orca y las bitácoras por GitHub, y publica su estado | 9188, solo local |

La Mac se duerme fuera del horario de trabajo. Como el equipo trabaja en el mismo horario, los huecos de noche no importan.

## Qué se mide por programa

Solo los procesos que importan, para no llenar el historial de datos inútiles:

`Revit`, `3dsmax`, `3dsmaxbatch`, `claude`, `rvt-mcp`

Para cada uno: uso de procesador, memoria, lectura y escritura de disco, y memoria de video.

## Instalación

### 1. Estaciones Windows

En PowerShell **como administrador**:

```powershell
.\observabilidad\windows\instalar-exporter.ps1
```

- Descarga el MSI oficial y verifica su SHA-256.
- Lo instala como servicio con los colectores necesarios y el filtro de procesos.
- Abre el puerto 9182 **solo para direcciones de Tailscale** (`100.64.0.0/10`).
- No requiere cerrar Revit ni 3ds Max.

### 2. Mac coordinadora

```bash
cd observabilidad/mac
cp .env.example .env      # escribir los nombres reales de las estaciones en Tailscale
./instalar.sh
```

- Instala Prometheus y Grafana con Homebrew como servicios.
- Genera la configuración de Prometheus a partir de `.env`, con 90 días de historial.
- Conecta Grafana con Prometheus.
- Prometheus y Grafana escuchan solo en la Mac (`127.0.0.1`).

Grafana queda en <http://127.0.0.1:3000>. El primer inicio pide cambiar la contraseña `admin`.

## Seguridad

- Nada se expone a internet. Las métricas viajan solo por Tailscale.
- El puerto 9182 de cada estación acepta solo direcciones de Tailscale.
- Los nombres reales de las máquinas viven en `observabilidad/mac/.env`, que no se publica.
- El tablero se puede ver desde otro equipo de la red de Tailscale con **Tailscale Serve** (2026-11-19). Nunca con Funnel, que lo publicaría en internet.

### Ver el tablero desde otro equipo

| Paso | Qué |
|---|---|
| Activar, en la Mac | `tailscale serve --bg --http=80 http://127.0.0.1:3000`. Grafana sigue escuchando solo en `127.0.0.1` |
| Abrir | `http://<nombre corto de la Mac en Tailscale>/d/uondr-estaciones` desde un equipo con Tailscale y la misma cuenta. El nombre real está en `privado/` |
| Apagar | `tailscale serve --http=80 off` |
| Por qué http | El túnel de Tailscale ya va cifrado. Los certificados HTTPS de Tailscale publicarían el nombre de la Mac en un registro público |
| Nombre corto | Chrome bloquea la dirección larga `*.ts.net` por http; el nombre corto sí abre |
| Quién lo ve | Las PCs de las estaciones también pueden abrirlo, porque la vista es anónima y de solo lectura. Desde el 10-dic el arquitecto de la estación Revit lo usa a propósito, con `?var-estacion=Estaci%C3%B3n%20Revit` al final de la liga para abrirlo filtrado a su estación. El filtro se puede quitar desde el selector, así que no es un candado. Que la otra estación también pueda abrirlo está aceptado: no se pone regla en Tailscale |
| Comprobado | 10-dic, desde la PC de la estación Revit: la salud de Grafana, la página del tablero y su API responden 200 sin contraseña |
| Requisito | La Mac prendida y despierta |

## Estado

| Pieza | Versión | Estado |
|---|---|---|
| Prometheus | 3.16.0 | ✅ En la Mac desde 2026-11-13 |
| Grafana | 13.3.1 | ✅ En la Mac desde 2026-11-13 |
| windows_exporter, estación Revit | 0.32.1 | ✅ |
| windows_exporter, estación 3ds Max | 0.32.1 | ✅ |
| OhmGraphite + PawnIO, estación 3ds Max | 0.38.0 + 2.2.0 | ✅ Temperatura del procesador |
| OhmGraphite + PawnIO, estación Revit | 0.38.0 + 2.2.0 | ✅ Temperatura del procesador |
| Exportador de eventos de agentes | — | ✅ En la Mac desde 2026-12-10, solo para la estación Revit |
| Tablero por Tailscale Serve | — | ✅ La estación Revit lo ve en solo lectura desde 2026-12-10 |

### Temperatura del procesador

Windows no expone la temperatura de los Ryzen. La lee **OhmGraphite**, un servicio basado en LibreHardwareMonitor que publica los sensores en el puerto 4445, con ayuda de **PawnIO**, un controlador firmado que reemplaza al antiguo WinRing0. Se instala con:

```powershell
.\observabilidad\windows\instalar-temperatura.ps1    # como administrador
```

El sensor del tablero es `Core (Tctl/Tdie)`. Prometheus lo recoge en el trabajo `sensores`.

### Vista sin contraseña, solo en la Mac

Con `OBS_VISTA_ANONIMA="si"` en `observabilidad/mac/.env`, Grafana permite ver los tableros en modo lectura sin iniciar sesión. Como Grafana escucha solo en `127.0.0.1`, esto aplica únicamente dentro de la Mac. Sirve para que el agente coordinador tome capturas del tablero. Para quitarlo: `OBS_VISTA_ANONIMA="no"` y volver a correr `instalar.sh`.

Cada estación reporta dos tarjetas de video: la integrada del procesador y la NVIDIA. Para el tablero se filtra la NVIDIA.

## Operación diaria en la Mac

| Qué | Comando |
|---|---|
| Ver si los servicios corren | `brew services list` |
| Reiniciar | `brew services restart prometheus` · `brew services restart grafana` |
| Estado de las estaciones | <http://127.0.0.1:9090/targets> |
| Tableros | <http://127.0.0.1:3000> |
| Configuración | `/opt/homebrew/etc/prometheus.yml` · `/opt/homebrew/etc/grafana/grafana.ini` |
| Historial | `/opt/homebrew/var/prometheus` |

## Operación en las estaciones

| Qué | Comando en PowerShell |
|---|---|
| Ver si el medidor corre | `Get-Service windows_exporter` |
| Reiniciarlo | `Restart-Service windows_exporter`, como administrador |
| Ver sus datos | <http://127.0.0.1:9182/metrics> |
| Desinstalar | Panel de control → Programas → windows_exporter |
| Ver la tarea de tokens | `Get-ScheduledTask "UONDR tokens"` |
| Quitar el conteo de tokens | `instalar-tokens.ps1 -Cuenta <cuenta> -Deshacer`, como administrador |

## Tablero UONDR · Estaciones

En Grafana: carpeta **UONDR** → **UONDR · Estaciones**, o directo en <http://127.0.0.1:3000/d/uondr-estaciones>.

| Sección | Qué muestra |
|---|---|
| 01 · EN VIVO | Conexión, procesador, RAM, Revit abiertos, bakes, temperatura del procesador y de la NVIDIA, por estación. Dos filas |
| 02 · TENDENCIA | Procesador y RAM de las dos estaciones en el tiempo |
| 03 · POR PROGRAMA | RAM, procesador y memoria de video de Revit, 3dsmax, 3dsmaxbatch, claude y rvt-mcp. Una fila por estación |
| 04 · REVIT POR INSTANCIA | RAM y procesador de cada Revit abierto, identificado por su `pid` |
| 05 · TEMPERATURA | Procesador y tarjeta NVIDIA, con líneas punteadas de aviso y crítico |
| 06 · TARJETA DE VIDEO | Uso y memoria de la NVIDIA |
| 07 · DISCO Y RED | Espacio libre por disco y tráfico de red |
| 08 · AGENTES | Chats de agente de la estación Revit, casi en vivo: cuántos hay, cuántos trabajan, cuántos esperan al arquitecto (quietos con bloqueado o necesita decisión, o con una pregunta) o fallaron, si alguno tiene una pregunta en pantalla, el último resultado de cada uno y la bitácora de cada casa |
| 09 · CASAS | Casas del método nuevo de la estación Revit: inicio, días desde el inicio y días trabajados. Ver "Casas del método nuevo" |
| 10 · TOKENS | Consumo de Claude Code de la Mac y de cada estación: hoy, esta semana y este mes, y barras por día, semana y mes. Ver "Consumo de tokens" |
| 11 · FICHA TÉCNICA | Hardware de cada estación |

Los títulos de sección van numerados y en mayúsculas, sin emojis. Las áreas apiladas se dibujan sin línea para que cada color corresponda a su programa.

Pensado para leerse en pantalla dividida: los indicadores de EN VIVO van en dos filas con textos de tamaño fijo, las estaciones salen siempre en el mismo orden (3ds Max, Revit) y las leyendas van abajo para que no se corten los nombres. Revisado con capturas a 900 y 1200 px de ancho.

Colores: azul para la estación Revit y para Revit, naranja para la estación 3ds Max y para 3dsmax. Verde, amarillo y rojo solo marcan umbrales: procesador y RAM al 75 % y 90 %, temperatura de la tarjeta a 75 °C y 85 °C, temperatura del procesador a 80 °C y 90 °C, disco con menos de 20 % y 10 % libre.

El tablero es código: se genera con `observabilidad/mac/grafana/generar_tablero.py`. Para cambiarlo se edita ese archivo y se corre:

```bash
python3 observabilidad/mac/grafana/generar_tablero.py --probar --instalar   # prueba cada consulta e instala en Grafana
```

Grafana lo recarga solo en 30 segundos. Los cambios hechos a mano en Grafana se pierden al regenerarlo.

## Alertas y avisos por Discord

Las notificaciones llegan a un canal de Discord por medio de un **webhook**: un enlace que solo puede publicar en ese canal. No hay bot ni permisos sobre el servidor.

| Quién avisa | Cómo | Qué manda |
|---|---|---|
| Grafana | Punto de contacto `discord-uondr` | Las 5 alertas de las estaciones y las 4 de los agentes |
| Agente coordinador | Herramienta `avisar` del MCP `uondr-discord` | Avances terminados, fallas y decisiones pendientes |

### Alertas de Grafana

| Alerta | Condición | Severidad |
|---|---|---|
| Estación desconectada | Prometheus no lee la estación durante 5 min | crítico |
| RAM arriba de 90 % | Durante 10 min | aviso |
| Procesador arriba de 90 °C | Durante 2 min | crítico |
| Tarjeta NVIDIA arriba de 85 °C | Durante 2 min | crítico |
| Disco del sistema con menos de 10 % libre | Disco C:, durante 15 min | aviso |

Alertas de los agentes de la estación Revit (nivel 3 de los eventos de agentes, grupo `agentes`, se evalúan cada 30 s):

| Alerta | Condición | Severidad |
|---|---|---|
| Chat esperando al arquitecto | El último resultado dice `bloqueado` o `necesita-decisión` y el chat lleva 20 min sin trabajar | aviso |
| Chat con una pregunta en pantalla | Una pregunta o un permiso sin contestar durante 10 min | aviso |
| Agente reportó una falla | El último resultado o la fila más reciente de la bitácora de la casa dice `falló`. Avisa enseguida | crítico |
| La Mac no puede leer los chats de agente | La estación responde, pero Orca o GitHub no, durante 10 min. Si la estación está apagada, avisa solo "Estación desconectada" | aviso |


- Los avisos llegan de lunes a viernes de 9:00 a 18:00 y el sábado de 9:00 a 13:00. Fuera de ese horario y en domingo se silencian.
- Se agrupan por alerta y estación, y una alerta activa se repite cada 4 horas.
- Las alertas salen de la Mac: si está dormida, no se evalúan.
- Para probar el envío: Grafana → Alerting → Contact points → `discord-uondr` → Test. La prueba no respeta el silencio.

### MCP de avisos

`observabilidad/mac/discord/avisos_mcp.py` es un servidor MCP propio, en Python estándar y sin dependencias, con una sola herramienta:

| Herramienta | Parámetros |
|---|---|
| `avisar` | `texto` (obligatorio), `titulo`, `nivel`: `info`, `ok`, `aviso` o `critico`, que define el color |

`avisos-mcp.sh` lo arranca y le pasa solo la URL del webhook desde `.env`. Se registró en Claude Code con:

```bash
claude mcp add -s user uondr-discord -- /bin/sh "<repo>/observabilidad/mac/discord/avisos-mcp.sh"
claude mcp list     # debe decir uondr-discord ✔ Connected
```

Las sesiones de Claude abiertas antes de registrarlo lo ven al reiniciarse.

### Configuración

En `observabilidad/mac/.env`:

```bash
OBS_DISCORD_WEBHOOK="URL del webhook"   # Discord: Editar canal → Integraciones → Webhooks → Copiar URL
OBS_HORA_INICIO="09:00"
OBS_HORA_FIN="18:00"
OBS_HORA_FIN_SABADO="13:00"
```

| Día | Avisos a Discord |
|---|---|
| Lunes a viernes | 9:00 a 18:00 |
| Sábado | 9:00 a 13:00 |
| Domingo | Silencio |

Prometheus guarda datos todo el tiempo que la Mac y la estación estén encendidas. El horario solo silencia los avisos, no la recolección.

Después de cambiar `.env` se vuelve a correr `observabilidad/mac/instalar.sh`. La URL funciona como contraseña: no se publica ni se copia al chat. Si se filtra, se borra el webhook en Discord y se crea otro. Las reglas están en `observabilidad/mac/grafana/provisioning/alerting/reglas.yml`.

## Nombres de las estaciones

El repo es público y usa roles. En la Mac, el tablero y los avisos de Discord muestran el nombre que el coordinador reconoce más rápido, tomado de `observabilidad/mac/.env`:

```bash
OBS_NOMBRE_REVIT="..."
OBS_NOMBRE_MAX="..."
```

| Dónde | Qué se ve |
|---|---|
| `dashboards/uondr.json` en el repo | Roles |
| Tablero instalado (`generar_tablero.py --instalar`) | Nombres del `.env`: leyendas, colores, tabla, fichas y selector |
| Avisos de Discord (`instalar.sh`) | Nombres del `.env` en el texto de cada alerta |
| Etiqueta `estacion` en Prometheus | Roles, sin cambios: el historial no se parte |

## Ficha técnica

La sección **11 · FICHA TÉCNICA**, al final del tablero, muestra el hardware de cada estación. Se obtiene con `observabilidad/windows/ficha-tecnica.ps1`, que solo lee, y se escribe en `FICHA` dentro de `generar_tablero.py`. Hay que actualizarla cuando cambie el hardware.

Arriba de la ficha hay dos paneles en vivo que se actualizan solos cuando se mueve la RAM: **RAM instalada**, que reporta Windows, y **Módulos de RAM**, que lee OhmGraphite de cada módulo. Si no coinciden con la ficha, toca volver a correr el script.

## Eventos de agentes

Qué hace cada agente de la estación Revit, además del procesador y la memoria. Es solo lectura y la estación no manda nada a la Mac: la Mac pasa a leer.

| Nivel | Qué | Estado |
|---|---|---|
| 1 · Bitácora y bloque RESULTADO | Con la skill `casa-revit` del repo de modelado, cada agente lleva `casas/<clave>/BITACORA.md`, la sube a GitHub y cierra cada bloque de trabajo con un bloque `RESULTADO` de seis líneas: casa y hora, estado, hecho, verificado, sin verificar y siguiente | ✅ 10-dic: skill instalada en el repo de modelado con el visto bueno del arquitecto, y lector en la Mac |
| 2 · Estado por casa en Grafana | Exportador en la Mac (`observabilidad/mac/eventos/exportador.py`), casi en vivo: cada 2 s lee el estado de todos los chats por Orca y revisa GitHub cada 20 s. Prometheus lo recoge cada 2 s y el tablero se refresca cada 5 s, en 09 · AGENTES | ✅ 10-dic. Se hizo desde la Mac, sin tocar la estación ni pedir permiso de administrador. Ve si cada chat trabaja, espera o tiene una pregunta en pantalla |
| 3 · Alertas a Discord | Chat esperando al arquitecto 20 min, pregunta sin contestar 10 min, falla del agente y lectura caída 10 min. Ver "Alertas de Grafana" | ✅ 10-dic |

Estados del bloque: `completo`, `bloqueado`, `necesita-decisión` y `falló`.

### Casas del método nuevo

Sección **09 · CASAS**. Un renglón por casa, sin tocar la estación. El exportador lo recalcula cada 5 min.

| Columna | De dónde sale |
|---|---|
| Inicio | Fecha de creación del `.rvt` de la casa, leída una vez en la estación sin abrirlo y anotada en `privado/casas.json` de la Mac. El primer commit de la casa no sirve: el agente guarda al terminar cada bloque, y el trabajo puede vivir antes en otra rama |
| Días desde el inicio | Días de calendario desde el día de inicio |
| Días trabajados | Días con commits en `scripts/<clave>` del repo de modelado desde el inicio, más los días anotados a mano en `privado/casas.json` que git no tiene |

Para agregar una casa se añade un renglón a `privado/casas.json`, con su clave, su nombre y su fecha de inicio. El exportador lo toma en su siguiente vuelta, sin reiniciar nada. Las fechas y los nombres de las casas no van al repo.

```bash
python3 observabilidad/mac/eventos/eventos.py          # tabla: último RESULTADO de cada chat y bitácora de cada casa
python3 observabilidad/mac/eventos/eventos.py --json   # lo mismo en JSON
curl -s http://127.0.0.1:9188/metrics                 # lo que recoge Prometheus
```

`instalar.sh` instala el exportador como servicio de launchd y agrega a Prometheus el trabajo `agentes`, solo si `.env` tiene `EVENTOS_ESTACION_REVIT` y `EVENTOS_REPO_REVIT`. Su registro está en `~/Library/Logs/uondr-eventos.log`. Las métricas llevan el título del chat y la clave de la casa. Se guardan solo en el Prometheus de la Mac, nunca en el repo.

El lector toma el entorno de Orca y el repo de `observabilidad/mac/.env` (`EVENTOS_ESTACION_REVIT` y `EVENTOS_REPO_REVIT`). Lee la terminal de cada agente con `orca terminal read` y las bitácoras con `gh api`.

### Casi en vivo

Un cambio en un chat llega al tablero en unos 3 a 8 s. Medido el 10-dic: de Orca a Prometheus tarda de 1 a 3 s, y el tablero se refresca cada 5 s, el mínimo de Grafana.

| Qué | Cada cuánto | Cómo |
|---|---|---|
| Estado de cada chat: trabaja, espera o pregunta | 2 s | Una sola llamada, `orca terminal list`, trae todos los chats con el final de su pantalla. `esc to interrupt` quiere decir que trabaja. Una lista de opciones o un permiso quiere decir que espera a una persona |
| Bloque RESULTADO | Al terminar cada turno | Lee la pantalla del chat en cuanto deja de trabajar. Mientras trabaja, la lee cada 20 s, y como respaldo cada 5 min |
| Bitácoras | 20 s | Revisa el último commit de `casas/` y relee solo si cambió |
| Prometheus | 2 s | Trabajo `agentes`. El exportador entrega lo que ya leyó, sin esperar |
| Tablero | 5 s | Refresco de todo el tablero |

- Orca entrega solo la pantalla visible del chat, unas 30 líneas, sin historial. Por eso el exportador lee el bloque al terminar cada turno, cuando todavía está en pantalla. Guarda el último bloque que vio en `~/Library/Application Support/uondr-eventos/bloques.json`, así no se pierde si sale de la pantalla o si el servicio se reinicia.
- El lector de la terminal, `eventos.py`, tiene el mismo límite: solo ve el bloque si sigue en pantalla.
- Consumo en la Mac: cerca del 15 % de un núcleo, menos del 2 % del total.
- La columna Hace no baja de 0. Algunos agentes escribían en el bloque una hora unos minutos adelantada. Desde el 10-dic, con el visto bueno del arquitecto, la skill pide tomar la hora del reloj de la PC.

## Consumo de tokens

Sección **10 · TOKENS**: cuántos tokens de Claude Code usa cada máquina, para seguir el consumo de los arquitectos y del coordinador.

| Qué se cuenta | Detalle |
|---|---|
| Tokens nuevos | Entrada + salida + escritura de caché. Es la cifra principal del tablero, en millones (M) |
| Total de la cuenta | Las tres máquinas comparten una cuenta con límite semanal. Cada periodo tiene un número grande con la suma de las tres y, al lado, el desglose por máquina |
| Últimos 7 días | Hoy y los 6 días anteriores. Es la medida más cercana al límite semanal, que no necesariamente empieza el lunes. Los tokens no dan el % del límite: el modelo y la caché también pesan |
| Por modelo | Familia del modelo: Opus, Fable, Sonnet o Haiku, en los últimos 7 días y en el mes. Opus gasta más límite por token |
| Caché releída | Se guarda aparte (`tipo="cache_leida"`) y no entra en las barras: es mucho volumen y cuesta una décima parte |
| Subagentes | Cuentan. Sus registros están en `<sesión>/subagents/` y se leen junto con los del chat principal. En la Mac, del 1 al 15-dic los subagentes sumaron 44.9 M y los chats principales 28.9 M |
| Chats de cada casa | Cuentan dentro del total de su estación. Todavía no se separan por casa |
| Contenido | Nunca se lee. De cada respuesta se toman solo los números de uso (`message.usage`). Cada respuesta se cuenta una vez, por `message.id` y `requestId` |

| Máquina | Quién cuenta | Cómo llega a Prometheus |
|---|---|---|
| Mac coordinadora | `observabilidad/mac/eventos/tokens.py`, dentro del exportador de eventos, cada 5 min | Trabajo `agentes`, etiqueta `estacion="Mac coordinadora"` |
| Estaciones | `observabilidad/windows/tokens.ps1`, tarea programada `UONDR tokens` de la cuenta del arquitecto, sin ventana y con prioridad mínima. Lee solo lo nuevo de cada archivo cada 5 min | Escribe `C:\ProgramData\UONDR-obs\textfile\uondr_tokens.prom` y windows_exporter lo publica con su colector `textfile` |

- Claude Code borra sus registros a los 30 días. Por eso cada máquina guarda sus totales por día, que nunca bajan: en la Mac en `~/Library/Application Support/uondr-eventos/tokens-diarios.json` y en cada estación en `%LOCALAPPDATA%\UONDR-obs\tokens-diarios.json`.
- Métricas: `uondr_tokens_dia{dia}` (35 días), `uondr_tokens_semana{semana}` (10 semanas, con la fecha de su lunes), `uondr_tokens_mes{mes}` (12 meses), `uondr_tokens_periodo{periodo="hoy|7d|semana|mes"}` y `uondr_tokens_modelo{modelo, periodo="7d|semana|mes"}`, todas con `tipo` (`nuevos`, `salida`, `cache_leida`).
- Color de los modelos: morado Opus, rosa Fable, verde azulado Sonnet y ámbar Haiku. Son tonos que no usan las máquinas ni los umbrales.
- Para actualizar `tokens.ps1` en una estación se vuelve a correr `instalar-tokens.ps1`, que detiene la tarea y la arranca con el script nuevo. Desde el 17-dic la cuenta del arquitecto puede reemplazar el script sin administrador y cerrar su proceso; la tarea lo vuelve a abrir en menos de 5 min. No gana permisos, porque la tarea corre con esa misma cuenta.
- Color: azul la estación Revit, naranja la estación 3ds Max y gris neutro la Mac.
- Instalación en una estación, una vez y con la ventana de administrador aceptada por el arquitecto: `instalar-tokens.ps1 -Cuenta <cuenta>`. Le suma el colector `textfile` a windows_exporter, da permiso de escritura a esa cuenta en la carpeta `textfile` y crea la tarea. Deja registro en `C:\ProgramData\UONDR-obs\tokens.log`. `instalar-exporter.ps1` ya incluye el colector para instalaciones nuevas.
- Activado el 17-dic en las dos estaciones. El arquitecto de la estación Revit también ve esta sección en su liga de solo lectura, por decisión del coordinador.
- Primera lectura, probada el 17-dic sin instalar nada: 152 s en la estación Revit (128 archivos, 3 GB) y 7 s en la estación 3ds Max. Las dos formas de contar, la de la Mac y la de las estaciones, dan la misma cifra sobre los mismos registros.

## Siguientes pasos

| Paso | Qué |
|---|---|
| Eventos de agentes | A cargo del agente coordinador desde el 9-dic. Los tres niveles quedaron listos el 10-dic. Falta ajustar los tiempos de las alertas según cómo se use |
| Estación 3ds Max | Sin eventos de agentes por ahora (decisión del 10-dic). Puede abrir el tablero |
