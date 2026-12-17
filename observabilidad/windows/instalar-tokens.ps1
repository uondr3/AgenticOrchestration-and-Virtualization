#Requires -RunAsAdministrator
<#
  Activa el conteo de tokens de Claude Code en una estación Windows.

  - windows_exporter suma el colector "textfile", que lee archivos .prom de
    C:\ProgramData\UONDR-obs\textfile. Solo cambian los parámetros del servicio;
    el anterior queda escrito en el registro de instalación.
  - Copia tokens.ps1 a C:\ProgramData\UONDR-obs y crea la tarea programada
    "UONDR tokens" para la cuenta del arquitecto: arranca con Windows y se revisa
    cada 5 min; si ya corre, no abre otra. Corre sin ventana y con prioridad mínima.
  - La cuenta del arquitecto puede escribir en la carpeta textfile; nadie más,
    aparte de administradores y el sistema.

  No requiere cerrar Revit ni 3ds Max. No abre puertos nuevos.

  Para actualizar tokens.ps1 se vuelve a correr igual: detiene la tarea y la arranca con el nuevo.
  Desde esta versión la cuenta también puede reemplazar tokens.ps1 sin administrador y cerrar
  su proceso; la tarea lo vuelve a abrir en menos de 5 min.

  Uso, en PowerShell como administrador, con tokens.ps1 en la misma carpeta:
    .\instalar-tokens.ps1 -Cuenta <cuenta de Windows del arquitecto>
  Deshacer:
    .\instalar-tokens.ps1 -Cuenta <cuenta> -Deshacer
  Registro: C:\ProgramData\UONDR-obs\tokens.log
#>
param(
  [Parameter(Mandatory = $true)][string]$Cuenta,
  [switch]$Deshacer,
  [string]$Base = "C:\ProgramData\UONDR-obs",
  [string]$Tarea = "UONDR tokens"
)
$ErrorActionPreference = "Stop"
$textfile = Join-Path $Base "textfile"
$log = Join-Path $Base "tokens.log"
$servicio = "HKLM:\SYSTEM\CurrentControlSet\Services\windows_exporter"
New-Item -ItemType Directory -Force $Base | Out-Null

function Anotar($texto) {
  $l = "{0:yyyy-MM-dd HH:mm:ss} {1}" -f (Get-Date), ($texto -replace [regex]::Escape($Cuenta), "<cuenta>")
  Write-Host $l
  Add-Content -Path $log -Value $l -Encoding UTF8
}

function Reiniciar-Exporter {
  Restart-Service windows_exporter
  Start-Sleep 5
  Anotar ("servicio: " + (Get-Service windows_exporter).Status)
}

try {
  Anotar ("==> " + $(if ($Deshacer) { "Deshacer" } else { "Aplicar" }))
  $ruta = (Get-ItemProperty $servicio).ImagePath
  Anotar "parámetros antes: $ruta"

  if ($Deshacer) {
    Unregister-ScheduledTask -TaskName $Tarea -Confirm:$false -ErrorAction SilentlyContinue
    Anotar "tarea quitada"
    $nueva = $ruta -replace ",textfile", "" -replace '\s*--collector\.textfile\.directories="[^"]*"', ""
    if ($nueva -ne $ruta) {
      Set-ItemProperty $servicio -Name ImagePath -Value $nueva
      Anotar "parámetros después: $nueva"
      Reiniciar-Exporter
    }
    Remove-Item (Join-Path $textfile "uondr_tokens.prom*") -ErrorAction SilentlyContinue
    Anotar "listo. Los totales guardados de la cuenta quedan en su LOCALAPPDATA\UONDR-obs"
    return
  }

  # 1. Carpeta textfile: escribe la cuenta del arquitecto
  New-Item -ItemType Directory -Force $textfile | Out-Null
  $acl = Get-Acl $textfile
  $regla = New-Object Security.AccessControl.FileSystemAccessRule($Cuenta, "Modify", "ContainerInherit, ObjectInherit", "None", "Allow")
  $acl.AddAccessRule($regla)
  Set-Acl $textfile $acl
  Anotar "carpeta textfile lista, con permiso de escritura para la cuenta"

  # 2. Script del contador
  $origen = Join-Path $PSScriptRoot "tokens.ps1"
  if (-not (Test-Path $origen)) { throw "Falta tokens.ps1 junto a este script" }
  $destino = Join-Path $Base "tokens.ps1"
  Copy-Item $origen $destino -Force
  Anotar ("tokens.ps1 copiado · SHA-256 " + (Get-FileHash $destino -Algorithm SHA256).Hash.ToLower())
  # La cuenta puede reemplazar el script sin ventana de administrador. No gana permisos:
  # la tarea corre con esa misma cuenta, sin privilegios.
  $acl = Get-Acl $destino
  $acl.AddAccessRule((New-Object Security.AccessControl.FileSystemAccessRule($Cuenta, "Modify", "Allow")))
  Set-Acl $destino $acl

  # 3. windows_exporter con el colector textfile
  if ($ruta -notmatch "textfile") {
    if ($ruta -notmatch "--collectors\.enabled\s+(\S+)") { throw "No encontré --collectors.enabled en los parámetros del servicio" }
    $nueva = $ruta -replace "(--collectors\.enabled\s+)(\S+)", '$1$2,textfile'
    $nueva = "$nueva --collector.textfile.directories=`"$textfile`""
    Set-ItemProperty $servicio -Name ImagePath -Value $nueva
    Anotar "parámetros después: $nueva"
    Reiniciar-Exporter
  } else {
    Anotar "el colector textfile ya estaba activo"
  }
  $m = (Invoke-WebRequest "http://127.0.0.1:9182/metrics" -UseBasicParsing).Content -split "`n"
  Anotar ("métricas textfile: " + ($m | Where-Object { $_ -match "^windows_textfile" }).Count)

  # 4. Tarea programada para la cuenta del arquitecto, sin ventana.
  #    Si ya corre, se detiene para que arranque con el tokens.ps1 nuevo.
  if (Get-ScheduledTask -TaskName $Tarea -ErrorAction SilentlyContinue) {
    Stop-ScheduledTask -TaskName $Tarea -ErrorAction SilentlyContinue
    Anotar "tarea anterior detenida"
  }
  $accion = New-ScheduledTaskAction -Execute "powershell.exe" `
    -Argument "-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$destino`" -Bucle"
  $repetir = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) `
    -RepetitionInterval (New-TimeSpan -Minutes 5) -RepetitionDuration (New-TimeSpan -Days 3650)
  $arranque = New-ScheduledTaskTrigger -AtStartup
  $principal = New-ScheduledTaskPrincipal -UserId $Cuenta -LogonType S4U -RunLevel Limited
  $ajustes = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan) `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -Priority 7
  Register-ScheduledTask -TaskName $Tarea -Action $accion -Trigger @($repetir, $arranque) -Principal $principal `
    -Settings $ajustes -Description "UONDR: cuenta los tokens de Claude Code (solo números de uso) para Prometheus" -Force | Out-Null
  Start-ScheduledTask -TaskName $Tarea
  Start-Sleep 3
  Anotar ("tarea: " + (Get-ScheduledTask -TaskName $Tarea).State)
  Anotar "listo. La primera lectura tarda unos minutos; después lee solo lo nuevo"
} catch {
  Anotar "ERROR: $($_.Exception.Message)"
  throw
}
