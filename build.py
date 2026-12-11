"""Rigenera index.html a partire da src/SOTO-Was-Here.jsx.
Uso: python3 build.py [--artifact percorso.html]

Per caricare in fretta, la pagina non traduce piu il codice nel browser:
- i blocchi di dati grandi vengono spostati in uno <script> a parte (non passano dal traduttore);
- il JSX viene tradotto qui, una volta, con Babel (serve node con @babel/standalone:
  cartella indicata da SOTO_BABEL, altrimenti /home/claude/scratch-npm).
  Serve @babel/standalone 7 (npm i @babel/standalone@7.26.4): la versione 8 produce
  'import' di moduli e la pagina non parte.
Se node o Babel mancano, si ricade sulla pagina che traduce nel browser."""
import json, os, re, subprocess, sys
from pathlib import Path

root = Path(__file__).parent
src = (root / 'src' / 'SOTO-Was-Here.jsx').read_text(encoding='utf-8')
assert '</script' not in src, 'il codice non deve contenere </script'

LIBS = '''<script src="https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js"></script>
<script src="https://unpkg.com/react@18.3.1/umd/react.production.min.js"></script>
<script src="https://unpkg.com/react-dom@18.3.1/umd/react-dom.production.min.js"></script>
'''
# Sul sito le librerie stanno nella cartella vendor/ (stesso indirizzo del sito: niente collegamenti a server esterni).
VLIBS = '''<script src="vendor/three-r128.min.js"></script>
<script src="vendor/react-18.3.1.min.js"></script>
<script src="vendor/react-dom-18.3.1.min.js"></script>
'''
# Il service worker (sw.js) tiene sul telefono librerie, dati delle citta e foto: le visite successive partono subito.
SW = r'''<script>if ('serviceWorker' in navigator && /^https:|^http:\/\/localhost/.test(location.href)) window.addEventListener('load', function () { navigator.serviceWorker.register('sw.js').catch(function () {}); });</script>
'''

