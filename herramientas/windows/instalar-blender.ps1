# Instala Blender LTS en C:\Program Files, sin tocar 3ds Max, Corona ni la cadena de horneado.
# Uso, una fase a la vez:
#   .\instalar-blender.ps1 -Fase Revisar     # estado; no cambia nada
#   .\instalar-blender.ps1 -Fase Descargar   # baja el instalador oficial y comprueba su huella
#   .\instalar-blender.ps1 -Fase Instalar    # como administrador; se detiene si hay un horneado
#   .\instalar-blender.ps1 -Fase Probar      # sin ventana: crea un cubo, lo exporta a GLB y lo borra
# Version fija y huella publicada en download.blender.org. Nunca reinicia la PC.
# El resultado queda en C:\ProgramData\UONDR-obs\blender.log, o en LOCALAPPDATA si no hay permiso.
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("Revisar", "Descargar", "Instalar", "Probar")]
    [string]$Fase,
    [string]$Msi = (Join-Path $env:LOCALAPPDATA "UONDR-obs\blender\blender-5.2.6-windows-x64.msi")
)
$ErrorActionPreference = "Stop"
$url = "https://download.blender.org/release/Blender5.2/blender-5.2.6-windows-x64.msi"
$huella = "AF46D59EDC32EA9F28F2EDCAA12FE1C2CDC5620487452906DAA4075082B103ED"
$exe = Join-Path $env:ProgramFiles "Blender Foundation\Blender 5.2\blender.exe"

$dirLog = "C:\ProgramData\UONDR-obs"
$log = Join-Path $dirLog "blender.log"
try {
    New-Item -ItemType Directory -Force $dirLog | Out-Null
    Add-Content -Path $log -Value "" -Encoding UTF8
} catch {
    $dirLog = Join-Path $env:LOCALAPPDATA "UONDR-obs"
    New-Item -ItemType Directory -Force $dirLog | Out-Null
    $log = Join-Path $dirLog "blender.log"
}
function Anotar([string]$t) {
    $linea = (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + " " + $t
    Add-Content -Path $log -Value $linea -Encoding UTF8
    Write-Host $linea
}
function Horneando { [bool](Get-Process -Name "3dsmaxbatch" -ErrorAction SilentlyContinue) }
function ComprobarHuella {
    if (-not (Test-Path $Msi)) { throw "Falta el instalador. Corre primero la fase Descargar" }
    if ((Get-FileHash $Msi -Algorithm SHA256).Hash -ne $huella) { throw "La huella del instalador no coincide" }
}

try {
    Anotar "INICIO fase=$Fase"
    switch ($Fase) {
        "Revisar" {
            $claves = "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*",
                      "HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*"
            $previos = @(Get-ItemProperty $claves -ErrorAction SilentlyContinue | Where-Object { $_.DisplayName -like "*blender*" })
            Anotar ("BLENDER_INSTALADO " + $(if ($previos) { ($previos | ForEach-Object { $_.DisplayName + " " + $_.DisplayVersion }) -join "; " } else { "ninguno" }))
            Anotar ("LIBRE_C_GB " + [math]::Round((Get-PSDrive C).Free / 1GB, 1))
            Anotar ("HORNEANDO " + (Horneando))
            Anotar ("INSTALADOR_DESCARGADO " + (Test-Path $Msi))
        }
        "Descargar" {
            New-Item -ItemType Directory -Force (Split-Path $Msi) | Out-Null
            & curl.exe -L --fail --silent --show-error -o $Msi $url
            if ($LASTEXITCODE -ne 0) { throw "Fallo la descarga, codigo $LASTEXITCODE" }
            ComprobarHuella
            Anotar "HUELLA OK"
        }
        "Instalar" {
            $yo = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
            if (-not $yo.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw "Esta fase necesita permiso de administrador" }
            if (Horneando) { throw "Hay un horneado corriendo. Espera a que termine" }
            if (Test-Path $exe) { throw "Blender 5.2 ya esta instalado" }
            ComprobarHuella
            $p = Start-Process msiexec.exe -Wait -PassThru -ArgumentList "/i `"$Msi`" /qn /norestart /l*v `"$dirLog\blender-msi.log`""
            if ($p.ExitCode -notin 0, 3010) { throw "msiexec termino con codigo $($p.ExitCode)" }
            if (-not (Test-Path $exe)) { throw "No aparecio $exe" }
            Anotar "INSTALADO $exe codigo=$($p.ExitCode)"
        }
        "Probar" {
            if (Horneando) { throw "Hay un horneado corriendo. Espera a que termine" }
            if (-not (Test-Path $exe)) { throw "Blender no esta instalado" }
            $dir = Join-Path $env:TEMP ("uondr-blender-" + [guid]::NewGuid().ToString("N"))
            New-Item -ItemType Directory $dir | Out-Null
            try {
                $py = Join-Path $dir "prueba.py"
                $glb = Join-Path $dir "cubo.glb"
                Set-Content -Path $py -Encoding ASCII -Value @"
import bpy, sys
print("UONDR version", bpy.app.version_string)
bpy.ops.export_scene.gltf(filepath=sys.argv[-1], export_format='GLB')
p = bpy.context.preferences.addons['cycles'].preferences
for tipo in ('OPTIX', 'CUDA'):
    print("UONDR", tipo, [d.name for d in p.get_devices_for_type(tipo)])
"@
                $ErrorActionPreference = "Continue"
                $salida = & $exe --background --factory-startup --python-exit-code 1 --python $py -- $glb 2>&1 | ForEach-Object { "$_" }
                $codigo = $LASTEXITCODE
                $ErrorActionPreference = "Stop"
                $salida | Where-Object { $_ -match "UONDR|Error" } | ForEach-Object { Anotar $_ }
                if ($codigo -ne 0) { throw "Blender termino con codigo $codigo" }
                $bytes = [IO.File]::ReadAllBytes($glb)
                if ([Text.Encoding]::ASCII.GetString($bytes, 0, 4) -ne "glTF") { throw "El GLB no es valido" }
                Anotar "GLB OK $($bytes.Length) bytes"
            } finally { Remove-Item $dir -Recurse -Force }
        }
    }
    Anotar "RESULTADO OK"
} catch {
    Anotar ("RESULTADO ERROR " + $_.Exception.Message)
    exit 1
}
