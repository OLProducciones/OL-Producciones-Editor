# Instalador de ol producciones editor de audio 0.4
param([string]$Dest = '', [switch]$Elevado)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName Microsoft.VisualBasic
$Nombre = 'ol producciones editor de audio'
$Origen = $PSScriptRoot
$Arq = (Get-Content (Join-Path $Origen 'arquitectura.txt') -Raw).Trim()
$EsAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
$Log = Join-Path $env:TEMP 'OL-Producciones-Editor-instalacion.log'
function Registro($t) { Add-Content -Path $Log -Value ("{0} {1}" -f (Get-Date -Format 's'), $t) }
function Aviso($texto, $icono) { [void][System.Windows.Forms.MessageBox]::Show($texto, $Nombre, 'OK', $icono) }
function Ps1Arg($t) { '"' + $t + '"' }

try {
    Registro "Inicio. Paquete de $Arq bits. Windows de 64 bits: $([Environment]::Is64BitOperatingSystem). Administrador: $EsAdmin"
    $licTxt = Get-Content (Join-Path $Origen 'LICENCIA.txt') -Raw -Encoding UTF8
    $lf = New-Object System.Windows.Forms.Form
    $lf.Text = "$Nombre - Términos de licencia"; $lf.Width = 720; $lf.Height = 600; $lf.StartPosition = 'CenterScreen'
    $tb = New-Object System.Windows.Forms.TextBox
    $tb.Multiline = $true; $tb.ReadOnly = $true; $tb.ScrollBars = 'Vertical'; $tb.Text = $licTxt; $tb.AccessibleName = 'Términos de licencia'
    $tb.Dock = 'Fill'; $tb.Select(0, 0)
    $bp = New-Object System.Windows.Forms.FlowLayoutPanel; $bp.Dock = 'Bottom'; $bp.Height = 44; $bp.FlowDirection = 'RightToLeft'
    $bc = New-Object System.Windows.Forms.Button; $bc.Text = 'Cancelar'; $bc.DialogResult = 'Cancel'
    $ba = New-Object System.Windows.Forms.Button; $ba.Text = 'Aceptar y continuar'; $ba.DialogResult = 'OK'; $ba.AutoSize = $true
    $bp.Controls.Add($bc); $bp.Controls.Add($ba)
    $lf.Controls.Add($tb); $lf.Controls.Add($bp); $lf.AcceptButton = $ba; $lf.CancelButton = $bc
    $lf.Add_Shown({ $tb.Select(0, 0); $tb.Focus() })
    if ($lf.ShowDialog() -ne 'OK') { Aviso "Instalación cancelada. No se cambió nada." 'Information'; exit 0 }
    if ($Arq -eq '64' -and -not [Environment]::Is64BitOperatingSystem) {
        Aviso "Este instalador es de 64 bits y su Windows es de 32 bits. Use el instalador de 32 bits. No se instaló nada." 'Error'
        exit 1
    }
    $pf = if ([Environment]::Is64BitOperatingSystem -and $Arq -eq '32') { ${env:ProgramFiles(x86)} } else { $env:ProgramFiles }
    if (-not $Elevado) {
        $defecto = Join-Path $pf $Nombre
        $texto = "Escriba la carpeta donde instalar $Nombre y pulse Intro. Para aceptar la carpeta estándar, solo pulse Intro. Carpeta propuesta:"
        $Dest = [Microsoft.VisualBasic.Interaction]::InputBox($texto, $Nombre, $defecto)
        if ([string]::IsNullOrWhiteSpace($Dest)) {
            Aviso "Instalación cancelada. No se cambió nada." 'Information'
            exit 0
        }
        $Dest = $Dest.Trim().Trim('"')
        if (-not [IO.Path]::IsPathRooted($Dest)) {
            Aviso "La carpeta debe ser una ruta completa, por ejemplo $defecto. No se instaló nada." 'Error'
            exit 1
        }
        $necesitaAdmin = $false
        if (-not $EsAdmin) {
            $protegidas = @($env:ProgramFiles, ${env:ProgramFiles(x86)}, $env:ProgramW6432, $env:SystemRoot) | Where-Object { $_ }
            foreach ($p0 in $protegidas) {
                if ($Dest.StartsWith($p0, [StringComparison]::OrdinalIgnoreCase)) { $necesitaAdmin = $true }
            }
        }
        if ($necesitaAdmin) {
            [void][System.Windows.Forms.MessageBox]::Show("Para instalar en $Dest Windows va a pedir permiso de administrador. Acepte el aviso cuando aparezca.", $Nombre, 'OK', 'Information')
            $args2 = '-NoProfile -ExecutionPolicy Bypass -File ' + (Ps1Arg (Join-Path $Origen 'Instalar.ps1')) + ' -Dest ' + (Ps1Arg $Dest) + ' -Elevado'
            try {
                $p = Start-Process -FilePath 'powershell.exe' -ArgumentList $args2 -Verb RunAs -Wait -PassThru -WindowStyle Hidden
            } catch {
                Aviso "No se obtuvo el permiso de administrador, así que no se instaló nada. Puede volver a ejecutar el instalador y escribir una carpeta propia, por ejemplo en su carpeta de usuario." 'Warning'
                exit 1
            }
            exit $p.ExitCode
        }
    }
    New-Item -ItemType Directory -Force -Path $Dest | Out-Null
    $Comun = $EsAdmin
    # Conservar el contenido anterior de wipes (versiones viejas lo guardaban junto al programa)
    foreach ($c in 'python', 'app') {
        if (Test-Path (Join-Path $Dest $c)) { Remove-Item -Recurse -Force (Join-Path $Dest $c) }
    }
    Copy-Item -Recurse -Force (Join-Path $Origen 'python') (Join-Path $Dest 'python')
    Copy-Item -Recurse -Force (Join-Path $Origen 'app') (Join-Path $Dest 'app')
    Registro "Archivos copiados a $Dest"

    # Prueba de arranque antes de decir que terminó
    $py = Join-Path $Dest 'python\python.exe'
    $app = Join-Path $Dest 'app'
    $prueba = & $py -c "import sys; sys.path.insert(0, sys.argv[1]); import wx, numpy, soundfile, engine, model; print('ok')" $app 2>&1
    Registro ("Prueba: " + ($prueba -join ' '))
    $probado = (($prueba -join ' ') -match 'ok$')

    # Accesos directos y atajo Control Alt O
    $w = New-Object -ComObject WScript.Shell
    if ($Comun) {
        $carpetas = @([Environment]::GetFolderPath('CommonDesktopDirectory'), [Environment]::GetFolderPath('CommonPrograms'))
    } else {
        $carpetas = @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))
    }
    foreach ($d in $carpetas) {
        $s = $w.CreateShortcut((Join-Path $d "$Nombre.lnk"))
        $s.TargetPath = Join-Path $Dest 'python\pythonw.exe'
        $s.Arguments = Ps1Arg (Join-Path $app 'app.py')
        $s.WorkingDirectory = $app
        $s.Description = $Nombre
        $s.Hotkey = 'CTRL+ALT+O'
        $s.Save()
    }
    Registro 'Accesos directos creados.'

    # Desinstalador y entrada en Aplicaciones instaladas
    $des = Join-Path $Dest 'Desinstalar.ps1'
    Copy-Item -Force (Join-Path $Origen 'Desinstalar.ps1') $des
    $Reg = if ($Comun) { 'HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\OLProduccionesEditor' } else { 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\OLProduccionesEditor' }
    New-Item -Path $Reg -Force | Out-Null
    Set-ItemProperty $Reg DisplayName $Nombre
    Set-ItemProperty $Reg DisplayVersion '0.4.4'
    Set-ItemProperty $Reg Publisher 'ol producciones'
    Set-ItemProperty $Reg InstallLocation $Dest
    Set-ItemProperty $Reg UninstallString ('powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ' + (Ps1Arg $des))
    Registro 'Desinstalador registrado.'

    if ($probado) {
        Aviso ("$Nombre se instaló correctamente en la carpeta $Dest. Hay un acceso directo llamado $Nombre en el Escritorio y en el menú Inicio, y puede abrirlo con Control Alt O. Sus ajustes y sus wipes se guardan en la carpeta $env:APPDATA\$Nombre. Para quitarlo, use Aplicaciones instaladas de Windows. Pulse Aceptar para abrir el programa.") 'Information'
        Start-Process -FilePath (Join-Path $Dest 'python\pythonw.exe') -ArgumentList (Ps1Arg (Join-Path $app 'app.py')) -WorkingDirectory $app
    } else {
        Aviso ("Se copiaron los archivos a $Dest, pero la prueba de arranque falló y el programa podría no abrir. Detalle: " + ($prueba -join ' ') + " El registro está en $Log") 'Warning'
    }
    Registro 'Terminado.'
}
catch {
    Registro ("ERROR: " + $_.Exception.Message)
    Aviso ("La instalación no se pudo completar. " + $_.Exception.Message + " El registro está en $Log") 'Error'
    exit 1
}
