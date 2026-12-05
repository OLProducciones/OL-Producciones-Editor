# OL Producciones Editor

Editor de audio multipista accesible (NVDA, JAWS, Narrator, VoiceOver) y con interfaz visual (temas oscuro, claro y alto contraste, forma de onda, medidores). Hecho para radio y producción musical.

Accessible multitrack audio editor (NVDA, JAWS, Narrator, VoiceOver) with a visual interface (dark, light and high-contrast themes, waveforms, level meters). Built for radio and music production.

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
Python 3.10+. `instalador-windows/` arma el .exe autoextraíble (7-Zip + Python portátil, ver `build.sh`, necesita carpeta `/tmp/pkg` con descargas). `instalador-mac/` es un script `.command`.

## Estado / Status
Versión 0.4. No probado en un equipo Windows o Mac real por quien lo escribió; el motor de audio sí tiene pruebas manuales. Not tested on real Windows/Mac hardware yet.

Licencia: pendiente de elegir por el dueño. / License: to be chosen by the owner.
