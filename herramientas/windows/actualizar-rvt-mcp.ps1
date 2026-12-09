# Actualiza el conector de Revit (rvt-mcp) en la estación Revit, con respaldo y vuelta atrás.
# Todo es por usuario (%LOCALAPPDATA% y %APPDATA%): no hace falta permiso de administrador.
# Uso, desde PowerShell normal, una fase a la vez:
#   .\actualizar-rvt-mcp.ps1 -Fase Preparar           # descarga y comprueba los dos paquetes; no cambia nada
#   .\actualizar-rvt-mcp.ps1 -Fase DetenerConectores  # con Revit cerrado: detiene los rvt-mcp que dejaron los chats
#   .\actualizar-rvt-mcp.ps1 -Fase Respaldar          # copia la carpeta de datos y los complementos, y compara
#   .\actualizar-rvt-mcp.ps1 -Fase Probar             # el instalador nuevo con -WhatIf: solo dice qué haría
#   .\actualizar-rvt-mcp.ps1 -Fase Instalar           # instala la versión nueva con -Client none y verifica
#   .\actualizar-rvt-mcp.ps1 -Fase Verificar          # compara lo instalado con el paquete, byte por byte
#   .\actualizar-rvt-mcp.ps1 -Fase Revertir           # vuelve al respaldo (versión anterior) y verifica
# Respaldar, Probar, Instalar y Revertir se niegan a correr si hay un Revit o un rvt-mcp abierto.
# El resultado queda en C:\ProgramData\UONDR-obs\actualizar-rvt-mcp.log
# (o en %LOCALAPPDATA%\UONDR-obs\ si esa carpeta no admite escritura).
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("Preparar", "DetenerConectores", "Respaldar", "Probar", "Instalar", "Verificar", "Revertir")]
    [string]$Fase
)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

$nueva = "2.5.3"
$anterior = "1.2.2"
$paquetes = @{
    "2.5.3" = @{ Sha256 = "3EF79C29DBE92F85B7EE7061E7CCA88F95C8E81DDDF49F118D401F6C29890FB3"; Tamano = 86420053 }
    "1.2.2" = @{ Sha256 = "0322B2F7C3028F4D77991F66BA4CF601E4C1AA9CAF58079EA017D5738587E535"; Tamano = 94245198 }
}
$trabajo = Join-Path $env:LOCALAPPDATA "UONDR-obs\rvt-mcp"
$datos = Join-Path $env:LOCALAPPDATA "Bimwright\rvt-mcp"
$servidor = Join-Path $datos "server\current\rvt-mcp.exe"
$addins = Join-Path $env:APPDATA "Autodesk\Revit\Addins"
$marcaRespaldo = Join-Path $trabajo "ultimo-respaldo.txt"

$dirLog = "C:\ProgramData\UONDR-obs"
try {
    New-Item -ItemType Directory -Force $dirLog | Out-Null
    $prueba = Join-Path $dirLog ".prueba-escritura"
    Set-Content -Path $prueba -Value "x"; Remove-Item $prueba
} catch {
    $dirLog = Join-Path $env:LOCALAPPDATA "UONDR-obs"
    New-Item -ItemType Directory -Force $dirLog | Out-Null
}
$log = Join-Path $dirLog "actualizar-rvt-mcp.log"

