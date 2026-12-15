"""Monitor de 3 tiquetes separados: Medellín -> Orlando -> Bozeman -> Medellín (abril-mayo 2027), 1 adulto.

Uso: python3 bot/procesar.py <lectura.txt> <estado.json>
Lee lo que extraer.js sacó de Google Flights, suma la maleta de 23 kg, actualiza estado.json,
escribe index.html e imprime el reporte para la notificación.

lectura.txt tiene una sección por búsqueda (#T1, #T2-22, #T2-23, #T3). La última línea de cada
sección (=cantidad|suma de precios) sirve para comprobar que los datos se copiaron bien.
"""
import sys, re, json, base64, html, os
from datetime import datetime, timedelta, timezone

LECT, EST = sys.argv[1], sys.argv[2]
AQUI = os.path.dirname(os.path.abspath(__file__))
AHORA = datetime.now(timezone(timedelta(hours=-5)))
ISO = AHORA.isoformat(timespec="minutes")
META = 4_000_000
BUSQ = {
    "T1": ("2027-04-20", "MDE", "MCO"),
    "T2-22": ("2027-04-22", "MCO", "BZN"),
    "T2-23": ("2027-04-23", "MCO", "BZN"),
    "T3": ("2027-05-06", "BZN", "MDE"),
}
TITULO = {"T1": "Medellín → Orlando", "T2-22": "Orlando → Bozeman", "T2-23": "Orlando → Bozeman", "T3": "Bozeman → Medellín"}
DIA = {"2027-04-20": "mar 20 abr", "2027-04-22": "jue 22 abr", "2027-04-23": "vie 23 abr", "2027-05-06": "jue 6 may"}
# Costo de 1 maleta de bodega de 23 kg por trayecto, leído en las páginas de reserva de Google Flights
# el 15 dic 2026. En Orlando -> Bozeman el precio de Google ya la trae sumada.
# Si una aerolínea no publica el valor, no se inventa: la opción queda "sin dato" y no entra en el total.
MALETA = {
    "T1": {"JetBlue": 192_520, "Avianca": 332_800},
    "T3": {"United": 280_200, "American": 245_025},
}
# Combinaciones cuyo precio Google oculta en la página de reserva ("Precio oculto porque podría ser incorrecto").
# El valor de la lista de resultados no es confiable: se muestran con aviso, pero no entran en el total.
PRECIO_OCULTO = {("T3", frozenset({"United", "COPA"}))}
NOTA_MALETA = {("T3", "United"): "pasando a la tarifa Economy, que la incluye",
               ("T1", "Frontier"): "Frontier cobra la maleta aparte y su límite es de 18 kg"}
CIUDAD = {"MDE": "Medellín", "BOG": "Bogotá", "MCO": "Orlando", "BZN": "Bozeman", "PTY": "Panamá", "MIA": "Miami", "FLL": "Fort Lauderdale",
          "SJU": "San Juan", "SAL": "San Salvador", "DEN": "Denver", "IAH": "Houston", "ORD": "Chicago", "LAX": "Los Ángeles",
          "DFW": "Dallas", "SLC": "Salt Lake City", "MSP": "Minneapolis", "ATL": "Atlanta", "DAL": "Dallas Love", "SEA": "Seattle",
          "SAN": "San Diego", "JFK": "Nueva York", "EWR": "Newark", "IAD": "Washington", "CLT": "Charlotte", "SFO": "San Francisco",
          "LAS": "Las Vegas", "PHX": "Phoenix", "MDW": "Chicago Midway", "OKC": "Oklahoma City", "BNA": "Nashville", "CTG": "Cartagena"}
EEUU_ENTRADA = {"FLL", "MIA", "SJU", "MCO", "ATL", "IAH", "JFK", "EWR", "DFW", "CLT", "LAX", "IAD", "ORD"}
e = html.escape
ciudad = lambda c: CIUDAD.get(c, c)
plata = lambda x: "$" + f"{int(x):,}".replace(",", ".")
corto = lambda x: f"${x/1e6:.2f} M".replace(".", ",")

