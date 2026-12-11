# Actualiza Orca en una estación Windows a una versión fija, con el instalador oficial.
# Orca está instalado por usuario: no hace falta permiso de administrador.
# Uso, desde PowerShell normal:
#   .\actualizar-orca.ps1             # prepara: descarga y comprueba, no instala
#   .\actualizar-orca.ps1 -Instalar   # prepara y deja la instalación corriendo fuera de Orca
# La instalación cierra Orca, instala en silencio y lo vuelve a abrir. Las terminales y los
# agentes siguen en su sesión: el proceso de las terminales no se reinicia (comprobado el 4-dic).
# No usa el actualizador interno de Orca ni fija la carpeta: el instalador toma la carpeta
# registrada en Windows, y al final se comprueba que Orca no quedó en una carpeta temporal.
# El resultado queda en C:\ProgramData\UONDR-obs\actualizar-orca.log
# (o en %LOCALAPPDATA%\UONDR-obs\ si esa carpeta no admite escritura).
param(
    [switch]$Instalar,
    [switch]$Ejecutar   # uso interno: lo llama la tarea programada
)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

$version = "1.4.290"
$sha512 = "+WrtUYLYt6ST7LcQmnhVMkJYr9OQRB9QpG4WW0iB3CVpqDQDUuWZgzTw5iCAPu7rt1WnQPM06IQ2TJ6/TYitDA=="
$tamano = 218587792
$url = "https://github.com/stablyai/orca/releases/download/v$version/orca-windows-setup.exe"
$tarea = "UONDR-actualizar-orca"
$carpeta = Join-Path $env:LOCALAPPDATA "UONDR-obs\orca-$version"
$instalador = Join-Path $carpeta "orca-windows-setup.exe"

$dirLog = "C:\ProgramData\UONDR-obs"
try {
    New-Item -ItemType Directory -Force $dirLog | Out-Null
    $prueba = Join-Path $dirLog ".prueba-escritura"
    Set-Content -Path $prueba -Value "x"; Remove-Item $prueba
} catch {
    $dirLog = Join-Path $env:LOCALAPPDATA "UONDR-obs"
    New-Item -ItemType Directory -Force $dirLog | Out-Null
}
$log = Join-Path $dirLog "actualizar-orca.log"

