# ol producciones editor de audio

Creado por Osvaldo Luis Ortiz Martínez (ol producciones: las letras O y L).

Editor de audio multipista accesible (NVDA, JAWS, Narrator, VoiceOver) y con interfaz visual (temas oscuro, claro y alto contraste, forma de onda, medidores). Para radio y producción musical.

Accessible multitrack audio editor (NVDA, JAWS, Narrator, VoiceOver) with a visual interface (dark, light and high-contrast themes, waveforms, level meters). For radio and music production.

## Funciones / Features
- Pistas y clips: dividir, mover, duplicar, fundidos, fundido cruzado, deshacer/rehacer, marcadores, grabar del micrófono.
- M-Proces (procesador de voz de radio: EQ, compresor, limitador), efectos, wipes generados o propios.
- Exportar WAV, MP3, FLAC con nivel de radio (LUFS aproximado).
- Todo por teclado y menús; F1 muestra las teclas.

## Ejecutar / Run
```
pip install -r src/requirements.txt
python src/app.py
```
Python 3.10+. `instalador-windows/` arma el .exe autoextraíble (7-Zip + Python portátil; ver `build.sh`). `instalador-mac/` es un script `.command`.

## Estado / Status
Versión 0.7.41. Windows: busca actualizaciones cada 90 minutos y las instala sola si no hay trabajo sin guardar. Busca actualizaciones en GitHub al abrir (menú Ayuda, Buscar actualizaciones). No probado en un equipo Windows o Mac real todavía. Not tested on real Windows/Mac hardware yet.

Licencia / License: código cerrado, todos los derechos reservados. Ver LICENCIA.txt (términos de uso). Source-available only for viewing; see LICENCIA.txt.
