# 🧭 Plan general

## Problema de partida

- Los agentes de cada estación trabajan en Revit y 3ds Max, pero **la aplicación atiende una orden a la vez** y el arquitecto se queda esperando.
- Prompts, respuestas y entregas viajan **por WhatsApp**, con ZIP de hasta 1.3 GB.
- Un ciclo de bakes del recorrido 3D tarda **de 1 a 3 horas** y crecerá con casas más grandes.

## Decisiones tomadas

| Fecha | Decisión | Por qué |
|---|---|---|
| 2026-11-09 | No virtualizar las estaciones | GPU-P y passthrough no son viables en Windows 11 Pro con GeForce, y la licencia de Autodesk es por usuario |
| 2026-11-11 | Ambos agentes usan Claude Code | Confirmado por el equipo |
| 2026-11-11 | Un arquitecto y un agente nunca editan la misma casa a la vez | Autodesk desaconseja el mismo usuario en dos sesiones del mismo proyecto |
| 2026-11-11 | La tarjeta de video no acelera los bakes | Corona 9 renderiza solo con CPU |
| 2026-11-12 | Red: Tailscale | Direcciones fijas, cifrado y acceso desde fuera de la oficina |
| 2026-11-12 | Orquestación: Orca con servidores remotos | La Mac lanza agentes en las estaciones y recibe sus reportes |
| 2026-11-12 | Entregas por carpeta compartida de Windows sobre Tailscale | 1.3 GB en 39 s, con reanudación |
| 2026-11-12 | **Un agente por Revit, una casa por Revit** | Cada Revit acepta una sola conexión de agente |
| 2026-11-12 | rvt-mcp 1.2.2 en la estación Revit (reemplazada el 10-dic por la 2.5.3) | Desde la 1.1.0 distingue varios Revit del mismo año |
| 2026-11-13 | Observabilidad: Prometheus + Grafana en la Mac coordinadora | El equipo trabaja en el mismo horario; historial central y tableros propios |
| 2026-11-13 | Repo público en `uondr3` | Documentación compartida y trazabilidad |
| 2026-11-14 | Notificaciones por Discord en lugar de Gmail: webhook a un canal, para Grafana y para el agente coordinador | Decisión del coordinador. El webhook solo puede publicar en su canal |
| 2026-11-17 | Cada entrega espera el visto bueno de la arquitecta antes de ir a `para-mac\`, aunque la Mac la pida | Decisión de la arquitecta, anotada en sus reglas |
| 2026-11-17 | Las estaciones no se emparejan con el Orca de la Mac. El agente de la Mac avisa con una línea en el chat de la estación y vigila su propia bandeja | Las PCs de los arquitectos no deben tener acceso al Orca de la Mac |
| 2026-11-20 | Segundo recorrido 3D, producido en la estación Revit con un agente nuevo de 3ds Max. Orden: termina la ronda en curso → el agente de la estación 3ds Max escribe sus lecciones → limpieza y una carpeta por proyecto en el repo de la cadena → se instala lo que falta en la estación Revit → nace el agente nuevo y lee las lecciones | Reorganizar a media ronda rompería la cadena, y el agente nuevo debe partir de lo ya aprendido |
| 2026-11-20 | Las dos estaciones serán máquinas de horneado. El repo de la cadena llevará tareas y lecciones por proyecto | Hornear zonas a la vez solo se gana en PCs distintas; dos proyectos no deben pisarse |
| 2026-11-14 | El recorrido 3D deja WhatsApp: correo de Orca al chat del agente de la estación 3ds Max y archivos por la carpeta compartida | Habla con el agente que ya tiene el contexto, la arquitecta lo ve en su chat y cada archivo se verifica por huella |
| 2026-11-24 | El repo de la cadena de horneado deja de ser un espejo de la carpeta de la estación 3ds Max y pasa a ser el repo de trabajo de los dos agentes de 3ds Max | Cada proyecto en su carpeta, lo compartido en `comun/`, y tareas y lecciones por proyecto. Antes se marca la última entrega con una etiqueta |
| 2026-11-24 | La estación Revit se prueba para hornear con sus 32 GB; solo si no alcanza se sube la RAM | Un horneado de la primera casa pide de 26 a 32 GB, pero el segundo recorrido puede pesar distinto |
| 2026-11-25 | En la estación Revit, la carpeta de código del agente del segundo recorrido es un clon del repo de la cadena, sin sincronización intermedia | Evita que el repo y la carpeta de trabajo se separen, como pasa con la primera casa |
| 2026-11-25 | Repartir por zonas los horneados de una entrega entre las dos estaciones queda como idea validada, sin ponerla en marcha todavía | Las dos estaciones ya hornean con resultado equivalente (P6). Faltaría llevar la escena y las texturas completas a la estación Revit, que con 32 GB solo hornea con Revit y 3ds Max cerrados |
| 2026-11-25 | El trabajo queda en pausa hasta nueva indicación. La RAM de la estación Revit se decide después | Los arquitectos tienen que terminar su parte de los dos recorridos antes de seguir |
| 2026-12-04 | Orca se actualiza a una versión fija, la misma en las tres máquinas (desde el 10-dic: 1.4.290 en las estaciones y 1.4.291 en la Mac), con el instalador oficial comprobado por huella y firma. En las estaciones lo hace un script del repo, primero en una sola como prueba y con los agentes quietos | Elegir la versión evita mezclar versiones. El script no depende del actualizador de la versión vieja, que en Windows podía dejar Orca en una carpeta temporal (corregido en la 1.4.288) |
| 2026-12-09 | El conector de Revit pasa de la 1.2.2 a la 2.5.3 el 10-dic en la mañana, ejecutado por el agente coordinador con un script del repo: respaldo completo, prueba del instalador sin cambios, instalación sin tocar la configuración de los clientes, huella idéntica de una copia antes y después, y vuelta atrás al respaldo si algo falla dos veces | Avisa cuando una ventana bloquea a Revit, consulta la API real y da mejores errores. La prueba sobre copia cubre el cambio de compilador de los módulos guardados |
| 2026-12-09 | Los eventos de agentes (fase 5 de observabilidad) quedan a cargo del agente coordinador. Orden: bitácora por casa y bloque de resultado, después estado por casa en Grafana y al final alertas a Discord | El coordinador es dueño de la observabilidad. La propuesta inicial la hizo el agente del repo de producto |
| 2026-12-09 | Las estaciones se quedan en la versión de Orca que tienen. El 10-dic solo se actualiza la Mac, antes de la ventana del conector, y se prueba el canal con las estaciones | Decisión del coordinador. Una Mac más nueva ya controló bien a una estación más vieja (5-dic) |
| 2026-12-10 | El MCP de 3ds Max se queda en la línea 1.7: hoy en la 1.7.8. No se sube a la 2.0 | La 2.0 pide 3ds Max 2023 a 2027 y la estación usa 2021. La 1.7.8 solo cambia el lado de Python, así que se actualizó sin cerrar 3ds Max |
| 2026-12-10 | Orca de la Mac se queda en la 1.4.291, sin actualizar por ahora. Las estaciones siguen en la 1.4.290 | Decisión del coordinador, para no perder tiempo. La Mac controla bien a las dos estaciones con esas versiones |
| 2026-12-10 | El arquitecto de la estación Revit puede ver el tablero desde su PC, en solo lectura, con una liga que abre filtrada a su estación | Así ve en vivo a sus agentes. El filtro no es un candado: puede ver también la otra estación, y el coordinador lo aceptó así. Viaja solo por Tailscale Serve |
| 2026-12-10 | Los eventos de agentes se quedan solo en la estación Revit. La arquitecta de la estación 3ds Max también puede abrir el tablero, sin regla en Tailscale | Decisión del coordinador: no es prioridad ahora |
| 2026-12-10 | El plan de Tailscale se queda como está. El cambio de cuenta de GitHub espera el aviso de la empresa, y el segundo recorrido 3D espera a los arquitectos | Decisión del coordinador |
| 2026-12-11 | Entregas de la estación Revit por su carpeta compartida, montada en la Mac como la de la estación 3ds Max. Taildrop ya no se usa | Usa la cuenta del arquitecto, que ya tiene contraseña: así queda una sola cuenta en su PC. El acceso es solo para esa cuenta, con cifrado y solo por Tailscale |
| 2026-12-22 | Blender 5.2 LTS en la estación 3ds Max, aparte de la cadena de horneado | Para hacer modelos 3D en GLB para una página web con Three.js. No se usa durante un horneado: comparten procesador y RAM |
| 2026-12-22 | Los modelos web viajan por `web-3d`, dentro de la carpeta compartida de la estación 3ds Max, sin visto bueno de la arquitecta si no llevan material de sus proyectos | Son trabajo del coordinador y no se mezclan con las entregas del recorrido |
| 2026-12-22 | MCP de Blender 2.7.0 fijo y solo en `C:\UONDR-web3d`, con modo seguro y sin telemetría. No se usa su instalador automático | El automático cambia la configuración de todos los programas de IA de la PC y baja siempre la última versión. Este MCP necesita Blender abierto con ventana |
| 2026-12-22 | Los modelos web se modelan en la Mac coordinadora. La estación 3ds Max queda para el horneado final y para generar modelos con IA, fuera del horario de la arquitecta | El MCP pide Blender abierto con ventana durante horas. La estación hornea de 2.5 a 3.4 veces más rápido, pero su tarjeta está ocupada a la mitad mientras la arquitecta trabaja |

## Fases

| Fase | Contenido | Estado |
|---|---|---|
| 1. Diagnóstico | Flujo actual, MCPs, licencias, virtualización | ✅ |
| 2. Validación | Pruebas P1 a P7 ([pruebas.md](pruebas.md)) | ✅ 7 de 7. P6 pasa sin margen de memoria en la estación Revit |
| 3. Documentación para agentes | Reglas en los proyectos de cada estación ([agentes/](agentes)) | ✅ Reglas en las dos estaciones (3ds Max: `CLAUDE.md` → `AGENTS.md` → `ORQUESTACION.md`, 10-dic) · skill `casa-revit` en la estación Revit · guía de canales del recorrido 3D |
| 4. Coordinación y piloto | Trabajo real con varias casas y entregas automáticas | ⏸️ Las dos estaciones listas para hornear y entregan por carpeta compartida (11-dic). El segundo recorrido 3D espera a los arquitectos |
| 5. Observabilidad | Prometheus + Grafana ([observabilidad.md](observabilidad.md)) | ✅ Tablero, alertas por Discord y eventos de agentes de la estación Revit, niveles 1 a 3 (10-dic) |

## Pendientes

| Tema | Estado |
|---|---|
| Cambio de cuenta de GitHub | ⏸️ Hasta que avise la empresa |
| Plan de Tailscale | ✅ Se queda como está (10-dic) |
| Segundo recorrido 3D y el proyecto nuevo de recorrido | ⏸️ Esperan a los arquitectos |
| RAM de la estación Revit | ⏸️ Se decide después |
| Eventos de agentes en la estación 3ds Max | ⏸️ Por ahora solo en la estación Revit (10-dic) |
| Validación de modelado por fases, versión sencilla (15-dic) | 🟢 Primera casa pedida. Las demás casas esperan la decisión del coordinador |
| Agentes de la estación Revit entregan por la carpeta compartida en lugar de Taildrop | 🟡 Falta avisarles; lo decide el coordinador |

## Medidas preventivas que siempre se mantienen

- Respaldo antes de cualquier cambio en una estación.
- Pruebas en copias o en áreas aparte, nunca sobre el trabajo abierto del arquitecto.
- Nunca se toca la instancia interactiva de 3ds Max; los procesos pesados van en `3dsmaxbatch`.
- Se avisa al arquitecto antes de arrancar algo pesado.
- Si algo falla dos veces seguidas, el agente se detiene y reporta.
- Al terminar una prueba se borra lo que creó.
