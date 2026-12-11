# Deja oficial la carpeta de entregas de la estación Revit para que la Mac la monte, como en la estación 3ds Max.
# Sustituye el envío suelto por Taildrop. La carpeta y su recurso compartido ya existen; este script:
#   - crea la cuenta local "uondr-entregas", con contraseña, sin grupos (no puede iniciar sesión en la PC)
#     y oculta de la pantalla de inicio. El usuario del arquitecto no cambia;
#   - le da permiso de modificar solo en la carpeta de entregas;
#   - en el recurso compartido quita "Everyone", da acceso de cambio solo a esa cuenta y activa el cifrado;
#   - abre el puerto 445 solo para la red de Tailscale (100.64.0.0/10) y solo en su adaptador.
# Uso, una fase a la vez:
#   .\compartir-entregas.ps1 -Fase Revisar  -Carpeta <ruta> -Recurso <nombre>   # estado y plan; no cambia nada
#   .\compartir-entregas.ps1 -Fase Aplicar  -Carpeta <ruta> -Recurso <nombre>   # como administrador; pide la contraseña
#   .\compartir-entregas.ps1 -Fase Deshacer -Carpeta <ruta> -Recurso <nombre>   # como administrador; vuelve todo atrás
# La ruta y el nombre reales del recurso compartido viven en privado/, no en el repo.
# La contraseña la escribe el arquitecto en la ventana; no se guarda en ningún archivo ni sale de la PC.
# El resultado queda en C:\ProgramData\UONDR-obs\compartir-entregas.log
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("Revisar", "Aplicar", "Deshacer")]
    [string]$Fase,
    [Parameter(Mandatory = $true)] [string]$Carpeta,
    [Parameter(Mandatory = $true)] [string]$Recurso
)
$ErrorActionPreference = "Stop"

$cuenta = "uondr-entregas"
$carpeta = $Carpeta
$recurso = $Recurso
$regla = "UONDR entregas - SMB solo Tailscale"
$redTailscale = "100.64.0.0/10"
$ocultas = "HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon\SpecialAccounts\UserList"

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

