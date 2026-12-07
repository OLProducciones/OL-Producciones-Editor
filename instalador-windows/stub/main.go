package main

import (
	"archive/zip"
	"bytes"
	_ "embed"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"syscall"
	"time"
	"unsafe"
)

//go:embed payload.zip
var payload []byte

const nombre = "ol producciones editor de audio"
const version = "0.7.41"

var (
	user32   = syscall.NewLazyDLL("user32.dll")
	shell32  = syscall.NewLazyDLL("shell32.dll")
	msgBox   = user32.NewProc("MessageBoxW")
	findWin  = user32.NewProc("FindWindowW")
	postMsg  = user32.NewProc("PostMessageW")
	isAdmin  = shell32.NewProc("IsUserAnAdmin")
	shellExe = shell32.NewProc("ShellExecuteW")
	logf     *os.File
)

func u16(s string) *uint16 { p, _ := syscall.UTF16PtrFromString(s); return p }

func caja(texto string, flags uintptr) int {
	r, _, _ := msgBox.Call(0, uintptr(unsafe.Pointer(u16(texto))), uintptr(unsafe.Pointer(u16(nombre))), flags|0x10000|0x40000)
	return int(r)
}

func reg(f string, a ...interface{}) {
	if logf != nil {
		fmt.Fprintf(logf, "%s %s\r\n", time.Now().Format("2006-01-02T15:04:05"), fmt.Sprintf(f, a...))
	}
}

func oculto(nombreExe string, args ...string) ([]byte, error) {
	c := exec.Command(nombreExe, args...)
	c.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: 0x08000000}
	return c.CombinedOutput()
}

func fallo(msg string) {
	reg("ERROR: %s", msg)
	caja("La instalación no se pudo completar. "+msg+" El registro está en "+logPath(), 0x10)
	os.Exit(1)
}

func logPath() string { return filepath.Join(os.TempDir(), "OL-Producciones-Editor-instalacion.log") }

func destinoAnterior() string {
	for _, k := range []string{`HKLM\Software\Microsoft\Windows\CurrentVersion\Uninstall\OLProduccionesEditor`, `HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\OLProduccionesEditor`} {
		out, err := oculto("reg.exe", "query", k, "/v", "InstallLocation")
		if err != nil {
			continue
		}
		for _, l := range strings.Split(string(out), "\n") {
			if i := strings.Index(l, "REG_SZ"); i >= 0 {
				return strings.TrimSpace(l[i+6:])
			}
		}
	}
	return ""
}