def minutos(t):
    h = re.search(r"(\d+) h", t or ""); m = re.search(r"(\d+) min", t or "")
    return (int(h[1]) * 60 if h else 0) + (int(m[1]) if m else 0)

def dur(m):
    return f"{m} min" if m < 60 else f"{m // 60} h {m % 60:02d}"

def h12(hhmm):
    h, m = map(int, hhmm.split(":"))
    return f"{(h % 12) or 12}:{m:02d} {'am' if h < 12 else 'pm'}"

# ---------- enlaces de Google Flights ----------
def _v(n):
    o = b""
    while True:
        b = n & 0x7F; n >>= 7
        if n: o += bytes([b | 0x80])
        else: return o + bytes([b])
def _f(num, wt, p):
    k = _v((num << 3) | wt)
    if wt == 0: return k + _v(p)
    if isinstance(p, str): p = p.encode()
    return k + _v(len(p)) + p
def enlace(fecha, de, a, segs=()):
    b = _f(2, 2, fecha)
    for s in segs:
        b += _f(4, 2, _f(1, 2, s["de"]) + _f(2, 2, s["fecha"]) + _f(3, 2, s["a"]) + _f(5, 2, s["al"]) + _f(6, 2, s["num"]))
    b += _f(13, 2, _f(2, 2, de)) + _f(14, 2, _f(2, 2, a))
    t = _f(3, 2, b) + _f(8, 0, 1) + _f(9, 0, 1) + _f(13, 2, _f(2, 0, 1) + _f(3, 0, 1)) + _f(17, 0, 1) + _f(19, 0, 2)
    t = base64.urlsafe_b64encode(t).decode().rstrip("=")
    return f"https://www.google.com/travel/flights/{'booking' if segs else 'search'}?tfs={t}&hl=es&curr=COP&gl=CO"

# ---------- lectura ----------
def leer(sec, lineas):
    """Devuelve (opciones, error)."""
    fecha, de, a = BUSQ[sec]
    ctl = [l for l in lineas if l.startswith("=")]
    filas = [l for l in lineas if not l.startswith("=")]
    if not filas or not ctl: return None, "sin resultados"
    n, suma = map(int, ctl[-1][1:].split("|"))
    ops = []
    for l in filas:
        p = l.split("|")
        if len(p) != 7 or not p[0].isdigit(): return None, "línea mal copiada"
        segs = []
        for t in p[5].split(","):
            m = re.fullmatch(r"([A-Z]{3})-([A-Z]{3})-([A-Z0-9]{2})-(\d+)-(\d{4})(\d\d)(\d\d)", t)
            if not m: return None, "vuelo mal copiado"
            segs.append({"de": m[1], "a": m[2], "al": m[3], "num": m[4], "fecha": f"{m[5]}-{m[6]}-{m[7]}"})
        if segs[0]["de"] != de or segs[-1]["a"] != a or segs[0]["fecha"] != fecha: return None, "ruta o fecha equivocada"
        ops.append({"tarifa": int(p[0]), "al": p[1], "sale": p[2], "llega": p[3], "min": minutos(p[4]), "segs": segs,
                    "esc": [minutos(x) for x in p[6].split("/") if x]})
    if len(ops) != n or sum(o["tarifa"] for o in ops) != suma: return None, "la suma de control no coincide"
    return ops, None

secs, act = {}, None
for l in open(LECT, encoding="utf-8").read().splitlines():
    l = l.strip()
    if l.startswith("#"): act = l[1:].strip(); secs[act] = []
    elif l and act: secs[act].append(l)

try: E = json.load(open(EST, encoding="utf-8"))
except Exception: E = {}
E.setdefault("tramos", {}); E.setdefault("historial", [])
avisos, nuevos = [], 0
for sec in BUSQ:
    ops, err = leer(sec, secs.get(sec, []))
    if err:
        avisos.append(f"{TITULO[sec]} ({DIA[BUSQ[sec][0]]}): {err}; se muestran los últimos precios guardados.")
        continue
    nuevos += 1
    E["tramos"][sec] = {"visto": ISO, "opciones": ops}

