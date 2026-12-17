<#
  Cuenta los tokens de Claude Code usados en esta estación, por día, semana y mes,
  y los deja en un archivo .prom que windows_exporter publica para Prometheus.

  - Lee los registros de chat de la cuenta (%USERPROFILE%\.claude\projects y los
    perfiles de Orca), incluidos los de subagentes. De cada respuesta toma solo los
    números de uso ("usage"), nunca el contenido.
  - Cada respuesta se cuenta una vez: clave (message.id, requestId).
  - Con -Bucle se queda corriendo y cada 5 min lee solo lo nuevo de cada archivo.
    Prioridad mínima: no le quita procesador a Revit ni a 3ds Max.
  - Claude Code borra los registros a los 30 días. Los totales por día se guardan en
    %LOCALAPPDATA%\UONDR-obs\tokens-diarios.json y nunca bajan.

  Tipos: nuevos = entrada + salida + escritura de caché; salida; cache_leida.
  Por modelo: familia (Opus, Fable, Sonnet, Haiku), para hoy, 7 días, semana y mes.
  La Mac hace lo mismo con observabilidad/mac/eventos/tokens.py.

  Lo instala observabilidad/windows/instalar-tokens.ps1 como tarea programada.
  Prueba a mano, sin instalar nada:
    .\tokens.ps1 -Salida $env:TEMP
#>
param(
  [switch]$Bucle,
  [int]$Cada = 300,
  [string]$Salida = "C:\ProgramData\UONDR-obs\textfile",
  [string]$Almacen = (Join-Path $env:LOCALAPPDATA "UONDR-obs\tokens-diarios.json")
)
$ErrorActionPreference = "Stop"
try { [Diagnostics.Process]::GetCurrentProcess().PriorityClass = "Idle" } catch {}

$Tipos = "nuevos", "salida", "cache_leida"
$Leido = @{}     # archivo -> bytes ya leídos
$Vistos = @{}    # clave -> @(día, familia, nuevos, salida, cache_leida)
$Dias = @{}      # día -> [long[]] de los registros que existen
$Modelos = @{}   # día -> @{ familia = [long[]] }
$Guardado = @{}  # día -> @{ tipo = total; modelos = @{ familia = [long[]] } }, nunca baja
$Familias = "opus", "fable", "sonnet", "haiku"

$reId = [regex]'"id":"(msg_[^"]+)"'
$reReq = [regex]'"requestId":"([^"]+)"'
$reHora = [regex]'"timestamp":"([^"]+)"'
$reModelo = [regex]'"model":"([^"]+)"'
$reCampo = @{}
foreach ($c in "input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens") {
  $reCampo[$c] = [regex]('"' + $c + '":(\d+)')
}

function Leer-Almacen {
  if (Test-Path $Almacen) {
    $j = Get-Content $Almacen -Raw -Encoding UTF8 | ConvertFrom-Json
    foreach ($p in $j.PSObject.Properties) {
      $h = @{}; foreach ($t in $Tipos) { $h[$t] = [long]$p.Value.$t }
      if ($p.Value.modelos) {
        $h.modelos = @{}
        foreach ($m in $p.Value.modelos.PSObject.Properties) { $h.modelos[$m.Name] = [long[]]@($m.Value) }
      }
      $script:Guardado[$p.Name] = $h
    }
  }
}

function Raices {
  $r = @(Join-Path $env:USERPROFILE ".claude\projects")
  $r += @(Get-ChildItem (Join-Path $env:APPDATA "orca\claude-profiles\*\home\projects") -Directory -ErrorAction SilentlyContinue |
          ForEach-Object { $_.FullName })
  $r | Where-Object { Test-Path $_ }
}

function Familia([string]$modelo) {
  $m = $modelo.ToLowerInvariant()
  foreach ($f in $Familias) { if ($m.Contains($f)) { return $f.Substring(0, 1).ToUpper() + $f.Substring(1) } }
  "Otro"
}

function Numero($bloque, $campo) {
  $m = $reCampo[$campo].Match($bloque)
  if ($m.Success) { [long]$m.Groups[1].Value } else { [long]0 }
}

