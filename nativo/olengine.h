// ol producciones editor de audio - motor de audio en C++ (fase 1)
// Creado por Osvaldo Luis Ortiz Martinez. Codigo cerrado, ver LICENCIA.txt
#pragma once
#ifdef _WIN32
#define OL_API extern "C" __declspec(dllexport)
#else
#define OL_API extern "C"
#endif
// Todas las funciones trabajan sobre audio float32 entrelazado (n frames x ch canales).
OL_API int ol_version(void);
// Filtro IIR directo (forma II transpuesta, doble precision). b y a de largo nb y na. En sitio.
OL_API void ol_lfilter(const double* b, int nb, const double* a, int na, float* x, long n, int ch);
// Maximo deslizante centrado con borde repetido. x e y de largo n (puede ser el mismo).
OL_API void ol_maximum_filter1d(const float* x, float* y, long n, int size);
OL_API void ol_compresor(float* x, long n, int ch, int sr, double umbral_db, double razon,
                         double ataque_ms, double liberacion_ms, double makeup_db);
OL_API void ol_limitador(float* x, long n, int ch, int sr, double techo_db, double anticipacion_ms);
OL_API void ol_duck_ganancia(const float* voz, long n, int ch, int sr, double red_db, double umbral_db,
                             double ataque_ms, double liberacion_ms, float* salida);
// Convolucion con FFT por bloques. y debe tener nx+nir-1 valores.
OL_API void ol_convolver(const float* x, long nx, const float* ir, long nir, float* y);
// Respuesta al impulso sintetica de reverb (un canal), de largo ol_reverb_ir_largo.
OL_API long ol_reverb_ir_largo(int sr, double duracion, double predelay_ms);
OL_API void ol_reverb_ir(int sr, double duracion, double brillo, double predelay_ms, int canal, float* ir);
OL_API void ol_reverb(const float* x, long n, int ch, int sr, double mezcla, double duracion,
                      double brillo, double predelay_ms, float* salida /* n+largo_ir-1+... ver .cpp */);
OL_API long ol_reverb_largo_salida(long n, int sr, double duracion, double predelay_ms);
OL_API void ol_normalizar(float* x, long n, int ch, double objetivo_db);