# ---------- precios con maleta ----------
def preparar(sec, o):
    o = dict(o)
    if sec.startswith("T2"):
        o["maleta"], o["nota"] = 0, "ya sumada en el precio de Google"
    else:
        o["maleta"] = MALETA[sec].get(o["al"])
        o["nota"] = NOTA_MALETA.get((sec, o["al"]), "")
    o["oculto"] = (sec, frozenset(re.split(r", | y ", o["al"]))) in PRECIO_OCULTO
    o["total"] = None if o["oculto"] or o["maleta"] is None else o["tarifa"] + o["maleta"]
    al = []
    if sec == "T1":
        ent = next((k for k, s in enumerate(o["segs"]) if s["a"] in EEUU_ENTRADA), None)
        if ent is not None and ent < len(o["segs"]) - 1:
            m = o["esc"][ent] if ent < len(o["esc"]) else 0
            lug = ciudad(o["segs"][ent]["a"])
            al.append((m < 150, f"Migración en {lug}" + (": conexión corta" if m < 150 else f" con {dur(m)} de conexión")))
        else:
            al.append((False, "Migración directo en Orlando"))
    if any(m < 60 for m in o["esc"]): al.append((True, "Conexión de menos de 1 hora"))
    if any(m > 6 * 60 for m in o["esc"]): al.append((True, f"Escala larga: {dur(max(o['esc']))}"))
    o["alertas"] = al
    o["riesgo"] = any(x[0] and ("corta" in x[1] or "menos" in x[1]) for x in al)
    return o

T = {s: sorted((preparar(s, o) for o in E["tramos"].get(s, {}).get("opciones", [])),
               key=lambda o: (o["total"] is None, o["total"] or o["tarifa"], o["riesgo"], o["min"])) for s in BUSQ}

def mejor(sec, filtro=lambda o: True):
    return next((o for o in T[sec] if o["total"] is not None and filtro(o)), None)

def combo(nombre, t2, f1=lambda o: True, f3=lambda o: True):
    a, b, c = mejor("T1", f1), mejor(t2), mejor("T3", f3)
    if not (a and b and c): return None
    return {"nombre": nombre, "t2": t2, "ops": [("T1", a), (t2, b), ("T3", c)], "total": a["total"] + b["total"] + c["total"]}

NOCHES = {"T2-22": "2 noches en Orlando", "T2-23": "3 noches en Orlando"}
bases = [c for c in (combo(NOCHES["T2-22"], "T2-22"), combo(NOCHES["T2-23"], "T2-23")) if c]
M = min(bases, key=lambda c: c["total"]) if bases else None
variantes = list(bases)
if M:
    for c in (combo("Directo a Orlando", M["t2"], f1=lambda o: len(o["segs"]) == 1),
              combo("Regreso sin escalas largas", M["t2"], f3=lambda o: max(o["esc"] or [0]) <= 300 and min(o["esc"] or [99]) >= 60)):
        if c and c["ops"] != M["ops"]: variantes.append(c)

# ---------- historial ----------
prev = E["historial"][-1]["total"] if E["historial"] else None
if M and nuevos:
    E["historial"] = (E["historial"] + [{"t": ISO, "total": M["total"], "t2": M["t2"]}])[-1500:]
    if not E.get("minimo") or M["total"] < E["minimo"]["total"]: E["minimo"] = {"total": M["total"], "t": ISO}
E["actualizado"] = ISO
if nuevos: E["ultima_ok"] = ISO
json.dump(E, open(EST, "w", encoding="utf-8"), ensure_ascii=False, indent=0)

# ---------- página ----------
def via(o):
    n = len(o["segs"]) - 1
    return "Directo" if not n else f"{n} escala{'s' if n > 1 else ''} ({', '.join(ciudad(s['a']) for s in o['segs'][:-1])})"
def mas(o):
    # +1 día según duración y horas locales (la diferencia horaria máxima en estas rutas es de 2 h)
    h, m = map(int, o["sale"].split(":")); return " (+1 día)" if tuple(map(int, o["llega"].split(":"))) < (h, m) or o["min"] > 24 * 60 else ""
