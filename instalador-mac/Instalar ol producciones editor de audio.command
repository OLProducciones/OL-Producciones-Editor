#!/bin/bash
# Instala ol producciones editor de audio en este Mac. Necesita Python 3.10 o mayor (python.org).
cd "$(dirname "$0")"
clear
cat LICENCIA.txt
echo
read -p "Escriba S y pulse Intro para aceptar estos términos y continuar. Cualquier otra tecla cancela: " ACEPTO
case "$ACEPTO" in s|S|si|SI|Si|sí|Sí) ;; *) echo "Instalación cancelada."; exit 0;; esac
DEST="$HOME/Applications/ol producciones editor de audio"
PY=""
for c in python3.13 python3.12 python3.11 python3.10 python3; do
  if command -v $c >/dev/null 2>&1 && $c -c 'import sys; sys.exit(0 if sys.version_info>=(3,10) else 1)' 2>/dev/null; then PY=$c; break; fi
done
if [ -z "$PY" ]; then
  echo "No se encontro Python 3.10 o mayor. Se abre la pagina de descarga de python.org."
  echo "Instale Python, y luego abra otra vez este instalador."
  open "https://www.python.org/downloads/macos/"
  read -p "Pulse Intro para salir." x; exit 1
fi
echo "Instalando ol producciones editor de audio en $DEST. Espere unos minutos."
mkdir -p "$DEST"
cp -R app.py engine.py model.py LICENCIA.txt wipes "$DEST/"
$PY -m venv "$DEST/entorno" || { echo "No se pudo crear el entorno."; read x; exit 1; }
"$DEST/entorno/bin/pip" install --upgrade pip
"$DEST/entorno/bin/pip" install wxPython numpy soundfile sounddevice || { echo "Error instalando componentes."; read x; exit 1; }
LAN="$HOME/Desktop/ol producciones editor de audio.command"
cat > "$LAN" <<EOT
#!/bin/bash
cd "$DEST"
exec "$DEST/entorno/bin/python" app.py
EOT
chmod +x "$LAN"
osascript -e "display dialog \"ol producciones editor de audio se instaló en $DEST. Hay un acceso en el Escritorio llamado ol producciones editor de audio.\" buttons {\"Aceptar\"}"
exec "$LAN"
