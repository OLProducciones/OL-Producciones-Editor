"""Motor de audio de ol producciones editor de audio (sin interfaz)."""
import numpy as np
import os, sys, ctypes

_NATIVO = None


def _cargar_nativo():
    """Carga olengine.dll (o .so) si esta junto a la app; si no, se usa numpy."""
    global _NATIVO
    if _NATIVO is not None:
        return _NATIVO or None
    _NATIVO = False
    try:
        aqui = os.path.dirname(os.path.abspath(__file__))
        nombre = "olengine.dll" if os.name == "nt" else "libolengine.so"
        ruta = os.path.join(aqui, nombre)
        if os.path.exists(ruta):
            lib = ctypes.CDLL(ruta)
            lib.ol_lfilter.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p,
                                       ctypes.c_int, ctypes.c_void_p, ctypes.c_long, ctypes.c_int]
            lib.ol_lfilter.restype = None
            _NATIVO = lib
    except Exception:
        _NATIVO = False
    return _NATIVO or None


def _lfilter_nativo(b, a, x):
    lib = _cargar_nativo()
    if lib is None or x.shape[0] == 0:
        return None
    try:
        y = np.ascontiguousarray(x, dtype=np.float32).copy()
        ch = 1 if y.ndim == 1 else y.shape[1]
        bb = np.ascontiguousarray(b, dtype=np.float64)
        aa = np.ascontiguousarray(a, dtype=np.float64)
        lib.ol_lfilter(bb.ctypes.data, len(bb), aa.ctypes.data, len(aa),
                       y.ctypes.data, y.shape[0], ch)
        return y
    except Exception:
        return None



def lfilter(b, a, x, axis=0):
    """Filtro IIR con numpy solamente (sin scipy): respuesta al impulso + FFT."""
    b = np.asarray(b, dtype=np.float64)
    a = np.asarray(a, dtype=np.float64)
    x = np.asarray(x)
    if axis == 0 and x.ndim in (1, 2):
        r = _lfilter_nativo(b, a, x)
        if r is not None:
            return r
    n = x.shape[0]
    L = min(max(n, 1), 262144)
    # respuesta al impulso por la recursión
    h = np.zeros(L)
    nb, na = len(b), len(a)
    for i in range(L):
        acc = b[i] if i < nb else 0.0
        for k in range(1, na):
            if i - k >= 0:
                acc -= a[k] * h[i - k]
        h[i] = acc / a[0]
        if i > 2000 and abs(h[i]) < 1e-9 and abs(h[i - 1]) < 1e-9:
            h = h[:i + 1]
            break
    lh = len(h)
    bloque = 1 << 17
    m = 1
    while m < bloque + lh:
        m *= 2
    H = np.fft.rfft(h, m)
    salida = np.zeros(x.shape, dtype=np.float32)
    resto = None
    for i in range(0, n, bloque):
        trozo = x[i:i + bloque]
        if x.ndim == 1:
            y = np.fft.irfft(np.fft.rfft(trozo, m) * H, m)
        else:
            y = np.fft.irfft(np.fft.rfft(trozo, m, axis=0) * H[:, None], m, axis=0)
        fin = min(n, i + m)
        salida[i:fin] += y[:fin - i].astype(np.float32)
    return salida


def maximum_filter1d(x, size):
    """Máximo deslizante centrado (numpy solamente)."""
    if size <= 1:
        return x
    r = size // 2
    p = np.pad(x, (r, r), mode="edge")
    base = p
    w = 1
    cur = base
    while w * 2 <= size:
        cur = np.maximum(cur[:-w], cur[w:])
        w *= 2
    if w == size:
        win = cur
    else:
        k = size - w
        win = np.maximum(cur[:len(cur) - k], cur[k:])
    return win[:len(x)]
import soundfile as sf


def cargar(ruta):
    datos, sr = sf.read(ruta, dtype="float32", always_2d=True)
    if datos.shape[1] == 1:
        datos = np.repeat(datos, 2, axis=1)
    elif datos.shape[1] > 2:
        datos = datos[:, :2]
    return datos.copy(), sr