function Anotar([string]$t) {
    $linea = (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + " " + $t
    Add-Content -Path $log -Value $linea -Encoding UTF8
    Write-Host $linea   # Write-Host: no se mezcla con lo que devuelven las funciones
}

function Registro {
    $claves = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*", "HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*"
    Get-ItemProperty $claves -ErrorAction SilentlyContinue |
        Where-Object { $_.DisplayName -match "^Orca( |$)" } | Select-Object -First 1
}

function CarpetaInstalada {
    $r = Registro
    if ($r -and $r.InstallLocation) { return $r.InstallLocation.TrimEnd("\") }
    return (Join-Path $env:LOCALAPPDATA "Programs\orca")
}

function VersionDe([string]$exe) {
    if (-not (Test-Path $exe)) { return "" }
    return (Get-Item $exe).VersionInfo.ProductVersion
}

function ProcesosOrca([string]$dir) {
    Get-Process -Name "Orca" -ErrorAction SilentlyContinue |
        Where-Object { $_.Path -and $_.Path.StartsWith($dir, [System.StringComparison]::OrdinalIgnoreCase) }
}

function Sha512Base64([string]$ruta) {
    $hex = (Get-FileHash $ruta -Algorithm SHA512).Hash
    $bytes = for ($i = 0; $i -lt $hex.Length; $i += 2) { [Convert]::ToByte($hex.Substring($i, 2), 16) }
    return [Convert]::ToBase64String([byte[]]$bytes)
}

function InstaladorCorrecto {
    if (-not (Test-Path $instalador)) { return $false }
    if ((Get-Item $instalador).Length -ne $tamano) { return $false }
    return ((Sha512Base64 $instalador) -eq $sha512)
}

function Preparar {
    $dir = CarpetaInstalada
    $exe = Join-Path $dir "Orca.exe"
    $actual = VersionDe $exe
    Anotar "CARPETA $dir"
    Anotar "VERSION_ACTUAL $actual"
    if ($actual -like "$version*") { Anotar "YA_AL_DIA"; return $false }
    if (Get-Process -Name "3dsmaxbatch" -ErrorAction SilentlyContinue) {
        throw "Hay un 3dsmaxbatch corriendo. Se espera a que termine."
    }
    New-Item -ItemType Directory -Force $carpeta | Out-Null
    if (InstaladorCorrecto) {
        Anotar "INSTALADOR_YA_DESCARGADO"
    } else {
        $parcial = "$instalador.parcial"
        Remove-Item $parcial, $instalador -ErrorAction SilentlyContinue
        Anotar "DESCARGA_INICIO $url"
        & curl.exe -L --fail --silent --show-error --retry 3 -o $parcial $url
        if ($LASTEXITCODE -ne 0) { throw "Fallo la descarga (curl $LASTEXITCODE)" }
        Move-Item $parcial $instalador
        if (-not (InstaladorCorrecto)) { throw "El instalador no coincide con la huella oficial de la $version" }
    }
    Anotar "HUELLA_SHA512_OK tamano=$tamano"
    $firma = Get-AuthenticodeSignature $instalador
    if ($firma.Status -ne "Valid") { throw "Firma digital del instalador no valida: $($firma.Status)" }
    $firmaActual = Get-AuthenticodeSignature $exe
    Anotar "FIRMA_OK $($firma.SignerCertificate.Subject)"
    if ($firmaActual.SignerCertificate -and $firmaActual.SignerCertificate.Subject -ne $firma.SignerCertificate.Subject) {
        Anotar "AVISO_FIRMANTE_DISTINTO actual=$($firmaActual.SignerCertificate.Subject)"
    }
    Anotar "LISTO_PARA_INSTALAR"
    return $true
}

function Programar {
    $accion = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$PSCommandPath`" -Ejecutar"
    $quien = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
    $ajustes = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Minutes 30) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
    Register-ScheduledTask -TaskName $tarea -Action $accion -Principal $quien -Settings $ajustes -Force | Out-Null
    Start-ScheduledTask -TaskName $tarea
    Anotar "PROGRAMADA: en unos segundos Orca se cierra, se instala la $version y se vuelve a abrir"
}

function AbrirOrca([string]$exe) {
    # Se abre a traves del escritorio del usuario, fuera de la tarea programada.
    Start-Process -FilePath "explorer.exe" -ArgumentList "`"$exe`""
}

function EjecutarInstalacion {
    Start-Sleep -Seconds 10
    $dir = CarpetaInstalada
    $exe = Join-Path $dir "Orca.exe"
    Anotar "EJECUTAR inicio carpeta=$dir version=$(VersionDe $exe)"
    if (-not (InstaladorCorrecto)) { throw "El instalador cambio despues de comprobarlo" }

    foreach ($p in ProcesosOrca $dir) { try { [void]$p.CloseMainWindow() } catch {} }
    for ($i = 0; $i -lt 15 -and (ProcesosOrca $dir); $i++) { Start-Sleep -Seconds 1 }
    $quedan = @(ProcesosOrca $dir)
    if ($quedan.Count -gt 0) { $quedan | Stop-Process -Force -ErrorAction SilentlyContinue; Start-Sleep -Seconds 3 }
    Anotar "ORCA_CERRADO procesos_forzados=$($quedan.Count)"

    $info = New-Object System.Diagnostics.ProcessStartInfo
    $info.FileName = $instalador
    $info.Arguments = "--updated /S"
    $info.UseShellExecute = $false
    $proc = [System.Diagnostics.Process]::Start($info)
    if (-not $proc.WaitForExit(900000)) { throw "El instalador no termino en 15 minutos" }
    Anotar "INSTALADOR_TERMINO codigo=$($proc.ExitCode)"

    $dir = CarpetaInstalada
    $exe = Join-Path $dir "Orca.exe"
    $nueva = VersionDe $exe
    $r = Registro
    Anotar "DESPUES carpeta=$dir version=$nueva registro=$($r.DisplayVersion)"
    if ($dir -match "\\Temp\\|\\ns[^\\]*\.tmp") { throw "Orca quedo registrado en una carpeta temporal: $dir" }
    if ($proc.ExitCode -ne 0) { throw "El instalador termino con codigo $($proc.ExitCode)" }
    if ($nueva -notlike "$version*") { throw "La version instalada es $nueva, no $version" }

    AbrirOrca $exe
    for ($i = 0; $i -lt 60 -and -not (ProcesosOrca $dir); $i++) { Start-Sleep -Seconds 1 }
    if (-not (ProcesosOrca $dir)) { throw "Orca no volvio a abrir" }
    Anotar "FIN_OK version=$nueva Orca abierto"
}

try {
    if ($Ejecutar) {
        try {
            EjecutarInstalacion
        } catch {
            Anotar "FALLA $($_.Exception.Message)"
            $exe = Join-Path (CarpetaInstalada) "Orca.exe"
            if ((Test-Path $exe) -and -not (ProcesosOrca (CarpetaInstalada))) { AbrirOrca $exe; Anotar "ORCA_REABIERTO version=$(VersionDe $exe)" }
        } finally {
            Unregister-ScheduledTask -TaskName $tarea -Confirm:$false -ErrorAction SilentlyContinue
        }
        exit 0
    }
    Anotar "INICIO version_objetivo=$version instalar=$Instalar"
    $hayQueInstalar = Preparar
    if ($Instalar -and $hayQueInstalar) { Programar }
    Anotar "FIN_PREPARAR"
} catch {
    Anotar "FALLA $($_.Exception.Message)"
    exit 1
}