function Sumar([string]$linea) {
  if ($linea.IndexOf('"type":"assistant"', [StringComparison]::Ordinal) -lt 0) { return }
  $i = $linea.LastIndexOf('"usage":{', [StringComparison]::Ordinal)      # message.usage va después del contenido
  $id = $reId.Match($linea); $req = $reReq.Match($linea)
  $horas = $reHora.Matches($linea)
  if ($i -lt 0 -or -not $id.Success -or $horas.Count -eq 0) { return }
  $modelo = $reModelo.Match($linea)          # message.model es la primera clave del mensaje
  if ($modelo.Success -and $modelo.Groups[1].Value -eq "<synthetic>") { return }
  $fam = if ($modelo.Success) { Familia $modelo.Groups[1].Value } else { "Otro" }
  # Solo el bloque de uso principal: antes de su detalle por iteración
  $bloque = $linea.Substring($i, [Math]::Min(700, $linea.Length - $i))
  $corte = $bloque.IndexOf('"iterations"', [StringComparison]::Ordinal); if ($corte -gt 0) { $bloque = $bloque.Substring(0, $corte) }
  $entrada = Numero $bloque "input_tokens"; $sal = Numero $bloque "output_tokens"
  $escrita = Numero $bloque "cache_creation_input_tokens"; $leida = Numero $bloque "cache_read_input_tokens"
  $valores = [long[]]@(($entrada + $sal + $escrita), $sal, $leida)
  $dia = ([DateTime]::Parse($horas[$horas.Count - 1].Groups[1].Value, [Globalization.CultureInfo]::InvariantCulture,
          [Globalization.DateTimeStyles]::AdjustToUniversal -bor [Globalization.DateTimeStyles]::AssumeUniversal)).ToLocalTime().ToString("yyyy-MM-dd")
  $clave = $id.Groups[1].Value + "|" + $req.Groups[1].Value
  # La misma respuesta aparece en varias líneas; la última trae la salida completa
  $delta = $valores
  if ($Vistos.ContainsKey($clave)) {
    $previo = $Vistos[$clave]; $dia = $previo[0]; $fam = $previo[1]
    $nuevo = [long[]]@(0, 0, 0); $delta = [long[]]@(0, 0, 0)
    for ($k = 0; $k -lt 3; $k++) { $nuevo[$k] = [Math]::Max($previo[$k + 2], $valores[$k]); $delta[$k] = $nuevo[$k] - $previo[$k + 2] }
    $valores = $nuevo
  }
  $Vistos[$clave] = @($dia, $fam, $valores[0], $valores[1], $valores[2])
  if (-not $Dias.ContainsKey($dia)) { $Dias[$dia] = [long[]]@(0, 0, 0) }
  if (-not $Modelos.ContainsKey($dia)) { $Modelos[$dia] = @{} }
  if (-not $Modelos[$dia].ContainsKey($fam)) { $Modelos[$dia][$fam] = [long[]]@(0, 0, 0) }
  for ($k = 0; $k -lt 3; $k++) { $Dias[$dia][$k] += $delta[$k]; $Modelos[$dia][$fam][$k] += $delta[$k] }
}

function Leer-Nuevo {
  foreach ($raiz in Raices) {
    foreach ($f in Get-ChildItem $raiz -Recurse -Filter *.jsonl -File -ErrorAction SilentlyContinue) {
      $desde = 0; if ($Leido.ContainsKey($f.FullName)) { $desde = $Leido[$f.FullName] }
      if ($f.Length -lt $desde) { $desde = 0 }        # el archivo se reescribió
      if ($f.Length -eq $desde) { continue }
      try {
        $fs = [IO.File]::Open($f.FullName, "Open", "Read", "ReadWrite, Delete")
      } catch { continue }
      try {
        [void]$fs.Seek($desde, "Begin")
        $buf = New-Object byte[] (16MB)
        $resto = New-Object IO.MemoryStream
        $pos = $desde
        while (($n = $fs.Read($buf, 0, $buf.Length)) -gt 0) {
          $resto.Write($buf, 0, $n)
          $bytes = $resto.ToArray()
          $fin = [Array]::LastIndexOf($bytes, [byte]10) + 1   # la última línea puede ir a medias
          if ($fin -gt 0) {
            $texto = [Text.Encoding]::UTF8.GetString($bytes, 0, $fin)
            foreach ($linea in $texto.Split("`n")) {
              if ($linea.IndexOf('"usage"', [StringComparison]::Ordinal) -ge 0) { Sumar $linea }
            }
            $pos += $fin
          }
          $resto = New-Object IO.MemoryStream
          $resto.Write($bytes, $fin, $bytes.Length - $fin)
        }
        $Leido[$f.FullName] = $pos
      } finally { $fs.Dispose() }
    }
  }
}