def horario(o): return f"{h12(o['sale'])} → {h12(o['llega'])}{mas(o)}"
def maleta_txt(o):
    if o["oculto"]: return "Precio sin confirmar: Google lo oculta al reservar porque podría ser incorrecto"
    if o["maleta"] is None: return f"Tarifa {plata(o['tarifa'])} · costo de la maleta sin dato" + (f". {o['nota']}" if o["nota"] else "")
    if o["maleta"] == 0: return f"Maleta de 23 kg {o['nota']}"
    return f"Tarifa {plata(o['tarifa'])} + maleta {plata(o['maleta'])}" + (f" ({o['nota']})" if o["nota"] else "")
def maleta_rep(sec, o):
    if sec.startswith("T2"): return "🧳 maleta de 23 kg ya sumada por Google"
    return f"🧳 tarifa {plata(o['tarifa'])} + maleta {plata(o['maleta'])}" + (" (tarifa Economy, que la incluye)" if (sec, o["al"]) == ("T3", "United") else "")
def clase(t): return "na" if t is None else "meta" if t <= META else "lejos"
def visto(sec):
    v = E["tramos"].get(sec, {}).get("visto")
    if not v: return "—"
    d = datetime.fromisoformat(v); return f"{h12(d.strftime('%H:%M'))} del {d.strftime('%d/%m')}"

def tarjeta(sec, o, abierta):
    f, de, a = BUSQ[sec]
    li = ""
    for k, s in enumerate(o["segs"]):
        li += f'<li><span class="t">{h12(o["sale"]) if k == 0 else ""}</span><span class="a"><b>{e(ciudad(s["de"]))}</b> {s["de"]}</span><span class="n">{s["al"]} {s["num"]}</span></li>'
        if k < len(o["segs"]) - 1:
            m = o["esc"][k] if k < len(o["esc"]) else None
            li += f'<li class="esc"><span class="t"></span><span class="a">Escala en {e(ciudad(s["a"]))}' + (f": {dur(m)}" if m else "") + '</span></li>'
    li += f'<li><span class="t">{h12(o["llega"])}</span><span class="a"><b>{e(ciudad(a))}</b> {a}{mas(o)}</span><span class="n"></span></li>'
    precio = plata(o["total"]) if o["total"] is not None else "Sin confirmar" if o["oculto"] else plata(o["tarifa"]) + " + maleta"
    chips = "".join(f'<span class="{"ojo" if w else ""}">{e(t)}</span>' for w, t in o["alertas"])
    return (f'<details class="op"{" open" if abierta else ""}><summary><span class="sn">{e(o["al"].replace("COPA", "Copa"))}</span><span class="sp"><b>{precio}</b></span>'
            f'<span class="sa">{horario(o)} · {e(via(o))} · {dur(o["min"])}</span></summary><div class="cuerpo"><div class="chips"><span class="{"ojo" if o["total"] is None else ""}">{e(maleta_txt(o))}</span>{chips}</div>'
            f'<div class="tramos"><div class="tramo"><h3>{e(DIA[f])} <span>{dur(o["min"])}</span></h3><ol>{li}</ol></div></div>'
            f'<a class="btn" href="{e(enlace(f, de, a, o["segs"]))}" target="_blank" rel="noopener">Ver y reservar en Google Flights</a></div></details>')

def seccion(n, sec, extra=""):
    ops = T[sec]
    if not ops: return f'<h3 class="leg">Tiquete {n}: {TITULO[sec]} · {DIA[BUSQ[sec][0]]}</h3><p class="nota">Sin precios todavía.</p>'
    c = "".join(tarjeta(sec, o, False) for o in ops[:4])
    r = "".join(tarjeta(sec, o, False) for o in ops[4:])
    return (f'<h3 class="leg" id="{sec}">Tiquete {n}: {TITULO[sec]} · {DIA[BUSQ[sec][0]]}{extra}</h3><p class="nota">Revisado {visto(sec)}.</p><div class="ops">{c}</div>'
            + (f'<details class="mas"><summary>Ver {len(ops) - 4} más</summary><div class="ops">{r}</div></details>' if r else ""))

