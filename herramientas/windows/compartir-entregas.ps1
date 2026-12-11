# Deja oficial la carpeta de entregas de la estación Revit para que la Mac la monte, como en la estación 3ds Max.
# Sustituye el envío suelto por Taildrop. La carpeta y su recurso compartido ya existen; este script:
#   - usa la cuenta del arquitecto, que ya tiene contraseña (no se crea otra cuenta);
#   - en el recurso compartido quita "Everyone", da acceso de cambio solo a esa cuenta y activa el cifrado;
#   - si la cuenta no puede escribir en la carpeta, le da permiso de modificar ahí;
#   - abre el puerto 445 solo para la red de Tailscale (100.64.0.0/10) y solo en su adaptador.
# Uso, una fase a la vez:
#   .\compartir-entregas.ps1 -Fase Revisar  -Carpeta <ruta> -Recurso <nombre> -Cuenta <usuario>   # estado; no cambia nada
#   .\compartir-entregas.ps1 -Fase Aplicar  -Carpeta <ruta> -Recurso <nombre> -Cuenta <usuario>   # como administrador
#   .\compartir-entregas.ps1 -Fase Deshacer -Carpeta <ruta> -Recurso <nombre> -Cuenta <usuario>   # como administrador
# La ruta, el recurso y la cuenta reales viven en privado/, no en el repo.
# Ninguna contraseña pasa por este script.
# El resultado queda en C:\ProgramData\UONDR-obs\compartir-entregas.log
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("Revisar", "Aplicar", "Deshacer")]
    [string]$Fase,
    [Parameter(Mandatory = $true)] [string]$Carpeta,
    [Parameter(Mandatory = $true)] [string]$Recurso,
    [Parameter(Mandatory = $true)] [string]$Cuenta
)
$ErrorActionPreference = "Stop"

$cuenta = $Cuenta
$carpeta = $Carpeta
$recurso = $Recurso
$regla = "UONDR entregas - SMB solo Tailscale"
$redTailscale = "100.64.0.0/10"

$dirLog = "C:\ProgramData\UONDR-obs"
try {
    New-Item -ItemType Directory -Force $dirLog | Out-Null
    $prueba = Join-Path $dirLog ".prueba-escritura"
    Set-Content -Path $prueba -Value "x"; Remove-Item $prueba
} catch {
    $dirLog = Join-Path $env:LOCALAPPDATA "UONDR-obs"
    New-Item -ItemType Directory -Force $dirLog | Out-Null
}
$log = Join-Path $dirLog "compartir-entregas.log"

