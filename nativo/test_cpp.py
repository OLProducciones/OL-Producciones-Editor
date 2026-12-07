import sys, time, ctypes as C, numpy as np
sys.path.insert(0, "/downloads/OLProduccionesEditor")
import engine as E
L = C.CDLL("/tmp/cpp/libolengine.so")
fp = C.POINTER(C.c_float); dp = C.POINTER(C.c_double)
P = lambda a: a.ctypes.data_as(fp)
sr = 44100
rng = np.random.default_rng(1)
t = np.arange(sr*20)/sr
x = (0.5*np.sin(2*np.pi*220*t)*(1+np.sin(2*np.pi*0.5*t))+0.05*rng.standard_normal(len(t))).astype(np.float32)
x = np.stack([x, x*0.8], 1).copy()
n = len(x)
res = []
def chk(nombre, ref, got, tol, tpy, tcpp):
    err = float(np.max(np.abs(ref-got))) if ref.shape == got.shape else 9e9
    ok = err <= tol
    res.append(ok)
    print(f"{'OK ' if ok else 'FALLA'} {nombre}: error max {err:.2e} (tol {tol}); python {tpy:.2f}s, c++ {tcpp:.3f}s, x{tpy/max(tcpp,1e-9):.0f}")

# biquad / ecualizador
for tipo, f0, g, q in [("hp",100,0,.707),("lp",8000,0,.707),("peak",2000,6,.8),("lowshelf",120,6,.707),("highshelf",6000,-6,.707)]:
    b, a = E._biquad(tipo, f0, sr, g, q)
    t0=time.time(); ref = E.filtro(x, tipo, f0, sr, g, q); tp=time.time()-t0
    y = x.copy(); t0=time.time()
    L.ol_lfilter(b.ctypes.data_as(dp), 3, a.ctypes.data_as(dp), 3, P(y), n, 2); tc=time.time()-t0
    chk("filtro "+tipo, ref, y, 2e-3, tp, tc)
# maximo deslizante
m = np.max(np.abs(x),1).astype(np.float32)
for size in (1, 2, 5, 441, 442):
    ref = E.maximum_filter1d(m, size); y = np.zeros_like(m)
    t0=time.time(); L.ol_maximum_filter1d(P(m), P(y), n, size); tc=time.time()-t0
    chk(f"max deslizante {size}", ref, y, 0, 0.0, tc)
# compresor, limitador
t0=time.time(); ref = E.compresor(x, sr, -20, 3, 10, 120, 2); tp=time.time()-t0
y=x.copy(); t0=time.time(); L.ol_compresor(P(y), n, 2, sr, C.c_double(-20), C.c_double(3), C.c_double(10), C.c_double(120), C.c_double(2)); tc=time.time()-t0
chk("compresor", ref, y, 5e-3, tp, tc)
xl = (x*3).astype(np.float32)
t0=time.time(); ref = E.limitador(xl, sr, -1, 5); tp=time.time()-t0
y=xl.copy(); t0=time.time(); L.ol_limitador(P(y), n, 2, sr, C.c_double(-1), C.c_double(5)); tc=time.time()-t0
chk("limitador", ref, y, 5e-3, tp, tc)
print("  pico limitador c++:", float(np.abs(y).max()), "(techo 0.891)")
# duck
voz = np.zeros((n,2), np.float32); voz[sr*5:sr*10] = x[sr*5:sr*10]
t0=time.time(); ref = E.duck_ganancia(voz, sr, -12, -40, 30, 500); tp=time.time()-t0
g = np.zeros(n, np.float32); t0=time.time()
L.ol_duck_ganancia(P(voz), n, 2, sr, C.c_double(-12), C.c_double(-40), C.c_double(30), C.c_double(500), P(g)); tc=time.time()-t0
chk("duck", ref, g, 5e-3, tp, tc)
# convolucion
ir = rng.standard_normal(sr*2).astype(np.float32)*np.exp(-np.arange(sr*2)/sr*3).astype(np.float32)
x1 = np.ascontiguousarray(x[:sr*10,0])
t0=time.time(); ref = E._conv_bloques(x1.astype(np.float64), ir.astype(np.float64)); tp=time.time()-t0
y = np.zeros(len(x1)+len(ir)-1, np.float32); t0=time.time(); L.ol_convolver(P(x1), len(x1), P(ir), len(ir), P(y)); tc=time.time()-t0
chk("convolucion", ref.astype(np.float32), y, 1e-4*float(np.abs(ref).max()), tp, tc)
# reverb: el generador aleatorio es distinto, se compara longitud, energia y caida
xr = (0.2*rng.standard_normal((sr*5,2))).astype(np.float32)
t0=time.time(); ref = E.reverb(xr, sr, .3, 1.8, .6, 20); tp=time.time()-t0
L.ol_reverb_largo_salida.restype = C.c_long
no = L.ol_reverb_largo_salida(len(xr), sr, C.c_double(1.8), C.c_double(20))
y = np.zeros((no,2), np.float32); t0=time.time()
L.ol_reverb(P(xr), len(xr), 2, sr, C.c_double(.3), C.c_double(1.8), C.c_double(.6), C.c_double(20), P(y)); tc=time.time()-t0
rms = lambda a: float(np.sqrt(np.mean(a**2)))
cola = lambda a: rms(a[len(xr)+sr//2:])
ok = ref.shape == y.shape and abs(rms(ref)/rms(y)-1) < .05 and abs(cola(ref)/cola(y)-1) < .25 and np.abs(y).max() <= .8913
res.append(ok)
print(f"{'OK ' if ok else 'FALLA'} reverb (estadistico): forma {ref.shape}/{y.shape}, rms {rms(ref):.4f}/{rms(y):.4f}, cola {cola(ref):.5f}/{cola(y):.5f}; python {tp:.2f}s, c++ {tc:.3f}s, x{tp/tc:.0f}")
print("RESULTADO:", "TODO OK" if all(res) else "HAY FALLAS", sum(res), "/", len(res))
