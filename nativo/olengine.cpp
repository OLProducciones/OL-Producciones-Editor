#include "olengine.h"
#include <vector>
#include <deque>
#include <cmath>
#include <complex>
#include <algorithm>
#include <cstring>
#include <cstdint>
typedef std::complex<double> cd;
static const double PI = 3.14159265358979323846;

OL_API int ol_version(void) { return 1; }

OL_API void ol_lfilter(const double* b, int nb, const double* a, int na, float* x, long n, int ch) {
    int o = std::max(nb, na);
    std::vector<double> bb(o, 0.0), aa(o, 0.0);
    for (int i = 0; i < nb; i++) bb[i] = b[i] / a[0];
    for (int i = 0; i < na; i++) aa[i] = a[i] / a[0];
    std::vector<double> z(o > 1 ? o - 1 : 1);
    for (int c = 0; c < ch; c++) {
        std::fill(z.begin(), z.end(), 0.0);
        for (long i = 0; i < n; i++) {
            double xi = x[i * ch + c];
            double yi = bb[0] * xi + (o > 1 ? z[0] : 0.0);
            for (int k = 1; k < o; k++) {
                double nz = bb[k] * xi - aa[k] * yi + (k < o - 1 ? z[k] : 0.0);
                z[k - 1] = nz;
            }
            x[i * ch + c] = (float)yi;
        }
    }
}

OL_API void ol_maximum_filter1d(const float* x, float* y, long n, int size) {
    if (n <= 0) return;
    if (size <= 1) { if (x != y) memcpy(y, x, n * sizeof(float)); return; }
    long r = size / 2;
    // ventana numpy: indice i cubre p[i .. i+size-1], p = pad(x, r) => x[i-r .. i-r+size-1]
    std::vector<float> src(x, x + n);
    std::deque<long> dq;
    auto at = [&](long i) { return src[std::min(std::max(i, 0L), n - 1)]; };
    long next = -r;
    for (long i = 0; i < n; i++) {
        long hi = i - r + size - 1;
        while (next <= hi) {
            float v = at(next);
            while (!dq.empty() && at(dq.back()) <= v) dq.pop_back();
            dq.push_back(next);
            next++;
        }
        while (dq.front() < i - r) dq.pop_front();
        y[i] = at(dq.front());
    }
}

static void suavizar(std::vector<float>& e, int sr, double ms) {
    double c = std::exp(-1.0 / std::max(1.0, sr * ms / 1000.0));
    double b[1] = {1 - c}, a[2] = {1, -c};
    ol_lfilter(b, 1, a, 2, e.data(), (long)e.size(), 1);
}

static std::vector<float> maxabs(const float* x, long n, int ch) {
    std::vector<float> m(n);
    for (long i = 0; i < n; i++) {
        float v = 0;
        for (int c = 0; c < ch; c++) v = std::max(v, std::fabs(x[i * ch + c]));
        m[i] = v;
    }
    return m;
}

OL_API void ol_compresor(float* x, long n, int ch, int sr, double umbral_db, double razon,
                         double ataque_ms, double liberacion_ms, double makeup_db) {
    std::vector<float> env = maxabs(x, n, ch);
    suavizar(env, sr, 15.0);
    std::vector<float> red(n);
    for (long i = 0; i < n; i++) {
        double db = 20 * std::log10(std::max((double)env[i], 1e-6));
        double ex = std::max(db - umbral_db, 0.0);
        red[i] = (float)(-ex * (1 - 1 / razon));
    }
    suavizar(red, sr, (ataque_ms + liberacion_ms) / 2);
    for (long i = 0; i < n; i++) {
        float g = (float)std::pow(10.0, (red[i] + makeup_db) / 20);
        for (int c = 0; c < ch; c++) x[i * ch + c] *= g;
    }
}