def remuestrear(x, sr_origen, sr_destino):
    if sr_origen == sr_destino:
        return x
    n = int(round(len(x) * sr_destino / sr_origen))
    idx = np.linspace(0, len(x) - 1, n)
    i0 = np.floor(idx).astype(int)
    i1 = np.minimum(i0 + 1, len(x) - 1)
    f = (idx - i0)[:, None].astype(np.float32)
    return x[i0] * (1 - f) + x[i1] * f


MP3_NIVELES = {320: 0.0, 256: 0.2, 224: 0.3, 192: 0.4, 160: 0.5, 128: 0.65}


def guardar(ruta, x, sr, kbps=320):
    x = np.clip(x, -1.0, 1.0)
    low = ruta.lower()
    if low.endswith(".mp3"):
        nivel = MP3_NIVELES.get(int(kbps), 0.0)
        sf.write(ruta, x, sr, format="MP3", bitrate_mode="CONSTANT", compression_level=nivel)
    elif low.endswith(".flac"):
        sf.write(ruta, x, sr, subtype="PCM_24")
    elif low.endswith(".ogg"):
        sf.write(ruta, x, sr, format="OGG", subtype="VORBIS")
    elif low.endswith(".aiff") or low.endswith(".aif"):
        sf.write(ruta, x, sr, format="AIFF", subtype="PCM_16")
    else:
        sf.write(ruta, x, sr, subtype="PCM_16")


def exportar_audio(x, sr_proyecto, ruta, sr_salida=44100, kbps=320, nivel=0):
    """Aplica el nivel de salida (0 igual, 1 radio -16 LUFS, 2 streaming -14 LUFS, 3 pico -1 dB),
    cambia la frecuencia si hace falta y guarda. Devuelve el audio guardado."""
    if nivel == 1:
        x = normalizar_lufs(x, sr_proyecto, -16)
    elif nivel == 2:
        x = normalizar_lufs(x, sr_proyecto, -14)
    elif nivel == 3:
        x = normalizar(x, -1.0)
    if int(sr_salida) != int(sr_proyecto):
        x = remuestrear(x, sr_proyecto, int(sr_salida))
    guardar(ruta, x, int(sr_salida), kbps)
    return x


def pico_db(x):
    p = float(np.max(np.abs(x))) if len(x) else 0.0
    return -120.0 if p <= 1e-6 else 20 * np.log10(p)


def ganancia(x, db):
    return x * np.float32(10 ** (db / 20))


def normalizar(x, objetivo_db=-1.0):
    p = pico_db(x)
    if p <= -100:
        return x
    return ganancia(x, objetivo_db - p)


def fundido(x, sr, seg, entrada=True):
    n = min(len(x), int(seg * sr))
    if n <= 0:
        return x
    y = x.copy()
    rampa = np.linspace(0, 1, n, dtype=np.float32)[:, None]
    if entrada:
        y[:n] *= rampa
    else:
        y[-n:] *= rampa[::-1]
    return y


def silenciar(x):
    return np.zeros_like(x)


def invertir(x):
    return x[::-1].copy()


def _biquad(tipo, f0, sr, gain_db=0.0, q=0.707):
    A = 10 ** (gain_db / 40)
    w = 2 * np.pi * f0 / sr
    cw, sw = np.cos(w), np.sin(w)
    al = sw / (2 * q)
    if tipo == "hp":
        b = [(1 + cw) / 2, -(1 + cw), (1 + cw) / 2]
        a = [1 + al, -2 * cw, 1 - al]
    elif tipo == "lp":
        b = [(1 - cw) / 2, 1 - cw, (1 - cw) / 2]
        a = [1 + al, -2 * cw, 1 - al]
    elif tipo == "peak":
        b = [1 + al * A, -2 * cw, 1 - al * A]
        a = [1 + al / A, -2 * cw, 1 - al / A]
    elif tipo == "lowshelf":
        s = 2 * np.sqrt(A) * al
        b = [A * ((A + 1) - (A - 1) * cw + s), 2 * A * ((A - 1) - (A + 1) * cw),
             A * ((A + 1) - (A - 1) * cw - s)]
        a = [(A + 1) + (A - 1) * cw + s, -2 * ((A - 1) + (A + 1) * cw),
             (A + 1) + (A - 1) * cw - s]
    elif tipo == "highshelf":
        s = 2 * np.sqrt(A) * al
        b = [A * ((A + 1) + (A - 1) * cw + s), -2 * A * ((A - 1) + (A + 1) * cw),
             A * ((A + 1) + (A - 1) * cw - s)]
        a = [(A + 1) - (A - 1) * cw + s, 2 * ((A - 1) - (A + 1) * cw),
             (A + 1) - (A - 1) * cw - s]
    else:
        raise ValueError(tipo)
    b = np.array(b) / a[0]
    a = np.array(a) / a[0]
    return b, a