function Guardar {
  $cambio = $false
  foreach ($dia in @($Dias.Keys)) {
    if (-not $Guardado.ContainsKey($dia)) { $Guardado[$dia] = @{ nuevos = 0L; salida = 0L; cache_leida = 0L } }
    for ($k = 0; $k -lt 3; $k++) {
      $t = $Tipos[$k]
      if ($Dias[$dia][$k] -gt $Guardado[$dia][$t]) { $Guardado[$dia][$t] = $Dias[$dia][$k]; $cambio = $true }
    }
    if ($Modelos.ContainsKey($dia)) {
      if (-not $Guardado[$dia].ContainsKey("modelos")) { $Guardado[$dia].modelos = @{} }
      foreach ($fam in @($Modelos[$dia].Keys)) {
        if (-not $Guardado[$dia].modelos.ContainsKey($fam)) { $Guardado[$dia].modelos[$fam] = [long[]]@(0, 0, 0) }
        for ($k = 0; $k -lt 3; $k++) {
          if ($Modelos[$dia][$fam][$k] -gt $Guardado[$dia].modelos[$fam][$k]) { $Guardado[$dia].modelos[$fam][$k] = $Modelos[$dia][$fam][$k]; $cambio = $true }
        }
      }
    }
  }
  if ($cambio) {
    New-Item -ItemType Directory -Force (Split-Path $Almacen) | Out-Null
    $ordenado = [ordered]@{}
    foreach ($d in ($Guardado.Keys | Sort-Object)) { $ordenado[$d] = $Guardado[$d] }
    [IO.File]::WriteAllText("$Almacen.tmp", ($ordenado | ConvertTo-Json -Depth 5), (New-Object Text.UTF8Encoding $false))
    Move-Item "$Almacen.tmp" $Almacen -Force
  }
}

