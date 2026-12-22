# Mide cuanto tarda Cycles en esta maquina: un render y un horneado de luz
# sobre una escena pequena creada aqui mismo. No abre ni guarda archivos.
#
# Uso (sin ventana y sin cargar complementos del usuario):
#   blender -b --factory-startup --python medir-cycles.py -- --muestras 128
#
# Imprime una linea "UONDR_MEDICION {json}" con los resultados.
# En Windows baja su propia prioridad para no estorbar al arquitecto.

import json
import sys
import time

import bpy

argumentos = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


def opcion(nombre, defecto):
    if nombre in argumentos:
        return int(argumentos[argumentos.index(nombre) + 1])
    return defecto


MUESTRAS = opcion("--muestras", 128)
ANCHO = opcion("--ancho", 960)
ALTO = opcion("--alto", 540)
MAPA = opcion("--mapa", 1024)

if sys.platform == "win32":
    import ctypes
    nucleo = ctypes.windll.kernel32
    nucleo.SetPriorityClass(nucleo.GetCurrentProcess(), 0x00004000)  # por debajo de lo normal

for objeto in list(bpy.data.objects):
    bpy.data.objects.remove(objeto, do_unlink=True)

escena = bpy.context.scene
escena.render.engine = "CYCLES"

# --- tarjeta grafica -------------------------------------------------------
preferencias = bpy.context.preferences.addons["cycles"].preferences
candidatos = ["METAL"] if sys.platform == "darwin" else ["OPTIX", "CUDA"]
elegido = None
for tipo in candidatos:
    try:
        preferencias.compute_device_type = tipo
        preferencias.refresh_devices()
        if any(d.type == tipo for d in preferencias.devices):
            elegido = tipo
            break
    except Exception:
        continue
dispositivos = []
for d in preferencias.devices:
    d.use = elegido is not None and d.type == elegido
    if d.use:
        dispositivos.append(d.name)
escena.cycles.device = "GPU" if elegido else "CPU"
escena.cycles.samples = MUESTRAS
escena.cycles.use_adaptive_sampling = False
escena.cycles.use_denoising = False
escena.render.resolution_x = ANCHO
escena.render.resolution_y = ALTO
escena.render.resolution_percentage = 100


# --- escena de prueba: un cuarto con escritorio, lampara y ventana ----------
def material(nombre, color, emision=0.0, rugosidad=0.6):
    m = bpy.data.materials.new(nombre)
    try:
        m.use_nodes = True
    except Exception:
        pass
    arbol = m.node_tree
    arbol.nodes.clear()
    salida = arbol.nodes.new("ShaderNodeOutputMaterial")
    base = arbol.nodes.new("ShaderNodeBsdfPrincipled")
    arbol.links.new(base.outputs["BSDF"], salida.inputs["Surface"])
    base.inputs["Base Color"].default_value = (color[0], color[1], color[2], 1.0)
    base.inputs["Roughness"].default_value = rugosidad
    if emision:
        base.inputs["Emission Color"].default_value = (color[0], color[1], color[2], 1.0)
        base.inputs["Emission Strength"].default_value = emision
    return m


def caja(nombre, centro, medidas, mat):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=centro)
    o = bpy.context.active_object
    o.name = nombre
    o.scale = medidas
    o.data.materials.append(mat)
    return o


muro = material("Muro", (0.75, 0.72, 0.68))
madera = material("Madera", (0.36, 0.20, 0.10), rugosidad=0.45)
gris = material("Gris", (0.25, 0.25, 0.27))
calida = material("LuzCalida", (1.0, 0.72, 0.42), emision=25.0)
fria = material("LuzFria", (0.35, 0.5, 1.0), emision=3.0)

bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0, 0, 0))
piso = bpy.context.active_object
piso.name = "Piso"
piso.scale = (4.0, 4.0, 1.0)
piso.data.materials.append(madera)

caja("MuroFondo", (0, 2.0, 1.35), (4.0, 0.1, 2.7), muro)
caja("MuroIzq", (-2.0, 0, 1.35), (0.1, 4.0, 2.7), muro)
caja("MuroDer", (2.0, 0, 1.35), (0.1, 4.0, 2.7), muro)
caja("Techo", (0, 0, 2.75), (4.0, 4.0, 0.1), muro)
caja("Escritorio", (0, 1.4, 0.74), (1.8, 0.8, 0.04), madera)
caja("Monitor", (0, 1.6, 1.05), (0.62, 0.03, 0.36), gris)
caja("Ventana", (0, 1.94, 1.6), (2.0, 0.02, 1.2), fria)
caja("Lampara", (-0.7, 1.5, 1.0), (0.12, 0.12, 0.05), calida)
for i in range(24):
    caja("Libro%02d" % i, (-0.8 + (i % 8) * 0.2, 1.1 + (i // 8) * 0.12, 0.79 + (i // 8) * 0.02),
         (0.15, 0.1, 0.03), gris)

bpy.ops.object.camera_add(location=(0, -1.6, 1.4), rotation=(1.45, 0, 0))
escena.camera = bpy.context.active_object

mundo = bpy.data.worlds.new("Mundo")
escena.world = mundo

# --- render: dos veces, la primera carga el nucleo de la tarjeta ------------
tiempos = []
for _ in range(2):
    inicio = time.time()
    bpy.ops.render.render(write_still=False)
    tiempos.append(round(time.time() - inicio, 2))

# --- horneado de luz directa e indirecta sobre el piso ----------------------
imagen = bpy.data.images.new("MapaDeLuz", MAPA, MAPA)
nodo = madera.node_tree.nodes.new("ShaderNodeTexImage")
nodo.image = imagen
madera.node_tree.nodes.active = nodo
bpy.ops.object.select_all(action="DESELECT")
piso.select_set(True)
bpy.context.view_layer.objects.active = piso
horneado = None
error = ""
try:
    inicio = time.time()
    bpy.ops.object.bake(type="DIFFUSE", pass_filter={"DIRECT", "INDIRECT"}, margin=4)
    horneado = round(time.time() - inicio, 2)
except Exception as e:
    error = str(e)[:200]

print("UONDR_MEDICION " + json.dumps({
    "blender": bpy.app.version_string,
    "sistema": sys.platform,
    "motor": elegido or "CPU",
    "dispositivos": dispositivos,
    "muestras": MUESTRAS,
    "render_px": [ANCHO, ALTO],
    "render_1_s": tiempos[0],
    "render_2_s": tiempos[1],
    "mapa_px": MAPA,
    "horneado_s": horneado,
    "error": error,
}))
