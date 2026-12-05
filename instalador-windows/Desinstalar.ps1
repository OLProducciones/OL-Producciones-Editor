param([switch]$Elevado)
Add-Type -AssemblyName System.Windows.Forms
$Nombre = 'ol producciones editor de audio'
$Dest = $PSScriptRoot
$EsAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $Elevado) {
    $r = [System.Windows.Forms.MessageBox]::Show("¿Quitar $Nombre de esta computadora? Se borra la carpeta $Dest. Sus proyectos y audios guardados en otras carpetas no se borran, ni tampoco sus ajustes y wipes en $env:APPDATA\$Nombre.", $Nombre, 'YesNo', 'Question', 'Button2')
    if ($r -ne 'Yes') { exit 0 }
}
$enPF = $false
foreach ($p0 in @($env:ProgramFiles, ${env:ProgramFiles(x86)}, $env:ProgramW6432) | Where-Object { $_ }) {
    if ($Dest.StartsWith($p0, [StringComparison]::OrdinalIgnoreCase)) { $enPF = $true }
}
if ($enPF -and -not $EsAdmin) {
    try {
        $a = '-NoProfile -ExecutionPolicy Bypass -File "' + (Join-Path $Dest 'Desinstalar.ps1') + '" -Elevado'
        Start-Process powershell.exe -ArgumentList $a -Verb RunAs -WindowStyle Hidden -Wait
    } catch {
        [void][System.Windows.Forms.MessageBox]::Show("No se obtuvo el permiso de administrador. No se quitó nada.", $Nombre, 'OK', 'Warning')
    }
    exit 0
}
$dirs = @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'), [Environment]::GetFolderPath('CommonDesktopDirectory'), [Environment]::GetFolderPath('CommonPrograms'))
foreach ($d in $dirs) { Remove-Item -Force -ErrorAction SilentlyContinue (Join-Path $d "$Nombre.lnk") }
Remove-Item -Recurse -Force -ErrorAction SilentlyContinue 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\OLProduccionesEditor'
Remove-Item -Recurse -Force -ErrorAction SilentlyContinue 'HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\OLProduccionesEditor'
Start-Process -WindowStyle Hidden -FilePath 'cmd.exe' -ArgumentList ('/c ping 127.0.0.1 -n 4 >nul & rmdir /S /Q "' + $Dest + '"')
if (-not $Elevado) { [void][System.Windows.Forms.MessageBox]::Show("$Nombre se quitó.", $Nombre, 'OK', 'Information') }
