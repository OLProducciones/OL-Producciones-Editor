"""Modelo multipista de ol producciones editor de audio (sin interfaz)."""
import copy
import json
import os
import numpy as np
import soundfile as sf
import engine as E


class Clip:
    def __init__(self, datos, inicio, nombre="Clip"):
        self.datos = datos            # (n,2) float32, fuente inmutable
        self.inicio = int(inicio)     # posición en la línea de tiempo (muestras)
        self.off = 0                  # muestras recortadas al inicio de la fuente
        self.largo = len(datos)
        self.gan = 0.0                # dB
        self.fin_in = 0               # fundido entrada (muestras)
        self.fin_out = 0
        self.nombre = nombre
        self.marcado = False

    @property
    def fin(self):
        return self.inicio + self.largo

    def audio(self):
        a = self.datos[self.off:self.off + self.largo].copy()
        if self.gan:
            a *= np.float32(10 ** (self.gan / 20))
        n = min(self.fin_in, len(a))
        if n > 0:
            a[:n] *= np.linspace(0, 1, n, dtype=np.float32)[:, None]
        n = min(self.fin_out, len(a))
        if n > 0:
            a[-n:] *= np.linspace(1, 0, n, dtype=np.float32)[:, None]
        return a

    def copiar(self):
        return copy.copy(self)


class Pista:
    def __init__(self, nombre):
        self.nombre = nombre
        self.clips = []
        self.vol = 0.0
        self.pan = 0.0
        self.mute = False
        self.solo = False
        self.armada = False
        self.monitor = True
        self.fx = None            # nombre de preset M-Proces o None
        self.eq = (0.0, 0.0, 0.0)

    def copiar(self):
        p = copy.copy(self)
        p.clips = [c.copiar() for c in self.clips]
        return p


