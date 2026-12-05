"""Motor de audio de ol producciones editor de audio (sin interfaz)."""
import numpy as np


def lfilter(b, a, x, axis=0):
    """Filtro IIR con numpy solamente (sin scipy): respuesta al impulso + FFT."""
    b = np.asarray(b, dtype=np.float64)
    a = np.asarray(a, dtype=np.float64)
    x = np.asarray(x)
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


def guardar(ruta, x, sr):
    x = np.clip(x, -1.0, 1.0)
    low = ruta.lower()
    if low.endswith(".mp3"):
        sf.write(ruta, x, sr, format="MP3")
    elif low.endswith(".flac"):
        sf.write(ruta, x, sr, subtype="PCM_24")
    else:
        sf.write(ruta, x, sr, subtype="PCM_16")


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


def reverb(x, sr, mezcla=0.25):
    cola = np.zeros((len(x) + sr, 2), dtype=np.float32)
    cola[:len(x)] = x
    rng = np.random.default_rng(1)
    for ms, g in [(29, .5), (37, .45), (53, .4), (71, .35), (97, .3), (131, .25)]:
        d = int(sr * ms / 1000)
        cola[d:d + len(x)] += x * g * mezcla
    return limitador(cola, sr, -1.0)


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
    return f"{m} minutos {s:0.1f} segundos" if m else f"{s:0.1f} segundos"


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