OL_API void ol_limitador(float* x, long n, int ch, int sr, double techo_db, double anticipacion_ms) {
    double techo = std::pow(10.0, techo_db / 20);
    int w = std::max(1, (int)(sr * anticipacion_ms / 1000));
    std::vector<float> m = maxabs(x, n, ch), p(n), g(n);
    ol_maximum_filter1d(m.data(), p.data(), n, 2 * w + 1);
    for (long i = 0; i < n; i++) g[i] = (float)std::min(1.0, techo / std::max((double)p[i], 1e-6));
    suavizar(g, sr, anticipacion_ms);
    for (long i = 0; i < n; i++) {
        float gi = std::min(g[i], (float)std::min(1.0, techo / std::max((double)m[i], 1e-6)));
        for (int c = 0; c < ch; c++) x[i * ch + c] *= gi;
    }
}

OL_API void ol_duck_ganancia(const float* voz, long n, int ch, int sr, double red_db, double umbral_db,
                             double ataque_ms, double liberacion_ms, float* salida) {
    std::vector<float> corto = maxabs(voz, n, ch);
    suavizar(corto, sr, 20.0);
    float pico = 0;
    for (long i = 0; i < n; i++) pico = std::max(pico, corto[i]);
    double umbral = std::max(std::pow(10.0, -55.0 / 20.0), std::min(std::pow(10.0, umbral_db / 20.0), pico * 0.1));
    std::vector<float> act(n), sa, sr_;
    for (long i = 0; i < n; i++) act[i] = corto[i] > umbral ? 1.f : 0.f;
    sa = act; sr_ = act;
    suavizar(sa, sr, ataque_ms);
    suavizar(sr_, sr, liberacion_ms);
    double fl = std::pow(10.0, red_db / 20.0);
    for (long i = 0; i < n; i++) salida[i] = (float)(1.0 - std::max(sa[i], sr_[i]) * (1.0 - fl));
}

// ---- FFT radix-2 ----
static void fft(std::vector<cd>& a, bool inv) {
    size_t n = a.size();
    for (size_t i = 1, j = 0; i < n; i++) {
        size_t bit = n >> 1;
        for (; j & bit; bit >>= 1) j ^= bit;
        j ^= bit;
        if (i < j) std::swap(a[i], a[j]);
    }
    for (size_t len = 2; len <= n; len <<= 1) {
        double ang = 2 * PI / len * (inv ? 1 : -1);
        cd wl(std::cos(ang), std::sin(ang));
        for (size_t i = 0; i < n; i += len) {
            cd w(1);
            for (size_t k = 0; k < len / 2; k++) {
                cd u = a[i + k], v = a[i + k + len / 2] * w;
                a[i + k] = u + v; a[i + k + len / 2] = u - v;
                w *= wl;
            }
        }
    }
    if (inv) for (auto& v : a) v /= (double)n;
}

OL_API void ol_convolver(const float* x, long nx, const float* ir, long nir, float* y) {
    long n = nx + nir - 1;
    std::fill(y, y + n, 0.f);
    if (nx <= 0 || nir <= 0) return;
    size_t nf = 1;
    while ((long)nf < std::max(2L * nir, 1L << 15)) nf <<= 1;
    long paso = (long)nf - nir + 1;
    std::vector<cd> H(nf, cd(0));
    for (long i = 0; i < nir; i++) H[i] = ir[i];
    fft(H, false);
    std::vector<cd> buf(nf);
    for (long k = 0; k < nx; k += paso) {
        long m = std::min(paso, nx - k);
        std::fill(buf.begin(), buf.end(), cd(0));
        for (long i = 0; i < m; i++) buf[i] = x[k + i];
        fft(buf, false);
        for (size_t i = 0; i < nf; i++) buf[i] *= H[i];
        fft(buf, true);
        long mm = std::min(m + nir - 1, n - k);
        for (long i = 0; i < mm; i++) y[k + i] += (float)buf[i].real();
    }
}

