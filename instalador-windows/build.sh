set -e
ARCH=$1   # 64 | 32
if [ "$ARCH" = 64 ]; then EMB=amd64; VC=x64; W=/tmp/pkg/w64; else EMB=win32; VC=x86; W=/tmp/pkg/w32; fi
B=/tmp/build$ARCH; rm -rf $B; mkdir -p $B/pay/python $B/pay/app
cd $B/pay
7z x -y -opython /tmp/pkg/dl/python-3.12.8-embed-$EMB.zip >/dev/null
mkdir -p python/Lib/site-packages
for w in $W/*.whl; do 7z x -y -opython/Lib/site-packages "$w" >/dev/null; done
SP=python/Lib/site-packages
find $SP -type d \( -name tests -o -name test \) -prune -exec rm -rf {} + 2>/dev/null || true
rm -rf $SP/wx/include $SP/wx/tools $SP/wx/py $SP/wx/locale $SP/numpy/f2py $SP/numpy/_core/include $SP/numpy/distutils
for m in aui dataview glcanvas grid html html2 media propgrid ribbon richtext stc xrc adv gizmos; do rm -f $SP/wx/_$m.cp312-*.pyd $SP/wx/$m.py; done
rm -f $SP/wx/wxmsw334u_{adv,aui,gl,html,media,propgrid,qa,ribbon,richtext,stc,webview,xrc}_vc140*.dll $SP/wx/libcairo-2.dll $SP/wx/WebView2Loader.dll
rm -rf $SP/wx/lib $SP/wx/svg
find $SP -name '*.pyi' -delete; find $SP -name '*.lib' -delete; find $SP -name '__pycache__' -prune -exec rm -rf {} + 2>/dev/null || true
rm -f python/sqlite3.dll python/_sqlite3.pyd python/_msi.pyd python/_wmi.pyd python/_asyncio.pyd python/_overlapped.pyd python/_zoneinfo.pyd python/_elementtree.pyd python/pyexpat.pyd
zip -qd python/python312.zip 'pydoc_data/*' 'lib2to3/*' 'distutils/*' 'ensurepip/*' 'idlelib/*' 'test/*' 'turtledemo/*' >/dev/null 2>&1 || true
rm -f python/_bz2.pyd python/_lzma.pyd
cat > python/python312._pth <<'EOF'
python312.zip
.
Lib\site-packages
..\app
import site
EOF
cp /tmp/pkg/dll$VC/*.dll python/
cp /downloads/OLProduccionesEditor/{app.py,engine.py,model.py,LEEME.txt,LICENCIA.txt} app/
cp -r /downloads/OLProduccionesEditor/wipes app/
cp /tmp/pkg/inst/Instalar.ps1 /tmp/pkg/inst/Desinstalar.ps1 /downloads/OLProduccionesEditor/LICENCIA.txt .
echo $ARCH > arquitectura.txt
cd $B
7z a -t7z -mx=9 -md=64m -m0=lzma2 -ms=on pay.7z ./pay/* >/dev/null
cat > cfg.txt <<'EOF'
;!@Install@!UTF-8!
Title="ol producciones editor de audio"
BeginPrompt="Se va a instalar ol producciones editor de audio. No necesita Python. Primero le preguntará en qué carpeta instalar. Pulse Sí para continuar."
ExtractTitle="ol producciones editor de audio"
ExtractDialogText="Preparando la instalación de ol producciones editor de audio, espere por favor."
RunProgram="powershell.exe -NoProfile -ExecutionPolicy Bypass -File Instalar.ps1"
;!@InstallEnd@!
EOF
OUT="/downloads/ol-producciones-editor-de-audio-instalador-${ARCH}bits.exe"
cat /tmp/pkg/full/7z.sfx cfg.txt pay.7z > "$OUT"
ls -la "$OUT"