def city_bin(blob):
    """Dati di una citta in forma binaria compatta: coordinate come differenze (varint), il tutto in gzip."""
    import base64, gzip, struct
    G = json.loads(gzip.decompress(base64.b64decode(blob)))
    u16 = lambda s: struct.unpack('<%dH' % (len(base64.b64decode(s)) // 2), base64.b64decode(s))
    def vi(n, o):
        while n >= 0x80: o.append((n & 0x7f) | 0x80); n >>= 7
        o.append(n)
    zz = lambda v: (v << 1) ^ (v >> 31)
    def enc_e(A):
        o, pv = bytearray(), 0
        for v in A: vi(zz(v - pv), o); pv = v
        return o
    def enc_poly(A, rings):
        o, q, px, py = bytearray(), 0, 0, 0
        while q < len(A):
            vi(A[q], o); vi(A[q + 1], o); cnt = A[q + 1]; q += 2
            for _ in range(cnt if rings else 1):
                if rings: n = A[q]; vi(n, o); q += 1
                else: n = cnt
                for _ in range(n):
                    vi(zz(A[q] - px), o); vi(zz(A[q + 1] - py), o); px, py = A[q], A[q + 1]; q += 2
        assert q == len(A)
        return o
    secs = [('t', G['t'].encode('ascii'), len(G['t'])), ('h', base64.b64decode(G['h']), 0)]
    E = u16(G['e']); secs.append(('e', enc_e(E), len(E)))
    if G.get('fp'): F = u16(G['fp']); secs.append(('fp', enc_poly(F, True), len(F)))
    if G.get('rd'): R = u16(G['rd']); secs.append(('rd', enc_poly(R, False), len(R)))
    hdr = {k: G[k] for k in ('NX', 'NZ', 'cell', 'b', 'size', 'fpW', 'fpH', 'fpN') if k in G}
    hdr['s'] = [[k, len(b), c] for k, b, c in secs]
    hj = json.dumps(hdr, separators=(',', ':')).encode()
    raw = struct.pack('<I', len(hj)) + hj + b''.join(bytes(b) for _, b, _ in secs)
    return gzip.compress(raw, 9, mtime=0)

ERR = '''document.body.innerHTML = '<pre style="color:#f1eff5;padding:16px;white-space:pre-wrap">' + e.message + '\\n' + (e.stack || '') + '</pre>';'''
PREP = lambda c: re.sub(r'^import .*$', '', c, flags=re.M).replace('window.THREE = Object.assign({}, THREE_NS);', 'window.THREE = Object.assign({}, THREE_UMD);').replace('export default function App', 'window.__App = function App')

def compiled(split=False):
    """Sposta i dati grandi fuori dal codice e traduce il JSX. Restituisce (dati, codice) oppure None."""
    data, lines = [], []
    for ln in src.split('\n'):
        m = re.match(r'^(\s*)const (\w+) = (.*);$', ln) if len(ln) > 20000 else None
        if m and split and m.group(2) == 'EMBED_CITY':
            # Sul sito i dati di ogni citta stanno in un file a parte, scaricato solo quando la si apre.
            import hashlib
            (root / 'data').mkdir(exist_ok=True)
            urls = {}
            for cid, blob in re.findall(r"(\w+): '([^']+)'", m.group(3)):
                bn = city_bin(blob)
                (root / 'data' / (cid + '.bin')).write_bytes(bn)
                old = root / 'data' / (cid + '.txt')
                if old.exists(): old.unlink()
                urls[cid] = 'data/%s.bin?v=%s' % (cid, hashlib.sha1(bn).hexdigest()[:8])
            data.append('"EMBED_CITY":' + json.dumps(urls))
            lines.append('%sconst %s = window.__SOTO_DATA.%s;' % (m.group(1), m.group(2), m.group(2)))
        elif m and split and m.group(2) in ('EMBED_GRIDS', 'PREVIEW'):
            # Mappe di riserva e anteprime: sul sito in file a parte, scaricati solo se servono.
            import hashlib
            val = m.group(3)
            if m.group(2) == 'EMBED_GRIDS':
                name, body_ = 'grids.txt', val.strip("'")
            else:
                name, body_ = 'preview.json', val
            (root / 'data' / name).write_text(body_, encoding='ascii')
            url = 'data/%s?v=%s' % (name, hashlib.sha1(body_.encode()).hexdigest()[:8])
            data.append('%s:%s' % (json.dumps(m.group(2)), json.dumps(url)))
            lines.append('%sconst %s = window.__SOTO_DATA.%s;' % (m.group(1), m.group(2), m.group(2)))
        elif m:
            data.append('%s:%s' % (json.dumps(m.group(2)), m.group(3)))
            lines.append('%sconst %s = window.__SOTO_DATA.%s;' % (m.group(1), m.group(2), m.group(2)))
        else:
            lines.append(ln)
    node_dir = os.environ.get('SOTO_BABEL', '/home/claude/scratch-npm')
    js = "const B=require('@babel/standalone');let c='';process.stdin.on('data',d=>c+=d).on('end',()=>process.stdout.write(B.transform(c,{presets:['react'],compact:false}).code));"
    try:
        out = subprocess.run(['node', '-e', js], input=PREP('\n'.join(lines)).encode(), capture_output=True, cwd=node_dir, check=True).stdout.decode()
    except Exception as e:
        print('Babel non disponibile (%s): pagina con traduzione nel browser' % type(e).__name__)
        return None
    assert '</script' not in out
    return 'window.__SOTO_DATA={' + ','.join(data) + '};', out

def body(extra='', split=False):
    c = compiled(split)
    if c and split:
        # Sul sito il codice sta in app.js (con la versione nel nome): il telefono lo tiene in memoria tra una visita e l'altra.
        import hashlib
        app = c[0] + '\n(function (React, THREE_UMD) {\n  try {\n' + c[1] + '\n    ReactDOM.createRoot(document.getElementById(\'root\')).render(React.createElement(window.__App));\n  } catch (e) {\n    ' + ERR + '\n  }\n})(window.React, window.THREE);\n'
        (root / 'app.js').write_text(app, encoding='utf-8')
        v = hashlib.sha1(app.encode()).hexdigest()[:8]
        return VLIBS.replace('<script src', '<script defer src') + '<script defer src="app.js?v=%s"></script>\n' % v, '<div id="root"></div>\n' + extra
    if c:
        return (VLIBS if split else LIBS), '<div id="root"></div>\n<script>' + c[0] + '</script>\n' + extra + '<script>\n(function (React, THREE_UMD) {\n  try {\n' + c[1] + '\n    ReactDOM.createRoot(document.getElementById(\'root\')).render(React.createElement(window.__App));\n  } catch (e) {\n    ' + ERR + '\n  }\n})(window.React, window.THREE);\n</script>\n'
    return LIBS + '<script src="https://unpkg.com/@babel/standalone@7.26.4/babel.min.js"></script>\n', '<div id="root"></div>\n<script type="text/plain" id="soto-src">' + src + '</script>\n' + extra + '''<script>
(function () {
  try {
    var THREE_UMD = window.THREE;
    var code = document.getElementById('soto-src').textContent;
    code = code.replace(/^import .*$/gm, '').replace('window.THREE = Object.assign({}, THREE_NS);', 'window.THREE = Object.assign({}, THREE_UMD);').replace('export default function App', 'window.__App = function App');
    var out = Babel.transform(code, { presets: ['react'] }).code;
    new Function('React', 'THREE_UMD', out)(React, THREE_UMD);
    ReactDOM.createRoot(document.getElementById('root')).render(React.createElement(window.__App));
  } catch (e) {
    ''' + ERR + '''
  }
})();
</script>
'''

STYLE = '<style>html,body{margin:0;height:100%;background:#0b0a0f;color:#f1eff5;color-scheme:dark}#root{height:100%}</style>\n'
libs, bd = body(SW, split=True)
page = '''<!doctype html>
<html lang="it">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>SOTO Was Here</title>
<link rel="icon" href="favicon.ico" sizes="any">
<link rel="icon" type="image/png" sizes="32x32" href="favicon-32.png">
<link rel="apple-touch-icon" href="apple-touch-icon.png">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<meta name="description" content="SOTO WAS HERE: mappa pixel dell'Europa e diorami 3D di Genova, Lione, Mantova e Marsiglia.">
''' + STYLE + libs + '</head>\n<body>\n' + bd + '</body>\n</html>\n'
(root / 'index.html').write_text(page, encoding='utf-8')
print('index.html aggiornato,', len(page), 'caratteri')

if '--artifact' in sys.argv:
    # Versione per l'artifact di Claude: stessa pagina, piu l'avviso al posto di alert().
    TOAST = '''<script>
/* Nel visualizzatore degli artifact alert() non viene mostrato: lo sostituisco con un avviso nella pagina. */
window.alert = function (msg) {
  var el = document.getElementById('soto-toast');
  if (!el) { el = document.createElement('div'); el.id = 'soto-toast'; el.setAttribute('role', 'alert'); el.style.cssText = 'position:fixed;left:50%;bottom:calc(24px + env(safe-area-inset-bottom,0px));transform:translateX(-50%);z-index:9999;max-width:min(420px,calc(100% - 32px));padding:12px 16px;border-radius:10px;background:#0b0a0f;border:1px solid #ef6b4a;color:#f1eff5;font:14px/1.4 system-ui,sans-serif;box-shadow:0 8px 24px rgba(0,0,0,.5)'; document.body.appendChild(el); }
  el.textContent = String(msg); el.hidden = false; clearTimeout(el._t); el._t = setTimeout(function () { el.hidden = true; }, 4500);
};
</script>
'''
    libs2, bd2 = body(TOAST)
    out = Path(sys.argv[sys.argv.index('--artifact') + 1])
    out.write_text('<title>SOTO Was Here</title>\n' + STYLE + libs2 + bd2, encoding='utf-8')
    print(out.name, 'aggiornato,', out.stat().st_size, 'byte')
