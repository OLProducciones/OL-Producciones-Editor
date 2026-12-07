package main

import (
	"errors"
	"syscall"
	"unsafe"
)

var (
	ole32     = syscall.NewLazyDLL("ole32.dll")
	coInit    = ole32.NewProc("CoInitializeEx")
	coCreate  = ole32.NewProc("CoCreateInstance")
	coFree    = ole32.NewProc("CoTaskMemFree")
	shKnown   = syscall.NewLazyDLL("shell32.dll").NewProc("SHGetKnownFolderPath")
	clsidLink = syscall.GUID{Data1: 0x00021401, Data4: [8]byte{0xC0, 0, 0, 0, 0, 0, 0, 0x46}}
	iidLinkW  = syscall.GUID{Data1: 0x000214F9, Data4: [8]byte{0xC0, 0, 0, 0, 0, 0, 0, 0x46}}
	iidPFile  = syscall.GUID{Data1: 0x0000010B, Data4: [8]byte{0xC0, 0, 0, 0, 0, 0, 0, 0x46}}

	fDesktop     = syscall.GUID{Data1: 0xB4BFCC3A, Data2: 0xDB2C, Data3: 0x424C, Data4: [8]byte{0xB0, 0x29, 0x7F, 0xE9, 0x9A, 0x87, 0xC6, 0x41}}
	fPrograms    = syscall.GUID{Data1: 0xA77F5D77, Data2: 0x2E2B, Data3: 0x44C3, Data4: [8]byte{0xA6, 0xA2, 0xAB, 0xA6, 0x01, 0x05, 0x4A, 0x51}}
	fPubDesktop  = syscall.GUID{Data1: 0xC4AA340D, Data2: 0xF20F, Data3: 0x4863, Data4: [8]byte{0xAF, 0xEF, 0xF8, 0x7E, 0xF8, 0x7E, 0xF8, 0xE6}}
	fPubPrograms = syscall.GUID{Data1: 0x0139D44E, Data2: 0x6AFE, Data3: 0x49F2, Data4: [8]byte{0x86, 0x90, 0x3D, 0xAF, 0xCA, 0xE6, 0xFF, 0xB8}}
)

func init() {
	// GUID de Public Desktop: C4AA340D-F20F-4863-AFEF-F87EF2E6BA25
	fPubDesktop.Data4 = [8]byte{0xAF, 0xEF, 0xF8, 0x7E, 0xF2, 0xE6, 0xBA, 0x25}
}

func carpetaConocida(id *syscall.GUID) (string, error) {
	var p *uint16
	hr, _, _ := shKnown.Call(uintptr(unsafe.Pointer(id)), 0, 0, uintptr(unsafe.Pointer(&p)))
	if hr != 0 || p == nil {
		return "", errors.New("SHGetKnownFolderPath falló")
	}
	defer coFree.Call(uintptr(unsafe.Pointer(p)))
	return syscall.UTF16ToString((*[1 << 16]uint16)(unsafe.Pointer(p))[:]), nil
}

func vt(obj uintptr, idx int) uintptr {
	tabla := *(*uintptr)(unsafe.Pointer(obj))
	return *(*uintptr)(unsafe.Pointer(tabla + uintptr(idx)*unsafe.Sizeof(uintptr(0))))
}

func llamar(obj uintptr, idx int, args ...uintptr) uintptr {
	a := append([]uintptr{obj}, args...)
	r, _, _ := syscall.SyscallN(vt(obj, idx), a...)
	return r
}

// crearAcceso crea un .lnk con IShellLinkW, sin scripts.
func crearAcceso(ruta, destino, argumentos, carpetaTrabajo, descripcion string, tecla uint16) error {
	coInit.Call(0, 2)
	var obj uintptr
	hr, _, _ := coCreate.Call(uintptr(unsafe.Pointer(&clsidLink)), 0, 1|4, uintptr(unsafe.Pointer(&iidLinkW)), uintptr(unsafe.Pointer(&obj)))
	if hr != 0 || obj == 0 {
		return errors.New("CoCreateInstance falló")
	}
	defer llamar(obj, 2)
	if llamar(obj, 20, uintptr(unsafe.Pointer(u16(destino)))) != 0 {
		return errors.New("SetPath falló")
	}
	llamar(obj, 11, uintptr(unsafe.Pointer(u16(argumentos))))
	llamar(obj, 9, uintptr(unsafe.Pointer(u16(carpetaTrabajo))))
	llamar(obj, 7, uintptr(unsafe.Pointer(u16(descripcion))))
	if tecla != 0 {
		llamar(obj, 13, uintptr(tecla))
	}
	var pf uintptr
	if llamar(obj, 0, uintptr(unsafe.Pointer(&iidPFile)), uintptr(unsafe.Pointer(&pf))) != 0 || pf == 0 {
		return errors.New("IPersistFile no disponible")
	}
	defer llamar(pf, 2)
	if llamar(pf, 6, uintptr(unsafe.Pointer(u16(ruta))), 1) != 0 {
		return errors.New("no se pudo guardar el acceso directo " + ruta)
	}
	return nil
}