def filtro(x, tipo, f0, sr, gain_db=0.0, q=0.707):
    b, a = _biquad(tipo, f0, sr, gain_db, q)
    return lfilter(b, a, x, axis=0).astype(np.float32)


def ecualizar(x, sr, graves_db=0.0, medios_db=0.0, agudos_db=0.0):
    y = x
    if graves_db:
        y = filtro(y, "lowshelf", 120, sr, graves_db)
    if medios_db:
        y = filtro(y, "peak", 2000, sr, medios_db, 0.8)
    if agudos_db:
        y = filtro(y, "highshelf", 6000, sr, agudos_db)
    return y


def _suavizar(env, sr, ms):
    c = np.exp(-1.0 / max(1.0, sr * ms / 1000.0))
    return lfilter([1 - c], [1, -c], env).astype(np.float32)


def compresor(x, sr, umbral_db=-20.0, razon=3.0, ataque_ms=10.0, liberacion_ms=120.0,
              makeup_db=0.0):
    nivel = np.max(np.abs(x), axis=1)
    env = _suavizar(nivel, sr, 15.0)
    db = 20 * np.log10(np.maximum(env, 1e-6))
    exceso = np.maximum(db - umbral_db, 0)
    red = -exceso * (1 - 1 / razon)
    g = _suavizar(red, sr, (ataque_ms + liberacion_ms) / 2)
    gan = (10 ** ((g + makeup_db) / 20)).astype(np.float32)
    return x * gan[:, None]


def limitador(x, sr, techo_db=-1.0, anticipacion_ms=5.0):
    techo = 10 ** (techo_db / 20)
    n = max(1, int(sr * anticipacion_ms / 1000))
    pico = maximum_filter1d(np.max(np.abs(x), axis=1), size=2 * n + 1)
    g = np.minimum(1.0, techo / np.maximum(pico, 1e-6)).astype(np.float32)
    g = _suavizar(g, sr, anticipacion_ms)
    g = np.minimum(g, np.minimum(1.0, techo / np.maximum(np.max(np.abs(x), axis=1), 1e-6)))
    return x * g[:, None]


def reducir_ruido_simple(x, sr, umbral_db=-50.0):
    """Compuerta suave: baja el nivel en pausas muy silenciosas."""
    env = _suavizar(np.max(np.abs(x), axis=1), sr, 20.0)
    db = 20 * np.log10(np.maximum(env, 1e-6))
    g = np.clip((db - umbral_db) / 10.0, 0.15, 1.0).astype(np.float32)
    g = _suavizar(g, sr, 30.0)
    return x * g[:, None]


PRESETS_MPROCES = {
    "Voz de radio": dict(hp=80, graves=2.0, medios=2.0, agudos=3.0, umbral=-22.0,
                         razon=3.5, makeup=5.0, techo=-1.0),
    "Voz suave": dict(hp=70, graves=1.0, medios=1.0, agudos=1.5, umbral=-20.0,
                      razon=2.0, makeup=3.0, techo=-1.0),
    "Voz fuerte (más compresión)": dict(hp=90, graves=3.0, medios=3.0, agudos=4.0,
                                        umbral=-26.0, razon=5.0, makeup=8.0, techo=-0.5),
    "Música de radio": dict(hp=30, graves=1.5, medios=0.0, agudos=2.0, umbral=-18.0,
                            razon=2.5, makeup=3.0, techo=-0.5),
}


