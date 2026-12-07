"""ol producciones editor de audio - editor de audio multipista accesible para Windows.
Funciona con NVDA, JAWS y Narrator. Todo se maneja con teclado y menús."""
import os
import collections
import time
import wx
import numpy as np
import engine as E
import model as M

try:
    import sounddevice as sd
except Exception:
    sd = None
import sys
import subprocess
import threading
import json
import re
import webbrowser
import urllib.request

_SALIDA = None
if sys.platform == "darwin":
    class _VoiceOver:
        """Habla con VoiceOver en Mac; si no está activo, usa la voz del sistema."""
        def speak(self, texto, interrupt=True):
            t = texto.replace("\\", " ").replace('"', " ")
            subprocess.Popen(["osascript", "-e",
                              'tell application "VoiceOver" to output "%s"' % t],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    _SALIDA = _VoiceOver()
else:
    try:
        import accessible_output2.outputs.auto as _ao
        _SALIDA = _ao.Auto()
    except Exception:
        _SALIDA = None

_NVDA = None
_ERR_VOZ = []


def _cargar_nvda():
    """Habla con NVDA directamente por su biblioteca de control, sin depender de accessible_output2."""
    global _NVDA
    if sys.platform != "win32":
        return
    import ctypes
    nombre = "nvdaControllerClient64.dll" if ctypes.sizeof(ctypes.c_void_p) == 8 else "nvdaControllerClient32.dll"
    rutas = []
    for base in list(sys.path):
        rutas.append(os.path.join(base, "accessible_output2", "lib", nombre))
    rutas.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), nombre))
    for r in rutas:
        if os.path.isfile(r):
            try:
                lib = ctypes.WinDLL(r)
                lib.nvdaController_speakText.argtypes = [ctypes.c_wchar_p]
                _NVDA = lib
                return
            except Exception as ex:
                _ERR_VOZ.append("%s: %s" % (r, ex))
    _ERR_VOZ.append("no se encontró " + nombre)


try:
    _cargar_nvda()
except Exception as _ex:
    _ERR_VOZ.append(str(_ex))


def _hablar_nvda(msg):
    if _NVDA is None:
        return False
    try:
        if _NVDA.nvdaController_testIfRunning() != 0:
            return False
        _NVDA.nvdaController_cancelSpeech()
        return _NVDA.nvdaController_speakText(msg) == 0
    except Exception as ex:
        _ERR_VOZ.append(str(ex))
        return False

_NVDA_CACHE = [0.0, False]
_VOZ_PS = [None]


def _nvda_en_marcha():
    """NVDA está en marcha si su puente responde o si existe el proceso nvda.exe (se recuerda 3 segundos)."""
    if _NVDA is not None:
        try:
            if _NVDA.nvdaController_testIfRunning() == 0:
                return True
        except Exception:
            pass
    if sys.platform != "win32":
        return False
    ahora = time.time()
    if ahora - _NVDA_CACHE[0] < 3.0:
        return _NVDA_CACHE[1]
    r = False
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq nvda.exe", "/NH"], capture_output=True,
                             text=True, timeout=5, creationflags=0x08000000).stdout
        r = "nvda.exe" in out.lower()
    except Exception:
        r = False
    _NVDA_CACHE[0], _NVDA_CACHE[1] = ahora, r
    return r


def _hablar_respaldo(msg):
    """Voz de respaldo de Windows (System.Speech), solo cuando NVDA no está en marcha."""
    if sys.platform != "win32":
        return False
    try:
        p = _VOZ_PS[0]
        if p is None or p.poll() is not None:
            script = ("[Console]::InputEncoding=[Text.Encoding]::UTF8;"
                      "Add-Type -AssemblyName System.Speech;"
                      "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
                      "while(($l=[Console]::In.ReadLine()) -ne $null){$s.SpeakAsyncCancelAll();$null=$s.SpeakAsync($l)}")
            p = subprocess.Popen(["powershell", "-NoProfile", "-NoLogo", "-NonInteractive", "-Command", script],
                                 stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 creationflags=0x08000000)
            _VOZ_PS[0] = p
        p.stdin.write((msg.replace("\r", " ").replace("\n", " ") + "\n").encode("utf-8"))
        p.stdin.flush()
        return True
    except Exception as ex:
        _ERR_VOZ.append(str(ex))
        _VOZ_PS[0] = None
        return False


NOMBRE = "ol producciones editor de audio"
VERSION = "0.7.41"
REPO = "OLProducciones/OL-Producciones-Editor"
T = E.tiempo_txt


def carpeta_datos():
    """Ajustes y wipes del usuario: carpeta propia, escribible aunque el programa esté en Archivos de programa."""
    if sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support")
    else:
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    d = os.path.join(base, NOMBRE)
    try:
        viejo = os.path.join(base, "OL Producciones Editor")
        if os.path.isdir(viejo) and not os.path.isdir(d) and os.path.normcase(viejo) != os.path.normcase(d):
            import shutil
            shutil.copytree(viejo, d)
        os.makedirs(d, exist_ok=True)
    except Exception:
        d = os.path.dirname(os.path.abspath(__file__))
    return d



TEMAS = {
    "oscuro": dict(fondo="#16181d", carril="#1e2128", carril_sel="#272c36", texto="#e8eaf0",
                   regla="#2a2e38", rejilla="#303541", cursor="#ffffff", marca="#ffd166",
                   panel="#1b1e24", lista_bg="#1e2128", lista_fg="#e8eaf0"),
    "claro": dict(fondo="#f4f5f8", carril="#ffffff", carril_sel="#e6ecf7", texto="#1a1c22",
                  regla="#dfe3ea", rejilla="#d3d8e2", cursor="#000000", marca="#b36b00",
                  panel="#eceef3", lista_bg="#ffffff", lista_fg="#1a1c22"),
    "contraste": dict(fondo="#000000", carril="#000000", carril_sel="#1a1a00", texto="#ffffff",
                      regla="#000000", rejilla="#555555", cursor="#ffff00", marca="#00ffff",
                      panel="#000000", lista_bg="#000000", lista_fg="#ffffff"),
}
COLORES_PISTA = ["#4cc9f0", "#f72585", "#80ed99", "#ffb703", "#b388ff", "#ff7b54",
                 "#2ec4b6", "#e5989b"]
ALTO_REGLA = 24
ALTO_CARRIL = 72


