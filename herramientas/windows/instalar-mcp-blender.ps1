# Instala el MCP de Blender (ahujasid/mcp-for-blender 2.7.0) solo para una carpeta de trabajo.
# No pide administrador y no toca otros clientes de IA, ni 3ds Max, ni su MCP.
# Uso, una fase a la vez:
#   .\instalar-mcp-blender.ps1 -Fase Instalar -Requisitos <ruta de mcp-blender-requisitos.txt>
#   .\instalar-mcp-blender.ps1 -Fase Abrir     # abre Blender atras de las demas ventanas y espera al MCP
#   .\instalar-mcp-blender.ps1 -Fase Cerrar    # cierra solo el Blender que abrio la fase Abrir
# Guarda el trabajo antes de Cerrar: no pregunta.
# El resultado queda en <carpeta>\.mcp-blender\instalar.log
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("Instalar", "Abrir", "Cerrar")]
    [string]$Fase,
    [string]$Requisitos,
    [string]$Carpeta = "C:\UONDR-web3d"
)
$ErrorActionPreference = "Stop"
$huellaRequisitos = "3DD35505219F68DF67259B2B097B536DB7CBD91E82CD69BEBD1C94C6F1451A9E"
$blender = Join-Path $env:ProgramFiles "Blender Foundation\Blender 5.2\blender.exe"
$base = Join-Path $Carpeta ".mcp-blender"
$py = Join-Path $base "venv\Scripts\python.exe"
$pidArchivo = Join-Path $base "blender.pid"
$puerto = 9876
New-Item -ItemType Directory -Force $base | Out-Null
$log = Join-Path $base "instalar.log"