if M:
    t = M["total"]; lo, hi = 3_000_000, 5_000_000
    pos = lambda x: max(2, min(98, (x - lo) / (hi - lo) * 100))
    frase = (f"Está <b>{plata(META - t)} por debajo</b> del presupuesto de {plata(META)}." if t <= META
             else f"Faltan <b>{plata(t - META)}</b> para llegar al presupuesto de {plata(META)}.")
    suma = "".join(f'<li><span><b>{k}. {TITULO[s]}</b> · {DIA[BUSQ[s][0]]}</span><span class="v">{plata(o["total"])}</span>'
                   f'<small>{e(o["al"].replace("COPA", "Copa"))} · {horario(o)} · {e(via(o))}<br>{e(maleta_txt(o))} · <a href="{e(enlace(*BUSQ[s], o["segs"]))}" target="_blank" rel="noopener">Reservar</a></small></li>'
                   for k, (s, o) in enumerate(M["ops"], 1))
    heroe = f'''<p class="kicker">Los 3 tiquetes, con maleta de 23 kg</p>
  <p class="grande {clase(t)}">{plata(t)} <small>1 persona</small></p>
  <p class="sub">{M["nombre"]} · del 20 de abril al 6 de mayo</p>
  <div class="escala" role="img" aria-label="Total {plata(t)} frente al presupuesto {plata(META)}"><div class="zona z-meta" style="left:0;width:{pos(META):.1f}%;border-radius:99px 0 0 99px"></div><div class="punto {clase(t)}" style="left:{pos(t):.1f}%"><span>Hoy</span></div></div>
  <div class="escala-lbl"><span class="der" style="left:{pos(META):.1f}%">Presupuesto {corto(META)}</span></div>
  <p class="frase">{frase}</p><ol class="suma">{suma}</ol>'''
else:
    heroe = '<p class="kicker">Los 3 tiquetes, con maleta de 23 kg</p><p class="grande na">Buscando…</p>'

vars_h = "".join(f'<div class="var {clase(c["total"])}"><p class="vt">{e(c["nombre"])}</p><p class="vp">{plata(c["total"])}</p>'
                 f'<p class="vd">' + "<br>".join(f'{DIA[BUSQ[s][0]]}: {e(o["al"].replace("COPA", "Copa"))} {plata(o["total"])}' for s, o in c["ops"]) + '</p></div>' for c in variantes)

H = E["historial"]; graf = ""
if len(H) >= 2:
    ys = [h["total"] for h in H]; a, b = min(ys + [META]) - 100_000, max(ys + [META]) + 100_000
    Y = lambda y: 150 - (y - a) / (b - a) * 150
    pts = " ".join(f"{k / (len(H) - 1) * 600:.1f},{Y(y):.1f}" for k, y in enumerate(ys))
    graf = f'''<section class="band"><h2>Cómo se ha movido el total</h2><div class="graf"><svg viewBox="0 0 600 150" preserveAspectRatio="none" aria-hidden="true"><line x1="0" x2="600" y1="{Y(META):.1f}" y2="{Y(META):.1f}" class="lmeta"/><polyline points="{pts}" class="linea"/></svg><span class="gmeta" style="top:{Y(META) / 1.5:.1f}%">Presupuesto {corto(META)}</span></div>
<div class="gpie"><span>{H[0]["t"][8:10]}/{H[0]["t"][5:7]} · {corto(ys[0])}</span><span>Ahora · {corto(ys[-1])}</span></div><p class="nota">Total más bajo visto: {plata(E["minimo"]["total"])}, el {E["minimo"]["t"][8:10]}/{E["minimo"]["t"][5:7]}.</p></section>'''