def mproces(x, sr, preset="Voz de radio"):
    p = PRESETS_MPROCES[preset]
    y = filtro(x, "hp", p["hp"], sr)
    y = ecualizar(y, sr, p["graves"], p["medios"], p["agudos"])
    y = compresor(y, sr, p["umbral"], p["razon"], 8.0, 150.0, p["makeup"])
    y = limitador(y, sr, p["techo"])
    return y.astype(np.float32)


def eco(x, sr, retardo_ms=300, repeticiones=3, mezcla=0.4):
    d = int(sr * retardo_ms / 1000)
    salida = np.zeros((len(x) + d * repeticiones, 2), dtype=np.float32)
    salida[:len(x)] += x
    for i in range(1, repeticiones + 1):
        salida[d * i:d * i + len(x)] += x * (mezcla ** i)
    return salida


def _conv_bloques(x, ir, bloque=1 << 17):
    """Convolucion por bloques con FFT (suma y solapa). x e ir son 1D."""
    n = len(x) + len(ir) - 1
    nf = 1
    while nf < bloque + len(ir):
        nf *= 2
    H = np.fft.rfft(ir, nf)
    y = np.zeros(n, dtype=np.float64)
    paso = nf - len(ir) + 1
    for k in range(0, len(x), paso):
        seg = x[k:k + paso]
        r = np.fft.irfft(np.fft.rfft(seg, nf) * H, nf)
        m = min(len(seg) + len(ir) - 1, n - k)
        y[k:k + m] += r[:m]
    return y


def reverb(x, sr, mezcla=0.3, duracion=1.8, brillo=0.6, predelay_ms=20.0):
    """Reverberacion por convolucion con una respuesta sintetica.
    mezcla 0 a 1 (cuanta reverberacion se oye), duracion en segundos (hasta que baja 60 dB),
    brillo 0 a 1 (0 es oscura, 1 es brillante), predelay_ms retardo antes de la cola."""
    x = np.asarray(x, dtype=np.float64)
    duracion = float(np.clip(duracion, 0.2, 8.0))
    mezcla = float(np.clip(mezcla, 0.0, 1.0))
    brillo = float(np.clip(brillo, 0.0, 1.0))
    pre = int(sr * max(0.0, predelay_ms) / 1000)
    nir = int(sr * duracion * 1.1)
    t = np.arange(nir) / sr
    fc = 800.0 + brillo * 9000.0
    fr = np.fft.rfftfreq(nir, 1.0 / sr)
    amort = 1.0 / (1.0 + (fr / fc) ** 2)
    canales = []
    for ch in range(x.shape[1]):
        rng = np.random.default_rng(11 + ch)
        ir = rng.standard_normal(nir) * np.exp(-6.9078 * t / duracion)
        ir = np.fft.irfft(np.fft.rfft(ir) * amort, nir)
        ir[:int(sr * 0.002)] *= np.linspace(0, 1, int(sr * 0.002))
        ir /= np.sqrt(np.sum(ir ** 2)) + 1e-12
        ir = np.concatenate([np.zeros(pre), ir])
        canales.append(_conv_bloques(x[:, ch], ir))
    wet = np.stack(canales, axis=1)
    out = np.zeros_like(wet)
    out[:len(x)] += x * (1.0 - 0.5 * mezcla)
    out += wet * mezcla * 1.5
    return limitador(out.astype(np.float32), sr, -1.0)


# ---- Wipes (transiciones de radio) ----
def _env(n, sr, a=0.02, r=0.1):
    e = np.ones(n, dtype=np.float32)
    na, nr = int(a * sr), int(r * sr)
    if na:
        e[:na] = np.linspace(0, 1, na)
    if nr:
        e[-nr:] = np.minimum(e[-nr:], np.linspace(1, 0, nr))
    return e