class Proyecto:
    def __init__(self, sr=44100):
        self.sr = sr
        self.pistas = [Pista("Pista 1")]
        self.bpm = 120.0
        self.por_compas = 4
        self.marcadores = []      # (muestra, nombre)
        self.limite_master = -1.0
        self.duck = dict(on=False, musica=None, red=-12.0, umbral=-40.0, ataque=30.0, lib=500.0)
        self._cache = None
        self.deshacer, self.rehacer = [], []
        self.modificado = False

    # --- historial ---
    def estado(self):
        return ([p.copiar() for p in self.pistas], self.bpm, self.por_compas,
                list(self.marcadores))

    def guardar_estado(self):
        self.deshacer.append(self.estado())
        if len(self.deshacer) > 30:
            self.deshacer.pop(0)
        self.rehacer.clear()
        self.cambio()

    def _restaurar(self, e):
        self.pistas, self.bpm, self.por_compas, self.marcadores = e
        self.cambio()

    def undo(self):
        if not self.deshacer:
            return False
        self.rehacer.append(self.estado())
        self._restaurar(self.deshacer.pop())
        return True

    def redo(self):
        if not self.rehacer:
            return False
        self.deshacer.append(self.estado())
        self._restaurar(self.rehacer.pop())
        return True

    def cambio(self):
        self._cache = None
        self.modificado = True

    # --- tiempos ---
    def largo(self):
        return max([c.fin for p in self.pistas for c in p.clips] + [0])

    def beat(self):
        return int(self.sr * 60.0 / self.bpm)

    def a_beat(self, pos):
        b = self.beat()
        return int(round(pos / b)) * b

    # --- edición de clips ---
    def añadir_clip(self, pista, datos, inicio, nombre="Clip"):
        c = Clip(datos, inicio, nombre)
        self.pistas[pista].clips.append(c)
        self.pistas[pista].clips.sort(key=lambda k: k.inicio)
        self.cambio()
        return c

    def dividir(self, clip, pos):
        if not (clip.inicio < pos < clip.fin):
            return None
        d = clip.copiar()
        corte = pos - clip.inicio
        d.inicio = pos
        d.off = clip.off + corte
        d.largo = clip.largo - corte
        d.fin_in = 0
        clip.largo = corte
        clip.fin_out = 0
        return d

    def recortar_ini(self, clip, pos):
        if not (clip.inicio < pos < clip.fin):
            return False
        corte = pos - clip.inicio
        clip.off += corte
        clip.largo -= corte
        clip.inicio = pos
        return True

    def recortar_fin(self, clip, pos):
        if not (clip.inicio < pos < clip.fin):
            return False
        clip.largo = pos - clip.inicio
        return True

    def reemplazar_audio(self, clip, nuevo):
        clip.datos = nuevo.astype(np.float32)
        clip.off, clip.largo = 0, len(nuevo)

    # --- mezcla ---
    def pista_audio(self, p, n):
        buf = np.zeros((n, 2), dtype=np.float32)
        for c in p.clips:
            a = c.audio()
            fin = min(n, c.inicio + len(a))
            if fin > c.inicio:
                buf[c.inicio:fin] += a[:fin - c.inicio]
        if p.fx:
            buf = E.mproces(buf, self.sr, p.fx)
        if any(p.eq):
            buf = E.ecualizar(buf, self.sr, *p.eq)
        buf = E.ganancia(buf, p.vol)
        if p.pan:
            buf = E.panear(buf, p.pan)
        return buf

    def pistas_musica(self):
        """Conjunto de pistas que bajan con el auto duck; None si está apagado.
        Las pistas que no son de música son la voz que activa la bajada."""
        d = self.duck
        if not d.get("on") or len(self.pistas) < 2:
            return None
        if d.get("musica") is not None:
            return set(k for k in d["musica"] if 0 <= k < len(self.pistas))
        voz = d.get("voz", 1)   # proyectos guardados con la versión anterior
        return set(k for k in range(len(self.pistas)) if k != voz)

    def mezcla(self, master=True):
        if self._cache is not None and master:
            return self._cache
        n = self.largo()
        out = np.zeros((n, 2), dtype=np.float32)
        hay_solo = any(p.solo for p in self.pistas)
        mus = self.pistas_musica()
        g = None
        if mus is not None and n:
            voces = [p for k, p in enumerate(self.pistas) if k not in mus and not p.mute]
            if voces and mus:
                d = self.duck
                v = np.zeros((n, 2), dtype=np.float32)
                for p in voces:
                    v += self.pista_audio(p, n)
                g = E.duck_ganancia(v, self.sr, d["red"], d["umbral"], d["ataque"], d["lib"])
        for i, p in enumerate(self.pistas):
            if p.mute or (hay_solo and not p.solo):
                continue
            a = self.pista_audio(p, n)
            if g is not None and i in mus:
                a = a * g[:, None]
            out += a
        if master and n:
            out = E.limitador(out, self.sr, self.limite_master)
            self._cache = out
        return out

    # --- guardar/abrir proyecto (carpeta con json + wav) ---
    def guardar(self, carpeta):
        os.makedirs(carpeta, exist_ok=True)
        ids, meta = {}, []
        for p in self.pistas:
            cl = []
            for c in p.clips:
                k = id(c.datos)
                if k not in ids:
                    ids[k] = "fuente%03d.wav" % len(ids)
                    sf.write(os.path.join(carpeta, ids[k]), c.datos, self.sr, subtype="FLOAT")
                cl.append(dict(f=ids[k], ini=c.inicio, off=c.off, largo=c.largo, gan=c.gan,
                               fi=c.fin_in, fo=c.fin_out, n=c.nombre))
            meta.append(dict(n=p.nombre, vol=p.vol, pan=p.pan, mute=p.mute, solo=p.solo,
                             fx=p.fx, eq=list(p.eq), clips=cl))
        with open(os.path.join(carpeta, "proyecto.json"), "w", encoding="utf-8") as f:
            json.dump(dict(sr=self.sr, bpm=self.bpm, pc=self.por_compas,
                           marc=self.marcadores, pistas=meta, duck=self.duck), f, ensure_ascii=False, indent=1)
        self.modificado = False

    @staticmethod
    def abrir(carpeta):
        with open(os.path.join(carpeta, "proyecto.json"), encoding="utf-8") as f:
            m = json.load(f)
        pr = Proyecto(m["sr"])
        pr.bpm, pr.por_compas = m["bpm"], m["pc"]
        pr.marcadores = [tuple(x) for x in m["marc"]]
        pr.duck.update(m.get("duck", {}))
        fuentes, pr.pistas = {}, []
        for pm in m["pistas"]:
            p = Pista(pm["n"])
            p.vol, p.pan, p.mute, p.solo = pm["vol"], pm["pan"], pm["mute"], pm["solo"]
            p.fx, p.eq = pm["fx"], tuple(pm["eq"])
            for cm in pm["clips"]:
                if cm["f"] not in fuentes:
                    d, _ = sf.read(os.path.join(carpeta, cm["f"]), dtype="float32", always_2d=True)
                    fuentes[cm["f"]] = d
                c = Clip(fuentes[cm["f"]], cm["ini"], cm["n"])
                c.off, c.largo, c.gan = cm["off"], cm["largo"], cm["gan"]
                c.fin_in, c.fin_out = cm["fi"], cm["fo"]
                p.clips.append(c)
            pr.pistas.append(p)
        if not pr.pistas:
            pr.pistas = [Pista("Pista 1")]
        pr.modificado = False
        return pr