function Estado {
    Anotar "Estado:"
    Anotar ("  carpeta " + $carpeta + ": " + (Test-Path $carpeta) + " · para-mac: " + (Test-Path "$carpeta\para-mac") +
            " · para-estacion: " + (Test-Path "$carpeta\para-estacion"))
    $u = Get-LocalUser -Name $cuenta -ErrorAction SilentlyContinue
    if ($u) {
        $grupos = @()
        foreach ($g in Get-LocalGroup) {
            try {
                if (Get-LocalGroupMember -Group $g -ErrorAction Stop | Where-Object { $_.Name -like "*\$cuenta" }) { $grupos += $g.Name }
            } catch { }
        }
        Anotar ("  cuenta " + $cuenta + ": activa " + $u.Enabled + " · grupos: " + ($(if ($grupos) { $grupos -join ", " } else { "ninguno" })))
    } else {
        Anotar "  cuenta ${cuenta}: no existe"
    }
    $oculta = (Get-ItemProperty -Path $ocultas -Name $cuenta -ErrorAction SilentlyContinue).$cuenta
    Anotar ("  oculta en la pantalla de inicio: " + ($oculta -eq 0))
    $s = Get-SmbShare -Name $recurso -ErrorAction SilentlyContinue
    if ($s) {
        Anotar ("  recurso " + $recurso + ": ruta " + $s.Path + " · cifrado " + $s.EncryptData)
        foreach ($a in Get-SmbShareAccess -Name $recurso) {
            Anotar ("    acceso: " + $a.AccountName + " " + $a.AccessControlType + " " + $a.AccessRight)
        }
    } else {
        Anotar "  recurso ${recurso}: no existe"
    }
    if (Test-Path $carpeta) {
        foreach ($r in (Get-Acl $carpeta).Access) {
            Anotar ("    ntfs: " + $r.IdentityReference + " " + $r.FileSystemRights + " " + $r.AccessControlType + " heredado " + $r.IsInherited)
        }
    }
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

function LeerContrasena {
    $p1 = Read-Host "Contraseña nueva para $cuenta (12 caracteres o más; no se ve al escribir)" -AsSecureString
    $p2 = Read-Host "Escríbela otra vez" -AsSecureString
    $b1 = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($p1)
    $b2 = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($p2)
    try {
        $t1 = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($b1)
        $t2 = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($b2)
        if ($t1 -ne $t2) { throw "Las dos contraseñas no coinciden. No se cambió nada" }
        if ($t1.Length -lt 12) { throw "La contraseña tiene menos de 12 caracteres. No se cambió nada" }
    } finally {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($b1)
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($b2)
        $t1 = $null; $t2 = $null
    }
    return $p1
}

function Aplicar {
    ExigirAdministrador
    if (-not (Get-SmbShare -Name $recurso -ErrorAction SilentlyContinue)) { throw "No existe el recurso $recurso" }
    Anotar "== Aplicar · antes"
    Estado
    Anotar ("  ntfs antes (SDDL): " + (Get-Acl $carpeta).Sddl)

    foreach ($sub in "para-mac", "para-estacion") { New-Item -ItemType Directory -Force (Join-Path $carpeta $sub) | Out-Null }

    if (Get-LocalUser -Name $cuenta -ErrorAction SilentlyContinue) {
        Anotar "La cuenta $cuenta ya existe: se deja su contraseña como está"
    } else {
        $clave = LeerContrasena
        New-LocalUser -Name $cuenta -Password $clave -Description "Solo para la carpeta de entregas, desde la Mac" `
            -PasswordNeverExpires -UserMayNotChangePassword -AccountNeverExpires | Out-Null
        $clave = $null
        Anotar "Cuenta $cuenta creada, sin grupos"
    }

    if (-not (Test-Path $ocultas)) { New-Item -Path $ocultas -Force | Out-Null }
    New-ItemProperty -Path $ocultas -Name $cuenta -PropertyType DWord -Value 0 -Force | Out-Null
    Anotar "Cuenta oculta en la pantalla de inicio"

    $acl = Get-Acl $carpeta
    $acl.AddAccessRule((New-Object Security.AccessControl.FileSystemAccessRule($cuenta, "Modify",
        "ContainerInherit,ObjectInherit", "None", "Allow")))
    Set-Acl -Path $carpeta -AclObject $acl
    Anotar "Permiso de modificar para $cuenta en $carpeta"

    Grant-SmbShareAccess -Name $recurso -AccountName "$env:COMPUTERNAME\$cuenta" -AccessRight Change -Force | Out-Null
    foreach ($a in Get-SmbShareAccess -Name $recurso) {
        if (EsTodos $a.AccountName) { Revoke-SmbShareAccess -Name $recurso -AccountName $a.AccountName -Force | Out-Null }
    }
    Set-SmbShare -Name $recurso -EncryptData $true -Force
    Anotar "Recurso: acceso de cambio para $cuenta, sin Everyone, con cifrado"

    Get-NetFirewallRule -DisplayName $regla -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    $p = @{ DisplayName = $regla; Direction = "Inbound"; Protocol = "TCP"; LocalPort = 445
            RemoteAddress = $redTailscale; Action = "Allow"; Profile = "Any"
            Description = "Carpeta de entregas para la Mac coordinadora. Solo Tailscale" }
    if (Get-NetAdapter -Name "Tailscale" -ErrorAction SilentlyContinue) { $p.InterfaceAlias = "Tailscale" }
    New-NetFirewallRule @p | Out-Null
    Anotar "Firewall: 445 abierto solo desde $redTailscale"

    Anotar "== Aplicar · después"
    Estado
    Anotar "LISTO. La Mac ya puede montar \\$env:COMPUTERNAME\$recurso con la cuenta $cuenta"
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
    if (Test-Path $carpeta) {
        $acl = Get-Acl $carpeta
        $acl.PurgeAccessRules((New-Object Security.Principal.NTAccount($cuenta)))
        Set-Acl -Path $carpeta -AclObject $acl
    }
    Remove-ItemProperty -Path $ocultas -Name $cuenta -ErrorAction SilentlyContinue
    if (Get-LocalUser -Name $cuenta -ErrorAction SilentlyContinue) { Remove-LocalUser -Name $cuenta }
    Anotar "== Deshacer · después"
    Estado
    Anotar "LISTO. Todo como antes de Aplicar; los archivos de la carpeta no se tocaron"
}

try {
    Anotar "== compartir-entregas · fase $Fase"
    switch ($Fase) {
        "Revisar" {
            Estado
            Anotar "Revisar no cambia nada. Aplicar crearía la cuenta, daría permisos solo a ella y abriría el 445 solo a Tailscale"
        }
        "Aplicar" { Aplicar }
        "Deshacer" { Deshacer }
    }
} catch {
    Anotar ("ERROR: " + $_.Exception.Message)
    exit 1
}