func main() {
	logf, _ = os.OpenFile(logPath(), os.O_APPEND|os.O_CREATE|os.O_WRONLY, 0o644)
	defer func() {
		if r := recover(); r != nil {
			fallo(fmt.Sprint(r))
		}
	}()
	runtime.LockOSThread()
	silencioso := false
	elevado := false
	dest := ""
	for _, a := range os.Args[1:] {
		switch {
		case a == "/silencioso":
			silencioso = true
		case a == "/elevado":
			elevado = true
		case strings.HasPrefix(a, "/dest="):
			dest = a[6:]
		}
	}
	flag := filepath.Join(os.TempDir(), "olp_silencioso.flag")
	if _, err := os.Stat(flag); err == nil {
		os.Remove(flag)
		silencioso = true
		if !elevado {
			time.Sleep(3 * time.Second) // da tiempo a cerrar el programa anterior
		}
	}
	adm, _, _ := isAdmin.Call()
	esAdmin := adm != 0
	reg("Inicio. Administrador: %v. Silencioso: %v. Elevado: %v. Args: %v", esAdmin, silencioso, elevado, os.Args[1:])

	zr, err := zip.NewReader(bytes.NewReader(payload), int64(len(payload)))
	if err != nil {
		fallo("El instalador está dañado (" + err.Error() + "). Descárguelo de nuevo.")
	}
	if silencioso && dest == "" {
		dest = destinoAnterior()
		if dest == "" {
			silencioso = false
		}
	}
	if !silencioso && !elevado {
		lic := ""
		for _, f := range zr.File {
			if f.Name == "LICENCIA.txt" {
				rc, _ := f.Open()
				b, _ := io.ReadAll(rc)
				rc.Close()
				lic = string(b)
			}
		}
		t := "Bienvenido a la instalación de " + nombre + " " + version + ", creado por Osvaldo Luis Ortiz Martínez.\n\nTÉRMINOS DE LICENCIA:\n\n" + strings.TrimSpace(lic) + "\n\n¿Aceptas los términos y quieres instalar? Sí para instalar, No para cancelar."
		if caja(t, 0x24) != 6 {
			reg("Cancelado por el usuario")
			return
		}
	}
	pf := os.Getenv("ProgramFiles")
	if pf == "" {
		pf = `C:\Program Files`
	}
	if dest == "" {
		dest = filepath.Join(pf, nombre)
	}
	if !esAdmin && !elevado {
		args := "/elevado /dest=\"" + dest + "\""
		if silencioso {
			args += " /silencioso"
		}
		exe, _ := os.Executable()
		r, _, _ := shellExe.Call(0, uintptr(unsafe.Pointer(u16("runas"))), uintptr(unsafe.Pointer(u16(exe))), uintptr(unsafe.Pointer(u16(args))), 0, 1)
		if r > 32 {
			reg("Relanzado con permisos de administrador")
			return
		}
		reg("No se obtuvo administrador (código %d); se instala solo para el usuario", r)
		la := os.Getenv("LOCALAPPDATA")
		dest = filepath.Join(la, "Programs", nombre)
		if !silencioso {
			caja("No se obtuvo el permiso de administrador. Se instalará solo para su usuario en "+dest+".", 0x40)
		}
	}
	comun := esAdmin
	if !silencioso {
		go caja("Instalando "+nombre+". Espere, esto tarda menos de un minuto. No cierre esta ventana: se cierra sola.", 0x40)
		time.Sleep(300 * time.Millisecond)
	}
	cands := []string{dest}
	for _, b := range []string{filepath.Join(os.Getenv("LOCALAPPDATA"), "Programs"), os.Getenv("APPDATA"), os.Getenv("USERPROFILE"), os.TempDir()} {
		if b != "" && b != "Programs" {
			cands = append(cands, filepath.Join(b, nombre))
		}
	}
	elegido := ""
	for _, c := range cands {
		if err := os.MkdirAll(c, 0o755); err != nil {
			reg("Carpeta %s no sirve: %v", c, err)
			continue
		}
		t := filepath.Join(c, ".prueba")
		if err := os.WriteFile(t, []byte("x"), 0o644); err != nil {
			reg("Carpeta %s no es escribible: %v", c, err)
			continue
		}
		os.Remove(t)
		elegido = c
		break
	}
	if elegido == "" {
		cerrarInicio()
		fallo("No se encontró ninguna carpeta donde se pueda instalar.")
	}
	if elegido != dest {
		reg("Se usa la carpeta alternativa %s", elegido)
		dest = elegido
		comun = false
	}
	reg("Destino: %s", dest)
	for _, c := range []string{"python", "app"} {
		limpiarCarpeta(filepath.Join(dest, c))
	}
	for _, f := range zr.File {
		d := filepath.Join(dest, filepath.FromSlash(f.Name))
		if !strings.HasPrefix(d, dest+string(os.PathSeparator)) {
			continue
		}
		if f.FileInfo().IsDir() {
			os.MkdirAll(d, 0o755)
			continue
		}
		os.MkdirAll(filepath.Dir(d), 0o755)
		rc, err := f.Open()
		if err != nil {
			cerrarInicio()
			fallo("Error leyendo " + f.Name + ": " + err.Error())
		}
		out, err := os.Create(d)
		if err != nil {
			cerrarInicio()
			fallo("No se pudo escribir " + d + ": " + err.Error())
		}
		_, err = io.Copy(out, rc)
		out.Close()
		rc.Close()
		if err != nil {
			cerrarInicio()
			fallo("Error copiando " + f.Name + ": " + err.Error())
		}
	}
	reg("Archivos copiados")
	py := filepath.Join(dest, "python", "python.exe")
	app := filepath.Join(dest, "app")
	prueba, perr := oculto(py, "-c", "import sys; sys.path.insert(0, sys.argv[1]); import wx, numpy, soundfile, engine, model; print('ok')", app)
	ps := strings.TrimSpace(string(prueba))
	reg("Prueba: %s (%v)", ps, perr)
	probado := perr == nil && strings.HasSuffix(ps, "ok")

	var accesoRuta string
	var aerr error
	{
		dId, pId := &fDesktop, &fPrograms
		if comun {
			dId, pId = &fPubDesktop, &fPubPrograms
		}
		for i, id := range []*syscall.GUID{dId, pId} {
			c, e := carpetaConocida(id)
			if e != nil {
				aerr = e
				reg("Carpeta de accesos: %v", e)
				continue
			}
			l := filepath.Join(c, nombre+".lnk")
			if e := crearAcceso(l, filepath.Join(dest, "python", "pythonw.exe"), `"`+filepath.Join(dest, "app", "app.py")+`"`, filepath.Join(dest, "app"), nombre, 0x064F); e != nil {
				aerr = e
				reg("Acceso %s falló: %v", l, e)
				continue
			}
			reg("Acceso creado: %s", l)
			if i == 0 {
				accesoRuta = l
			}
		}
	}
	accesoOK := accesoRuta != ""
	reg("Accesos listos: %v (%v)", accesoOK, aerr)
	raiz := `HKCU`
	if comun {
		raiz = `HKLM`
	}
	k := raiz + `\Software\Microsoft\Windows\CurrentVersion\Uninstall\OLProduccionesEditor`
	des := filepath.Join(dest, "desinstalar.exe")
	for _, kv := range [][2]string{{"DisplayName", nombre}, {"DisplayVersion", version}, {"Publisher", "ol producciones"}, {"InstallLocation", dest},
		{"UninstallString", `"` + des + `"`}} {
		o, e := oculto("reg.exe", "add", k, "/v", kv[0], "/t", "REG_SZ", "/d", kv[1], "/f")
		if e != nil {
			reg("reg add %s falló: %s", kv[0], string(o))
		}
	}
	reg("Registro hecho")
	cerrarInicio()
	if probado {
		if !silencioso {
			t := nombre + " se instaló correctamente en la carpeta " + dest + "."
			if accesoOK {
				t += " Hay un acceso directo en el Escritorio y en el menú Inicio, y puede abrirlo con Control Alt O."
			} else {
				t += " No se pudieron crear los accesos directos; abra el programa desde python\\pythonw.exe en esa carpeta."
			}
			t += " Sus ajustes y sus wipes se guardan en " + os.Getenv("APPDATA") + "\\" + nombre + ". Para quitarlo, use Aplicaciones instaladas de Windows. Pulse Aceptar para abrir el programa."
			caja(t, 0x40)
		}
		if accesoOK && accesoRuta != "" {
			exec.Command("explorer.exe", accesoRuta).Start()
		} else {
			c := exec.Command(filepath.Join(dest, "python", "pythonw.exe"), filepath.Join(app, "app.py"))
			c.Dir = app
			c.Start()
		}
	} else {
		caja("Se copiaron los archivos a "+dest+", pero la prueba de arranque falló y el programa podría no abrir. Detalle: "+ps+" El registro está en "+logPath(), 0x30)
	}
	reg("Terminado")
}

