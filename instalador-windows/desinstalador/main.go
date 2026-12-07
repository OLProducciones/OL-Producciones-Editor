package main

import (
	"os"
	"os/exec"
	"path/filepath"
	"syscall"
	"unsafe"
)

const nombre = "ol producciones editor de audio"

var msgBox = syscall.NewLazyDLL("user32.dll").NewProc("MessageBoxW")

func u16(s string) *uint16 { p, _ := syscall.UTF16PtrFromString(s); return p }

func caja(t string, f uintptr) int {
	r, _, _ := msgBox.Call(0, uintptr(unsafe.Pointer(u16(t))), uintptr(unsafe.Pointer(u16(nombre))), f|0x10000|0x40000)
	return int(r)
}

func oculto(n string, a ...string) error {
	c := exec.Command(n, a...)
	c.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: 0x08000000}
	return c.Run()
}

func main() {
	exe, _ := os.Executable()
	dest := filepath.Dir(exe)
	if caja("¿Quitar "+nombre+" de esta computadora? Se borra la carpeta "+dest+". Sus proyectos y audios guardados en otras carpetas no se borran, ni sus ajustes y wipes.", 0x124) != 6 {
		return
	}
	for _, id := range []*syscall.GUID{&fDesktop, &fPrograms, &fPubDesktop, &fPubPrograms} {
		if c, err := carpetaConocida(id); err == nil {
			os.Remove(filepath.Join(c, nombre+".lnk"))
		}
	}
	for _, r := range []string{"HKCU", "HKLM"} {
		oculto("reg.exe", "delete", r+`\Software\Microsoft\Windows\CurrentVersion\Uninstall\OLProduccionesEditor`, "/f")
	}
	// borra la carpeta cuando este programa ya cerró (copia temporal de cmd)
	exec.Command("cmd.exe", "/c", "ping 127.0.0.1 -n 4 >nul & rmdir /S /Q \""+dest+"\"").Start()
	caja(nombre+" se quitó.", 0x40)
}
