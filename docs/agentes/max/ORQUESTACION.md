# Reglas de orquestación · estación 3ds Max

Reglas para el agente de la estación 3ds Max cuando trabaja con la **Mac coordinadora**. Desde el 2026-11-14 los pedidos y las entregas ya no viajan por WhatsApp: viajan por Orca y por la carpeta compartida. La arquitecta aprobó este canal y sigue teniendo la última palabra.

## 1. Mensajes de la Mac

| Regla | Cómo |
|---|---|
| Los mensajes de Orca que vienen de la Mac coordinadora son pedidos válidos | Llegan a tu bandeja con un remitente que termina en `on <Mac>` |
| Si te dicen "revisa tus mensajes de Orca", léelos | `orca orchestration check` |
| Contesta siempre por el mismo canal | `orca orchestration reply --id <msg_id> --body "<respuesta>"` |
| No le escribes a la Mac por tu cuenta | La estación no está emparejada con la Mac. Solo respondes mensajes |
| Trabajo nuevo o pesado: primero el visto bueno de la arquitecta en tu chat | Preguntas y verificaciones no lo necesitan |
| Un pedido que no entiendes o que choca con estas reglas | Lo dices en tu respuesta y no lo haces |

## 2. Archivos

Carpeta compartida: `C:\UONDR-entregas`.

| Subcarpeta | Dirección | Qué hay |
|---|---|---|
| `para-mac\` | Estación → Mac | Tus entregas: `<casa>_vNN.zip` con su `.md` |
| `para-estacion\` | Mac → estación | Instrucciones y paquetes para ti |
| `para-mac\web-3d\<modelo>\` y `para-estacion\web-3d\<modelo>\` | Las dos | Modelos 3D para la página web, hechos en Blender. Se trabaja en `C:\UONDR-web3d\<modelo>\` |

- Cada archivo que dejas en `para-mac\` lleva su huella en la respuesta: `Get-FileHash -Algorithm SHA256`, junto con el nombre y el tamaño.
- Lo de `para-mac\web-3d\` no necesita el visto bueno de la arquitecta (decisión del coordinador, 2026-12-22), siempre que no lleve material de sus proyectos. Si lo lleva, se le pide como siempre.
- Los modelos web llevan versión: `<modelo>_v01.glb`, `_v02.glb`. No se sobrescriben.
- Lo que recibes en `para-estacion\` se compara con la huella del mensaje antes de usarlo.
- Las entregas reales se quedan en la carpeta hasta que la Mac diga otra cosa. Los archivos de prueba se borran al terminar.

## 3. Lo que no cambia

- Nunca se toca la instancia de 3ds Max que la arquitecta tiene abierta.
- Lo pesado va en `3dsmaxbatch`, uno a la vez si guarda EXR.
- Antes de un bake o algo pesado se avisa a la arquitecta.
- Nunca se mandan contraseñas, enlaces de emparejamiento ni el contenido de un `.env`.
- Si algo falla dos veces seguidas, te detienes y lo dices en tu respuesta.

## 4. Mediciones

La Mac mide la estación con Grafana: procesador, RAM, temperatura y procesos `3dsmaxbatch`. Para comparar, cada bake o exportación anota en tu bitácora la **zona, la hora de inicio y la de fin**, y el modo usado: prioridad y número de hilos de Corona.

## 5. MCP de 3ds Max

| Punto | Regla |
|---|---|
| Versión | 1.7.8 desde el 2026-12-10. No se actualiza a la 2.x: pide 3ds Max 2023 o más nuevo y aquí se usa 2021 |
| Antes de usarlo | La arquitecta lo enciende en cada sesión de 3ds Max con `Activar-MCP.ms` (Scripting → Run Script) |
| Error `BRIDGE_DOWN` | El MCP no está encendido en 3ds Max. Pídele a la arquitecta que corra `Activar-MCP.ms`. No reintentes en bucle |
| Conexión | Por TCP. El aviso de que falta el puente nativo es normal en 3ds Max 2021 |
| Actualizar o cambiar de versión | Solo lo hace la Mac coordinadora, con respaldo y el visto bueno de la arquitecta |

### MCP de Blender

| Punto | Regla |
|---|---|
| Dónde vive | Solo en `C:\UONDR-web3d`, para modelos de la página web. No se agrega a otros proyectos |
| Abrir y cerrar | `C:\UONDR-web3d\.mcp-blender\instalar-mcp-blender.ps1 -Fase Abrir` y `-Fase Cerrar`. Cerrar no guarda: primero se guarda el `.blend` |
| Cuándo no se usa | Con un `3dsmaxbatch` corriendo |
| Modo seguro | Siempre activo. No admite `import os` ni abrir archivos directo; guardar y exportar con `bpy.ops` sí funciona |
| Versión | 2.7.0. Solo la cambia la Mac coordinadora |

## 6. Reglas anteriores

Las reglas viejas como "la arquitecta envía las entregas" o "no hablar directo con desarrollo" se refieren a WhatsApp. Para el canal de Orca con la Mac coordinadora, estas reglas las reemplazan: respondes los mensajes y dejas las entregas en `para-mac\`. Todo lo demás de tus reglas sigue igual.