func cerrarInicio() {
	h, _, _ := findWin.Call(0, uintptr(unsafe.Pointer(u16(nombre))))
	if h == 0 {
		h, _, _ = findWin.Call(uintptr(unsafe.Pointer(u16("#32770"))), uintptr(unsafe.Pointer(u16(nombre))))
	}
	if h != 0 {
		postMsg.Call(h, 0x10, 0, 0)
		time.Sleep(200 * time.Millisecond)
	}
}

// limpiarCarpeta borra lo anterior. Si un archivo esta en uso (el editor abierto),
// Windows no deja borrarlo pero si renombrarlo: se aparta y se borra mas tarde.
func limpiarCarpeta(raiz string) {
	var dirs []string
	filepath.Walk(raiz, func(p string, info os.FileInfo, err error) error {
		if err != nil || info == nil {
			return nil
		}
		if info.IsDir() {
			dirs = append(dirs, p)
			return nil
		}
		if err := os.Remove(p); err != nil {
			n := fmt.Sprintf("%s.viejo%d", p, time.Now().UnixNano())
			if err2 := os.Rename(p, n); err2 != nil {
				reg("No se pudo apartar %s: %v", p, err2)
			} else {
				reg("En uso, apartado: %s", p)
			}
		}
		return nil
	})
	for i := len(dirs) - 1; i >= 0; i-- {
		os.Remove(dirs[i])
	}
}