def generar_wipe(sr, tipo, dur=1.0):
    n = int(sr * dur)
    t = np.arange(n) / sr
    rng = np.random.default_rng(7)
    if tipo == "Barrido ascendente":
        f = 200 * (2 ** (t / dur * 5))
        s = np.sin(2 * np.pi * np.cumsum(f) / sr) * 0.5
    elif tipo == "Barrido descendente":
        f = 3000 * (2 ** (-t / dur * 4))
        s = np.sin(2 * np.pi * np.cumsum(f) / sr) * 0.5
    elif tipo == "Whoosh (ruido)":
        ruido = rng.standard_normal(n)
        fc = 300 * (2 ** (np.sin(np.pi * t / dur) * 4))
        s = np.zeros(n)
        # filtro paso bajo variable simple
        y = 0.0
        a = np.clip(2 * np.pi * fc / sr, 0, 0.99)
        for i in range(n):
            y += a[i] * (ruido[i] - y)
            s[i] = y
        s = s / (np.max(np.abs(s)) + 1e-9) * 0.6
    else:  # Pitido de estación
        s = 0.4 * np.sin(2 * np.pi * 1000 * t) * (t % 0.5 < 0.15)
    s = (s * _env(n, sr)).astype(np.float32)
    return np.stack([s, s], axis=1)


TIPOS_WIPE = ["Barrido ascendente", "Barrido descendente", "Whoosh (ruido)", "Pitido de estación"]


def insertar(x, pos, bloque):
    return np.concatenate([x[:pos], bloque, x[pos:]], axis=0)


def mezclar_en(x, pos, bloque, ganancia_db=0.0):
    """Superpone bloque sobre x desde pos (extiende si hace falta)."""
    b = bloque * np.float32(10 ** (ganancia_db / 20))
    fin = pos + len(b)
    if fin > len(x):
        x = np.concatenate([x, np.zeros((fin - len(x), 2), dtype=np.float32)])
    y = x.copy()
    y[pos:fin] += b
    return y


def transicion_cruzada(a, b, sr, seg):
    """Une a y b con fundido cruzado de 'seg' segundos."""
    n = min(int(seg * sr), len(a), len(b))
    if n <= 0:
        return np.concatenate([a, b])
    r = np.linspace(0, 1, n, dtype=np.float32)[:, None]
    medio = a[-n:] * (1 - r) + b[:n] * r
    return np.concatenate([a[:-n], medio, b[n:]])


