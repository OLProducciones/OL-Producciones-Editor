"""ol producciones editor de audio - editor de audio multipista accesible para Windows.
Funciona con NVDA, JAWS y Narrator. Todo se maneja con teclado y menús."""
import os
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

NOMBRE = "ol producciones editor de audio"
VERSION = "0.4.4"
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

    def clic(self, ev):
        x, y = ev.GetPosition()
        self.v.cursor = max(0, int(self.seg_de(x) * self.v.pr.sr))
        if y > ALTO_REGLA:
            i = (y - ALTO_REGLA + self.y0) // ALTO_CARRIL
            if 0 <= i < len(self.v.pr.pistas):
                self.v.lp.SetSelection(i)
                self.v.ver_clips()
        self.v.decir(T(self.v.sec(self.v.cursor)))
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
        self.lp.Bind(wx.EVT_LISTBOX, lambda e: (self.ver_clips(), self.linea.Refresh()))
        self.lc.Bind(wx.EVT_LISTBOX, lambda e: self.linea.Refresh())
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
        self.decir("Bienvenido a %s, creado por Osvaldo Luis Ortiz Martínez. Control I para importar audio. F1 para ayuda." % NOMBRE)

    # ---------- utilidades ----------
    def decir(self, msg):
        self.SetStatusText(msg)
        if _SALIDA is not None:
            try:
                _SALIDA.speak(msg, interrupt=True)
                return
            except Exception:
                pass
        # sin voz directa: aviso breve que el lector sí lee
        wx.MessageBox(msg, NOMBRE, wx.OK, self)

    def aviso(self, msg, titulo=NOMBRE):
        wx.MessageBox(msg, titulo, wx.OK | wx.ICON_INFORMATION, self)

    def sec(self, m):
        return m / self.pr.sr

    def muestras(self, s):
        return int(round(s * self.pr.sr))

    def pista_i(self):
        i = self.lp.GetSelection()
        return 0 if i == wx.NOT_FOUND else i

    def pista(self):
        return self.pr.pistas[self.pista_i()]

    def clip(self):
        i = self.lc.GetSelection()
        cl = self.pista().clips
        if i == wx.NOT_FOUND or i >= len(cl):
            self.decir("Seleccione primero un clip en la lista de clips.")
            return None
        return cl[i]

    def num(self, msg, titulo, defecto):
        v = wx.GetTextFromUser(msg, titulo, str(defecto), self)
        try:
            return float(v.replace(",", "."))
        except ValueError:
            return None

    def elegir(self, msg, opciones, titulo=NOMBRE):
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
        self.lc.Set(["%s, empieza en %s, dura %s%s" % (
            c.nombre, T(self.sec(c.inicio)), T(self.sec(c.largo)),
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
        d = wx.Dialog(self, title="Acerca de " + NOMBRE, size=(700, 560), style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        v = wx.BoxSizer(wx.VERTICAL)
        v.Add(wx.StaticText(d, label="%s, versión %s. Creado por Osvaldo Luis Ortiz Martínez." % (NOMBRE, VERSION)), 0, wx.ALL, 8)
        t = wx.TextCtrl(d, value=lic, style=wx.TE_MULTILINE | wx.TE_READONLY, name="Términos de licencia")
        v.Add(t, 1, wx.EXPAND | wx.ALL, 8)
        v.Add(d.CreateButtonSizer(wx.OK), 0, wx.ALL | wx.ALIGN_RIGHT, 8)
        d.SetSizer(v)
        t.SetFocus()
        d.ShowModal()
        d.Destroy()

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
                wx.CallAfter(self.resultado_actualizacion, nueva, actual, etiqueta, url, manual, None)
            except Exception as ex:
                wx.CallAfter(self.resultado_actualizacion, None, None, "", "", manual, ex)
        threading.Thread(target=trabajo, daemon=True).start()
        if manual:
            self.decir("Buscando actualizaciones.")

    def resultado_actualizacion(self, nueva, actual, etiqueta, url, manual, error):
        if error is not None or not nueva:
            if manual:
                self.aviso("No se pudo comprobar si hay una versión nueva. Revise su conexión a internet e intente otra vez.")
            return
        if nueva > actual:
            if not manual and self.avisada == nueva:
                return
            self.avisada = nueva
            r = wx.MessageBox("Hay una versión nueva: %s. Su versión es la %s. ¿Abrir la página de descarga ahora? "
                              "Descargue el instalador y ejecútelo para actualizar." % (etiqueta, VERSION),
                              "Actualización disponible", wx.YES_NO | wx.ICON_INFORMATION, self)
            if r == wx.YES:
                webbrowser.open(url)
        elif manual:
            self.aviso("Ya tiene la última versión, la %s." % VERSION)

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
            ("&Abrir proyecto...\tCtrl+O", self.abrir_pr),
            ("&Guardar proyecto\tCtrl+S", self.guardar_pr),
            ("Guardar proyecto &como...", lambda e: self.guardar_pr(e, True)),
            None,
            ("&Importar audio a la pista, en el cursor...\tCtrl+I", self.importar),
            ("&Exportar mezcla...\tCtrl+E", self.exportar),
            ("Exportar solo la &pista seleccionada...", self.exportar_pista),
            None,
            ("&Salir\tAlt+F4", lambda e: self.Close())])
        menu("&Edición", [
            ("&Deshacer\tCtrl+Z", self.on_undo),
            ("&Rehacer\tCtrl+Y", self.on_redo),
            None,
            ("D&ividir el clip en el cursor\tS", self.dividir),
            ("&Eliminar clip\tDelete", self.eliminar),
            ("Du&plicar clip a continuación\tCtrl+D", self.duplicar),
            ("&Copiar clip\tCtrl+C", self.copiar),
            ("&Pegar clip en el cursor\tCtrl+V", self.pegar),
            ("&Recortar inicio del clip hasta el cursor\tCtrl+[", self.rec_ini),
            ("Recortar &final del clip desde el cursor\tCtrl+]", self.rec_fin),
            ("&Mover clip a un tiempo...\tCtrl+M", self.mover),
            ("&Ganancia del clip...", self.gan_clip),
            ("Fundido de e&ntrada del clip...", lambda e: self.fade_clip(True)),
            ("Fundido de &salida del clip...", lambda e: self.fade_clip(False)),
            ("Fundido &cruzado con el clip siguiente...", self.cruzado)])
        menu("&Pistas", [
            ("&Nueva pista", self.nueva_pista),
            ("&Eliminar pista", self.del_pista),
            ("&Renombrar pista...", self.ren_pista),
            ("&Volumen de la pista...", self.vol_pista),
            ("&Panorama de la pista...", self.pan_pista),
            ("&Silenciar o activar pista\tCtrl+K", self.mute_pista),
            ("S&olo de la pista\tCtrl+J", self.solo_pista),
            ("&Procesador M-Proces de la pista...", self.fx_pista),
            ("&Ecualizador de la pista...", self.eq_pista)])
        menu("&Efectos", [
            ("&Normalizar clip", lambda e: self.fx_clip(lambda a: E.normalizar(a, -1.0), "normalización")),
            ("&M-Proces sobre el clip...", self.mproces_clip),
            ("&Ecualizador sobre el clip...", self.eq_clip),
            ("E&co sobre el clip...", self.eco_clip),
            ("&Reverberación sobre el clip", lambda e: self.fx_clip(lambda a: E.reverb(a, self.pr.sr), "reverberación")),
            ("Reducir &ruido en pausas del clip", lambda e: self.fx_clip(lambda a: E.reducir_ruido_simple(a, self.pr.sr), "reducción de ruido")),
            ("&Invertir clip", lambda e: self.fx_clip(E.invertir, "inversión"))])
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
            ("Marcador &anterior\tF7", lambda e: self.marc_ir(-1)),
            ("Marcador &siguiente\tF8", lambda e: self.marc_ir(1)),
            ("&Lista de marcadores...", self.marc_lista)])
        menu("&Reproducción", [
            ("&Reproducir o pausar\tF5", self.alternar),
            ("Reproducir solo el &clip seleccionado\tF6", self.rep_clip),
            ("&Detener\tF4", lambda e: self.detener(True)),
            ("&Grabar en la pista, en el cursor\tF9", self.grabar),
            ("Detener g&rabación\tF10", self.parar_grabacion)])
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
            ("Decir el &nivel de la mezcla\tF3", self.decir_nivel)])
        menu("A&yuda", [
            ("&Teclas\tF1", self.ayuda),
            ("&Dónde estoy\tF2", self.donde),
            ("&Buscar actualizaciones", lambda e: self.buscar_actualizacion(True)),
            ("&Acerca de", self.acerca)])
        self.SetMenuBar(mb)

    # ---------- teclado global ----------
    def on_tecla(self, ev):
        k = ev.GetKeyCode()
        if k == wx.WXK_SPACE:
            self.alternar()
            return
        paso = 10.0 if ev.ControlDown() else (0.1 if ev.ShiftDown() else self.paso)
        if k in (wx.WXK_LEFT, wx.WXK_RIGHT) and not ev.AltDown():
            sg = -1 if k == wx.WXK_LEFT else 1
            was = self.tocando
            if was:
                self.detener(True)
            self.cursor = int(max(0, self.cursor + sg * self.muestras(paso)))
            if was:
                self.reproducir(self.cursor)
            else:
                self.decir(T(self.sec(self.cursor)))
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
            return wx.MessageBox("Hay cambios sin guardar. ¿Continuar?", NOMBRE,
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
        self.decir("Proyecto abierto, %d pistas." % len(self.pr.pistas))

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
        self.cambiado("Importado en la pista %d." % (self.pista_i() + 1))

    def _guardar_audio(self, x, titulo):
        if not len(x):
            self.decir("No hay audio para exportar.")
            return
        opciones = ["Mantener el nivel tal cual", "Radio: sonoridad -16 LUFS aproximada",
                    "Música en streaming: -14 LUFS aproximada", "Máximo volumen sin pasar de -1 dB (pico)"]
        o = self.elegir("Nivel de salida:", opciones, titulo)
        if o is None:
            return
        with wx.FileDialog(self, titulo, wildcard="WAV 16 bits|*.wav|MP3|*.mp3|FLAC 24 bits|*.flac",
                           style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT) as d:
            if d.ShowModal() != wx.ID_OK:
                return
            ruta = d.GetPath()
            if not os.path.splitext(ruta)[1]:
                ruta += [".wav", ".mp3", ".flac"][d.GetFilterIndex()]
        sr = self.pr.sr
        try:
            if o == 1:
                x = E.normalizar_lufs(x, sr, -16)
            elif o == 2:
                x = E.normalizar_lufs(x, sr, -14)
            elif o == 3:
                x = E.normalizar(x, -1.0)
            E.guardar(ruta, x, sr)
        except Exception as ex:
            self.aviso("No se pudo exportar: %s" % ex)
            return
        self.decir("Exportado %s, pico %.1f dB, sonoridad %.1f LUFS aproximada." % (
            os.path.basename(ruta), E.pico_db(x), E.lufs(x, sr)))

    def exportar(self, _=None):
        self.decir("Preparando la mezcla.")
        self._guardar_audio(self.pr.mezcla(), "Exportar mezcla")

    def exportar_pista(self, _=None):
        self._guardar_audio(self.pr.pista_audio(self.pista(), self.pr.largo()), "Exportar pista")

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
        c = self.clip()
        if c:
            self.pr.guardar_estado()
            self.pista().clips.remove(c)
            self.cambiado("Clip eliminado.")

    def duplicar(self, _=None):
        c = self.clip()
        if c:
            self.pr.guardar_estado()
            d = c.copiar()
            d.inicio = c.fin
            self.pista().clips.append(d)
            self.pista().clips.sort(key=lambda k: k.inicio)
            self.cambiado("Clip duplicado a continuación.")

    def copiar(self, _=None):
        c = self.clip()
        if c:
            self.clip_pb = c.copiar()
            self.decir("Clip copiado.")

    def pegar(self, _=None):
        if self.clip_pb is None:
            self.decir("No hay clip copiado.")
            return
        self.pr.guardar_estado()
        d = self.clip_pb.copiar()
        d.inicio = self.cursor
        self.pista().clips.append(d)
        self.pista().clips.sort(key=lambda k: k.inicio)
        self.cambiado("Clip pegado en %s." % T(self.sec(self.cursor)))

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
        c = self.clip()
        if c:
            v = self.num("Ganancia en decibelios:", "Ganancia del clip", c.gan)
            if v is not None:
                self.pr.guardar_estado()
                c.gan = v
                self.cambiado("Ganancia %+.1f decibelios." % v)

    def fade_clip(self, entrada):
        c = self.clip()
        if c:
            v = self.num("Segundos:", "Fundido", 1)
            if v is not None:
                self.pr.guardar_estado()
                if entrada:
                    c.fin_in = self.muestras(v)
                else:
                    c.fin_out = self.muestras(v)
                self.cambiado("Fundido aplicado.")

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
        self.pr.guardar_estado()
        self.pr.pistas.append(M.Pista("Pista %d" % (len(self.pr.pistas) + 1)))
        self.ver_pistas(len(self.pr.pistas) - 1)
        self.decir("Pista %d creada." % len(self.pr.pistas))

    def del_pista(self, _=None):
        if len(self.pr.pistas) <= 1:
            self.decir("Debe quedar al menos una pista.")
            return
        self.pr.guardar_estado()
        del self.pr.pistas[self.pista_i()]
        self.ver_pistas(0)
        self.decir("Pista eliminada.")

    def ren_pista(self, _=None):
        v = wx.GetTextFromUser("Nombre de la pista:", "Renombrar", self.pista().nombre, self)
        if v:
            self.pr.guardar_estado()
            self.pista().nombre = v
            self.cambiado("Renombrada.")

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
        c = self.clip()
        if not c:
            return
        self.pr.guardar_estado()
        try:
            self.pr.reemplazar_audio(c, fn(c.audio()))
            c.gan, c.fin_in, c.fin_out = 0.0, 0, 0
        except Exception as ex:
            self.pr.deshacer.pop()
            self.aviso("Error: %s" % ex)
            return
        self.cambiado("%s aplicado al clip." % nombre.capitalize())

    def mproces_clip(self, _=None):
        n = list(E.PRESETS_MPROCES)
        i = self.elegir("Ajuste M-Proces:", n, "M-Proces")
        if i is not None:
            self.fx_clip(lambda a: E.mproces(a, self.pr.sr, n[i]), "M-Proces " + n[i])

    def eq_clip(self, _=None):
        v = self._pedir_eq()
        if v:
            self.fx_clip(lambda a: E.ecualizar(a, self.pr.sr, *v), "ecualizador")

    def eco_clip(self, _=None):
        v = self.num("Retardo en milisegundos:", "Eco", 300)
        if v:
            self.fx_clip(lambda a: E.eco(a, self.pr.sr, v), "eco")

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
        sd.play(x[ini:fin], self.pr.sr)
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
                self.decir("Detenido en " + T(self.sec(self.cursor)))

    def alternar(self, _=None):
        if self.tocando:
            self.detener(True)
        else:
            self.reproducir(self.cursor)

    def rep_clip(self, _=None):
        c = self.clip()
        if c:
            self.reproducir(0, None, c.audio())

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
                        self.medidor.poner(float(v[:, 0].max()), float(v[:, 1].max()))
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

        def cb(indata, frames, t, status):
            self.rec_trozos.append(indata.copy())
        try:
            self.grabando = sd.InputStream(samplerate=self.pr.sr, channels=2, dtype="float32", callback=cb)
            self.grabando.start()
        except Exception as ex:
            self.grabando = None
            self.aviso("No se pudo abrir el micrófono: %s" % ex)
            return
        self.decir("Grabando. F10 para detener.")

    def parar_grabacion(self, _=None):
        if not self.grabando:
            self.decir("No se está grabando.")
            return
        self.grabando.stop()
        self.grabando.close()
        self.grabando = None
        if not self.rec_trozos:
            self.decir("No se grabó nada.")
            return
        x = np.concatenate(self.rec_trozos).astype(np.float32)
        self.pr.guardar_estado()
        self.pr.añadir_clip(self.pista_i(), x, self.rec_pos, "Grabación")
        self.cambiado("Grabación terminada, %s." % T(self.sec(len(x))))

    # ---------- ayuda ----------
    def donde(self, _=None):
        p = self.pista()
        self.decir("Cursor en %s. Pista %d, %s. Duración total %s. Tempo %.0f." % (
            T(self.sec(self.cursor)), self.pista_i() + 1, p.nombre, T(self.sec(self.pr.largo())), self.pr.bpm))

    def ayuda(self, _=None):
        self.aviso(
            "Tabulador: pasar entre la lista de pistas y la lista de clips. Flechas arriba y abajo: elegir.\n"
            "Espacio o F5: reproducir y pausar. F4: detener. F6: escuchar el clip.\n"
            "Flechas izquierda y derecha: mover el cursor. Shift: 0.1 segundo. Control: 10 segundos.\n"
            "Inicio y Fin: principio y final. F2: dónde estoy.\n"
            "S: dividir el clip en el cursor. Suprimir: eliminar clip.\n"
            "Control I: importar. Control E: exportar. Control S: guardar proyecto.\n"
            "Control Z y Control Y: deshacer y rehacer. Control C y V: copiar y pegar clip.\n"
            "Control K: silenciar pista. Control J: solo. Control M: mover clip.\n"
            "F9: grabar. F10: detener grabación. F7 y F8: marcadores. Control B: ajustar al pulso.\n"
            "Alt abre los menús: Archivo, Edición, Pistas, Efectos, Música, Wipes, Marcadores, Reproducción.", "Ayuda")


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
            0, "ol producciones editor de audio tuvo un error y se cerró.\n\n" + texto[-900:] +
            "\n\nEl detalle está en el archivo " + ruta, "ol producciones editor de audio", 0x10)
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