function Anotar([string]$t) {
    $linea = (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + " " + $t
    Add-Content -Path $log -Value $linea -Encoding UTF8
    Write-Host $linea
}
function Zip([string]$v) { Join-Path $trabajo "RvtMcp.Setup-v$v-win-x64.zip" }
function Paquete([string]$v) { Join-Path $trabajo "setup-$v" }
function Huella([string]$ruta) { (Get-FileHash $ruta -Algorithm SHA256).Hash }

function ExigirLibre {
    $p = @(Get-Process -Name "Revit", "rvt-mcp" -ErrorAction SilentlyContinue)
    if ($p.Count -gt 0) { throw "Siguen abiertos: " + (($p | ForEach-Object { $_.Name + " " + $_.Id }) -join ", ") }
}

function Medir([string]$dir) {
    if (-not (Test-Path $dir)) { return "0 archivos 0 bytes" }
    $m = Get-ChildItem $dir -Recurse -File -Force -ErrorAction SilentlyContinue | Measure-Object Length -Sum
    return "$($m.Count) archivos $([int64]$m.Sum) bytes"
}

# Complementos de RvtMcp por año: la carpeta RvtMcp y todo manifiesto .addin que mencione RvtMcp.
function ComplementosInstalados {
    Get-ChildItem $addins -Directory -ErrorAction SilentlyContinue | Where-Object { $_.Name -match "^20\d\d$" } | ForEach-Object {
        $anio = $_
        Get-ChildItem $anio.FullName -Force -ErrorAction SilentlyContinue | Where-Object {
            ($_.PSIsContainer -and $_.Name -like "RvtMcp*") -or
            ((-not $_.PSIsContainer) -and $_.Extension -eq ".addin" -and (Select-String -Path $_.FullName -Pattern "RvtMcp" -SimpleMatch -Quiet))
        } | ForEach-Object { [pscustomobject]@{ Anio = $anio.Name; Item = $_ } }
    }
}

function Preparar {
    Anotar "CONECTOR_ACTUAL huella_servidor=$(if (Test-Path $servidor) { Huella $servidor } else { 'no-instalado' })"
    Anotar "DATOS $(Medir $datos)"
    foreach ($c in @(ComplementosInstalados)) { Anotar "COMPLEMENTO $($c.Anio)\$($c.Item.Name)" }
    $global = @(Get-ChildItem "$env:ProgramData\Autodesk\Revit\Addins\*\RvtMcp*" -ErrorAction SilentlyContinue)
    if ($global.Count -gt 0) { Anotar "AVISO_COPIA_DE_TODA_LA_MAQUINA $($global.Count): el instalador se detendria" }
    $config = Join-Path $datos "rvtmcp.config.json"
    if (Test-Path $config) {
        try { Anotar "CONFIG claves=$(((Get-Content $config -Raw | ConvertFrom-Json).PSObject.Properties.Name) -join ',')" }
        catch { Anotar "AVISO_CONFIG: PowerShell no la pudo leer (revisar a mano: si el conector nuevo tampoco, arranca en solo lectura)" }
    }
    New-Item -ItemType Directory -Force $trabajo | Out-Null
    foreach ($v in @($nueva, $anterior)) {
        $zip = Zip $v
        $ok = (Test-Path $zip) -and ((Get-Item $zip).Length -eq $paquetes[$v].Tamano) -and ((Huella $zip) -eq $paquetes[$v].Sha256)
        if (-not $ok) {
            Remove-Item $zip -ErrorAction SilentlyContinue
            $url = "https://github.com/bimwright/rvt-mcp/releases/download/v$v/RvtMcp.Setup-v$v-win-x64.zip"
            Anotar "DESCARGA $url"
            & curl.exe -L --fail --silent --show-error --retry 3 -o "$zip.parcial" $url
            if ($LASTEXITCODE -ne 0) { throw "Fallo la descarga de la $v (curl $LASTEXITCODE)" }
            Move-Item "$zip.parcial" $zip
            if ((Get-Item $zip).Length -ne $paquetes[$v].Tamano -or (Huella $zip) -ne $paquetes[$v].Sha256) { throw "El paquete $v no coincide con su huella oficial" }
        }
        Anotar "PAQUETE_OK $v sha256"
        $dir = Paquete $v
        if (Test-Path $dir) { Remove-Item $dir -Recurse -Force }
        Expand-Archive -Path $zip -DestinationPath $dir
        Get-ChildItem (Join-Path $dir "plugins") -Filter "RvtMcp.Plugin.R*.zip" | ForEach-Object {
            Expand-Archive -Path $_.FullName -DestinationPath (Join-Path $dir ("plugins-x\" + $_.BaseName))
        }
        Anotar "PAQUETE_EXTRAIDO $v"
    }
    if (Test-Path $servidor) { Verificar $anterior -Informativo }
    Anotar "LISTO_PREPARAR"
}

function DetenerConectores {
    if (Get-Process -Name "Revit" -ErrorAction SilentlyContinue) { throw "Revit sigue abierto. Primero se guarda y se cierra" }
    $p = @(Get-Process -Name "rvt-mcp" -ErrorAction SilentlyContinue)
    $p | Stop-Process -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 2
    $quedan = @(Get-Process -Name "rvt-mcp" -ErrorAction SilentlyContinue)
    if ($quedan.Count -gt 0) { throw "Quedan $($quedan.Count) rvt-mcp abiertos" }
    Anotar "CONECTORES_DETENIDOS $($p.Count)"
}

function Respaldar {
    ExigirLibre
    $dest = Join-Path $trabajo ("respaldo-" + (Get-Date -Format "yyyyMMdd-HHmmss"))
    New-Item -ItemType Directory -Force $dest | Out-Null
    & robocopy.exe $datos (Join-Path $dest "datos") /E /COPY:DAT /R:1 /W:1 /NFL /NDL /NJH /NJS /NP | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "Fallo la copia de la carpeta de datos (robocopy $LASTEXITCODE)" }
    $origen = Medir $datos; $copia = Medir (Join-Path $dest "datos")
    if ($origen -ne $copia) { throw "La copia de datos no coincide: origen $origen, copia $copia" }
    Anotar "RESPALDO_DATOS $copia"
    $lista = @()
    foreach ($c in @(ComplementosInstalados)) {
        $destino = Join-Path $dest ("addins\" + $c.Anio)
        New-Item -ItemType Directory -Force $destino | Out-Null
        Copy-Item $c.Item.FullName -Destination $destino -Recurse -Force
        $lista += "$($c.Anio)\$($c.Item.Name)"
    }
    Anotar "RESPALDO_COMPLEMENTOS $($lista.Count) $(Medir (Join-Path $dest 'addins'))"
    $huellaServidor = if (Test-Path $servidor) { Huella $servidor } else { "" }
    @{ fecha = (Get-Date -Format "s"); datos = $copia; complementos = $lista; huella_servidor = $huellaServidor } |
        ConvertTo-Json | Set-Content -Path (Join-Path $dest "respaldo.json") -Encoding UTF8
    Set-Content -Path $marcaRespaldo -Value $dest -Encoding UTF8
    Anotar "RESPALDO_LISTO"
}

function UltimoRespaldo {
    if (-not (Test-Path $marcaRespaldo)) { throw "No hay respaldo. Correr antes -Fase Respaldar" }
    $dest = (Get-Content $marcaRespaldo -Raw).Trim()
    $info = Get-Content (Join-Path $dest "respaldo.json") -Raw | ConvertFrom-Json
    return [pscustomobject]@{ Dir = $dest; Info = $info }
}

function Instalador([string[]]$extra) {
    $ps1 = Join-Path (Paquete $nueva) "install.ps1"
    if (-not (Test-Path $ps1)) { throw "Falta el paquete $nueva. Correr antes -Fase Preparar" }
    $salida = Join-Path $trabajo ("instalador-" + (Get-Date -Format "yyyyMMdd-HHmmss") + ".txt")
    $argumentos = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "`"$ps1`"", "-Client", "none") + $extra
    $p = Start-Process -FilePath "powershell.exe" -ArgumentList $argumentos -NoNewWindow -Wait -PassThru `
        -RedirectStandardOutput $salida -RedirectStandardError "$salida.err"
    $codigo = $p.ExitCode
    Get-Content $salida, "$salida.err" -ErrorAction SilentlyContinue | Select-Object -Last 25 | ForEach-Object { Write-Host ("  | " + $_) }
    Anotar "INSTALADOR codigo=$codigo salida=$salida"
    return $codigo
}

function Probar {
    ExigirLibre
    $codigo = Instalador @("-WhatIf")
    if ($codigo -ne 0) { throw "La prueba del instalador termino con codigo $codigo" }
    Anotar "PRUEBA_OK"
}

function Verificar([string]$v, [switch]$Informativo) {
    $paq = Paquete $v
    $ok = $true
    $esperado = Huella (Join-Path $paq "server\rvt-mcp.exe")
    $actual = if (Test-Path $servidor) { Huella $servidor } else { "falta" }
    if ($actual -eq $esperado) { Anotar "SERVIDOR_IGUAL_AL_PAQUETE $v" } else { Anotar "SERVIDOR_DISTINTO del paquete $v"; $ok = $false }
    Get-ChildItem $addins -Directory -ErrorAction SilentlyContinue | Where-Object { $_.Name -match "^20\d\d$" } | ForEach-Object {
        $corto = $_.Name.Substring(2)
        $instalado = Join-Path $_.FullName "RvtMcp\RvtMcp.Plugin.dll"
        $dePaquete = Get-ChildItem (Join-Path $paq "plugins-x\RvtMcp.Plugin.R$corto") -Recurse -Filter "RvtMcp.Plugin.dll" -ErrorAction SilentlyContinue | Select-Object -First 1
        if ((Test-Path $instalado) -and $dePaquete) {
            if ((Huella $instalado) -eq (Huella $dePaquete.FullName)) { Anotar "COMPLEMENTO_IGUAL_AL_PAQUETE $($_.Name) $v" }
            else { Anotar "COMPLEMENTO_DISTINTO $($_.Name) del paquete $v"; $ok = $false }
        }
    }
    if (-not $ok) {
        if ($Informativo) { Anotar "DATO: lo instalado no es identico al paquete $v"; return }
        throw "Lo instalado no coincide con la version $v"
    }
    Anotar "VERIFICADO $v"
}

function Instalar {
    ExigirLibre
    $r = UltimoRespaldo
    if (((Get-Date) - [datetime]$r.Info.fecha).TotalHours -gt 12) { throw "El ultimo respaldo tiene mas de 12 horas. Respaldar de nuevo" }
    $huellaHoy = if (Test-Path $servidor) { Huella $servidor } else { "" }
    if ($huellaHoy -ne $r.Info.huella_servidor) { throw "El conector cambio despues del respaldo. Respaldar de nuevo" }
    $codigo = Instalador @()
    if ($codigo -ne 0) { throw "El instalador termino con codigo $codigo" }
    Verificar $nueva
    Anotar "INSTALADO $nueva"
}

function Revertir {
    ExigirLibre
    $r = UltimoRespaldo
    $marca = Get-Date -Format "yyyyMMdd-HHmmss"
    $apartado = Join-Path $trabajo "descartado-$marca"
    New-Item -ItemType Directory -Force $apartado | Out-Null
    if (Test-Path $datos) { Move-Item $datos (Join-Path $apartado "datos") }
    & robocopy.exe (Join-Path $r.Dir "datos") $datos /E /COPY:DAT /R:1 /W:1 /NFL /NDL /NJH /NJS /NP | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "Fallo la restauracion de datos (robocopy $LASTEXITCODE)" }
    Anotar "DATOS_RESTAURADOS $(Medir $datos)"
    foreach ($c in @(ComplementosInstalados)) {
        $destino = Join-Path $apartado ("addins\" + $c.Anio)
        New-Item -ItemType Directory -Force $destino | Out-Null
        Move-Item $c.Item.FullName $destino
    }
    $respaldoAddins = Join-Path $r.Dir "addins"
    if (Test-Path $respaldoAddins) {
        Get-ChildItem $respaldoAddins -Directory | ForEach-Object {
            $anio = Join-Path $addins $_.Name
            New-Item -ItemType Directory -Force $anio | Out-Null
            Get-ChildItem $_.FullName -Force | ForEach-Object { Copy-Item $_.FullName -Destination $anio -Recurse -Force }
        }
    }
    Anotar "COMPLEMENTOS_RESTAURADOS lo_quitado_quedo_en=$apartado"
    if ((Huella $servidor) -ne $r.Info.huella_servidor) { throw "El servidor restaurado no coincide con el respaldo" }
    Anotar "SERVIDOR_IGUAL_AL_RESPALDO"
    Verificar $anterior -Informativo
    Anotar "REVERTIDO al respaldo $($r.Dir)"
}

try {
    Anotar "INICIO fase=$Fase nueva=$nueva anterior=$anterior"
    switch ($Fase) {
        "Preparar" { Preparar }
        "DetenerConectores" { DetenerConectores }
        "Respaldar" { Respaldar }
        "Probar" { Probar }
        "Instalar" { Instalar }
        "Verificar" { if ((Test-Path $servidor) -and ((Huella $servidor) -eq (Huella (Join-Path (Paquete $nueva) "server\rvt-mcp.exe")))) { Verificar $nueva } else { Verificar $anterior -Informativo } }
        "Revertir" { Revertir }
    }
    Anotar "FIN fase=$Fase"
} catch {
    Anotar "FALLA fase=$Fase $($_.Exception.Message)"
    exit 1
}