function Publicar {
  $hoy = (Get-Date).Date
  $lunes = $hoy.AddDays(-(([int]$hoy.DayOfWeek + 6) % 7))
  $dia = @{}; $semana = @{}; $mes = @{}
  for ($i = 0; $i -lt 35; $i++) { $dia[$hoy.AddDays(-$i).ToString("yyyy-MM-dd")] = [long[]]@(0, 0, 0) }
  for ($i = 0; $i -lt 10; $i++) { $semana[$lunes.AddDays(-7 * $i).ToString("yyyy-MM-dd")] = [long[]]@(0, 0, 0) }
  for ($i = 0; $i -lt 12; $i++) { $mes[$hoy.AddMonths(-$i).ToString("yyyy-MM")] = [long[]]@(0, 0, 0) }
  foreach ($d in $Guardado.Keys) {
    $f = [DateTime]::ParseExact($d, "yyyy-MM-dd", $null)
    $s = $f.AddDays(-(([int]$f.DayOfWeek + 6) % 7)).ToString("yyyy-MM-dd")
    $m = $d.Substring(0, 7)
    for ($k = 0; $k -lt 3; $k++) {
      $v = $Guardado[$d][$Tipos[$k]]
      if ($dia.ContainsKey($d)) { $dia[$d][$k] += $v }
      if ($semana.ContainsKey($s)) { $semana[$s][$k] += $v }
      if ($mes.ContainsKey($m)) { $mes[$m][$k] += $v }
    }
  }
  $l = New-Object Collections.Generic.List[string]
  foreach ($g in @(@("dia", $dia, "Tokens de Claude Code por dia (nuevos = entrada + salida + escritura de cache)."),
                   @("semana", $semana, "Tokens de Claude Code por semana; semana = su lunes."),
                   @("mes", $mes, "Tokens de Claude Code por mes."))) {
    $l.Add("# HELP uondr_tokens_$($g[0]) $($g[2])"); $l.Add("# TYPE uondr_tokens_$($g[0]) gauge")
    foreach ($llave in ($g[1].Keys | Sort-Object)) {
      for ($k = 0; $k -lt 3; $k++) { $l.Add("uondr_tokens_$($g[0]){tipo=`"$($Tipos[$k])`",$($g[0])=`"$llave`"} $($g[1][$llave][$k])") }
    }
  }
  # Periodos en curso; 7d = hoy y los 6 días anteriores (ventana móvil)
  $f = "yyyy-MM-dd"; $hasta = $hoy.ToString($f)
  $rangos = [ordered]@{ hoy = $hasta; "7d" = $hoy.AddDays(-6).ToString($f); semana = $lunes.ToString($f); mes = $hoy.ToString("yyyy-MM-01") }
  $l.Add("# HELP uondr_tokens_periodo Tokens de Claude Code de hoy, de los ultimos 7 dias, de la semana y del mes.")
  $l.Add("# TYPE uondr_tokens_periodo gauge")
  $porModelo = New-Object Collections.Generic.List[string]
  foreach ($p in $rangos.Keys) {
    $tot = [long[]]@(0, 0, 0); $mods = @{}
    foreach ($d in $Guardado.Keys) {
      if ($d -ge $rangos[$p] -and $d -le $hasta) {
        for ($k = 0; $k -lt 3; $k++) { $tot[$k] += $Guardado[$d][$Tipos[$k]] }
        if ($Guardado[$d].ContainsKey("modelos")) {
          foreach ($fam in $Guardado[$d].modelos.Keys) {
            if (-not $mods.ContainsKey($fam)) { $mods[$fam] = [long[]]@(0, 0, 0) }
            for ($k = 0; $k -lt 3; $k++) { $mods[$fam][$k] += $Guardado[$d].modelos[$fam][$k] }
          }
        }
      }
    }
    for ($k = 0; $k -lt 3; $k++) { $l.Add("uondr_tokens_periodo{tipo=`"$($Tipos[$k])`",periodo=`"$p`"} $($tot[$k])") }
    if ($p -ne "hoy") {
      foreach ($fam in ($mods.Keys | Sort-Object)) {
        for ($k = 0; $k -lt 3; $k++) { $porModelo.Add("uondr_tokens_modelo{tipo=`"$($Tipos[$k])`",modelo=`"$fam`",periodo=`"$p`"} $($mods[$fam][$k])") }
      }
    }
  }
  $l.Add("# HELP uondr_tokens_modelo Tokens de Claude Code por familia de modelo y periodo.")
  $l.Add("# TYPE uondr_tokens_modelo gauge")
  foreach ($x in $porModelo) { $l.Add($x) }
  $l.Add("# HELP uondr_tokens_lectura_hora Hora (unix) de la ultima lectura de los registros.")
  $l.Add("# TYPE uondr_tokens_lectura_hora gauge")
  $l.Add("uondr_tokens_lectura_hora $([DateTimeOffset]::UtcNow.ToUnixTimeSeconds())")
  New-Item -ItemType Directory -Force $Salida | Out-Null
  $destino = Join-Path $Salida "uondr_tokens.prom"
  # Sin BOM y con saltos LF; se escribe aparte y se mueve para que nunca se lea a medias
  [IO.File]::WriteAllText("$destino.tmp", (($l -join "`n") + "`n"), (New-Object Text.UTF8Encoding $false))
  Move-Item "$destino.tmp" $destino -Force
}

Leer-Almacen
do {
  $t0 = Get-Date
  try {
    Leer-Nuevo
    Guardar
    Publicar
    if (-not $Bucle) {
      "{0} archivos, {1} respuestas, {2:N1} s · {3}" -f $Leido.Count, $Vistos.Count, ((Get-Date) - $t0).TotalSeconds, (Join-Path $Salida "uondr_tokens.prom")
    }
  } catch {
    if (-not $Bucle) { throw }
  }
  if ($Bucle) { Start-Sleep -Seconds $Cada }
} while ($Bucle)