function Anotar([string]$t) {
    $linea = (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + " " + $t
    Add-Content -Path $log -Value $linea -Encoding UTF8
    Write-Host $linea
}

function ExigirAdministrador {
    $yo = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
    if (-not $yo.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw "Esta fase necesita permiso de administrador"
    }
}

function EsTodos([string]$nombre) { $nombre -match "^(Everyone|Todos)$" }

function CuentaPuedeEscribir {
    foreach ($r in (Get-Acl $carpeta).Access) {
        $quien = [string]$r.IdentityReference
        if ($r.AccessControlType -eq "Allow" -and ($quien -eq $cuenta -or $quien -like "*\$cuenta") -and
            ($r.FileSystemRights -match "FullControl|Modify")) { return $true }
    }
    return $false
}

function Estado {
    Anotar "Estado:"
    Anotar ("  carpeta: " + (Test-Path $carpeta) + " · para-mac: " + (Test-Path "$carpeta\para-mac") +
            " · para-estacion: " + (Test-Path "$carpeta\para-estacion"))
    $u = Get-LocalUser -Name $cuenta -ErrorAction SilentlyContinue
    if ($u) {
        $admin = $false
        try { $admin = [bool](Get-LocalGroupMember -SID "S-1-5-32-544" | Where-Object { $_.Name -like "*\$cuenta" }) } catch { }
        Anotar ("  cuenta: activa " + $u.Enabled + " · tipo " + $u.PrincipalSource + " · pide contraseña " + $u.PasswordRequired +
                " · contraseña puesta " + $u.PasswordLastSet + " · administrador " + $admin)
    } else {
        Anotar "  cuenta: no existe"
    }
    $filtro = (Get-ItemProperty "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System" -Name LocalAccountTokenFilterPolicy -ErrorAction SilentlyContinue).LocalAccountTokenFilterPolicy
    Anotar ("  acceso remoto de administrador para cuentas locales (LocalAccountTokenFilterPolicy): " + $(if ($filtro -eq 1) { "ABIERTO" } else { "cerrado" }))
    $s = Get-SmbShare -Name $recurso -ErrorAction SilentlyContinue
    if ($s) {
        Anotar ("  recurso: ruta igual a la carpeta " + ($s.Path -eq $carpeta) + " · cifrado " + $s.EncryptData)
        foreach ($a in Get-SmbShareAccess -Name $recurso) {
            $n = $a.AccountName; if ($n -like "*\$cuenta") { $n = "<cuenta>" }
            Anotar ("    acceso: " + $n + " " + $a.AccessControlType + " " + $a.AccessRight)
        }
    } else {
        Anotar "  recurso: no existe"
    }
    if (Test-Path $carpeta) { Anotar ("  la cuenta puede escribir en la carpeta: " + (CuentaPuedeEscribir)) }
    $f = Get-NetFirewallRule -DisplayName $regla -ErrorAction SilentlyContinue
    if ($f) {
        $dir = ($f | Get-NetFirewallAddressFilter).RemoteAddress -join ","
        $int = ($f | Get-NetFirewallInterfaceFilter).InterfaceAlias -join ","
        Anotar ("  regla de firewall: activa " + $f.Enabled + " · desde " + $dir + " · adaptador " + $int)
    } else {
        Anotar "  regla de firewall: no existe"
    }
    $otras = @(Get-NetFirewallPortFilter -Protocol TCP -ErrorAction SilentlyContinue |
        Where-Object { $_.LocalPort -contains "445" } | Get-NetFirewallRule |
        Where-Object { $_.Enabled -eq "True" -and $_.Direction -eq "Inbound" -and $_.Action -eq "Allow" -and $_.DisplayName -ne $regla })
    Anotar ("  otras reglas que abren el 445: " + $otras.Count)
}

function Aplicar {
    ExigirAdministrador
    if (-not (Get-SmbShare -Name $recurso -ErrorAction SilentlyContinue)) { throw "No existe el recurso compartido" }
    $u = Get-LocalUser -Name $cuenta -ErrorAction SilentlyContinue
    if (-not $u) { throw "No existe la cuenta local indicada" }
    if (-not $u.Enabled) { throw "La cuenta está desactivada" }
    Anotar "== Aplicar · antes"
    Estado
    Anotar ("  ntfs antes (SDDL): " + (Get-Acl $carpeta).Sddl)

    foreach ($sub in "para-mac", "para-estacion") { New-Item -ItemType Directory -Force (Join-Path $carpeta $sub) | Out-Null }

    if (CuentaPuedeEscribir) {
        Anotar "NTFS: la cuenta ya puede escribir en la carpeta; no se cambia"
    } else {
        $acl = Get-Acl $carpeta
        $acl.AddAccessRule((New-Object Security.AccessControl.FileSystemAccessRule($cuenta, "Modify",
            "ContainerInherit,ObjectInherit", "None", "Allow")))
        Set-Acl -Path $carpeta -AclObject $acl
        Anotar "NTFS: permiso de modificar para la cuenta en la carpeta"
    }

    Grant-SmbShareAccess -Name $recurso -AccountName "$env:COMPUTERNAME\$cuenta" -AccessRight Change -Force | Out-Null
    foreach ($a in Get-SmbShareAccess -Name $recurso) {
        if (EsTodos $a.AccountName) { Revoke-SmbShareAccess -Name $recurso -AccountName $a.AccountName -Force | Out-Null }
    }
    Set-SmbShare -Name $recurso -EncryptData $true -Force
    Anotar "Recurso: acceso de cambio para la cuenta, sin Everyone, con cifrado"

    Get-NetFirewallRule -DisplayName $regla -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    $p = @{ DisplayName = $regla; Direction = "Inbound"; Protocol = "TCP"; LocalPort = 445
            RemoteAddress = $redTailscale; Action = "Allow"; Profile = "Any"
            Description = "Carpeta de entregas para la Mac coordinadora. Solo Tailscale" }
    if (Get-NetAdapter -Name "Tailscale" -ErrorAction SilentlyContinue) { $p.InterfaceAlias = "Tailscale" }
    New-NetFirewallRule @p | Out-Null
    Anotar "Firewall: 445 abierto solo desde $redTailscale"

    Anotar "== Aplicar · después"
    Estado
    Anotar "LISTO. La Mac ya puede montar el recurso con la cuenta del arquitecto"
}

function Deshacer {
    ExigirAdministrador
    Anotar "== Deshacer · antes"
    Estado
    Get-NetFirewallRule -DisplayName $regla -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    if (Get-SmbShare -Name $recurso -ErrorAction SilentlyContinue) {
        Revoke-SmbShareAccess -Name $recurso -AccountName "$env:COMPUTERNAME\$cuenta" -Force -ErrorAction SilentlyContinue | Out-Null
        Grant-SmbShareAccess -Name $recurso -AccountName "Everyone" -AccessRight Full -Force | Out-Null
        Set-SmbShare -Name $recurso -EncryptData $false -Force
    }
    Anotar "== Deshacer · después"
    Estado
    Anotar "LISTO. Recurso y firewall como antes de Aplicar; la cuenta y los archivos no se tocaron. Si Aplicar cambió NTFS, el SDDL anterior está en este log"
}

try {
    Anotar "== compartir-entregas · fase $Fase"
    switch ($Fase) {
        "Revisar" {
            Estado
            Anotar "Revisar no cambia nada. Aplicar daría acceso solo a la cuenta, con cifrado, y abriría el 445 solo a Tailscale"
        }
        "Aplicar" { Aplicar }
        "Deshacer" { Deshacer }
    }
} catch {
    Anotar ("ERROR: " + $_.Exception.Message)
    exit 1
}