def tiempo_txt(seg):
    seg = max(0.0, seg)
    m = int(seg // 60)
    s = seg - m * 60
    return f"{m} {'minuto' if m == 1 else 'minutos'} {s:0.1f} segundos" if m else f"{s:0.1f} segundos"


def panear(x, pan):
    """pan -1 (izquierda) a 1 (derecha), potencia constante."""
    ang = (pan + 1) * np.pi / 4
    y = x.copy()
    y[:, 0] *= np.float32(np.cos(ang) * np.sqrt(2))
    y[:, 1] *= np.float32(np.sin(ang) * np.sqrt(2))
    return y


def lufs(x, sr):
    """Sonoridad integrada aproximada (BS.1770, filtro K aproximado, puerta -70)."""
    if len(x) < sr // 2:
        return -70.0
    y = filtro(x, "highshelf", 1500, sr, 4.0, 0.7)
    y = filtro(y, "hp", 38, sr, 0, 0.5)
    bloque = int(0.4 * sr)
    salto = bloque // 4
    ms = []
    for i in range(0, len(y) - bloque + 1, salto):
        ms.append(float(np.sum(np.mean(y[i:i + bloque] ** 2, axis=0))))
    ms = np.array(ms)
    if not len(ms):
        return -70.0
    l = -0.691 + 10 * np.log10(np.maximum(ms, 1e-12))
    ms = ms[l > -70]
    if not len(ms):
        return -70.0
    l = -0.691 + 10 * np.log10(ms)
    rel = np.mean(ms)
    gate = -0.691 + 10 * np.log10(rel) - 10
    ms2 = ms[l > gate]
    if not len(ms2):
        ms2 = ms
    return float(-0.691 + 10 * np.log10(np.mean(ms2)))


def normalizar_lufs(x, sr, objetivo=-16.0, techo_db=-1.0):
    l = lufs(x, sr)
    if l <= -69:
        return x
    y = ganancia(x, objetivo - l)
    return limitador(y, sr, techo_db)


def metronomo(sr, bpm, compases, por_compas=4):
    n_beats = compases * por_compas
    beat = int(sr * 60.0 / bpm)
    out = np.zeros((beat * n_beats, 2), dtype=np.float32)
    t = np.arange(int(0.03 * sr)) / sr
    for i in range(n_beats):
        f = 1500 if i % por_compas == 0 else 1000
        c = (0.5 * np.sin(2 * np.pi * f * t) * np.exp(-t * 120)).astype(np.float32)
        out[i * beat:i * beat + len(c), :] = c[:, None]
    return out


def tono(sr, freq, dur):
    t = np.arange(int(sr * dur)) / sr
    s = (0.4 * np.sin(2 * np.pi * freq * t)).astype(np.float32)
    return np.stack([s, s], axis=1)


def quitar_voz_principal(x, sr, fuerza=1.0, f_ini=150.0, f_fin=7500.0):
    """Quita la voz principal (la que va al centro del estéreo) y deja lo que va a los lados,
    como coros abiertos y guitarras. Los graves (bombo y bajo) se conservan.
    Necesita audio estéreo. No es separación perfecta: ver LEEME."""
    x = np.asarray(x, dtype=np.float64)
    if x.ndim < 2 or x.shape[1] < 2:
        raise ValueError("Esta función necesita audio estéreo; este clip es mono.")
    if np.max(np.abs(x[:, 0] - x[:, 1])) < 1e-4:
        raise ValueError("Este clip es mono (los dos canales son iguales): no hay forma de separar la voz.")
    n = x.shape[0]
    N, H = 4096, 1024
    win = np.hanning(N + 1)[:N]
    pad = np.zeros((N + (-(n + N) % H), 2))
    xp = np.concatenate([np.zeros((N, 2)), x[:, :2], pad])
    nf = (xp.shape[0] - N) // H + 1
    idx = np.arange(N)[None, :] + H * np.arange(nf)[:, None]
    L = np.fft.rfft(xp[:, 0][idx] * win, axis=1)
    R = np.fft.rfft(xp[:, 1][idx] * win, axis=1)
    eps = 1e-9
    centro = 1.0 - np.abs(L - R) / (np.abs(L) + np.abs(R) + eps)
    centro = np.clip(centro, 0.0, 1.0) ** 2
    # suaviza en el tiempo para evitar sonido burbujeante
    k = np.array([0.25, 0.5, 0.25])
    cs = centro.copy()
    cs[1:-1] = k[0] * centro[:-2] + k[1] * centro[1:-1] + k[2] * centro[2:]
    fr = np.fft.rfftfreq(N, 1.0 / sr)
    banda = np.clip(np.minimum((fr - f_ini * 0.7) / (f_ini * 0.6), (f_fin * 1.2 - fr) / (f_fin * 0.4)), 0, 1)
    g = 1.0 - float(fuerza) * cs * banda[None, :]
    g = np.clip(g, 0.0, 1.0)
    out = np.zeros_like(xp)
    ola = np.zeros(xp.shape[0])
    for ch, S in ((0, L), (1, R)):
        y = np.fft.irfft(S * g, n=N, axis=1) * win
        for i in range(nf):
            out[i * H:i * H + N, ch] += y[i]
    for i in range(nf):
        ola[i * H:i * H + N] += win ** 2
    ola[ola < 1e-6] = 1.0
    out = out / ola[:, None]
    return out[N:N + n]


# ---------- efectos extra (nivel estudio, sin modelos de IA) ----------
def quitar_dc(x):
    return x - np.mean(x, axis=0, keepdims=True)


def puerta_ruido(x, sr, umbral_db=-45.0, ataque_ms=5.0, liberacion_ms=150.0):
    """Puerta de ruido: baja el sonido cuando cae por debajo del umbral."""
    x = np.asarray(x, dtype=np.float64)
    nivel = np.max(np.abs(x), axis=1)
    w = max(1, int(sr * 0.01))
    nivel = np.convolve(nivel, np.ones(w) / w, mode="same")
    abierto = (nivel > 10 ** (umbral_db / 20.0)).astype(np.float64)
    g = _suavizar(abierto, sr, min(ataque_ms, liberacion_ms)) if False else abierto
    a = np.exp(-1.0 / (sr * ataque_ms / 1000.0)); r = np.exp(-1.0 / (sr * liberacion_ms / 1000.0))
    out = np.empty_like(g); y = 0.0
    for i in range(len(g)):
        c = a if g[i] > y else r
        y = c * y + (1 - c) * g[i]
        out[i] = y
    return (x * out[:, None]).astype(np.float32)


def de_esser(x, sr, db=6.0, f0=6500.0, limite=0.30):
    """Reduce las eses fuertes (sibilancia) en voces: baja las frecuencias altas
    cuando pesan mas del 30 % del nivel total en ese instante."""
    x = np.asarray(x, dtype=np.float64)
    alta = filtro(x, "hp", f0, sr).astype(np.float64)
    w = max(1, int(sr * 0.005))
    k = np.ones(w) / w
    ea = np.convolve(np.max(np.abs(alta), axis=1), k, mode="same")
    et = np.convolve(np.max(np.abs(x), axis=1), k, mode="same")
    razon = ea / (et + 1e-9)
    red = np.clip(limite / np.maximum(razon, 1e-9), 10 ** (-db / 20.0), 1.0)
    red[et < 1e-4] = 1.0
    return (x - alta + alta * red[:, None]).astype(np.float32)


def _retardo_mod(x, sr, base_ms, prof_ms, hz, mezcla, realim=0.0):
    x = np.asarray(x, dtype=np.float64)
    n = x.shape[0]
    t = np.arange(n) / sr
    d = (base_ms + prof_ms * (0.5 + 0.5 * np.sin(2 * np.pi * hz * t))) * sr / 1000.0
    pos = np.arange(n) - d
    i0 = np.clip(np.floor(pos).astype(int), 0, n - 1); fr = (pos - np.floor(pos))[:, None]
    i1 = np.clip(i0 + 1, 0, n - 1)
    ret = x[i0] * (1 - fr) + x[i1] * fr
    ret[pos < 0] = 0
    return (x * (1 - mezcla * 0.5) + ret * mezcla).astype(np.float32)


def chorus(x, sr, mezcla=0.5):
    return _retardo_mod(x, sr, 18.0, 8.0, 0.8, mezcla)


def flanger(x, sr, mezcla=0.6):
    return _retardo_mod(x, sr, 1.0, 4.0, 0.25, mezcla)


def cambiar_velocidad(x, sr, factor):
    """Cambia velocidad y tono juntos (como un disco). factor 2 = el doble de rápido."""
    x = np.asarray(x, dtype=np.float64)
    n = int(len(x) / factor)
    pos = np.arange(n) * factor
    i0 = np.clip(pos.astype(int), 0, len(x) - 1); i1 = np.clip(i0 + 1, 0, len(x) - 1)
    fr = (pos - np.floor(pos))[:, None]
    return (x[i0] * (1 - fr) + x[i1] * fr).astype(np.float32)


def estirar_tiempo(x, sr, factor):
    """Cambia la duración sin cambiar el tono (WSOLA). factor 2 = el doble de largo."""
    x = np.asarray(x, dtype=np.float64)
    N = 2048; Hs = N // 2; Ha = Hs / factor
    win = np.hanning(N)
    nout = int(len(x) * factor) + N
    out = np.zeros((nout, x.shape[1])); norm = np.zeros(nout)
    ref = x.mean(axis=1)
    pos_out = 0; pos_in = 0.0; prev = 0
    tol = 256
    while pos_out + N < nout and pos_in + N + tol < len(x):
        c = int(pos_in)
        if pos_out > 0:
            tgt = ref[prev + Hs: prev + Hs + N]
            best, bs = c, -1e18
            for k in range(max(0, c - tol), min(len(x) - N, c + tol), 16):
                seg = ref[k:k + N]
                if len(seg) < N or len(tgt) < N:
                    break
                s = float(np.dot(seg[:512], tgt[:512]))
                if s > bs:
                    bs, best = s, k
            c = best
        out[pos_out:pos_out + N] += x[c:c + N] * win[:, None]
        norm[pos_out:pos_out + N] += win
        prev = c; pos_out += Hs; pos_in += Ha
    norm[norm < 1e-6] = 1.0
    res = out / norm[:, None]
    return res[:pos_out + Hs - 0][: int(len(x) * factor)].astype(np.float32)


def cambiar_tono(x, sr, semitonos):
    """Cambia el tono sin cambiar la duración."""
    f = 2.0 ** (semitonos / 12.0)
    est = estirar_tiempo(x, sr, f)
    r = cambiar_velocidad(est, sr, f)
    n = len(x)
    if len(r) < n:
        r = np.concatenate([r, np.zeros((n - len(r), r.shape[1]), dtype=r.dtype)])
    return r[:n]


def ensanchar_estereo(x, sr, ancho=1.5):
    x = np.asarray(x, dtype=np.float64)
    m = (x[:, 0] + x[:, 1]) / 2; s = (x[:, 0] - x[:, 1]) / 2 * ancho
    if float(np.max(np.abs(s))) < 1e-4 and len(x) > 1:
        # audio mono: crea anchura con un retardo corto en el canal derecho
        d = max(1, int(0.012 * 44100))
        r = np.concatenate([np.zeros(d), m[:-d]]) if len(m) > d else m
        return np.stack([m, 0.5 * m + 0.5 * r], 1).astype(np.float32)
    return np.stack([m + s, m - s], 1).astype(np.float32)


def intercambiar_canales(x):
    return x[:, ::-1].copy()


def duck_ganancia(voz, sr, red_db=-12.0, umbral_db=-40.0, ataque_ms=30.0, liberacion_ms=500.0):
    """Ganancia (n,) para bajar la musica cuando la voz suena."""
    rect = np.abs(voz).max(axis=1) if voz.ndim == 2 else np.abs(voz)
    corto = _suavizar(rect, sr, 20.0)
    # umbral seguro: si la voz es muy baja, se usa un umbral relativo a su nivel
    pico = float(corto.max()) if len(corto) else 0.0
    umbral = max(10 ** (-55.0 / 20.0), min(10 ** (umbral_db / 20.0), pico * 0.1))
    act = (corto > umbral).astype(np.float32)
    s_a = _suavizar(act, sr, ataque_ms)
    s_r = _suavizar(act, sr, liberacion_ms)
    mezcla = np.maximum(s_a, s_r)
    fl = 10 ** (red_db / 20.0)
    return (1.0 - mezcla * (1.0 - fl)).astype(np.float32)


def separar_voces(x, sr, que, fuerza=1.0):
    """Reparte un clip estereo en pistas. 'que' es una lista de: voz, musica, coros, bajo.
    Sin IA: usa el centro del estereo. Devuelve {clave: audio (n,2)}."""
    x = np.asarray(x, dtype=np.float32)
    resto = quitar_voz_principal(x, sr, fuerza).astype(np.float32)
    r = {}
    if "voz" in que:
        r["voz"] = (x - resto).astype(np.float32)
    if "musica" in que:
        r["musica"] = resto
    if "coros" in que:
        lado = ((x[:, 0] - x[:, 1]) * 0.5).astype(np.float32)
        lado = filtro(filtro(lado, "hp", 150.0, sr), "lp", 7500.0, sr)
        r["coros"] = np.stack([lado, lado], axis=1)
    if "bajo" in que:
        r["bajo"] = filtro(resto, "lp", 150.0, sr)
    return r