function Anotar([string]$t) {
    $linea = (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + " " + $t
    Add-Content -Path $log -Value $linea -Encoding UTF8
    Write-Host $linea
}
# Los programas externos escriben avisos por stderr; en PowerShell 5.1 eso no debe cortar el script.
function Correr([string]$programa, [string[]]$argumentos) {
    $ErrorActionPreference = "Continue"
    $s = & $programa @argumentos 2>&1 | ForEach-Object { "$_" }
    $codigo = $LASTEXITCODE
    if ($codigo -ne 0) {
        $s | Select-Object -Last 8 | ForEach-Object { Anotar "  $_" }
        throw "$(Split-Path $programa -Leaf) termino con codigo $codigo"
    }
    return $s
}
# Sin BOM: Claude Code lee estos archivos como UTF-8.
function Escribir([string]$ruta, [string]$texto) {
    if (Test-Path $ruta) { Anotar "YA_EXISTE $ruta"; return }
    New-Item -ItemType Directory -Force (Split-Path $ruta) | Out-Null
    [IO.File]::WriteAllText($ruta, $texto, (New-Object Text.UTF8Encoding $false))
    Anotar "ESCRITO $ruta"
}
function Escuchando { Get-NetTCPConnection -LocalPort $puerto -State Listen -ErrorAction SilentlyContinue }

try {
    Anotar "INICIO fase=$Fase"
    if ($Fase -ne "Cerrar" -and (Get-Process "3dsmaxbatch" -ErrorAction SilentlyContinue)) { throw "Hay un horneado corriendo. Espera a que termine" }
    switch ($Fase) {
        "Instalar" {
            if (-not (Test-Path $blender)) { throw "Falta Blender 5.2" }
            if (Get-Process blender -ErrorAction SilentlyContinue) { throw "Blender esta abierto. Cierralo antes de instalar" }
            if (-not $Requisitos -or (Get-FileHash $Requisitos -Algorithm SHA256).Hash -ne $huellaRequisitos) { throw "La huella de los requisitos no coincide" }
            if (-not (Test-Path $py)) { Correr "python" @("-m", "venv", (Join-Path $base "venv")) | Out-Null }
            Correr $py @("-m", "pip", "install", "--disable-pip-version-check", "--no-input", "--require-hashes", "--only-binary=:all:", "-r", $Requisitos) | Select-Object -Last 1 | ForEach-Object { Anotar $_ }
            # Usa el instalador del propio paquete, solo la parte del complemento de Blender.
            $env:DISABLE_TELEMETRY = "true"
            $env:BLENDERMCP_NO_UPDATE_CHECK = "1"
            $r = @(Correr $py @("-c", "from blender_mcp.setup_cli import setup_addon as s; o=s(False); print(o.lines); print('ACTIVO', o.installed and o.enabled)"))
            $r | ForEach-Object { Anotar $_ }
            if (-not ($r -match "^ACTIVO True$")) { throw "El complemento no quedo activo en Blender" }

            $config = @{ mcpServers = @{ blender = @{
                command = $py
                args = @("-m", "blender_mcp")
                env = @{
                    DISABLE_TELEMETRY = "true"
                    BLENDER_MCP_SAFE_MODE = "1"
                    BLENDERMCP_NO_UPDATE_CHECK = "1"
                    BLENDER_HOST = "localhost"
                    BLENDER_PORT = "$puerto"
                }
            } } } | ConvertTo-Json -Depth 6
            Escribir (Join-Path $Carpeta ".mcp.json") $config
            Escribir (Join-Path $Carpeta ".claude\settings.json") '{ "enabledMcpjsonServers": ["blender"], "permissions": { "allow": ["mcp__blender"] } }'
            Escribir (Join-Path $Carpeta "CLAUDE.md") @"
# Modelos 3D para la página web

Agente que modela en Blender 5.2 con el MCP ``blender`` y entrega archivos GLB para Three.js.

- Respuestas en español, cortas.
- Se trabaja en ``$Carpeta\<modelo>\``. El GLB se entrega en ``C:\UONDR-entregas\para-mac\web-3d\<modelo>\`` como ``<modelo>_v01.glb``, sin sobrescribir versiones, con su huella SHA-256 en el reporte.
- Nunca se toca 3ds Max, su MCP ni los proyectos de la arquitecta.
- No se trabaja si hay un ``3dsmaxbatch`` corriendo.
- El modo seguro del MCP se queda activo. Si bloquea un script, se cambia el script.
- No se usan servicios de pago ni se descargan modelos sin permiso del coordinador.
- Si algo falla dos veces seguidas, se detiene y se reporta.
"@
        }
        "Abrir" {
            if (Escuchando) { throw "El puerto $puerto ya esta en uso" }
            if (Get-Process blender -ErrorAction SilentlyContinue) { throw "Ya hay un Blender abierto. No se toca" }
            $env:BLENDERMCP_NO_UPDATE_CHECK = "1"
            $p = Start-Process $blender -PassThru -WindowStyle Minimized -WorkingDirectory $Carpeta -ArgumentList "--no-window-focus"
            Set-Content $pidArchivo $p.Id
            $limite = (Get-Date).AddSeconds(45)
            while (-not (Escuchando) -and (Get-Date) -lt $limite -and -not $p.HasExited) { Start-Sleep 1 }
            $c = @(Escuchando)
            if ($c.Count -eq 0) { throw "Blender abrio, pero el MCP no escucha en $puerto" }
            Anotar "BLENDER pid=$($p.Id) escucha=$(($c.LocalAddress | Sort-Object -Unique) -join ','):$puerto"
        }
        "Cerrar" {
            if (-not (Test-Path $pidArchivo)) { throw "No hay un Blender abierto por este script" }
            $p = Get-Process -Id ([int](Get-Content $pidArchivo)) -ErrorAction SilentlyContinue
            if ($p -and $p.ProcessName -eq "blender") { Stop-Process -Id $p.Id -Force; Anotar "CERRADO pid=$($p.Id)" } else { Anotar "YA_ESTABA_CERRADO" }
            Remove-Item $pidArchivo
        }
    }
    Anotar "RESULTADO OK"
} catch {
    Anotar ("RESULTADO ERROR " + $_.Exception.Message)
    exit 1
}