// ---- reverb ----
static uint64_t splitmix(uint64_t& s) {
    uint64_t z = (s += 0x9E3779B97F4A7C15ULL);
    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ULL;
    z = (z ^ (z >> 27)) * 0x94D049BB133111EBULL;
    return z ^ (z >> 31);
}
static double gauss(uint64_t& s) {
    double u1 = ((splitmix(s) >> 11) + 1.0) / 9007199254740993.0;
    double u2 = (splitmix(s) >> 11) / 9007199254740992.0;
    return std::sqrt(-2 * std::log(u1)) * std::cos(2 * PI * u2);
}
static double clampd(double v, double a, double b) { return std::min(std::max(v, a), b); }

OL_API long ol_reverb_ir_largo(int sr, double duracion, double predelay_ms) {
    duracion = clampd(duracion, 0.2, 8.0);
    return (long)(sr * std::max(0.0, predelay_ms) / 1000) + (long)(sr * duracion * 1.1);
}

OL_API void ol_reverb_ir(int sr, double duracion, double brillo, double predelay_ms, int canal, float* out) {
    duracion = clampd(duracion, 0.2, 8.0);
    brillo = clampd(brillo, 0.0, 1.0);
    long pre = (long)(sr * std::max(0.0, predelay_ms) / 1000);
    long nir = (long)(sr * duracion * 1.1);
    size_t nf = 1;
    while ((long)nf < nir) nf <<= 1;
    uint64_t seed = 11 + canal;
    std::vector<cd> a(nf, cd(0));
    for (long i = 0; i < nir; i++) a[i] = gauss(seed) * std::exp(-6.9078 * ((double)i / sr) / duracion);
    fft(a, false);
    double fc = 800.0 + brillo * 9000.0;
    for (size_t k = 0; k < nf; k++) {
        double f = (k <= nf / 2 ? (double)k : (double)(nf - k)) * sr / nf;
        a[k] *= 1.0 / (1.0 + (f / fc) * (f / fc));
    }
    fft(a, true);
    std::vector<double> ir(nir);
    long rampa = (long)(sr * 0.002);
    double e = 0;
    for (long i = 0; i < nir; i++) {
        ir[i] = a[i].real();
        if (i < rampa) ir[i] *= rampa > 1 ? (double)i / (rampa - 1) : 0;
        e += ir[i] * ir[i];
    }
    double nr = std::sqrt(e) + 1e-12;
    std::fill(out, out + pre, 0.f);
    for (long i = 0; i < nir; i++) out[pre + i] = (float)(ir[i] / nr);
}

OL_API long ol_reverb_largo_salida(long n, int sr, double duracion, double predelay_ms) {
    return n + ol_reverb_ir_largo(sr, duracion, predelay_ms) - 1;
}

OL_API void ol_reverb(const float* x, long n, int ch, int sr, double mezcla, double duracion,
                      double brillo, double predelay_ms, float* salida) {
    mezcla = clampd(mezcla, 0, 1);
    long nir = ol_reverb_ir_largo(sr, duracion, predelay_ms);
    long no = n + nir - 1;
    std::vector<float> ir(nir), xc(n), yc(no);
    std::fill(salida, salida + no * ch, 0.f);
    for (int c = 0; c < ch; c++) {
        ol_reverb_ir(sr, duracion, brillo, predelay_ms, c, ir.data());
        for (long i = 0; i < n; i++) xc[i] = x[i * ch + c];
        ol_convolver(xc.data(), n, ir.data(), nir, yc.data());
        for (long i = 0; i < no; i++) {
            double seco = i < n ? xc[i] * (1.0 - 0.5 * mezcla) : 0.0;
            salida[i * ch + c] = (float)(seco + yc[i] * mezcla * 1.5);
        }
    }
    ol_limitador(salida, no, ch, sr, -1.0, 5.0);
}

OL_API void ol_normalizar(float* x, long n, int ch, double objetivo_db) {
    float p = 0;
    for (long i = 0; i < n * ch; i++) p = std::max(p, std::fabs(x[i]));
    if (p < 1e-9f) return;
    float g = (float)(std::pow(10.0, objetivo_db / 20) / p);
    for (long i = 0; i < n * ch; i++) x[i] *= g;
}