viejo = [s for s in BUSQ if E["tramos"].get(s, {}).get("visto") != ISO]
ok = E.get("ultima_ok", ISO); okd = datetime.fromisoformat(ok)
page = f'''<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Orlando y Bozeman · 3 tiquetes</title><meta http-equiv="refresh" content="900"><meta name="robots" content="noindex">
<meta name="description" content="Medellín, Orlando, Bozeman y regreso en 3 tiquetes separados, abril y mayo de 2027, con maleta de 23 kg.">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Manrope:wght@400;600;800&display=swap" rel="stylesheet">
<style>{open(os.path.join(AQUI, "estilo.css"), encoding="utf-8").read()}</style></head><body><div class="wrap">
<header class="band"><div class="ruta"><h1>Medellín → Orlando → Bozeman</h1><span>3 tiquetes separados · 1 persona · equipaje de mano + maleta de 23 kg · 20 de abril al 6 de mayo de 2027</span></div>
<p class="act">Precios del {okd.strftime("%d/%m")}, {h12(okd.strftime("%H:%M"))}<span id="edad"></span>{' · <span class="ojo">Algún tramo no se pudo revisar en la última vuelta</span>' if viejo else ""}</p>
<div class="heroe">{heroe}</div></header>
<section class="band"><h2>Compara combinaciones</h2><div class="vars">{vars_h}</div></section>
<section class="band" id="tramos"><h2>Opciones de cada tiquete</h2>
{seccion(1, "T1")}{seccion(2, "T2-22", " (2 noches)")}{seccion(2, "T2-23", " (3 noches)")}{seccion(3, "T3")}</section>
{graf}
<section class="band suave"><details class="info"><summary>¿Cómo leer esta página?</summary><div class="cuerpo">
<p><b>Qué incluye el precio.</b> Cada tiquete es solo ida para 1 persona, en pesos con impuestos, con bolso personal, equipaje de mano y 1 maleta de bodega de 23 kg. El total suma los tres.</p>
<p><b>Costo de la maleta.</b> De Orlando a Bozeman, Google ya la suma al precio. En los otros dos tiquetes se agrega lo que mostraba la página de reserva el 15 de diciembre de 2026: JetBlue {plata(192520)}, Avianca {plata(332800)}, American {plata(245025)} y United {plata(280200)}, que es lo que cuesta pasar a la tarifa Economy con maleta. Puede cambiar: confírmalo antes de pagar.</p>
<p><b>Opciones "+ maleta".</b> Frontier, Copa y otras no muestran el valor de la maleta. No entran en el total.</p>
<p><b>Opciones "Sin confirmar".</b> En los vuelos de United con Copa, Google oculta el precio al reservar porque podría ser incorrecto. Se muestran, pero no entran en el total.</p>
<p><b>Equipaje de mano.</b> Las tarifas consultadas incluyen una maleta de cabina. Revisa el límite de peso de cada aerolínea si llevas 10 kg.</p>
<p><b>Compra por separado.</b> Son tres reservas independientes. Si cambia un vuelo, las otras dos no se ajustan solas.</p></div></details></section>
<footer class="band"><p>Precios de Google Flights. Cambian a toda hora: confirma antes de pagar. Se revisa cada 2 horas hasta el 19 de abril de 2027.</p></footer>
</div><script>{{const m=Math.round((Date.now()-new Date("{ok}"))/6e4);document.getElementById("edad").textContent=m<2?" · hace un momento":m<90?` · hace ${{m}} min`:` · hace ${{Math.round(m/60)}} horas`}}</script></body></html>'''
open(os.path.join(os.path.dirname(AQUI), "index.html"), "w", encoding="utf-8").write(page)

# ---------- reporte ----------
L = []
if M:
    t = M["total"]
    cam = "" if prev is None else " · igual que antes" if t == prev else f" · 🔻 bajó {plata(prev - t)}" if t < prev else f" · 🔺 subió {plata(t - prev)}"
    L.append(f"✈️ 3 tiquetes con maleta de 23 kg: {plata(t)}{cam}")
    L.append(f"✅ {plata(META - t)} por debajo de tus {plata(META)}." if t <= META else f"Faltan {plata(t - META)} para llegar a {plata(META)}.")
    for k, (s, o) in enumerate(M["ops"], 1):
        L.append(f"{k}. {TITULO[s]}, {DIA[BUSQ[s][0]]}: {plata(o['total'])} · {o['al'].replace('COPA', 'Copa')} · {horario(o)} · {via(o)}")
        L.append(f"   {maleta_rep(s, o)}")
    otras = [c for c in variantes if c is not M]
    if otras: L.append("Otras: " + " · ".join(f"{c['nombre']} {plata(c['total'])}" for c in otras))
else: L.append("✈️ Todavía no hay precios para los 3 tiquetes.")
L += ["⚠️ " + a for a in avisos]
print("\n".join(L))