class Linea(wx.Panel):
    """Vista visual de pistas: forma de onda, cursor, marcadores, regla. Solo dibuja;
    el teclado y el lector de pantalla siguen usando las listas y los menús."""

    def __init__(self, parent, v):
        super().__init__(parent, style=wx.FULL_REPAINT_ON_RESIZE, name="Vista visual de las pistas")
        self.v = v
        self.pps = 40.0        # píxeles por segundo
        self.ini = 0.0         # segundo en el borde izquierdo
        self.y0 = 0
        self.cache = {}
        self.SetMinSize((300, 180))
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.Bind(wx.EVT_PAINT, self.pintar)
        self.Bind(wx.EVT_LEFT_DOWN, self.clic)
        self.Bind(wx.EVT_LEFT_UP, self.soltar)
        self.Bind(wx.EVT_MOTION, self.arrastrar)
        self.Bind(wx.EVT_RIGHT_DOWN, self.menu_contextual)
        self.Bind(wx.EVT_MOUSE_CAPTURE_LOST, lambda e: setattr(self, "drag", None))
        self.drag = None
        self.Bind(wx.EVT_MOUSEWHEEL, self.rueda)

    def AcceptsFocus(self):
        return False

    def x_de(self, seg):
        return int((seg - self.ini) * self.pps)

    def seg_de(self, x):
        return self.ini + x / self.pps

    def acercar(self, f):
        c = self.v.sec(self.v.cursor)
        self.pps = max(2.0, min(4000.0, self.pps * f))
        ancho = max(1, self.GetClientSize().x)
        self.ini = max(0.0, c - ancho / self.pps / 2)
        self.Refresh()

    def ajustar_todo(self):
        d = max(1.0, self.v.sec(self.v.pr.largo()))
        self.pps = max(2.0, (self.GetClientSize().x - 20) / d)
        self.ini = 0.0
        self.Refresh()

    def seguir(self):
        ancho = max(1, self.GetClientSize().x) / self.pps
        c = self.v.sec(self.v.cursor)
        if c < self.ini or c > self.ini + ancho * 0.95:
            self.ini = max(0.0, c - ancho * 0.1)

    def pista_en(self, y):
        if y <= ALTO_REGLA:
            return None
        i = (y - ALTO_REGLA + self.y0) // ALTO_CARRIL
        return int(i) if 0 <= i < len(self.v.pr.pistas) else None

    def clic(self, ev):
        x, y = ev.GetPosition()
        v = self.v
        pos = max(0, int(self.seg_de(x) * v.pr.sr))
        i = self.pista_en(y)
        if i is not None:
            v.lp.SetSelection(i)
            v.ver_clips()
            for ci, c in enumerate(v.pr.pistas[i].clips):
                if c.inicio <= pos < c.fin:
                    v.lc.SetSelection(ci)
                    self.drag = dict(c=c, x0=x, ini0=c.inicio, p0=i, y0=y, mov=False)
                    if not self.HasCapture():
                        self.CaptureMouse()
                    v.decir("Pista %d, %s. Clip %s." % (i + 1, v.pr.pistas[i].nombre, c.nombre))
                    self.Refresh()
                    return
        v.cursor = pos
        v.decir(T(v.sec(v.cursor)) if i is None else "Pista %d, %s. %s" % (
            i + 1, v.pr.pistas[i].nombre, T(v.sec(v.cursor))))
        self.Refresh()

    def arrastrar(self, ev):
        d = self.drag
        if not d or not ev.Dragging() or not ev.LeftIsDown():
            return
        x, y = ev.GetPosition()
        if not d["mov"]:
            if abs(x - d["x0"]) < 4 and abs(y - d["y0"]) < 4:
                return
            d["mov"] = True
            self.v.pr.guardar_estado()
        d["c"].inicio = max(0, d["ini0"] + int((x - d["x0"]) / self.pps * self.v.pr.sr))
        self.pr_cambio()
        self.Refresh()

    def pr_cambio(self):
        self.v.pr._cache = None
        self.v.pr.modificado = True

    def soltar(self, ev):
        d, self.drag = self.drag, None
        if self.HasCapture():
            self.ReleaseMouse()
        if not d or not d["mov"]:
            return
        v = self.v
        c = d["c"]
        destino = self.pista_en(ev.GetPosition()[1])
        pistas = v.pr.pistas
        if destino is None or destino == d["p0"]:
            destino = d["p0"]
        else:
            pistas[d["p0"]].clips.remove(c)
            pistas[destino].clips.append(c)
        pistas[destino].clips.sort(key=lambda k: k.inicio)
        v.pr.cambio()
        v.ver_pistas(destino)
        v.lp.SetSelection(destino)
        v.ver_clips(pistas[destino].clips.index(c))
        v.linea.Refresh()
        v.decir("Clip movido a la pista %d, empieza en %s." % (destino + 1, T(v.sec(c.inicio))))

    def menu_contextual(self, ev):
        x, y = ev.GetPosition()
        v = self.v
        i = self.pista_en(y)
        if i is not None:
            v.lp.SetSelection(i)
            v.ver_clips()
            pos = max(0, int(self.seg_de(x) * v.pr.sr))
            v.cursor = pos
            for ci, c in enumerate(v.pr.pistas[i].clips):
                if c.inicio <= pos < c.fin:
                    v.lc.SetSelection(ci)
        m = wx.Menu()
        for et, fn in (("Dividir el clip aquí", v.dividir), ("Eliminar el clip", v.eliminar),
                       ("Nueva pista", v.nueva_pista), ("Renombrar la pista", v.ren_pista),
                       ("Silenciar o activar la pista", v.mute_pista), ("Eliminar la pista", v.del_pista)):
            it = m.Append(wx.ID_ANY, et)
            self.Bind(wx.EVT_MENU, fn, it)
        self.PopupMenu(m)
        m.Destroy()
        self.Refresh()

    def rueda(self, ev):
        if ev.ControlDown():
            self.acercar(1.25 if ev.GetWheelRotation() > 0 else 0.8)
        else:
            self.ini = max(0.0, self.ini - ev.GetWheelRotation() / 120 * 40 / self.pps * 3)
            self.Refresh()

    def picos(self, clip, ancho_px, spp):
        """Máximos y mínimos por columna de píxel para un clip (con caché)."""
        k = (id(clip.datos), clip.off, clip.largo, round(spp))
        if k in self.cache:
            return self.cache[k]
        a = clip.datos[clip.off:clip.off + clip.largo]
        mono = a.mean(axis=1) if len(a) else a[:, 0]
        paso = max(1, int(spp))
        n = len(mono) // paso
        if n < 1:
            r = (np.zeros(1), np.zeros(1))
        else:
            m = mono[:n * paso].reshape(n, paso)
            r = (m.max(axis=1), m.min(axis=1))
        if len(self.cache) > 200:
            self.cache.clear()
        self.cache[k] = r + (paso,)
        return self.cache[k]

    def pintar(self, _):
        dc = wx.AutoBufferedPaintDC(self)
        t = TEMAS[self.v.tema]
        W, H = self.GetClientSize()
        dc.SetBackground(wx.Brush(t["fondo"]))
        dc.Clear()
        sr = self.v.pr.sr
        self.seguir()
        # carriles
        pistas = self.v.pr.pistas
        sel = self.v.pista_i()
        n_vis = max(1, (H - ALTO_REGLA) // ALTO_CARRIL)
        if sel * ALTO_CARRIL < self.y0:
            self.y0 = sel * ALTO_CARRIL
        elif (sel + 1) * ALTO_CARRIL > self.y0 + n_vis * ALTO_CARRIL:
            self.y0 = (sel + 1) * ALTO_CARRIL - n_vis * ALTO_CARRIL
        font = dc.GetFont()
        font.SetPointSize(max(9, self.v.tam - 1))
        dc.SetFont(font)
        for i, p in enumerate(pistas):
            y = ALTO_REGLA + i * ALTO_CARRIL - self.y0
            if y + ALTO_CARRIL < ALTO_REGLA or y > H:
                continue
            col = COLORES_PISTA[i % len(COLORES_PISTA)]
            dc.SetPen(wx.TRANSPARENT_PEN)
            dc.SetBrush(wx.Brush(t["carril_sel"] if i == sel else t["carril"]))
            dc.DrawRectangle(0, y, W, ALTO_CARRIL - 2)
            clip_sel = None
            if i == sel:
                ci = self.v.lc.GetSelection()
                if ci != wx.NOT_FOUND and ci < len(p.clips):
                    clip_sel = p.clips[ci]
            for c in p.clips:
                x1, x2 = self.x_de(c.inicio / sr), self.x_de(c.fin / sr)
                if x2 < 0 or x1 > W:
                    continue
                dc.SetPen(wx.Pen(col, 3 if c is clip_sel else 1))
                dc.SetBrush(wx.Brush(wx.Colour(col).ChangeLightness(60 if self.v.tema != "claro" else 140)
                                     if not p.mute else wx.Brush(t["rejilla"]).GetColour()))
                dc.DrawRoundedRectangle(x1, y + 2, max(2, x2 - x1), ALTO_CARRIL - 6, 4)
                # forma de onda
                spp = sr / self.pps
                mx, mn, paso = self.picos(c, x2 - x1, spp)
                mid = y + ALTO_CARRIL // 2 - 1
                alto = (ALTO_CARRIL - 14) / 2
                g = 10 ** (c.gan / 20)
                dc.SetPen(wx.Pen(col, 1))
                lineas = []
                i0 = max(0, int((0 - x1) * spp / paso))
                i1 = min(len(mx), int((W - x1) * spp / paso) + 2)
                for j in range(i0, i1):
                    px = x1 + int(j * paso / spp)
                    a = int(min(1, mx[j] * g) * alto)
                    b = int(min(1, -mn[j] * g) * alto)
                    lineas.append((px, mid - a, px, mid + b + 1))
                if lineas:
                    dc.DrawLineList(lineas)
                dc.SetTextForeground(t["texto"])
                dc.DrawText(c.nombre, max(x1 + 4, 2), y + 3)
            dc.SetTextForeground(t["texto"])
            etiqueta = "%d %s%s%s" % (i + 1, p.nombre, " [M]" if p.mute else "", " [S]" if p.solo else "")
            dc.SetPen(wx.TRANSPARENT_PEN)
            dc.SetBrush(wx.Brush(t["panel"]))
            tw, th = dc.GetTextExtent(etiqueta)
            dc.DrawRectangle(0, y, tw + 10, th + 4)
            dc.SetTextForeground(col)
            dc.DrawText(etiqueta, 4, y + 2)
        # regla y rejilla de pulsos
        dc.SetPen(wx.TRANSPARENT_PEN)
        dc.SetBrush(wx.Brush(t["regla"]))
        dc.DrawRectangle(0, 0, W, ALTO_REGLA)
        dc.SetTextForeground(t["texto"])
        paso_s = 1
        for cand in (0.1, 0.5, 1, 2, 5, 10, 30, 60, 300):
            paso_s = cand
            if cand * self.pps >= 70:
                break
        s0 = int(self.ini / paso_s) * paso_s
        s = s0
        while self.x_de(s) < W:
            x = self.x_de(s)
            if x >= 0:
                dc.SetPen(wx.Pen(t["rejilla"], 1))
                dc.DrawLine(x, ALTO_REGLA - 6, x, H)
                dc.DrawText("%d:%04.1f" % (int(s // 60), s % 60), x + 3, 3)
            s += paso_s
        b = self.v.pr.beat() / sr
        if b * self.pps > 8:
            dc.SetPen(wx.Pen(t["rejilla"], 1, wx.PENSTYLE_DOT))
            k = int(self.ini / b)
            while self.x_de(k * b) < W:
                x = self.x_de(k * b)
                if x >= 0:
                    dc.DrawLine(x, ALTO_REGLA, x, H)
                k += 1
        # marcadores
        dc.SetPen(wx.Pen(t["marca"], 2))
        dc.SetTextForeground(t["marca"])
        for pos, nombre in self.v.pr.marcadores:
            x = self.x_de(pos / sr)
            if 0 <= x <= W:
                dc.DrawLine(x, 0, x, H)
                dc.DrawText(nombre, x + 3, ALTO_REGLA - 16 if False else 3)
        # cursor
        x = self.x_de(self.v.cursor / sr)
        dc.SetPen(wx.Pen(t["cursor"], 2))
        dc.DrawLine(x, 0, x, H)
        dc.SetBrush(wx.Brush(t["cursor"]))
        dc.DrawPolygon([wx.Point(x - 6, 0), wx.Point(x + 6, 0), wx.Point(x, 9)])


class Medidor(wx.Panel):
    """Medidores de nivel izquierdo y derecho con retención de pico."""

    def __init__(self, parent, v):
        super().__init__(parent, name="Medidor de nivel")
        self.v = v
        self.nivel = [0.0, 0.0]
        self.pico = [0.0, 0.0]
        self.SetMinSize((90, 180))
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.Bind(wx.EVT_PAINT, self.pintar)

    def AcceptsFocus(self):
        return False

    def poner(self, l, r):
        for i, v in enumerate((l, r)):
            self.nivel[i] = max(v, self.nivel[i] * 0.80)
            self.pico[i] = max(v, self.pico[i] * 0.985)
        self.Refresh()

    def pintar(self, _):
        dc = wx.AutoBufferedPaintDC(self)
        t = TEMAS[self.v.tema]
        W, H = self.GetClientSize()
        dc.SetBackground(wx.Brush(t["panel"]))
        dc.Clear()
        dc.SetTextForeground(t["texto"])
        top, bot = 16, H - 6
        alto = bot - top

        def y_de(db):
            return int(top + alto * (1 - (max(-60.0, min(0.0, db)) + 60) / 60))

        for db in (0, -6, -12, -24, -48):
            y = y_de(db)
            dc.SetPen(wx.Pen(t["rejilla"], 1))
            dc.DrawLine(0, y, W, y)
            dc.DrawText(str(db), 2, y - 7 if db else y)
        for i in range(2):
            x = 36 + i * 24
            v = self.nivel[i]
            db = 20 * np.log10(v) if v > 1e-6 else -80
            y = y_de(db)
            for seg_db, col in ((-60, "#2ecc71"), (-12, "#f1c40f"), (-3, "#e74c3c")):
                y_ini = y_de(max(db, seg_db)) if False else None
            # barra por franjas de color
            dc.SetPen(wx.TRANSPARENT_PEN)
            for (d0, d1, col) in ((-60, -12, "#2ecc71"), (-12, -3, "#f1c40f"), (-3, 0, "#e74c3c")):
                if db <= d0:
                    continue
                ya, yb = y_de(min(db, d1)), y_de(d0)
                dc.SetBrush(wx.Brush(col))
                dc.DrawRectangle(x, ya, 18, max(1, yb - ya))
            pv = self.pico[i]
            pdb = 20 * np.log10(pv) if pv > 1e-6 else -80
            dc.SetPen(wx.Pen(t["texto"], 2))
            dc.DrawLine(x, y_de(pdb), x + 18, y_de(pdb))
        dc.DrawText("L", 42, 0)
        dc.DrawText("R", 66, 0)


class Ventana(wx.Frame):
    def __init__(self):
        super().__init__(None, title=NOMBRE, size=(1100, 760))
        self.pr = M.Proyecto()
        self.cursor = 0
        self.paso = 1.0
        self.ruta_pr = None
        self.clip_pb = None
        self.tocando = False
        self.t0 = 0.0
        self.p0 = 0
        self.fin_rep = 0
        self.grabando = None
        self.rec_trozos = []
        self.fuente_rep = None

        self.tema = self.leer_tema()
        self.tam = self.leer_tam()
        panel = wx.Panel(self)
        self.panel = panel
        s = wx.BoxSizer(wx.VERTICAL)
        barra = wx.BoxSizer(wx.HORIZONTAL)
        for et, fn in (("Importar", self.importar), ("Reproducir o detener", self.alternar),
                       ("Detener", self.detener_todo), ("Grabar", self.alternar_grabacion),
                       ("Dividir", self.dividir), ("Eliminar clip", self.eliminar),
                       ("Deshacer", self.on_undo), ("Rehacer", self.on_redo),
                       ("Acercar", lambda e: self.zoom(1.5)), ("Alejar", lambda e: self.zoom(1 / 1.5))):
            b = wx.Button(panel, label=et, name=et)
            b.Bind(wx.EVT_BUTTON, fn)
            barra.Add(b, 0, wx.ALL, 2)
        s.Add(barra, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 4)
        arriba = wx.BoxSizer(wx.HORIZONTAL)
        self.linea = Linea(panel, self)
        self.medidor = Medidor(panel, self)
        arriba.Add(self.linea, 1, wx.EXPAND)
        arriba.Add(self.medidor, 0, wx.EXPAND | wx.LEFT, 4)
        s.Add(arriba, 2, wx.EXPAND | wx.ALL, 4)
        s.Add(wx.StaticText(panel, label="&Pistas"), 0, wx.LEFT | wx.TOP, 6)
        self.lp = wx.ListBox(panel, name="Pistas")
        s.Add(self.lp, 1, wx.EXPAND | wx.ALL, 6)
        s.Add(wx.StaticText(panel, label="&Clips de la pista seleccionada"), 0, wx.LEFT, 6)
        self.lc = wx.ListBox(panel, name="Clips de la pista")
        s.Add(self.lc, 1, wx.EXPAND | wx.ALL, 6)
        panel.SetSizer(s)
        self.CreateStatusBar()
        self._menus()
        self.lp.Bind(wx.EVT_LISTBOX, self.al_elegir_pista)
        self.lc.Bind(wx.EVT_LISTBOX, self.al_elegir_clip)
        self.Bind(wx.EVT_CHAR_HOOK, self.on_tecla)
        self.Bind(wx.EVT_CLOSE, self.on_cerrar)
        self.timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, self.on_timer, self.timer)
        self.timer.Start(50)
        self.aplicar_tema()
        self.ver_pistas(0)
        self.lp.SetFocus()
        self.avisada = None
        wx.CallLater(3000, self.buscar_actualizacion, False)
        self.timer_act = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, lambda e: self.buscar_actualizacion(False), self.timer_act)
        self.timer_act.Start(90 * 60 * 1000)  # cada 90 minutos
        self.decir("Editor de audio listo. Control I para importar audio. F1 para ayuda.")

    # ---------- utilidades ----------
    def decir(self, msg):
        """Con NVDA en marcha habla solo NVDA (sin voz propia encima). Sin NVDA, voz de respaldo."""
        self.SetStatusText(msg)
        if _nvda_en_marcha():
            if not _hablar_nvda(msg):
                # el puente falló pero NVDA sigue abierto: segundo intento sin cancelar, sin voz propia
                try:
                    if _NVDA is not None:
                        _NVDA.nvdaController_speakText(msg)
                except Exception:
                    pass
            return
        if _hablar_respaldo(msg):
            return
        if _SALIDA is not None:
            try:
                ga = getattr(_SALIDA, "get_first_available_output", None)
                if ga is None or ga() is not None:
                    _SALIDA.speak(msg, interrupt=True)
                    return
            except Exception:
                pass
        # sin voz directa: aviso breve que el lector sí lee
        wx.MessageBox(msg, "Aviso", wx.OK, self)

    def aviso(self, msg, titulo=None):
        """Avisos cortos: se dicen por voz, sin cuadro ni botón OK. Los textos largos van en un cuadro de lectura."""
        if "\n" in msg or len(msg) > 400:
            self.texto_dialogo(titulo or "Información", msg)
        else:
            self.decir(msg)

    def texto_dialogo(self, titulo, texto):
        d = wx.Dialog(self, title=titulo, size=(700, 520), style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        v = wx.BoxSizer(wx.VERTICAL)
        t = wx.TextCtrl(d, value=texto, style=wx.TE_MULTILINE | wx.TE_READONLY, name=titulo)
        v.Add(t, 1, wx.EXPAND | wx.ALL, 8)
        v.Add(d.CreateButtonSizer(wx.CLOSE), 0, wx.ALL | wx.ALIGN_RIGHT, 8)
        d.SetSizer(v)
        d.SetEscapeId(wx.ID_CLOSE)
        t.SetFocus()
        d.ShowModal()
        d.Destroy()

    def sec(self, m):
        return m / self.pr.sr

    def muestras(self, s):
        return int(round(s * self.pr.sr))

    def pista_i(self):
        i = self.lp.GetSelection()
        return 0 if i == wx.NOT_FOUND else i

    def pista(self):
        return self.pr.pistas[self.pista_i()]

    def al_elegir_pista(self, e=None):
        self.ver_clips()
        self.linea.Refresh()
        i = self.pista_i()
        self.decir("Pista %d, %s." % (i + 1, self.pr.pistas[i].nombre))

    def al_elegir_clip(self, e=None):
        self.linea.Refresh()
        i = self.pista_i()
        j = self.lc.GetSelection()
        cl = self.pr.pistas[i].clips
        if j != wx.NOT_FOUND and j < len(cl):
            self.decir("Pista %d, %s. %s" % (i + 1, self.pr.pistas[i].nombre, cl[j].nombre))

    def musica_sugerida(self):
        """Pistas de música para el auto duck: las que tienen clips marcados; si no hay, las guardadas;
        si tampoco, todas menos la pista dos (o la que se llame voz o locución)."""
        pistas = self.pr.pistas
        marc = [i for i, p in enumerate(pistas) if any(getattr(c, "marcado", False) for c in p.clips)]
        if marc:
            return marc
        g = self.pr.duck.get("musica")
        if g is not None:
            return [k for k in g if k < len(pistas)]
        voz = [i for i, p in enumerate(pistas) if any(w in p.nombre.lower() for w in ("voz", "locu", "micr"))]
        voz = voz or ([1] if len(pistas) > 1 else [])
        return [i for i in range(len(pistas)) if i not in voz]

    def auto_duck(self, _=None):
        if len(self.pr.pistas) < 2:
            self.decir("Hace falta al menos otra pista, una de música y otra de voz.")
            return
        d0 = self.pr.duck
        d = wx.Dialog(self, title="Auto duck")
        v = wx.BoxSizer(wx.VERTICAL)
        chk = wx.CheckBox(d, label="&Activar el auto duck")
        chk.SetValue(True)
        v.Add(chk, 0, wx.ALL, 6)
        v.Add(wx.StaticText(d, label="&Pistas de música, las que bajan (Espacio marca o desmarca). "
                                     "La pista que no marques es la voz:"), 0, wx.LEFT | wx.TOP, 6)
        nombres = ["Pista %d: %s" % (i + 1, p.nombre) for i, p in enumerate(self.pr.pistas)]
        lb = wx.CheckListBox(d, choices=nombres, name="Pistas de música")
        for i in self.musica_sugerida():
            lb.Check(i)
        lb.SetSelection(0)
        v.Add(lb, 0, wx.EXPAND | wx.ALL, 6)
        campos = []
        for et, k in (("&Cuántos decibelios baja la música (por ejemplo -12):", "red"),
                      ("&Umbral de la voz en decibelios (por ejemplo -40):", "umbral"),
                      ("&Rapidez al bajar en milisegundos (por ejemplo 30):", "ataque"),
                      ("Rapidez al &subir de nuevo en milisegundos (por ejemplo 500):", "lib")):
            v.Add(wx.StaticText(d, label=et), 0, wx.LEFT | wx.TOP, 6)
            t = wx.TextCtrl(d, value=str(d0[k]), name=et.replace("&", "").rstrip(":"))
            v.Add(t, 0, wx.EXPAND | wx.ALL, 6)
            campos.append((k, t))
        bprev = wx.Button(d, label="&Vista previa")
        v.Add(bprev, 0, wx.ALL, 6)
        v.Add(d.CreateStdDialogButtonSizer(wx.OK | wx.CANCEL), 0, wx.ALL, 6)
        d.SetSizerAndFit(v)

        def leer():
            nuevo = dict(d0, on=True, musica=[i for i in range(len(nombres)) if lb.IsChecked(i)])
            for k, t in campos:
                try:
                    nuevo[k] = float(t.GetValue().replace(",", "."))
                except ValueError:
                    self.decir("Valor no válido en uno de los campos.")
                    return None
            nuevo["red"] = -abs(nuevo["red"])
            nuevo["ataque"] = max(1.0, nuevo["ataque"])
            nuevo["lib"] = max(1.0, nuevo["lib"])
            if not nuevo["musica"]:
                self.decir("Marca al menos una pista de música.")
                return None
            if len(nuevo["musica"]) == len(nombres):
                self.decir("Deja sin marcar la pista de la voz.")
                return None
            return nuevo

        def previa(_):
            if self.tocando:
                self.detener(False)
                self.decir("Vista previa detenida.")
                return
            n = leer()
            if n:
                self.vista_previa_duck(n)
        bprev.Bind(wx.EVT_BUTTON, previa)
        lb.SetFocus()
        ok = d.ShowModal() == wx.ID_OK
        nuevo = leer() if ok and chk.GetValue() else None
        activar = chk.GetValue()
        d.Destroy()
        self.detener(False)
        self.pr._cache = None
        if not ok:
            return
        if not activar:
            self.pr.duck = dict(d0, on=False)
            self.pr.cambio()
            self.cambiado("Auto duck desactivado.")
            return
        if nuevo is None:
            return
        self.pr.duck = nuevo
        self.pr.cambio()
        voz = [i + 1 for i in range(len(nombres)) if i not in nuevo["musica"]]
        self.cambiado("Auto duck activado. La música baja %g decibelios cuando suena la voz, pista %s." % (
            -nuevo["red"], " y ".join(str(x) for x in voz)))

    def vista_previa_duck(self, params):
        """Reproduce unos segundos con el auto duck aplicado, sin guardarlo."""
        guardado = self.pr.duck
        try:
            self.pr.duck = params
            self.pr._cache = None
            x = self.pr.mezcla()
            mus = self.pr.pistas_musica() or set()
            n = len(x)
            v = np.zeros(n, dtype=np.float32)
            for k, p in enumerate(self.pr.pistas):
                if k not in mus and not p.mute:
                    v = np.maximum(v, np.abs(self.pr.pista_audio(p, n)).max(axis=1))
        finally:
            self.pr.duck = guardado
            self.pr._cache = None
        sr = self.pr.sr
        umbral = 10 ** (params["umbral"] / 20.0)
        idx = np.nonzero(v[min(self.cursor, n):] > umbral)[0]
        if len(idx) == 0:
            self.decir("No se oye ninguna voz desde el cursor. Mueve el cursor antes de la voz y prueba otra vez.")
            return
        ini = max(0, min(self.cursor, n) + int(idx[0]) - 2 * sr)
        fin = min(n, ini + 12 * sr)
        self.decir("Vista previa del auto duck. Pulsa otra vez el botón para detenerla.")
        self.reproducir(0, None, x[ini:fin])

    def clip(self):
        i = self.lc.GetSelection()
        cl = self.pista().clips
        if i == wx.NOT_FOUND or i >= len(cl):
            self.decir("Selecciona primero un clip en la lista de clips.")
            return None
        return cl[i]

    def clips_objetivo(self):
        """Los clips marcados (de cualquier pista); si no hay ninguno, el clip elegido."""
        marc = [c for p in self.pr.pistas for c in p.clips if getattr(c, "marcado", False)]
        if marc:
            return marc
        c = self.clip()
        return [c] if c else []

    def marcar_clip(self, _=None):
        c = self.clip()
        if not c:
            return
        c.marcado = not getattr(c, "marcado", False)
        n = sum(1 for p in self.pr.pistas for k in p.clips if getattr(k, "marcado", False))
        i = self.lc.GetSelection()
        self.ver_clips(i)
        self.decir("Clip %s. %d %s en total." % ("marcado" if c.marcado else "desmarcado", n,
                                                 "marcado" if n == 1 else "marcados"))

    def lista_marcados(self):
        return [(pi, ci, c) for pi, p in enumerate(self.pr.pistas) for ci, c in enumerate(p.clips)
                if getattr(c, "marcado", False)]

    def total_marcados(self):
        return len(self.lista_marcados())

    def clip_bajo_cursor(self):
        """Indice del clip de la pista elegida que contiene el cursor, o None."""
        for ci, c in enumerate(self.pista().clips):
            if c.inicio <= self.cursor < c.fin:
                return ci
        return None

    def elegir_clip(self, pi, ci):
        self.lp.SetSelection(pi)
        self.ver_clips(ci)
        if ci is not None and ci < self.lc.GetCount():
            self.lc.SetSelection(ci)

    def buscar_clip_cursor(self):
        """(pista, clip) que contiene el cursor: primero en la pista elegida, luego en las demás."""
        pi = self.pista_i()
        ci = self.clip_bajo_cursor()
        if ci is not None:
            return pi, ci
        for pj, p in enumerate(self.pr.pistas):
            for cj, c in enumerate(p.clips):
                if c.inicio <= self.cursor < c.fin:
                    return pj, cj
        # el cursor justo al final de un clip (donde terminó la voz): toma ese clip
        for pj, p in [(self.pista_i(), self.pista())] + list(enumerate(self.pr.pistas)):
            for cj, c in enumerate(p.clips):
                if c.inicio < self.cursor <= c.fin:
                    return pj, cj
        return None, None

    def marcar_desde_cursor(self, pi, ci):
        """Marca el clip desde el cursor en adelante: si el cursor está dentro del clip, lo divide ahí y
        marca la parte que empieza en el cursor. Devuelve (clip marcado, indice, se_dividio)."""
        p = self.pr.pistas[pi]
        c = p.clips[ci]
        if c.inicio < self.cursor < c.fin:
            self.pr.guardar_estado()
            d = self.pr.dividir(c, self.cursor)
            d.marcado = True
            c.marcado = False
            p.clips.append(d)
            p.clips.sort(key=lambda k: k.inicio)
            return d, p.clips.index(d), True
        c.marcado = True
        return c, ci, False

    def corte_inicio(self, _=None):
        """Tecla 1: fija el inicio del corte en el cursor (también detiene el audio si suena)."""
        if self.tocando:
            self.detener(False)
        self.corte_ini = self.cursor
        self.decir("Inicio del corte en %s. Ve al final y pulsa 2." % T(self.sec(self.cursor)))

    def corte_fin(self, _=None):
        """Tecla 2: fija el final del corte en el cursor y marca todo lo que hay entre el 1 y el 2
        en la pista elegida (divide los clips en esos dos puntos). Suprimir borra lo marcado."""
        if self.tocando:
            self.detener(False)
        ini = getattr(self, "corte_ini", None)
        if ini is None:
            self.decir("Primero marca el inicio con la tecla 1.")
            return
        fin = self.cursor
        if fin < ini:
            ini, fin = fin, ini
        if fin - ini < 2:
            self.decir("El final tiene que estar después del inicio.")
            return
        p = self.pista()
        if not any(c.inicio < fin and c.fin > ini for c in p.clips):
            self.decir("No hay audio entre el inicio y el final en la pista %d." % (self.pista_i() + 1))
            return
        self.pr.guardar_estado()
        n = 0
        for c in list(p.clips):
            if c.fin <= ini or c.inicio >= fin:
                continue
            medio = c
            if c.inicio < ini < c.fin:
                medio = self.pr.dividir(c, ini)
                p.clips.append(medio)
            if medio.inicio < fin < medio.fin:
                resto = self.pr.dividir(medio, fin)
                p.clips.append(resto)
            medio.marcado = True
            n += 1
        p.clips.sort(key=lambda k: k.inicio)
        self.corte_ini = None
        self.cambiado("Final del corte en %s. Marcado desde %s hasta %s en la pista %d, %d %s. Suprimir lo borra." % (
            T(self.sec(fin)), T(self.sec(ini)), T(self.sec(fin)), self.pista_i() + 1, n,
            "clip" if n == 1 else "clips"))

    def seleccionar_todo(self, _=None):
        """Control A: selecciona (marca) todos los clips de todas las pistas."""
        pistas = 0
        clips = 0
        for p in self.pr.pistas:
            if p.clips:
                pistas += 1
            for c in p.clips:
                c.marcado = True
                clips += 1
        if not clips:
            self.decir("No hay nada que seleccionar.")
            return
        self.ver_clips(self.lc.GetSelection())
        self.decir("Seleccionadas %d %s, %d %s." % (pistas, "pista" if pistas == 1 else "pistas",
                                                     clips, "clip" if clips == 1 else "clips"))

    def seleccionar_item(self, _=None):
        """Letra D: selecciona solo el clip del cursor en la pista elegida (quita las demás marcas)."""
        pi = self.pista_i()
        ci = self.clip_bajo_cursor()
        if ci is None:
            pi, ci = self.buscar_clip_cursor()
        if ci is None:
            self.decir("No hay ningún clip en el cursor.")
            return
        for p in self.pr.pistas:
            for c in p.clips:
                c.marcado = False
        if pi != self.pista_i():
            self.lp.SetSelection(pi)
        self.elegir_clip(pi, ci)
        c = self.pr.pistas[pi].clips[ci]
        c.marcado = True
        self.ver_clips(ci)
        self.decir("Item seleccionado, pista %d, %s." % (pi + 1, c.nombre))

    def marcar_en_cursor(self, _=None):
        """Control Espacio: detiene el audio donde estás y marca (o desmarca) el clip de ese punto. Siempre habla."""
        estaba = self.tocando
        if estaba:
            self.detener(False)
        pi, ci = self.buscar_clip_cursor()
        if ci is None:
            self.decir("Pausa. No hay ningún clip en el cursor." if estaba else "No hay ningún clip en el cursor.")
            return
        if pi != self.pista_i():
            self.lp.SetSelection(pi)
        self.elegir_clip(pi, ci)
        c = self.pr.pistas[pi].clips[ci]
        if getattr(c, "marcado", False):
            c.marcado = False
            self.ver_clips(ci)
            n = self.total_marcados()
            self.decir("%sClip desmarcado, pista %d, %s. %d %s en total." % (
                "Pausa. " if estaba else "", pi + 1, c.nombre, n, "marcado" if n == 1 else "marcados"))
            return
        c, ci, div = self.marcar_desde_cursor(pi, ci)
        self.elegir_clip(pi, ci)
        self.ver_clips(ci)
        n = self.total_marcados()
        self.decir("%sMarcado desde %s, pista %d, %s. %d %s en total. Suprimir borra desde aquí." % (
            "Pausa. " if estaba else "", T(self.sec(self.cursor)) if div else "el principio del clip", pi + 1,
            c.nombre, n, "marcado" if n == 1 else "marcados"))

    def anadir_marcado(self, _=None):
        """Letra A: añade a los marcados el clip que está en el cursor. Siempre dice algo."""
        pi, ci = self.buscar_clip_cursor()
        if ci is None:
            # si en la pista elegida no hay clip en el cursor, busca en las demás pistas
            for pj, p in enumerate(self.pr.pistas):
                for cj, c in enumerate(p.clips):
                    if c.inicio <= self.cursor < c.fin:
                        pi, ci = pj, cj
                        break
                if ci is not None:
                    break
        if ci is None:
            self.decir("No hay ningún clip en el cursor.")
            return
        if pi != self.pista_i():
            self.lp.SetSelection(pi)
        self.elegir_clip(pi, ci)
        c = self.pr.pistas[pi].clips[ci]
        if getattr(c, "marcado", False):
            self.decir("Ya estaba añadido. %d en total." % self.total_marcados())
            return
        c, ci, div = self.marcar_desde_cursor(pi, ci)
        self.elegir_clip(pi, ci)
        self.ver_clips(ci)
        n = self.total_marcados()
        self.decir("Item añadido, pista %d, %s. %d %s en total." % (pi + 1, c.nombre, n, "marcado" if n == 1 else "marcados"))

    def ir_marcado(self, _=None):
        """Control flecha derecha: pasa al siguiente audio marcado, listo para copiar o editar."""
        lm = self.lista_marcados()
        if not lm:
            self.decir("No hay clips marcados.")
            return
        if not getattr(self, "origen", None):
            self.origen = (self.pista_i(), self.lc.GetSelection(), self.cursor)
            self.k_marcado = -1
        self.k_marcado = (self.k_marcado + 1) % len(lm)
        pi, ci, c = lm[self.k_marcado]
        self.elegir_clip(pi, ci)
        self.cursor = c.inicio
        self.decir("Marcado %d de %d, pista %d, %s, empieza en %s." % (
            self.k_marcado + 1, len(lm), pi + 1, c.nombre, T(self.sec(c.inicio))))

    def volver_original(self, _=None):
        """Control flecha izquierda: vuelve al audio original donde estabas antes de pasar a los marcados."""
        o = getattr(self, "origen", None)
        if not o:
            self.decir("Ya estás en el audio original.")
            return
        pi, ci, cur = o
        self.origen = None
        pi = min(pi, len(self.pr.pistas) - 1)
        self.elegir_clip(pi, ci if ci not in (None, wx.NOT_FOUND) else None)
        self.cursor = cur
        self.decir("Audio original, pista %d, en %s." % (pi + 1, T(self.sec(cur))))

    def ir_grabado(self, _=None):
        """Letra W: va al principio de la última grabación, esté donde esté el cursor."""
        g = getattr(self, "ultima_grabacion", None)
        hallado = None
        for pi, p in enumerate(self.pr.pistas):
            for ci, c in enumerate(p.clips):
                if c is g:
                    hallado = (pi, ci, c)
        if hallado is None:
            # el clip pudo cambiar de objeto (deshacer, dividir, unir): busca por nombre y por la pista grabada
            pref = getattr(self, "rec_pista", None)
            cand = [(pi, ci, c) for pi, p in enumerate(self.pr.pistas) for ci, c in enumerate(p.clips)
                    if str(c.nombre).startswith("Grabaci")]
            if cand:
                en = [x for x in cand if x[0] == pref] or cand
                hallado = max(en, key=lambda x: x[2].inicio) if getattr(self, "rec_pos", None) is None else \
                    min(en, key=lambda x: abs(x[2].inicio - self.rec_pos))
        if hallado is None:
            self.decir("Todavía no hay ninguna grabación.")
            return
        pi, ci, c = hallado
        if pi != self.pista_i():
            self.lp.SetSelection(pi)
        self.elegir_clip(pi, ci)
        self.cursor = c.inicio
        self.decir("Audio grabado, pista %d, %s, empieza en %s." % (pi + 1, c.nombre, T(self.sec(c.inicio))))

    def quitar_marcas(self, _=None):
        for p in self.pr.pistas:
            for c in p.clips:
                c.marcado = False
        self.ver_clips(self.lc.GetSelection())
        self.decir("Se quitaron todas las marcas.")

    def num(self, msg, titulo, defecto):
        v = wx.GetTextFromUser(msg, titulo, str(defecto), self)
        try:
            return float(v.replace(",", "."))
        except ValueError:
            return None

    def formulario(self, titulo, campos):
        """Cuadro con un campo de texto por parámetro. campos: (clave, etiqueta, defecto, minimo, maximo).
        Recuerda los últimos valores. Devuelve dict de floats o None si cancelas o hay un valor no válido."""
        mem = self.__dict__.setdefault("_form_mem", {})
        d = wx.Dialog(self, title=titulo)
        v = wx.BoxSizer(wx.VERTICAL)
        ts = []
        for k, et, ini, lo, hi in campos:
            txt = "&%s (de %g a %g, por ejemplo %g):" % (et, lo, hi, ini)
            v.Add(wx.StaticText(d, label=txt), 0, wx.LEFT | wx.TOP, 6)
            t = wx.TextCtrl(d, value=mem.get((titulo, k), str(ini)), name=et)
            v.Add(t, 0, wx.EXPAND | wx.ALL, 6)
            ts.append((k, t, et, lo, hi))
        v.Add(d.CreateStdDialogButtonSizer(wx.OK | wx.CANCEL), 0, wx.ALL, 6)
        d.SetSizerAndFit(v)
        ts[0][1].SetFocus()
        ok = d.ShowModal() == wx.ID_OK
        res = {}
        if ok:
            for k, t, et, lo, hi in ts:
                try:
                    x = float(t.GetValue().replace(",", "."))
                except ValueError:
                    self.decir("Valor no válido en %s. No se aplicó." % et)
                    ok = False
                    break
                if not lo <= x <= hi:
                    self.decir("%s tiene que estar entre %g y %g. No se aplicó." % (et, lo, hi))
                    ok = False
                    break
                res[k] = x
                mem[(titulo, k)] = t.GetValue()
        d.Destroy()
        return res if ok else None

    def elegir(self, msg, opciones, titulo="Elegir"):
        d = wx.SingleChoiceDialog(self, msg, titulo, opciones)
        try:
            return d.GetSelection() if d.ShowModal() == wx.ID_OK else None
        finally:
            d.Destroy()

    def ver_pistas(self, sel=None):
        sel = self.pista_i() if sel is None else sel
        items = []
        for i, p in enumerate(self.pr.pistas):
            e = ["Pista %d: %s" % (i + 1, p.nombre), "volumen %+.1f dB" % p.vol,
                 "%d clips" % len(p.clips)]
            if p.pan:
                e.append("panorama %+.0f%%" % (p.pan * 100))
            if p.mute:
                e.append("silenciada")
            if p.solo:
                e.append("solo")
            if p.armada:
                e.append("armada, monitor " + ("encendido" if p.monitor else "apagado"))
            if p.fx:
                e.append("M-Proces " + p.fx)
            items.append(", ".join(e))
        self.lp.Set(items)
        self.lp.SetSelection(min(sel, len(items) - 1))
        self.ver_clips()
        self.SetTitle(NOMBRE + (" - " + os.path.basename(self.ruta_pr) if self.ruta_pr else "")
                      + ("*" if self.pr.modificado else ""))

    def ver_clips(self, sel=None):
        cl = self.pista().clips
        self.lc.Set(["%s%s, empieza en %s, dura %s%s" % (
            "marcado, " if getattr(c, "marcado", False) else "", c.nombre, T(self.sec(c.inicio)), T(self.sec(c.largo)),
            ", ganancia %+.1f dB" % c.gan if c.gan else "") for c in cl])
        if cl:
            self.lc.SetSelection(min(sel if sel is not None else 0, len(cl) - 1))

    def cambiado(self, msg, sel_clip=None):
        self.ver_pistas()
        self.linea.Refresh()
        if sel_clip is not None:
            self.ver_clips(sel_clip)
        self.decir(msg)

    # ---------- tema y vista ----------
    def _ruta_cfg(self):
        return os.path.join(carpeta_datos(), "ajustes.txt")

    def leer_tema(self):
        try:
            t = open(self._ruta_cfg(), encoding="utf-8").read().strip()
            return t if t in TEMAS else "oscuro"
        except Exception:
            return "oscuro"

    def poner_tema(self, nombre):
        self.tema = nombre
        try:
            open(self._ruta_cfg(), "w", encoding="utf-8").write(nombre)
        except Exception:
            pass
        self.aplicar_tema()
        self.decir("Tema " + {"oscuro": "oscuro", "claro": "claro", "contraste": "de alto contraste"}[nombre])

    def leer_tam(self):
        try:
            return max(9, min(32, int(open(self._ruta_cfg() + ".tam", encoding="utf-8").read())))
        except Exception:
            return 11

    def cambiar_tam(self, d):
        self.tam = max(9, min(32, self.tam + d))
        try:
            open(self._ruta_cfg() + ".tam", "w", encoding="utf-8").write(str(self.tam))
        except Exception:
            pass
        self.aplicar_tema()
        self.decir("Tamaño de texto %d." % self.tam)

    def aplicar_tema(self):
        t = TEMAS[self.tema]
        f = wx.Font(self.tam, wx.FONTFAMILY_DEFAULT, wx.FONTSTYLE_NORMAL, wx.FONTWEIGHT_NORMAL)
        for w in (self.lp, self.lc):
            w.SetFont(f)
        for ch in self.panel.GetChildren():
            if isinstance(ch, wx.StaticText):
                ch.SetFont(f)
        self.panel.Layout()
        self.panel.SetBackgroundColour(t["panel"])
        for w in (self.lp, self.lc):
            w.SetBackgroundColour(t["lista_bg"])
            w.SetForegroundColour(t["lista_fg"])
        for ch in self.panel.GetChildren():
            if isinstance(ch, wx.StaticText):
                ch.SetForegroundColour(t["texto"])
        self.panel.Refresh()
        self.linea.Refresh()
        self.medidor.Refresh()

    def zoom(self, f):
        self.linea.acercar(f)
        self.decir("Zoom: %.0f píxeles por segundo." % self.linea.pps)

    def ver_todo(self, _=None):
        self.linea.ajustar_todo()
        self.decir("Se ve todo el proyecto.")

    def decir_duracion(self, _=None):
        """Control Shift J: dice cuánto dura el proyecto editado."""
        n = self.pr.largo()
        if not n:
            self.decir("El proyecto está vacío, dura cero segundos.")
            return
        s = n / float(self.pr.sr)
        m, seg = int(s // 60), int(round(s - int(s // 60) * 60))
        if seg == 60:
            m, seg = m + 1, 0
        txt = []
        if m:
            txt.append("%d %s" % (m, "minuto" if m == 1 else "minutos"))
        if seg or not m:
            txt.append("%d %s" % (seg, "segundo" if seg == 1 else "segundos"))
        self.decir("El proyecto dura %s." % " con ".join(txt))

    def decir_nivel(self, _=None):
        m = self.pr.mezcla()
        if not len(m):
            self.decir("No hay audio.")
            return
        self.decir("Pico de la mezcla %.1f decibelios. Sonoridad aproximada %.1f LUFS." % (E.pico_db(m), E.lufs(m, self.pr.sr)))

    def acerca(self, _=None):
        ruta = os.path.join(os.path.dirname(os.path.abspath(__file__)), "LICENCIA.txt")
        try:
            lic = open(ruta, encoding="utf-8").read()
        except Exception:
            lic = "No se encontró el archivo LICENCIA.txt."
        d = wx.Dialog(self, title="Acerca de", size=(700, 560), style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        v = wx.BoxSizer(wx.VERTICAL)
        v.Add(wx.StaticText(d, label="%s, versión %s. Creado por Osvaldo Luis Ortiz Martínez." % (NOMBRE, VERSION)), 0, wx.ALL, 8)
        t = wx.TextCtrl(d, value=lic, style=wx.TE_MULTILINE | wx.TE_READONLY, name="Términos de licencia")
        v.Add(t, 1, wx.EXPAND | wx.ALL, 8)
        v.Add(d.CreateButtonSizer(wx.CLOSE), 0, wx.ALL | wx.ALIGN_RIGHT, 8)
        d.SetSizer(v)
        d.SetEscapeId(wx.ID_CLOSE)
        t.SetFocus()
        d.ShowModal()
        d.Destroy()

    # ---------- instalación automática (Windows) ----------
    def auto_instalar(self, etiqueta):
        """Descarga el instalador de la release y lo ejecuta en modo silencioso. Devuelve True si lo lanzó."""
        import struct
        import tempfile
        if self.tocando or self.grabando or self.pr.modificado or getattr(self, "descargando", False):
            return False   # no cerrar el programa con trabajo sin guardar: avisa con el cuadro normal
        bits = "64" if struct.calcsize("P") * 8 == 64 else "32"
        asset = None
        for a in getattr(self, "assets", []):
            if a.get("name", "").lower().endswith("instalador-%sbits.exe" % bits):
                asset = a
        if not asset:
            return False
        self.descargando = True

        def trabajo():
            try:
                ruta = os.path.join(tempfile.gettempdir(), "olp-actualizacion-%sbits.exe" % bits)
                req = urllib.request.Request(asset["browser_download_url"], headers={"User-Agent": "ol-producciones-editor-de-audio"})
                with urllib.request.urlopen(req, timeout=60) as r, open(ruta, "wb") as f:
                    while True:
                        b = r.read(1 << 20)
                        if not b:
                            break
                        f.write(b)
                if os.path.getsize(ruta) != int(asset.get("size", -1)):
                    raise IOError("tamaño distinto al publicado")
                wx.CallAfter(self.lanzar_actualizacion, ruta, etiqueta)
            except Exception:
                self.descargando = False
        threading.Thread(target=trabajo, daemon=True).start()
        return True

    def lanzar_actualizacion(self, ruta, etiqueta):
        self.descargando = False
        if self.tocando or self.grabando or self.pr.modificado:
            return      # el usuario empezó a trabajar durante la descarga: se reintenta en la próxima comprobación
        try:
            open(os.path.join(os.environ.get("TEMP", "."), "olp_silencioso.flag"), "w").write("1")
            self.decir("Actualizando a la versión %s. El programa se cerrará y se abrirá solo en unos segundos." % etiqueta)
            subprocess.Popen([ruta], close_fds=True)
        except Exception:
            return
        wx.CallLater(1500, self.Close, True)

    # ---------- actualizaciones ----------
    def buscar_actualizacion(self, manual=False):
        def trabajo():
            try:
                req = urllib.request.Request(
                    "https://api.github.com/repos/%s/releases/latest" % REPO,
                    headers={"User-Agent": "ol-producciones-editor-de-audio", "Accept": "application/vnd.github+json"})
                with urllib.request.urlopen(req, timeout=10) as r:
                    d = json.loads(r.read().decode("utf-8"))
                etiqueta = d.get("tag_name", "")
                url = d.get("html_url", "https://github.com/%s/releases" % REPO)
                nueva = tuple(int(x) for x in re.findall(r"\d+", etiqueta))
                actual = tuple(int(x) for x in re.findall(r"\d+", VERSION))
                self.assets = d.get("assets", [])
                wx.CallAfter(self.resultado_actualizacion, nueva, actual, etiqueta, url, manual, None)
            except Exception as ex:
                wx.CallAfter(self.resultado_actualizacion, None, None, "", "", manual, ex)
        threading.Thread(target=trabajo, daemon=True).start()
        if manual:
            self.decir("Buscando actualizaciones.")

    def resultado_actualizacion(self, nueva, actual, etiqueta, url, manual, error):
        if error is not None or not nueva:
            if manual:
                self.aviso("No se pudo comprobar si hay una versión nueva. Revisa tu conexión a internet e inténtalo otra vez.")
            return
        if nueva > actual:
            if sys.platform == "win32" and self.auto_instalar(etiqueta):
                return
            if not manual and self.avisada == nueva:
                return
            self.avisada = nueva
            r = wx.MessageBox("Hay una versión nueva: %s. Su versión es la %s. ¿Abrir la página de descarga ahora? "
                              "Descargue el instalador y ejecútelo para actualizar." % (etiqueta, VERSION),
                              "Actualización disponible", wx.YES_NO | wx.ICON_INFORMATION, self)
            if r == wx.YES:
                webbrowser.open(url)
        elif manual:
            self.aviso("Ya tienes la última versión, la %s." % VERSION)

    # ---------- menús ----------
    def _menus(self):
        mb = wx.MenuBar()

        def menu(titulo, items):
            m = wx.Menu()
            for it in items:
                if it is None:
                    m.AppendSeparator()
                else:
                    mi = m.Append(wx.ID_ANY, it[0])
                    self.Bind(wx.EVT_MENU, it[1], mi)
            mb.Append(m, titulo)

        menu("&Archivo", [
            ("&Nuevo proyecto\tCtrl+N", self.nuevo),
            ("&Abrir proyecto...\tCtrl+Shift+O", self.abrir_pr),
            ("&Configuración...\tCtrl+O", self.configuracion),
            ("&Guardar proyecto\tCtrl+S", self.guardar_pr),
            ("Guardar proyecto &como...", lambda e: self.guardar_pr(e, True)),
            None,
            ("&Importar audio a la pista, en el cursor...\tCtrl+I", self.importar),
            ("Elegir archivos para &trabajar...\tCtrl+Shift+I", self.importar),
            ("&Exportar mezcla...\tCtrl+E", self.exportar),
            ("&Renderizar la mezcla y exportarla...\tCtrl+Alt+R", self.renderizar),
            ("Exportar solo la &pista seleccionada...", self.exportar_pista),
            None,
            ("&Salir\tAlt+F4", lambda e: self.Close())])
        menu("&Edición", [
            ("&Deshacer\tCtrl+Z", self.on_undo),
            ("&Rehacer\tCtrl+Y", self.on_redo),
            None,
            ("D&ividir el clip en el cursor\tS", self.dividir),
            ("&Marcar o desmarcar el clip para editar\tCtrl+Space", self.marcar_clip),
            ("&Añadir el clip del cursor a los marcados\tA", self.anadir_marcado),
            ("Seleccionar &todo\tCtrl+A", self.seleccionar_todo),
            ("Seleccionar el &item del cursor\tD", self.seleccionar_item),
            ("Marcar el &inicio del corte en el cursor\t1", self.corte_inicio),
            ("Marcar el &final del corte y marcar lo de en medio\t2", self.corte_fin),
            ("Ir al siguiente clip marcado (Control flecha derecha)", self.ir_marcado),
            ("Volver al audio original (Control flecha izquierda)", self.volver_original),
            ("Ir al audio &grabado\tW", self.ir_grabado),
            ("&Quitar todas las marcas", self.quitar_marcas),
            ("&Eliminar clip\tDelete", self.eliminar),
            ("Eliminar audio o pista (según dónde estés)\tCtrl+X", self.quitar_ctrl_x),
            ("Du&plicar clip a continuación\tCtrl+D", self.duplicar),
            ("&Copiar clip\tCtrl+C", self.copiar),
            ("&Pegar clip en el cursor\tCtrl+V", self.pegar),
            ("&Recortar inicio del clip hasta el cursor\tCtrl+[", self.rec_ini),
            ("Recortar &final del clip desde el cursor\tCtrl+]", self.rec_fin),
            ("&Mover clip a un tiempo...\tCtrl+Alt+M", self.mover),
            ("&Mezclar todo\tCtrl+M", self.mezclar),
            ("&Unir los clips de la pista en un solo audio\tCtrl+Alt+U", self.unir_pista),
            ("&Ganancia del clip...", self.gan_clip),
            ("Fundido de e&ntrada del clip...", lambda e: self.fade_clip(True)),
            ("Fundido de &salida del clip...", lambda e: self.fade_clip(False)),
            ("Fundido &cruzado con el clip siguiente...", self.cruzado)])
        menu("&Pistas", [
            ("&Nueva pista\tCtrl+T", self.nueva_pista),
            ("A&uto duck, bajar la música cuando habla la voz...\tCtrl+Alt+D", self.auto_duck),
            ("&Armar o desarmar la pista para grabar\tF7", self.armar_pista),
            ("Apagar o encender el &monitor de la pista\tF8", self.monitor_pista),
            ("&Eliminar pista", self.del_pista),
            ("&Renombrar la pista actual...\tCtrl+Shift+R", self.ren_pista),
            ("&Volumen de la pista...", self.vol_pista),
            ("&Panorama de la pista...", self.pan_pista),
            ("&Silenciar o activar pista\tCtrl+K", self.mute_pista),
            ("S&olo de la pista\tCtrl+J", self.solo_pista),
            ("&Procesador M-Proces de la pista...", self.fx_pista),
            ("&Ecualizador de la pista...", self.eq_pista)])
        menu("&Efectos", [
            ("Convertir a es&téreo (mono a estéreo)\tU", self.a_estereo),
            ("Convertir a mono (estéreo a mono)\tY", self.a_mono),
            ("&Normalizar clip...", self.normalizar_clip),
            ("&M-Proces sobre el clip...", self.mproces_clip),
            ("&Ecualizador sobre el clip...", self.eq_clip),
            ("E&co sobre el clip...", self.eco_clip),
            ("&Reverberación sobre el clip...", self.reverb_clip),
            ("Reducir &ruido en pausas del clip...", self.ruido_clip),
            ("&Invertir clip", lambda e: self.fx_clip(E.invertir, "inversión")),
            ("&Quitar voz principal del clip (hacer pista)...", self.quitar_voz_clip),
            ("Se&parar voces en pistas (voz, música, coros, bajo)...\tV", self.separar_voces),
            ("Más efectos de &estudio...", self.mas_efectos)])
        menu("Mú&sica", [
            ("&Tempo en pulsos por minuto...", self.tempo),
            ("&Pulsos por compás...", self.compas),
            ("&Ajustar el cursor al pulso más cercano\tCtrl+B", self.ajustar_cursor),
            ("Ajustar clip a la &rejilla de pulsos", self.ajustar_clip),
            ("&Repetir clip varias veces...\tCtrl+R", self.repetir),
            ("Crear pista de &metrónomo...", self.crear_metronomo),
            ("Insertar &tono de prueba en el cursor...", self.insertar_tono),
            ("Paso del cursor: &elegir...", self.elegir_paso)])
        menu("&Wipes", [
            ("&Insertar wipe en el cursor, en la pista...\tCtrl+W", self.wipe_insertar),
            ("Abrir la &carpeta de mis wipes", self.abrir_carpeta_wipes)])
        menu("&Marcadores", [
            ("&Añadir marcador en el cursor\tCtrl+Shift+M", self.marc_add),
            ("Marcador &anterior\tCtrl+F7", lambda e: self.marc_ir(-1)),
            ("Marcador &siguiente\tCtrl+F8", lambda e: self.marc_ir(1)),
            ("&Lista de marcadores...", self.marc_lista)])
        menu("&Reproducción", [
            ("&Reproducir o pausar\tF5", self.alternar),
            ("Reproducir solo el &clip seleccionado\tF6", self.rep_clip),
            ("&Detener\tF4", self.detener_todo),
            ("&Grabar en la pista, en el cursor (la barra espaciadora detiene)\tR", self.alternar_grabacion)])
        menu("&Ver", [
            ("Tema &oscuro", lambda e: self.poner_tema("oscuro")),
            ("Tema &claro", lambda e: self.poner_tema("claro")),
            ("Tema de alto &contraste", lambda e: self.poner_tema("contraste")),
            None,
            ("&Acercar\tCtrl+=", lambda e: self.zoom(1.5)),
            ("A&lejar\tCtrl+-", lambda e: self.zoom(1 / 1.5)),
            ("Ver &todo el proyecto\tCtrl+0", self.ver_todo),
            ("Texto &más grande\tCtrl+Shift+=", lambda e: self.cambiar_tam(2)),
            ("Texto m&ás pequeño\tCtrl+Shift+-", lambda e: self.cambiar_tam(-2)),
            None,
            ("Decir el &nivel de la mezcla\tF3", self.decir_nivel),
            ("Decir cuánto &dura el proyecto\tCtrl+Shift+J", self.decir_duracion)])
        menu("A&yuda", [
            ("&Teclas\tF1", self.ayuda),
            ("&Lista de comandos y atajos\tF12", self.comandos),
            ("&Dónde estoy\tF2", self.donde),
            ("&Buscar actualizaciones", lambda e: self.buscar_actualizacion(True)),
            ("&Acerca de", self.acerca)])
        self.SetMenuBar(mb)

    # ---------- teclado global ----------
    def on_tecla(self, ev):
        k = ev.GetKeyCode()
        if isinstance(self.FindFocus(), wx.Button) and k in (wx.WXK_SPACE, wx.WXK_RETURN) and not ev.ControlDown():
            ev.Skip()
            return
        if k == wx.WXK_SPACE and ev.ControlDown():
            self.marcar_en_cursor()
            return
        if k in (ord("1"), ord("2"), wx.WXK_NUMPAD1, wx.WXK_NUMPAD2) and not ev.ControlDown() \
                and not ev.AltDown() and not ev.ShiftDown() \
                and not isinstance(self.FindFocus(), (wx.TextCtrl, wx.Button)):
            if k in (ord("1"), wx.WXK_NUMPAD1):
                self.corte_inicio()
            else:
                self.corte_fin()
            return
        if k in (ord("A"), ord("a")) and not ev.ControlDown() and not ev.AltDown() and not ev.ShiftDown() \
                and not isinstance(self.FindFocus(), (wx.TextCtrl, wx.Button)):
            self.anadir_marcado()
            return
        if k in (ord("A"), ord("a")) and ev.ControlDown() and not ev.AltDown() and not ev.ShiftDown() \
                and not isinstance(self.FindFocus(), wx.TextCtrl):
            self.seleccionar_todo()
            return
        if k in (ord("D"), ord("d")) and not ev.ControlDown() and not ev.AltDown() and not ev.ShiftDown() \
                and not isinstance(self.FindFocus(), (wx.TextCtrl, wx.Button)):
            self.seleccionar_item()
            return
        if k in (ord("U"), ord("u")) and ev.ControlDown() and (ev.AltDown() or ev.ShiftDown()):
            self.unir_pista()
            return
        if k in (ord("W"), ord("w")) and not ev.ControlDown() and not ev.AltDown() and not ev.ShiftDown() \
                and not isinstance(self.FindFocus(), (wx.TextCtrl, wx.Button)):
            self.ir_grabado()
            return
        if k in (ord("R"), ord("r")) and ev.ControlDown() and ev.AltDown() and not ev.ShiftDown():
            self.renderizar()
            return
        if k in (ord("D"), ord("d")) and ev.ControlDown() and (ev.AltDown() or ev.ShiftDown()):
            self.auto_duck()
            return
        if k in (wx.WXK_LEFT, wx.WXK_RIGHT) and ev.ControlDown() and not ev.AltDown() and not ev.ShiftDown() \
                and self.lista_marcados():
            if k == wx.WXK_RIGHT:
                self.ir_marcado()
            else:
                self.volver_original()
            return
        if k == wx.WXK_SPACE and self.grabando:
            self.parar_grabacion()
            return
        if k == wx.WXK_SPACE:
            self.alternar()
            return
        paso = 10.0 if ev.ControlDown() else (0.1 if ev.ShiftDown() else self.paso)
        if k in (wx.WXK_LEFT, wx.WXK_RIGHT) and not ev.AltDown():
            sg = -1 if k == wx.WXK_LEFT else 1
            was = self.tocando
            if was:
                self.detener(False)
            self.cursor = int(max(0, self.cursor + sg * self.muestras(paso)))
            if was:
                self.reproducir(self.cursor)
            else:
                self.decir(T(self.sec(self.cursor)))
            return
        if k in (wx.WXK_PAGEUP, wx.WXK_PAGEDOWN) and not ev.ControlDown() and not ev.AltDown():
            sg = -1 if k == wx.WXK_PAGEUP else 1
            was = self.tocando
            if was:
                self.detener(False)
            self.cursor = int(min(max(0, self.cursor + sg * self.muestras(30.0)), max(0, self.pr.largo())))
            if was:
                self.reproducir(self.cursor)
            else:
                self.decir("%s 30 segundos, %s." % ("Atrás" if sg < 0 else "Adelante", T(self.sec(self.cursor))))
            return
        if k in (ord("J"), ord("j")) and ev.ControlDown() and ev.ShiftDown() and not ev.AltDown():
            self.decir_duracion()
            return
        if k == wx.WXK_HOME and not ev.ControlDown():
            self.cursor = 0
            self.decir("Inicio.")
            return
        if k == wx.WXK_END and not ev.ControlDown():
            self.cursor = self.pr.largo()
            self.decir("Final, " + T(self.sec(self.cursor)))
            return
        ev.Skip()

    # ---------- proyecto ----------
    def confirmar(self):
        if self.pr.modificado and self.pr.largo():
            return wx.MessageBox("Hay cambios sin guardar. ¿Continuar?", "Cambios sin guardar",
                                 wx.YES_NO | wx.NO_DEFAULT, self) == wx.YES
        return True

    def nuevo(self, _=None):
        if self.confirmar():
            self.detener(True)
            self.pr, self.cursor, self.ruta_pr = M.Proyecto(), 0, None
            self.ver_pistas(0)
            self.decir("Proyecto nuevo.")

    def abrir_pr(self, _=None):
        if not self.confirmar():
            return
        with wx.DirDialog(self, "Carpeta del proyecto") as d:
            if d.ShowModal() != wx.ID_OK:
                return
            c = d.GetPath()
        try:
            self.pr = M.Proyecto.abrir(c)
        except Exception as ex:
            self.aviso("No se pudo abrir: %s" % ex)
            return
        self.ruta_pr, self.cursor = c, 0
        self.ver_pistas(0)
        self.decir("Proyecto abierto, %d %s." % (len(self.pr.pistas), "pista" if len(self.pr.pistas) == 1 else "pistas"))

    def guardar_pr(self, _=None, como=False):
        if self.ruta_pr is None or como:
            with wx.DirDialog(self, "Elija o cree la carpeta del proyecto",
                              style=wx.DD_DEFAULT_STYLE) as d:
                if d.ShowModal() != wx.ID_OK:
                    return
                self.ruta_pr = d.GetPath()
        try:
            self.pr.guardar(self.ruta_pr)
        except Exception as ex:
            self.aviso("No se pudo guardar: %s" % ex)
            return
        self.ver_pistas()
        self.decir("Proyecto guardado.")

    def on_cerrar(self, ev):
        if self.confirmar():
            self.detener(True)
            ev.Skip()

    def importar(self, _=None):
        with wx.FileDialog(self, "Importar audio", wildcard="Audio|*.wav;*.mp3;*.flac;*.ogg;*.aiff|Todos|*.*",
                           style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST | wx.FD_MULTIPLE) as d:
            if d.ShowModal() != wx.ID_OK:
                return
            rutas = d.GetPaths()
        self.decir("Procesando.")
        wx.Yield()
        self.pr.guardar_estado()
        pos = self.cursor
        for r in rutas:
            try:
                x, sr = E.cargar(r)
            except Exception as ex:
                self.aviso("No se pudo abrir %s: %s" % (os.path.basename(r), ex))
                continue
            x = E.remuestrear(x, sr, self.pr.sr)
            self.pr.añadir_clip(self.pista_i(), x, pos, os.path.splitext(os.path.basename(r))[0])
            pos += len(x)
        self.cambiado("Ya ha procesado. Importado en la pista %d." % (self.pista_i() + 1))

    FORMATOS = [("MP3", ".mp3"), ("WAV 16 bits", ".wav"), ("FLAC 24 bits", ".flac"),
                ("OGG Vorbis", ".ogg"), ("AIFF", ".aiff")]
    KBPS = ["320", "256", "224", "192", "160", "128"]

    def _carpeta_defecto(self):
        c = getattr(self, "_exp_dir", None)
        if c and os.path.isdir(c):
            return c
        if self.ruta_pr and os.path.isdir(self.ruta_pr):
            return self.ruta_pr
        home = os.path.expanduser("~")
        for n in ("Documents", "Documentos"):
            p = os.path.join(home, n)
            if os.path.isdir(p):
                return p
        return home

    def _guardar_audio(self, x, titulo, boton="Renderizar", verbo="Renderizando", fin="Proyecto renderizado"):
        """Cuadro: nombre del proyecto, formato (flecha abajo), frecuencia, calidad, nivel, carpeta y el botón."""
        if not len(x):
            self.decir("No hay audio para exportar.")
            return
        d = wx.Dialog(self, title=titulo)
        v = wx.BoxSizer(wx.VERTICAL)
        base = os.path.basename(self.ruta_pr) if self.ruta_pr else ""
        v.Add(wx.StaticText(d, label="&Nombre del proyecto:"), 0, wx.LEFT | wx.TOP, 6)
        tn = wx.TextCtrl(d, value=getattr(self, "_exp_nombre", base) or "Mi proyecto", name="Nombre del proyecto")
        v.Add(tn, 0, wx.EXPAND | wx.ALL, 6)
        elecciones = []
        for et, ops, ini in (("&Formato de audio, con flecha abajo eliges:", [f[0] for f in self.FORMATOS], getattr(self, "_exp_fmt", 0)),
                             ("F&recuencia:", ["44100 Hz", "48000 Hz"], getattr(self, "_exp_hz", 0)),
                             ("&Calidad del MP3 en kilobits por segundo, hasta 320:", self.KBPS, getattr(self, "_exp_kb", 0)),
                             ("&Nivel de salida:", ["Mantener el nivel tal cual", "Radio: sonoridad -16 LUFS aproximada",
                                                    "Música en streaming: -14 LUFS aproximada",
                                                    "Máximo volumen sin pasar de -1 dB (pico)"],
                              getattr(self, "_exp_niv", 0))):
            v.Add(wx.StaticText(d, label=et), 0, wx.LEFT | wx.TOP, 6)
            ch = wx.Choice(d, choices=ops, name=et.replace("&", "").rstrip(":"))
            ch.SetSelection(ini)
            v.Add(ch, 0, wx.EXPAND | wx.ALL, 6)
            elecciones.append(ch)
        v.Add(wx.StaticText(d, label="Carpeta donde se &guarda:"), 0, wx.LEFT | wx.TOP, 6)
        tc = wx.TextCtrl(d, value=self._carpeta_defecto(), name="Carpeta donde se guarda")
        v.Add(tc, 0, wx.EXPAND | wx.ALL, 6)
        fila = wx.BoxSizer(wx.HORIZONTAL)
        bok = wx.Button(d, wx.ID_OK, label=boton)
        bok.SetDefault()
        fila.Add(bok, 0, wx.ALL, 6)
        fila.Add(wx.Button(d, wx.ID_CANCEL, label="Cancelar"), 0, wx.ALL, 6)
        v.Add(fila, 0, wx.ALL, 6)
        d.SetSizerAndFit(v)
        tn.SetFocus()
        ok = d.ShowModal() == wx.ID_OK
        nombre = tn.GetValue().strip()
        carpeta = tc.GetValue().strip()
        fmt, hz, kb, niv = [c.GetSelection() for c in elecciones]
        d.Destroy()
        if not ok:
            return
        if not nombre:
            self.decir("Escribe un nombre para el proyecto.")
            return
        nombre = re.sub(r'[\\/:*?"<>|]', "_", nombre)
        try:
            os.makedirs(carpeta, exist_ok=True)
        except Exception:
            self.decir("No se pudo usar esa carpeta.")
            return
        self._exp_nombre, self._exp_fmt, self._exp_hz, self._exp_kb, self._exp_niv = nombre, fmt, hz, kb, niv
        self._exp_dir = carpeta
        ext = self.FORMATOS[fmt][1]
        ruta = os.path.join(carpeta, nombre + ext)
        if os.path.exists(ruta):
            k = 2
            while os.path.exists(os.path.join(carpeta, "%s %d%s" % (nombre, k, ext))):
                k += 1
            ruta = os.path.join(carpeta, "%s %d%s" % (nombre, k, ext))
        sr = self.pr.sr
        self.decir(verbo + ".")
        wx.Yield()
        try:
            x = E.exportar_audio(x, sr, ruta, [44100, 48000][hz], int(self.KBPS[kb]), niv)
        except Exception as ex:
            self.aviso("No se pudo guardar: %s" % ex)
            return
        self.decir("%s. %s, en la carpeta %s. Pico %.1f decibelios, sonoridad %.1f LUFS aproximada." % (
            fin, os.path.basename(ruta), carpeta, E.pico_db(x), E.lufs(x, [44100, 48000][hz])))

    def exportar(self, _=None):
        self._guardar_audio(self.pr.mezcla(), "Exportar mezcla", "Exportar", "Exportando", "Audio exportado")

    def unir_pista(self, _=None):
        """Control Alt U: junta los clips de la pista (o solo los marcados de la pista) en un único audio."""
        p = self.pista()
        cs = [c for c in p.clips if getattr(c, "marcado", False)]
        if len(cs) < 2:
            cs = list(p.clips)
        if len(cs) < 2:
            self.decir("Hace falta más de un clip en la pista para unir.")
            return
        self.decir("Procesando.")
        wx.Yield()
        ini = min(c.inicio for c in cs)
        fin = max(c.fin for c in cs)
        buf = np.zeros((fin - ini, 2), dtype=np.float32)
        for c in cs:
            a = c.audio()
            buf[c.inicio - ini:c.inicio - ini + len(a)] += a
        self.pr.guardar_estado()
        p.clips = [k for k in p.clips if not any(k is c for c in cs)]
        nuevo = M.Clip(buf, ini, "Audio unido")
        p.clips.append(nuevo)
        p.clips.sort(key=lambda k: k.inicio)
        self.cambiado("Ya ha procesado. %d clips unidos en un solo audio." % len(cs), p.clips.index(nuevo))

    def mezclar(self, _=None):
        """Control M: calcula la mezcla de todas las pistas (con auto duck, efectos y límite)."""
        if not self.pr.largo():
            self.decir("No hay audio para mezclar.")
            return
        self.decir("Procesando mezclas.")
        wx.Yield()
        try:
            x = self.pr.mezcla()
        except Exception as ex:
            self.decir("Error al mezclar: %s" % ex)
            return
        self.linea.Refresh()
        self.decir("La mezcla ha sido procesada.")
        return x

    def renderizar(self, _=None):
        """Control Alt R: mezcla todo y exporta el resultado a un archivo."""
        if not self.pr.largo():
            self.decir("No hay audio para renderizar.")
            return
        try:
            x = self.pr.mezcla()
        except Exception as ex:
            self.decir("Error al mezclar: %s" % ex)
            return
        self._guardar_audio(x, "Renderizar", "Renderizar", "Renderizando", "Proyecto renderizado")

    def exportar_pista(self, _=None):
        self._guardar_audio(self.pr.pista_audio(self.pista(), self.pr.largo()), "Exportar pista", "Exportar", "Exportando", "Pista exportada")

    # ---------- historial ----------
    def on_undo(self, _=None):
        self.decir("Deshecho." if self.pr.undo() else "Nada que deshacer.")
        self.ver_pistas()

    def on_redo(self, _=None):
        self.decir("Rehecho." if self.pr.redo() else "Nada que rehacer.")
        self.ver_pistas()

    # ---------- clips ----------
    def dividir(self, _=None):
        c = self.clip()
        if not c:
            return
        if not (c.inicio < self.cursor < c.fin):
            self.decir("El cursor no está dentro del clip seleccionado. Está en %s y el clip va de %s a %s." % (
                T(self.sec(self.cursor)), T(self.sec(c.inicio)), T(self.sec(c.fin))))
            return
        self.pr.guardar_estado()
        d = self.pr.dividir(c, self.cursor)
        p = self.pista()
        p.clips.append(d)
        p.clips.sort(key=lambda k: k.inicio)
        self.cambiado("Clip dividido en %s." % T(self.sec(self.cursor)), p.clips.index(c))

    def eliminar(self, _=None):
        cs = self.clips_objetivo()
        if cs:
            self.pr.guardar_estado()
            for p in self.pr.pistas:
                p.clips = [k for k in p.clips if not any(k is c for c in cs)]
            self.cambiado("Audio eliminado.", 0)

    def quitar_ctrl_x(self, _=None):
        """Control X: en la lista de pistas borra la pista elegida; en la lista de clips (o con clips marcados) borra el audio."""
        marcados = any(getattr(c, "marcado", False) for p in self.pr.pistas for c in p.clips)
        if self.FindFocus() is self.lp and not marcados:
            self.del_pista()
        else:
            self.eliminar()

    def duplicar(self, _=None):
        c = self.clip()
        if c:
            self.pr.guardar_estado()
            d = c.copiar()
            d.inicio = c.fin
            self.pista().clips.append(d)
            self.pista().clips.sort(key=lambda k: k.inicio)
            self.cambiado("Audio añadido.")

    def copiar(self, _=None):
        cs = self.clips_objetivo()
        if cs:
            base = min(c.inicio for c in cs)
            self.clip_pb = []
            for c in sorted(cs, key=lambda k: k.inicio):
                d = c.copiar()
                d.marcado = False
                self.clip_pb.append((d, c.inicio - base))
            self.decir("Audio copiado.")

    def pegar(self, _=None):
        if not self.clip_pb:
            self.decir("No hay audio copiado.")
            return
        self.pr.guardar_estado()
        pl = self.pista().clips
        for c, desp in self.clip_pb:
            d = c.copiar()
            d.inicio = self.cursor + desp
            pl.append(d)
        pl.sort(key=lambda k: k.inicio)
        self.cambiado("Audio pegado.")

    def rec_ini(self, _=None):
        c = self.clip()
        if c:
            self.pr.guardar_estado()
            if self.pr.recortar_ini(c, self.cursor):
                self.cambiado("Inicio recortado.")
            else:
                self.pr.deshacer.pop()
                self.decir("El cursor debe estar dentro del clip.")

    def rec_fin(self, _=None):
        c = self.clip()
        if c:
            self.pr.guardar_estado()
            if self.pr.recortar_fin(c, self.cursor):
                self.cambiado("Final recortado.")
            else:
                self.pr.deshacer.pop()
                self.decir("El cursor debe estar dentro del clip.")

    def mover(self, _=None):
        c = self.clip()
        if c:
            v = self.num("Nuevo inicio del clip en segundos:", "Mover clip", round(self.sec(c.inicio), 3))
            if v is not None:
                self.pr.guardar_estado()
                c.inicio = max(0, self.muestras(v))
                self.pista().clips.sort(key=lambda k: k.inicio)
                self.cambiado("Clip movido a %s." % T(self.sec(c.inicio)))

    def gan_clip(self, _=None):
        cs = self.clips_objetivo()
        if cs:
            v = self.num("Ganancia en decibelios:", "Ganancia del clip", cs[0].gan)
            if v is not None:
                self.pr.guardar_estado()
                for c in cs:
                    c.gan = v
                self.cambiado("Ganancia %+.1f decibelios en %d %s." % (v, len(cs), "clip" if len(cs) == 1 else "clips"))

    def fade_clip(self, entrada):
        cs = self.clips_objetivo()
        if cs:
            v = self.num("Segundos:", "Fundido", 1)
            if v is not None:
                self.pr.guardar_estado()
                for c in cs:
                    if entrada:
                        c.fin_in = self.muestras(v)
                    else:
                        c.fin_out = self.muestras(v)
                self.cambiado("Fundido aplicado a %d %s." % (len(cs), "clip" if len(cs) == 1 else "clips"))

    def cruzado(self, _=None):
        c = self.clip()
        if not c:
            return
        cl = self.pista().clips
        i = cl.index(c)
        if i + 1 >= len(cl):
            self.decir("No hay clip siguiente en esta pista.")
            return
        v = self.num("Segundos de fundido cruzado:", "Fundido cruzado", 2)
        if v is None:
            return
        n = min(self.muestras(v), c.largo, cl[i + 1].largo)
        self.pr.guardar_estado()
        sig = cl[i + 1]
        sig.inicio = c.fin - n
        c.fin_out = n
        sig.fin_in = n
        cl.sort(key=lambda k: k.inicio)
        self.cambiado("Fundido cruzado de %s." % T(self.sec(n)))

    # ---------- pistas ----------
    def nueva_pista(self, _=None):
        p1 = self.pr.pistas[0]
        if not getattr(self, "p1_preguntada", False) and p1.nombre == "Pista 1" and len(self.pr.pistas) == 1:
            # primer Control T: solo se pone nombre a la pista 1; el siguiente crea la pista 2
            self.p1_preguntada = True
            d = wx.TextEntryDialog(self, "Nombre de la pista 1:", "Pista 1", p1.nombre)
            if d.ShowModal() == wx.ID_OK and d.GetValue().strip():
                self.pr.guardar_estado()
                p1.nombre = d.GetValue().strip()
            d.Destroy()
            self.ver_pistas(0)
            self.lp.SetSelection(0)
            self.cambiado("Pista 1 creada, %s. Pulsa Control T para crear la pista 2." % p1.nombre)
            return
        self.pr.guardar_estado()
        self.pr.pistas.append(M.Pista("Pista %d" % (len(self.pr.pistas) + 1)))
        n = len(self.pr.pistas)
        self.ver_pistas(n - 1)
        self.lp.SetSelection(n - 1)
        self.ver_clips()
        d = wx.TextEntryDialog(self, "Nombre de la pista nueva:", "Pista %d creada" % n, self.pr.pistas[-1].nombre)
        if d.ShowModal() == wx.ID_OK and d.GetValue().strip():
            self.pr.pistas[-1].nombre = d.GetValue().strip()
            self.ver_pistas(n - 1)
            self.lp.SetSelection(n - 1)
        d.Destroy()
        self.decir("Pista %d creada, %s." % (n, self.pr.pistas[-1].nombre))

    def del_pista(self, _=None):
        if len(self.pr.pistas) <= 1:
            self.decir("Debe quedar al menos una pista.")
            return
        self.pr.guardar_estado()
        del self.pr.pistas[self.pista_i()]
        self.ver_pistas(0)
        self.decir("Pista eliminada.")

    def ren_pista(self, _=None):
        n = self.pista_i()
        d = wx.TextEntryDialog(self, "Nombre de la pista %d:" % (n + 1), "Renombrar la pista %d" % (n + 1), self.pista().nombre)
        if d.ShowModal() == wx.ID_OK and d.GetValue().strip():
            self.pr.guardar_estado()
            self.pista().nombre = d.GetValue().strip()
            d.Destroy()
            self.ver_pistas(n)
            self.lp.SetSelection(n)
            self.cambiado("Pista %d renombrada, %s." % (n + 1, self.pista().nombre))
        else:
            d.Destroy()

    def vol_pista(self, _=None):
        v = self.num("Volumen en decibelios (0 es normal):", "Volumen", self.pista().vol)
        if v is not None:
            self.pr.guardar_estado()
            self.pista().vol = v
            self.cambiado("Volumen %+.1f decibelios." % v)

    def pan_pista(self, _=None):
        v = self.num("Panorama de -100 (izquierda) a 100 (derecha):", "Panorama", self.pista().pan * 100)
        if v is not None:
            self.pr.guardar_estado()
            self.pista().pan = max(-1, min(1, v / 100))
            self.cambiado("Panorama %+.0f por ciento." % v)

    def mute_pista(self, _=None):
        self.pr.guardar_estado()
        p = self.pista()
        p.mute = not p.mute
        self.cambiado("Pista silenciada." if p.mute else "Pista activada.")

    def armar_pista(self, _=None):
        p = self.pista()
        p.armada = not p.armada
        i = self.pista_i()
        self.ver_pistas(i)
        self.lp.SetSelection(i)
        self.decir("Pista %d armada para grabar." % (i + 1) if p.armada else "Pista %d desarmada." % (i + 1))

    def monitor_pista(self, _=None):
        p = self.pista()
        p.monitor = not p.monitor
        i = self.pista_i()
        self.ver_pistas(i)
        self.lp.SetSelection(i)
        self.decir("Monitor de la pista %d %s." % (i + 1, "encendido" if p.monitor else "apagado"))

    def pista_grabacion(self):
        for i, p in enumerate(self.pr.pistas):
            if p.armada:
                return i
        return self.pista_i()

    def solo_pista(self, _=None):
        self.pr.guardar_estado()
        p = self.pista()
        p.solo = not p.solo
        self.cambiado("Solo activado." if p.solo else "Solo desactivado.")

    def fx_pista(self, _=None):
        n = ["Ninguno"] + list(E.PRESETS_MPROCES)
        i = self.elegir("M-Proces en esta pista:", n, "M-Proces")
        if i is not None:
            self.pr.guardar_estado()
            self.pista().fx = None if i == 0 else n[i]
            self.cambiado("M-Proces: " + n[i])

    def eq_pista(self, _=None):
        v = self._pedir_eq()
        if v:
            self.pr.guardar_estado()
            self.pista().eq = v
            self.cambiado("Ecualizador de pista ajustado.")

    def _pedir_eq(self):
        g = self.num("Graves en decibelios (-12 a 12):", "Ecualizador", 0)
        m = self.num("Medios en decibelios:", "Ecualizador", 0)
        a = self.num("Agudos en decibelios:", "Ecualizador", 0)
        return None if None in (g, m, a) else (g, m, a)

    # ---------- efectos destructivos sobre clip ----------
    def fx_clip(self, fn, nombre):
        cs = self.clips_objetivo()
        if not cs:
            return
        self.pr.guardar_estado()
        self.decir("Procesando.")
        wx.Yield()
        try:
            for c in cs:
                self.pr.reemplazar_audio(c, fn(c.audio()))
                c.gan, c.fin_in, c.fin_out = 0.0, 0, 0
        except Exception as ex:
            self.pr.deshacer.pop()
            self.pr.undo() if False else None
            self.aviso("Error: %s" % ex)
            return
        self.cambiado("Ya ha procesado. %s aplicado a %s." % (nombre.capitalize(), "el clip" if len(cs) == 1 else "%d clips" % len(cs)))

    @staticmethod
    def es_mono(x):
        return len(x) == 0 or float(np.max(np.abs(x[:, 0] - x[:, 1]))) < 1e-5

    def a_mono(self, _=None):
        """Letra Y: pasa el audio de estéreo a mono (mezcla izquierda y derecha en los dos canales)."""
        cs = [c for c in self.clips_objetivo() if not self.es_mono(c.audio())]
        if not self.clips_objetivo():
            self.decir("No hay clip.")
            return
        if not cs:
            self.decir("El audio ya es mono.")
            return
        self.decir("Procesando.")
        wx.Yield()
        self.pr.guardar_estado()
        for c in cs:
            x = c.audio()
            m = ((x[:, 0] + x[:, 1]) * 0.5).astype(np.float32)
            self.pr.reemplazar_audio(c, np.stack([m, m], axis=1))
            c.gan, c.fin_in, c.fin_out = 0.0, 0, 0
        self.cambiado("Ya ha procesado. Audio convertido a mono.")

    def a_estereo(self, _=None):
        """Letra U: pasa el audio de mono a estéreo (el canal derecho se retrasa unos 15 milisegundos)."""
        cs = [c for c in self.clips_objetivo() if self.es_mono(c.audio())]
        if not self.clips_objetivo():
            self.decir("No hay clip.")
            return
        if not cs:
            self.decir("El audio ya es estéreo.")
            return
        self.decir("Procesando.")
        wx.Yield()
        self.pr.guardar_estado()
        for c in cs:
            x = c.audio()
            m = x[:, 0].astype(np.float32)
            d = max(1, int(self.pr.sr * 0.015))
            der = np.concatenate([np.zeros(d, np.float32), m])[:len(m)]
            self.pr.reemplazar_audio(c, np.stack([m, der * 0.95], axis=1).astype(np.float32))
            c.gan, c.fin_in, c.fin_out = 0.0, 0, 0
        self.cambiado("Ya ha procesado. Audio convertido a estéreo.")

    def mproces_clip(self, _=None):
        n = list(E.PRESETS_MPROCES)
        i = self.elegir("Ajuste M-Proces:", n, "M-Proces")
        if i is not None:
            self.fx_clip(lambda a: E.mproces(a, self.pr.sr, n[i]), "M-Proces " + n[i])

    def mas_efectos(self, _=None):
        sr = self.pr.sr
        nombres = ["Quitar desfase de corriente continua (DC)", "Puerta de ruido",
                   "De-esser: reducir eses fuertes en la voz", "Chorus", "Flanger", "Ensanchar estéreo",
                   "Intercambiar canales izquierdo y derecho", "Cambiar velocidad y tono juntos",
                   "Cambiar duración sin cambiar el tono", "Cambiar tono sin cambiar la duración"]
        i = self.elegir("Efecto de estudio para el clip:", nombres, "Más efectos")
        if i is None:
            return
        f = None
        if i == 0:
            f = lambda a: E.quitar_dc(a)
        elif i == 1:
            r = self.formulario("Puerta de ruido", [("u", "Umbral en decibelios", -45, -80, -10),
                                                    ("a", "Rapidez al abrir en milisegundos", 5, 1, 500),
                                                    ("l", "Rapidez al cerrar en milisegundos", 150, 10, 2000)])
            if r: f = lambda a: E.puerta_ruido(a, sr, r["u"], r["a"], r["l"])
        elif i == 2:
            r = self.formulario("De-esser", [("d", "Cuántos decibelios baja las eses", 6, 1, 20),
                                             ("f", "Frecuencia desde donde actúa en hercios", 6500, 3000, 10000),
                                             ("s", "Sensibilidad en porcentaje, más bajo es más fuerte", 30, 5, 90)])
            if r: f = lambda a: E.de_esser(a, sr, r["d"], r["f"], r["s"] / 100.0)
        elif i == 3:
            r = self.formulario("Chorus", [("m", "Cantidad en porcentaje", 50, 0, 100)])
            if r: f = lambda a: E.chorus(a, sr, r["m"] / 100.0)
        elif i == 4:
            r = self.formulario("Flanger", [("m", "Cantidad en porcentaje", 60, 0, 100)])
            if r: f = lambda a: E.flanger(a, sr, r["m"] / 100.0)
        elif i == 5:
            r = self.formulario("Ensanchar estéreo", [("w", "Anchura en porcentaje, 100 es la original", 150, 0, 300)])
            if r: f = lambda a: E.ensanchar_estereo(a, sr, r["w"] / 100.0)
        elif i == 6:
            f = E.intercambiar_canales
        elif i == 7:
            r = self.formulario("Velocidad", [("v", "Factor de velocidad, 1 normal, 2 el doble de rápido", 1, 0.25, 8)])
            if r and r["v"] != 1: f = lambda a: E.cambiar_velocidad(a, sr, r["v"])
        elif i == 8:
            r = self.formulario("Duración", [("v", "Factor de duración, 1 igual, 2 el doble de largo", 1, 0.25, 4)])
            if r and r["v"] != 1: f = lambda a: E.estirar_tiempo(a, sr, r["v"])
        else:
            r = self.formulario("Tono", [("s", "Semitonos, 12 es una octava arriba", 0, -12, 12)])
            if r and r["s"] != 0: f = lambda a: E.cambiar_tono(a, sr, r["s"])
        if f is not None:
            self.fx_clip(f, nombres[i].split(":")[0].lower())

    def quitar_voz_clip(self, _=None):
        op = [("Fuerza completa", 1.0), ("Fuerza media", 0.7), ("Suave", 0.4)]
        i = self.elegir("Quita la voz principal (la del centro del estéreo) y deja los coros "
                        "abiertos y los instrumentos. No es perfecto. Fuerza:", [o[0] for o in op],
                        "Quitar voz principal")
        if i is not None:
            self.fx_clip(lambda a: E.quitar_voz_principal(a, self.pr.sr, op[i][1]),
                         "quitar voz principal, " + op[i][0].lower())

    def separar_voces(self, _=None):
        """Letra V: reparte el clip en pistas (voz principal, música, coros, bajo)."""
        c = self.clip()
        if not c:
            return
        x = c.audio()
        if len(x) == 0 or self.es_mono(x):
            self.decir("Este clip es mono, no se puede separar la voz.")
            return
        op = [("Voz principal", "voz"), ("Música sin la voz principal", "musica"),
              ("Coros y ambiente de los lados", "coros"), ("Bajo y bombo", "bajo")]
        d = wx.Dialog(self, title="Separar voces")
        v = wx.BoxSizer(wx.VERTICAL)
        v.Add(wx.StaticText(d, label="&Pistas que quieres crear (Espacio marca o desmarca):"), 0, wx.ALL, 6)
        lb = wx.CheckListBox(d, choices=[o[0] for o in op], name="Pistas que quieres crear")
        lb.Check(0)
        lb.Check(1)
        lb.SetSelection(0)
        v.Add(lb, 0, wx.EXPAND | wx.ALL, 6)
        v.Add(d.CreateStdDialogButtonSizer(wx.OK | wx.CANCEL), 0, wx.ALL, 6)
        d.SetSizerAndFit(v)
        lb.SetFocus()
        ok = d.ShowModal() == wx.ID_OK
        que = [op[i][1] for i in range(len(op)) if lb.IsChecked(i)]
        d.Destroy()
        if not ok:
            return
        if not que:
            self.decir("No elegiste ninguna pista.")
            return
        self.decir("Procesando.")
        wx.Yield()
        try:
            res = E.separar_voces(x, self.pr.sr, que)
        except Exception as ex:
            self.decir("Error: %s" % ex)
            return
        self.pr.guardar_estado()
        nombres = dict((k, n) for n, k in op)
        for k in ("voz", "musica", "coros", "bajo"):
            if k in res:
                p = M.Pista(nombres[k])
                p.clips.append(M.Clip(res[k].astype(np.float32), c.inicio, nombres[k]))
                self.pr.pistas.append(p)
        n = len(self.pr.pistas)
        self.ver_pistas(n - 1)
        self.lp.SetSelection(n - 1)
        self.ver_clips()
        self.cambiado("Ya ha procesado. Se %s %d %s. No es perfecto: separa por el centro del estéreo, sin inteligencia artificial." % ("creó" if len(res) == 1 else "crearon", len(res), "pista" if len(res) == 1 else "pistas"))

    def eq_clip(self, _=None):
        r = self.formulario("Ecualizador", [("g", "Graves en decibelios", 0, -18, 18),
                                            ("m", "Medios en decibelios", 0, -18, 18),
                                            ("a", "Agudos en decibelios", 0, -18, 18)])
        if r:
            self.fx_clip(lambda a: E.ecualizar(a, self.pr.sr, r["g"], r["m"], r["a"]), "ecualizador")

    def normalizar_clip(self, _=None):
        r = self.formulario("Normalizar", [("p", "Pico objetivo en decibelios", -1, -24, 0)])
        if r:
            self.fx_clip(lambda a: E.normalizar(a, r["p"]), "normalización")

    def ruido_clip(self, _=None):
        r = self.formulario("Reducir ruido", [("u", "Umbral del ruido en decibelios", -50, -80, -20)])
        if r:
            self.fx_clip(lambda a: E.reducir_ruido_simple(a, self.pr.sr, r["u"]), "reducción de ruido")

    def reverb_clip(self, _=None):
        if not self.clips_objetivo():
            self.decir("No hay clip.")
            return
        d = wx.Dialog(self, title="Reverberación")
        v = wx.BoxSizer(wx.VERTICAL)
        campos = []
        for et, k, ini in (("&Tamaño de la sala, duración de la cola en segundos, de 0.2 a 8 (por ejemplo 1.8):", "dur", "1.8"),
                           ("&Cantidad de reverberación, de 0 a 100 por ciento (por ejemplo 30):", "mez", "30"),
                           ("&Brillo, de 0 oscura a 100 brillante (por ejemplo 60):", "bri", "60"),
                           ("&Pre retardo en milisegundos, de 0 a 200 (por ejemplo 20):", "pre", "20")):
            v.Add(wx.StaticText(d, label=et), 0, wx.LEFT | wx.TOP, 6)
            t = wx.TextCtrl(d, value=getattr(self, "_rv_" + k, ini), name=et.replace("&", "").split(",")[0])
            v.Add(t, 0, wx.EXPAND | wx.ALL, 6)
            campos.append((k, t))
        v.Add(d.CreateStdDialogButtonSizer(wx.OK | wx.CANCEL), 0, wx.ALL, 6)
        d.SetSizerAndFit(v)
        campos[0][1].SetFocus()
        ok = d.ShowModal() == wx.ID_OK
        vals = {}
        try:
            for k, t in campos:
                vals[k] = float(t.GetValue().replace(",", "."))
        except ValueError:
            ok = False
            self.decir("Valor no válido. No se aplicó la reverberación.")
        d.Destroy()
        if not ok or len(vals) < 4:
            return
        for k, t in campos:
            setattr(self, "_rv_" + k, t.GetValue())
        sr = self.pr.sr
        self.fx_clip(lambda a: E.reverb(a, sr, vals["mez"] / 100.0, vals["dur"], vals["bri"] / 100.0, vals["pre"]),
                     "reverberación")

    def eco_clip(self, _=None):
        r = self.formulario("Eco", [("r", "Retardo en milisegundos", 300, 20, 2000),
                                    ("n", "Número de repeticiones", 3, 1, 10),
                                    ("m", "Volumen de cada repetición en porcentaje", 40, 5, 90)])
        if r:
            self.fx_clip(lambda a: E.eco(a, self.pr.sr, r["r"], int(r["n"]), r["m"] / 100.0), "eco")

    # ---------- música ----------
    def tempo(self, _=None):
        v = self.num("Pulsos por minuto (30 a 300):", "Tempo", self.pr.bpm)
        if v and 30 <= v <= 300:
            self.pr.guardar_estado()
            self.pr.bpm = v
            self.decir("Tempo %.1f pulsos por minuto." % v)

    def compas(self, _=None):
        v = self.num("Pulsos por compás:", "Compás", self.pr.por_compas)
        if v and 1 <= v <= 16:
            self.pr.guardar_estado()
            self.pr.por_compas = int(v)
            self.decir("%d pulsos por compás." % int(v))

    def ajustar_cursor(self, _=None):
        self.cursor = self.pr.a_beat(self.cursor)
        b = self.cursor // self.pr.beat()
        self.decir("Cursor en compás %d pulso %d, %s." % (
            b // self.pr.por_compas + 1, b % self.pr.por_compas + 1, T(self.sec(self.cursor))))

    def ajustar_clip(self, _=None):
        c = self.clip()
        if c:
            self.pr.guardar_estado()
            c.inicio = self.pr.a_beat(c.inicio)
            self.pista().clips.sort(key=lambda k: k.inicio)
            self.cambiado("Clip ajustado al pulso.")

    def repetir(self, _=None):
        c = self.clip()
        if not c:
            return
        v = self.num("Cuántas copias extra:", "Repetir", 3)
        if not v or v < 1 or v > 200:
            return
        self.pr.guardar_estado()
        pos = c.fin
        for _i in range(int(v)):
            d = c.copiar()
            d.inicio = pos
            self.pista().clips.append(d)
            pos += c.largo
        self.pista().clips.sort(key=lambda k: k.inicio)
        self.cambiado("Repetido %d veces." % int(v))

    def crear_metronomo(self, _=None):
        v = self.num("Cuántos compases:", "Metrónomo", 8)
        if not v:
            return
        self.pr.guardar_estado()
        self.pr.pistas.append(M.Pista("Metrónomo"))
        self.pr.añadir_clip(len(self.pr.pistas) - 1,
                            E.metronomo(self.pr.sr, self.pr.bpm, int(v), self.pr.por_compas), 0, "Metrónomo")
        self.ver_pistas(len(self.pr.pistas) - 1)
        self.decir("Pista de metrónomo creada.")

    def insertar_tono(self, _=None):
        f = self.num("Frecuencia en hercios:", "Tono", 440)
        d = self.num("Duración en segundos:", "Tono", 2)
        if f and d:
            self.pr.guardar_estado()
            self.pr.añadir_clip(self.pista_i(), E.tono(self.pr.sr, f, d), self.cursor, "Tono %d Hz" % f)
            self.cambiado("Tono insertado.")

    # ---------- dispositivos de audio ----------
    def _ruta_disp(self):
        return self._ruta_cfg() + ".dispositivos"

    def disp_guardados(self):
        try:
            import json
            return json.load(open(self._ruta_disp(), encoding="utf-8"))
        except Exception:
            return {}

    def disp_lista(self, tipo):
        """Lista de (nombre, indice) del tipo 'entrada' o 'salida', en la API de audio predeterminada."""
        campo = "max_input_channels" if tipo == "entrada" else "max_output_channels"
        res = []
        if sd is None:
            return res
        try:
            api = sd.query_hostapis(sd.default.hostapi if isinstance(sd.default.hostapi, int) else 0)
            for i in api["devices"]:
                d = sd.query_devices(i)
                if d[campo] > 0:
                    res.append((d["name"], i))
        except Exception:
            try:
                for i, d in enumerate(sd.query_devices()):
                    if d[campo] > 0:
                        res.append((d["name"], i))
            except Exception:
                pass
        return res

    def disp_idx(self, tipo):
        """Indice del dispositivo elegido, o None para el predeterminado de Windows."""
        nombre = self.disp_guardados().get(tipo)
        if not nombre:
            return None
        for n, i in self.disp_lista(tipo):
            if n == nombre:
                return i
        return None

    def pasos_op(self):
        return [("1 segundo", 1.0), ("0.1 segundo", 0.1), ("0.5 segundo", 0.5), ("5 segundos", 5.0),
                ("Un pulso del tempo", 60.0 / self.pr.bpm)]

    def configuracion(self, _=None):
        """Ventana de configuración con pestañas: Dispositivos, Apariencia, Reproducción, Actualizaciones."""
        guard = self.disp_guardados()
        d = wx.Dialog(self, title="Configuración")
        raiz = wx.BoxSizer(wx.VERTICAL)
        nb = wx.Notebook(d)
        nb.SetName("Pestañas de configuración")

        def pagina(titulo):
            p = wx.Panel(nb)
            s = wx.BoxSizer(wx.VERTICAL)
            p.SetSizer(s)
            nb.AddPage(p, titulo)
            return p, s

        def campo(p, s, rotulo, nombres, sel):
            s.Add(wx.StaticText(p, label=rotulo), 0, wx.ALL, 6)
            ch = wx.Choice(p, choices=nombres, name=rotulo)
            ch.SetSelection(sel)
            s.Add(ch, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)
            return ch

        # Pestaña 1: dispositivos
        p, s = pagina("Dispositivos")
        disp = {}
        if sd is None:
            s.Add(wx.StaticText(p, label="No se encontró la biblioteca de audio (sounddevice)."), 0, wx.ALL, 6)
        else:
            for tipo, rotulo in (("entrada", "Micrófono de entrada:"), ("salida", "Salida de audio:")):
                nombres = ["Predeterminado de Windows"] + [n for n, _i in self.disp_lista(tipo)]
                sel = nombres.index(guard[tipo]) if guard.get(tipo) in nombres else 0
                disp[tipo] = (campo(p, s, rotulo, nombres, sel), nombres)
        # Pestaña 2: apariencia
        p, s = pagina("Apariencia")
        temas = [("oscuro", "Tema oscuro"), ("claro", "Tema claro"), ("contraste", "Tema de alto contraste")]
        ch_tema = campo(p, s, "Tema:", [t[1] for t in temas], [t[0] for t in temas].index(self.tema))
        s.Add(wx.StaticText(p, label="Tamaño del texto (9 a 32):"), 0, wx.ALL, 6)
        sp = wx.SpinCtrl(p, min=9, max=32, initial=self.tam, name="Tamaño del texto")
        s.Add(sp, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)
        # Pestaña 3: reproducción
        p, s = pagina("Edición")
        ops = self.pasos_op()
        actual = [k for k, o in enumerate(ops) if abs(o[1] - self.paso) < 1e-6]
        ch_paso = campo(p, s, "Paso de las flechas izquierda y derecha:", [o[0] for o in ops], actual[0] if actual else 0)
        # Pestaña 4: actualizaciones
        p, s = pagina("Actualizaciones")
        s.Add(wx.StaticText(p, label="El programa busca actualizaciones solo cada 90 minutos."), 0, wx.ALL, 6)
        b = wx.Button(p, label="Buscar actualizaciones ahora")
        b.Bind(wx.EVT_BUTTON, lambda e: self.buscar_actualizacion(True))
        s.Add(b, 0, wx.ALL, 6)

        raiz.Add(nb, 1, wx.EXPAND | wx.ALL, 6)
        raiz.Add(d.CreateStdDialogButtonSizer(wx.OK | wx.CANCEL), 0, wx.ALL, 6)
        d.SetSizerAndFit(raiz)
        d.SetMinSize((460, 300))
        nb.SetFocus()
        if d.ShowModal() == wx.ID_OK:
            nuevo = {}
            for tipo, (ch, nombres) in disp.items():
                if ch.GetSelection() > 0:
                    nuevo[tipo] = nombres[ch.GetSelection()]
            if disp:
                try:
                    import json
                    json.dump(nuevo, open(self._ruta_disp(), "w", encoding="utf-8"))
                except Exception:
                    pass
            t = temas[ch_tema.GetSelection()][0]
            if t != self.tema:
                self.poner_tema(t)
            if sp.GetValue() != self.tam:
                self.cambiar_tam(sp.GetValue() - self.tam)
            self.paso = ops[max(0, ch_paso.GetSelection())][1]
            self.decir("Configuración guardada. Micrófono: %s. Salida: %s." % (
                nuevo.get("entrada", "predeterminado de Windows"), nuevo.get("salida", "predeterminada de Windows")))
        d.Destroy()

    TECLAS_EXTRA = [
        ("Reproducir o detener", "Espacio o F5"), ("Detener", "F4"), ("Escuchar el clip", "F6"),
        ("Grabar", "R"), ("Detener la grabación o el audio", "Barra espaciadora o F4"), ("Mover el cursor", "Flechas izquierda y derecha"),
        ("Mover el cursor 10 segundos", "Control con flechas izquierda y derecha"),
        ("Mover el cursor en pasos finos", "Shift con flechas izquierda y derecha"),
        ("Ir al inicio", "Inicio"), ("Ir al final", "Fin"),
        ("Marcar o desmarcar el clip", "Control Espacio"),
        ("Armar la pista para grabar", "F7"), ("Apagar o encender el monitor", "F8"),
        ("Pista nueva", "Control T"), ("Configuración", "Control O"), ("Abrir proyecto", "Control Shift O")]

    @staticmethod
    def atajo_hablado(at):
        """Convierte 'Ctrl+Alt+U' en 'Control Alt U', para que el lector lo diga bien."""
        pal = {"Ctrl": "Control", "Space": "Espacio", "Delete": "Suprimir", "-": "menos", "=": "más",
               "[": "corchete izquierdo", "]": "corchete derecho"}
        return " ".join(pal.get(p, p) for p in at.split("+") if p != "") + (" más" if at.endswith("++") else "")

    def comandos(self, _=None):
        """Lista explorable de todos los comandos del menú y sus atajos. Intro ejecuta el comando elegido."""
        filas, accion = [], []
        mb = self.GetMenuBar()
        for k in range(mb.GetMenuCount()):
            tm = mb.GetMenuLabelText(k)
            for it in mb.GetMenu(k).GetMenuItems():
                if it.IsSeparator():
                    continue
                et = it.GetItemLabel()
                nom, _, at = et.partition("\t")
                nom = nom.replace("&", "").rstrip(".")
                filas.append("%s, %s: %s" % (tm, nom, self.atajo_hablado(at) if at else "sin atajo"))
                accion.append(it.GetId())
        for nom, at in self.TECLAS_EXTRA:
            filas.append("Tecla, %s: %s" % (nom, at))
            accion.append(None)
        d = wx.Dialog(self, title="Comandos y atajos")
        v = wx.BoxSizer(wx.VERTICAL)
        v.Add(wx.StaticText(d, label="Comandos (flechas para recorrer, Intro para ejecutar, Escape para cerrar):"), 0, wx.ALL, 6)
        lb = wx.ListBox(d, choices=filas, name="Comandos")
        lb.SetMinSize((620, 320))
        lb.SetSelection(0)
        v.Add(lb, 1, wx.EXPAND | wx.ALL, 6)
        v.Add(d.CreateStdDialogButtonSizer(wx.CANCEL), 0, wx.ALL, 6)
        d.SetSizerAndFit(v)
        res = {"id": None}

        def ejecutar(_e=None):
            i = lb.GetSelection()
            if i != wx.NOT_FOUND and accion[i] is not None:
                res["id"] = accion[i]
                d.EndModal(wx.ID_OK)

        def tecla(e):
            if e.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER):
                ejecutar()
            else:
                e.Skip()
        lb.Bind(wx.EVT_KEY_DOWN, tecla)
        lb.Bind(wx.EVT_LISTBOX_DCLICK, ejecutar)
        lb.SetFocus()
        d.ShowModal()
        d.Destroy()
        if res["id"] is not None:
            wx.CallAfter(lambda: self.ProcessEvent(wx.CommandEvent(wx.EVT_MENU.typeId, res["id"])))

    def elegir_paso(self, _=None):
        op = [("1 segundo", 1.0), ("0.1 segundo", 0.1), ("0.5 segundo", 0.5), ("5 segundos", 5.0),
              ("Un pulso del tempo", 60.0 / self.pr.bpm)]
        i = self.elegir("Paso de las flechas izquierda y derecha:", [o[0] for o in op], "Paso")
        if i is not None:
            self.paso = op[i][1]
            self.decir("Paso: " + op[i][0])

    # ---------- wipes ----------
    def carpeta_wipes(self):
        c = os.path.join(carpeta_datos(), "wipes")
        os.makedirs(c, exist_ok=True)
        # primera vez: copia el aviso inicial que trae el programa
        orig = os.path.join(os.path.dirname(os.path.abspath(__file__)), "wipes")
        try:
            for f in os.listdir(orig):
                if not os.path.exists(os.path.join(c, f)):
                    import shutil
                    shutil.copy(os.path.join(orig, f), c)
        except Exception:
            pass
        return c

    def wipe_insertar(self, _=None):
        carp = self.carpeta_wipes()
        archivos = sorted(f for f in os.listdir(carp)
                          if f.lower().endswith((".wav", ".mp3", ".flac", ".ogg", ".aiff")))
        op = ["Generado: " + t for t in E.TIPOS_WIPE] + ["Archivo: " + f for f in archivos] + \
             ["Elegir otro archivo de mi computadora..."]
        i = self.elegir("Wipe a insertar en el cursor. Sus propios archivos van en la carpeta wipes del programa:",
                        op, "Wipes")
        if i is None:
            return
        if i < len(E.TIPOS_WIPE):
            x, nombre = E.generar_wipe(self.pr.sr, E.TIPOS_WIPE[i]), E.TIPOS_WIPE[i]
        else:
            if i == len(op) - 1:
                with wx.FileDialog(self, "Archivo de wipe", style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST) as d:
                    if d.ShowModal() != wx.ID_OK:
                        return
                    ruta = d.GetPath()
            else:
                ruta = os.path.join(carp, archivos[i - len(E.TIPOS_WIPE)])
            try:
                x, sr = E.cargar(ruta)
            except Exception as ex:
                self.aviso("No se pudo abrir: %s" % ex)
                return
            x, nombre = E.remuestrear(x, sr, self.pr.sr), os.path.splitext(os.path.basename(ruta))[0]
        self.pr.guardar_estado()
        self.pr.añadir_clip(self.pista_i(), x, self.cursor, "Wipe " + nombre)
        self.cambiado("Wipe insertado: " + nombre)

    def abrir_carpeta_wipes(self, _=None):
        if sys.platform == "darwin":
            subprocess.Popen(["open", self.carpeta_wipes()])
        else:
            os.startfile(self.carpeta_wipes())

    # ---------- marcadores ----------
    def marc_add(self, _=None):
        n = wx.GetTextFromUser("Nombre del marcador:", "Marcador", "Marcador %d" % (len(self.pr.marcadores) + 1), self)
        if n:
            self.pr.guardar_estado()
            self.pr.marcadores = sorted(self.pr.marcadores + [(self.cursor, n)])
            self.decir("Marcador añadido: " + n)

    def marc_ir(self, d):
        m = self.pr.marcadores
        c = [x for x in m if (x[0] > self.cursor if d > 0 else x[0] < self.cursor)]
        if not c:
            self.decir("No hay más marcadores en esa dirección.")
            return
        x = c[0] if d > 0 else c[-1]
        self.cursor = x[0]
        self.decir("%s, %s" % (x[1], T(self.sec(x[0]))))

    def marc_lista(self, _=None):
        m = self.pr.marcadores
        if not m:
            self.decir("No hay marcadores.")
            return
        i = self.elegir("Ir a marcador:", ["%s, %s" % (n, T(self.sec(p))) for p, n in m], "Marcadores")
        if i is not None:
            self.cursor = m[i][0]
            self.decir("%s, %s" % (m[i][1], T(self.sec(self.cursor))))

    # ---------- reproducción y grabación ----------
    def reproducir(self, ini, fin=None, datos=None):
        if sd is None:
            self.aviso("No se encontró la biblioteca de audio (sounddevice).")
            return
        self.detener(False)
        x = self.pr.mezcla() if datos is None else datos
        fin = len(x) if fin is None else min(fin, len(x))
        if ini >= fin:
            self.decir("No hay audio en esa posición.")
            return
        try:
            sd.play(x[ini:fin], self.pr.sr, device=self.disp_idx("salida"))
        except Exception:
            try:
                sd.play(x[ini:fin], self.pr.sr)
                self.decir("La salida elegida no se pudo abrir; uso la predeterminada de Windows.")
            except Exception as ex:
                self.aviso("No se pudo abrir la salida de audio: %s" % ex)
                return
        self.fuente_rep = x
        self.tocando, self.t0, self.p0, self.fin_rep = True, time.time(), ini, fin
        self.decir("Reproduciendo.")

    def pos_rep(self):
        return min(self.p0 + int((time.time() - self.t0) * self.pr.sr), self.fin_rep)

    def detener(self, hablar=False):
        if self.tocando and sd is not None:
            sd.stop()
            self.cursor = self.pos_rep()
            self.tocando = False
            if hablar:
                self.decir("Detenido.")

    def alternar(self, _=None):
        if self.tocando:
            self.detener(True)
        else:
            self.reproducir(self.cursor)
            if self.tocando:
                self.decir("Reproducido.")

    def rep_clip(self, _=None):
        c = self.clip()
        if c:
            self.reproducir(0, None, c.audio())
            if self.tocando:
                self.decir("Reproducido.")

    def on_timer(self, _):
        if self.tocando:
            p = self.pos_rep()
            if p >= self.fin_rep:
                self.tocando = False
                self.cursor = self.fin_rep
                self.medidor.poner(0, 0)
                self.decir("Fin de la reproducción.")
            else:
                self.cursor = p
                x = self.pr._cache if self.pr._cache is not None else None
                if x is not None and self.fuente_rep is x:
                    v = np.abs(x[p:p + int(self.pr.sr * 0.05)])
                    if len(v):
                        self.medidor.poner(float(v[:, 0].max()), float(v[:, -1].max()))
            self.linea.Refresh()
        elif self.grabando and self.rec_trozos:
            v = np.abs(self.rec_trozos[-1])
            self.medidor.poner(float(v[:, 0].max()), float(v[:, 1].max()))
        elif max(self.medidor.nivel) > 0.001:
            self.medidor.poner(0, 0)

    def grabar(self, _=None):
        if sd is None:
            self.aviso("No se encontró la biblioteca de audio (sounddevice).")
            return
        if self.grabando:
            return
        self.detener(False)
        self.rec_trozos = []
        self.rec_pos = self.cursor
        self.rec_pista = self.pista_grabacion()
        pm = self.pr.pistas[self.rec_pista]

        cola = collections.deque(maxlen=64)

        def cb(indata, frames, t, status):
            self.rec_trozos.append(indata.copy())
            if pm.monitor:
                cola.append(indata.copy())
        di = self.disp_idx("entrada")
        cands = [di] if di is not None else []
        cands.append(None)
        ultimo = None
        abierto = None
        for dev in cands:
            try:
                info = sd.query_devices(dev, "input")
            except Exception as ex:
                ultimo = ex
                continue
            maxc = int(info.get("max_input_channels", 0)) or 1
            canales = []
            for c in (1, 2, maxc):
                if 1 <= c <= maxc and c not in canales:
                    canales.append(c)
            tasas = [float(self.pr.sr)]
            try:
                tasas.append(float(info.get("default_samplerate") or self.pr.sr))
            except Exception:
                pass
            for tasa in tasas:
                for c in canales:
                    try:
                        s = sd.InputStream(samplerate=tasa, channels=c, dtype="float32", callback=cb, device=dev)
                        s.start()
                        abierto = (s, c, tasa)
                        break
                    except Exception as ex:
                        ultimo = ex
                if abierto:
                    break
            if abierto:
                if dev is None and di is not None:
                    self.decir("El micrófono elegido no se pudo abrir; uso el predeterminado de Windows.")
                break
        if not abierto:
            self.grabando = None
            self.aviso("No se pudo abrir el micrófono: %s" % ultimo)
            return
        self.grabando, self.rec_canales, self.rec_tasa = abierto
        self.rec_salida = None
        if pm.monitor:
            try:
                do = self.disp_idx("salida")
                inf = sd.query_devices(do, "output")
                cs = 2 if int(inf.get("max_output_channels", 2)) >= 2 else 1
                nc = self.rec_canales

                def cbs(outdata, frames, t, status):
                    outdata[:] = 0
                    if cola:
                        x = cola.popleft()
                        n = min(len(x), frames)
                        if cs == 2:
                            y = np.repeat(x[:n, :1], 2, axis=1) if nc == 1 else x[:n, :2]
                        else:
                            y = x[:n, :1]
                        outdata[:n, :y.shape[1]] = y
                self.rec_salida = sd.OutputStream(samplerate=self.rec_tasa, channels=cs, dtype="float32", callback=cbs, device=do)
                self.rec_salida.start()
            except Exception:
                self.rec_salida = None
        self.decir("Grabando.")

    def alternar_grabacion(self, _=None):
        """Letra R: solo empieza a grabar. No detiene; para detener se usa la barra espaciadora."""
        if self.grabando:
            self.decir("Ya está grabando. Para detener, pulsa la barra espaciadora.")
        else:
            self.grabar()

    def detener_todo(self, _=None):
        """Barra espaciadora y F4: detienen la grabación o el audio que suena."""
        if self.grabando:
            self.parar_grabacion()
        else:
            self.detener(True)

    def parar_grabacion(self, _=None):
        if not self.grabando:
            self.decir("No se está grabando.")
            return
        for s in (self.grabando, getattr(self, "rec_salida", None)):
            try:
                if s is not None:
                    s.stop()
                    s.close()
            except Exception:
                pass
        self.grabando = None
        self.rec_salida = None
        if not self.rec_trozos:
            self.decir("No se grabó nada.")
            return
        x = np.concatenate(self.rec_trozos).astype(np.float32)
        if x.ndim == 1:
            x = x[:, None]
        if x.shape[1] == 1:
            x = np.repeat(x, 2, axis=1)
        elif x.shape[1] > 2:
            x = x[:, :2]
        tasa = getattr(self, "rec_tasa", self.pr.sr)
        if abs(tasa - self.pr.sr) > 1 and len(x) > 1:
            n = int(round(len(x) * self.pr.sr / tasa))
            pos = np.linspace(0, len(x) - 1, n)
            x = np.stack([np.interp(pos, np.arange(len(x)), x[:, k]) for k in (0, 1)], axis=1).astype(np.float32)
        self.pr.guardar_estado()
        self.ultima_grabacion = self.pr.añadir_clip(getattr(self, "rec_pista", self.pista_i()), x, self.rec_pos, "Grabación")
        self.cursor = self.rec_pos
        self.ver_pistas(self.rec_pista)
        try:
            ci = self.pr.pistas[self.rec_pista].clips.index(self.ultima_grabacion)
        except ValueError:
            ci = None
        self.elegir_clip(self.rec_pista, ci)
        self.linea.Refresh()
        self.decir("Detenido. Grabación en la pista %d, el cursor está al principio, en %s. "
                   "Control Espacio la marca." % (self.rec_pista + 1, T(self.sec(self.rec_pos))))

    # ---------- ayuda ----------
    def donde(self, _=None):
        p = self.pista()
        self.decir("Cursor en %s. Pista %d, %s. Duración total %s. Tempo %.0f pulsos por minuto." % (
            T(self.sec(self.cursor)), self.pista_i() + 1, p.nombre, T(self.sec(self.pr.largo())), self.pr.bpm))

    def ayuda(self, _=None):
        self.aviso(
            "Tabulador: pasar entre la lista de pistas y la lista de clips. Flechas arriba y abajo: elegir.\n"
            "Espacio o F5: reproducir, y al pulsar otra vez detiene el audio donde está. F4: detener (también detiene la grabación). La barra espaciadora detiene la grabación. F6: escuchar el clip.\n"
            "Flechas izquierda y derecha: mover el cursor. Shift: 0.1 segundo. Control: 10 segundos.\n"
            "Inicio y Fin: principio y final. F2: dónde estoy.\n"
            "S: dividir el clip en el cursor. Suprimir: eliminar clip. Control X: elimina el audio si estás en la lista de clips o hay clips marcados, y la pista si estás en la lista de pistas; se deshace con Control Z.\n"
            "Control Espacio: marcar o desmarcar clips (de cualquier pista); los efectos, la ganancia, los fundidos y Suprimir se aplican a todos los marcados.\n"
            "Control I o Control Shift I: elegir los archivos para trabajar. Control M: mezclar todo. Control Alt U: unir los clips de la pista en un solo audio. Control E: exportar la mezcla. Control Alt R: mezclar y renderizar a un archivo. Control S: guardar proyecto.\n"
            "Control Z y Control Y: deshacer y rehacer. Control C y V: copiar y pegar el audio marcado (o el clip elegido). Avisos: audio copiado, pegado, añadido, eliminado; grabando; detenido con la barra espaciadora.\n"
            "Control K: silenciar pista. Control J: solo. Control Alt M: mover clip.\n"
            "R: empezar a grabar (la R no detiene; para detener, la barra espaciadora). F7: armar la pista. F8: apagar o encender el monitor. U: de mono a estéreo. Y: de estéreo a mono. Control T: pista nueva, con un cuadro para ponerle nombre. Control Shift R: renombrar la pista actual. V: separar voces, un cuadro donde eliges qué pistas crear (voz principal, música, coros, bajo) a partir del clip elegido. Control Alt D: auto duck, un cuadro donde marcas las pistas de música; la pista que no marques es la voz. Tiene botón de vista previa. Al moverte con flecha arriba y abajo se dice en qué pista estás. Control F7 y Control F8: marcador anterior y siguiente. Control Espacio: pausa en el sitio donde estás, para cortar, y marca el clip del cursor. A: añade el clip del cursor a los marcados. Control flecha derecha: ir al siguiente marcado. Control flecha izquierda: volver al audio original. W: ir al audio grabado. Control O: configuración, con pestañas (dispositivos de audio, apariencia, edición, actualizaciones). F12: lista de comandos y atajos, que se recorre con las flechas. Control Shift O: abrir proyecto. Control B: ajustar al pulso.\n"
            "Con el ratón: clic en una pista o clip para elegirlo, arrastrar un clip para moverlo (también a otra pista), clic derecho para el menú de la pista y botones visibles arriba (Importar, Reproducir, Detener, Grabar, Dividir, Eliminar, Deshacer, Rehacer, Acercar, Alejar).\nAlt abre los menús: Archivo, Edición, Pistas, Efectos, Música, Wipes, Marcadores, Reproducción.", "Ayuda")


def _error_fatal(texto):
    """Muestra el error en un cuadro (lo lee el lector de pantalla) y lo guarda."""
    ruta = os.path.join(carpeta_datos(), "error.log")
    try:
        open(ruta, "a", encoding="utf-8").write(texto + "\n")
    except Exception:
        pass
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(
            0, "El editor tuvo un error y se cerró.\n\n" + texto[-900:] +
            "\n\nEl detalle está en el archivo " + ruta, "Error", 0x10)
    except Exception:
        print(texto)


def main():
    try:
        app = wx.App(False)
        Ventana().Show()
        app.MainLoop()
    except Exception:
        import traceback
        _error_fatal(traceback.format_exc())


if __name__ == "__main__":
    main()
