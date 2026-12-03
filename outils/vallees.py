#!/usr/bin/env python3
# (03/12 13:2x : relance après correction du contrôle « déjà fabriqué »)
# 🌊 Carnet de route — couche « Vallées » d'un pays : les routes qui LONGENT une rivière (à côté ET dans la même
# direction), en tracés continus, avec l'altitude (relief Copernicus GLO-90, 90 m) pour la pente.
# Entrée : osmium export geojsonseq (routes + cours d'eau, propriétés @id + étiquettes) sur stdin.
# Sortie : <sortie>.json.gz = {"v":1, "date":…, "t":[{n, nm, l, g:[[lat,lon]…], z:[m…], r:[routes]}…]}
# Méthode : chaque rivière (bouts de même nom recousus) est parcourue tous les 100 m ; à chaque pas on cherche la route
# la plus proche (≤ 250 m) dont la direction suit celle de la rivière (écart ≤ 35°), en gardant de préférence la même
# route qu'au pas précédent (pas de zigzag d'une rive à l'autre). Les pas trouvés à la suite forment un tracé (trous de
# 300 m au plus recousus) ; un tracé de moins de 3 km est jeté (le carnet filtre ensuite : 10 km par défaut).
# Usage : python3 vallees.py <sortie.json.gz> < export.geojsonseq
import sys, json, math, gzip, time, os, urllib.request
from collections import defaultdict

D_MAX, ANGLE, PAS, TROU, MIN_L = 250.0, 35.0, 100.0, 300.0, 3000.0
ROUTES = {'primary', 'secondary', 'tertiary', 'unclassified', 'residential', 'living_street', 'track', 'cycleway', 'path', 'road'}
C = 0.004  # cellule de la grille (~400 m)

def m_par_deg(lat): return 111320.0 * math.cos(math.radians(lat)), 110540.0
def dist(a, b):
    kx, ky = m_par_deg((a[0] + b[0]) / 2); return math.hypot((a[1] - b[1]) * kx, (a[0] - b[0]) * ky)
def cap(a, b):
    kx, ky = m_par_deg((a[0] + b[0]) / 2); return math.degrees(math.atan2((b[0] - a[0]) * ky, (b[1] - a[1]) * kx)) % 180.0
def ecart(x, y): d = abs(x - y) % 180.0; return min(d, 180.0 - d)

routes, rivieres = [], []
def lire(flux, garder):
    for ligne in flux:
        ligne = ligne.strip()
        if not ligne: continue
        try: f = json.loads(ligne)
        except Exception: continue
        g, p = f.get('geometry') or {}, f.get('properties') or {}
        if g.get('type') != 'LineString': continue
        pts = [(round(c[1], 5), round(c[0], 5)) for c in g['coordinates']]
        if len(pts) >= 2: garder(pts, p)
def riviere(pts, p):
    if p.get('waterway') in ('river', 'canal'): rivieres.append((pts, p.get('name') or ''))
# 03/12 : grands pays (France, Allemagne) = trop de routes en mémoire → d'abord les rivières (2e argument : fichier à part),
# puis seulement les routes qui passent à moins de ~800 m d'une rivière
pres = None
if len(sys.argv) > 2:
    with open(sys.argv[2], encoding='utf-8') as fe: lire(fe, riviere)
    pres = set()
    for pts, _ in rivieres:
        for la, lo in pts:
            ci, cj = int(math.floor(la / C)), int(math.floor(lo / C))
            for u in (-2, -1, 0, 1, 2):
                for v in (-2, -1, 0, 1, 2): pres.add((ci + u, cj + v))
def route(pts, p):
    if p.get('highway') in ROUTES:
        if p.get('highway') == 'path' and p.get('bicycle') not in ('yes', 'designated', 'permissive'): return
        if pres is not None and not any((int(math.floor(la / C)), int(math.floor(lo / C))) in pres for la, lo in pts): return
        ref, nm = p.get('ref') or '', p.get('name') or ''
        routes.append((pts, ref if ref == nm else ref + (' · ' if ref and nm else '') + nm))
    elif pres is None: riviere(pts, p)
lire(sys.stdin, route)
print(len(routes), 'routes ·', len(rivieres), 'bouts de rivière', file=sys.stderr)

# --- grille des segments de route
grille = defaultdict(list)
for ri, (pts, _) in enumerate(routes):
    for i in range(1, len(pts)):
        a, b = pts[i - 1], pts[i]
        for ci in range(int(math.floor(min(a[0], b[0]) / C)), int(math.floor(max(a[0], b[0]) / C)) + 1):
            for cj in range(int(math.floor(min(a[1], b[1]) / C)), int(math.floor(max(a[1], b[1]) / C)) + 1):
                grille[(ci, cj)].append((ri, a, b))

def projete(p, a, b):
    kx, ky = m_par_deg(p[0])
    ax, ay, bx, by = (a[1] - p[1]) * kx, (a[0] - p[0]) * ky, (b[1] - p[1]) * kx, (b[0] - p[0]) * ky
    dx, dy = bx - ax, by - ay; L2 = dx * dx + dy * dy
    t = max(0.0, min(1.0, -(ax * dx + ay * dy) / L2)) if L2 else 0.0
    qx, qy = ax + t * dx, ay + t * dy
    return math.hypot(qx, qy), (p[0] + qy / ky, p[1] + qx / kx)

def chercher(p, c, pref):
    ci, cj = int(math.floor(p[0] / C)), int(math.floor(p[1] / C)); best = None; bestp = None
    for i in (-1, 0, 1):
        for j in (-1, 0, 1):
            for ri, a, b in grille.get((ci + i, cj + j), ()):
                if ecart(cap(a, b), c) > ANGLE: continue
                d, q = projete(p, a, b)
                if d > D_MAX: continue
                if best is None or d < best[0]: best = (d, q, ri)
                if ri == pref and d <= D_MAX * 1.5 and (bestp is None or d < bestp[0]): bestp = (d, q, ri)
    return bestp or best

# --- rivières : bouts de même nom recousus par leurs extrémités
def recoudre(l):
    par = defaultdict(list)
    for k, (pts, n) in enumerate(l): par[n].append(pts)
    sortie = []
    for n, bouts in par.items():
        if not n: sortie += [(b, '') for b in bouts]; continue
        bouts = [list(b) for b in bouts]; fini = False
        while not fini:
            fini = True; fins = {}
            for k, b in enumerate(bouts):
                if b is None: continue
                fins.setdefault(b[0], []).append((k, 0)); fins.setdefault(b[-1], []).append((k, 1))
            for k, b in enumerate(bouts):
                if b is None: continue
                for (k2, cote) in fins.get(b[-1], []):
                    if k2 == k or bouts[k2] is None: continue
                    b2 = bouts[k2] if cote == 0 else bouts[k2][::-1]
                    bouts[k] = b + b2[1:]; bouts[k2] = None; fini = False; break
                if not fini: break
        sortie += [(b, n) for b in bouts if b]
    return sortie

def echantillons(pts):
    out = [pts[0]]; reste = 0.0
    for i in range(1, len(pts)):
        a, b = pts[i - 1], pts[i]; L = dist(a, b); s = PAS - reste
        while s <= L:
            t = s / L; out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)); s += PAS
        reste = (reste + L) % PAS
    return out

traces = []
for pts, nom in recoudre(rivieres):
    e = echantillons(pts)
    if len(e) < 3: continue
    run, trou, pref = [], 0, None
    def clore():
        if len(run) < 2: return
        L = sum(dist(run[k - 1][0], run[k][0]) for k in range(1, len(run)))
        if L >= MIN_L: traces.append((nom, L, run[:]))
    for k in range(len(e)):
        c = cap(e[max(0, k - 2)], e[min(len(e) - 1, k + 2)])
        r = chercher(e[k], c, pref)
        if r and run and dist(run[-1][0], r[1]) > 2.5 * PAS + TROU: r = None  # saut d'une rive à l'autre : on coupe
        if r:
            run.append((r[1], r[2])); pref = r[2]; trou = 0
        else:
            trou += 1
            if trou * PAS > TROU: clore(); run = []; pref = None
    clore()
print(len(traces), 'tracés', file=sys.stderr)

# --- altitude : Copernicus GLO-90 (dalles de 1°, AWS open data)
dalles = {}
def dalle(la, lo):
    k = (la, lo)
    if k in dalles: return dalles[k]
    nom = 'Copernicus_DSM_COG_30_%s%02d_00_%s%03d_00_DEM' % ('N' if la >= 0 else 'S', abs(la), 'E' if lo >= 0 else 'W', abs(lo))
    url = 'https://copernicus-dem-90m.s3.amazonaws.com/%s/%s.tif' % (nom, nom)
    try:
        import rasterio
        f = '/tmp/' + nom + '.tif'
        if not os.path.exists(f): urllib.request.urlretrieve(url, f)
        ds = rasterio.open(f); dalles[k] = (ds, ds.read(1))
    except Exception: dalles[k] = None
    return dalles[k]
def alti(p):
    d = dalle(int(math.floor(p[0])), int(math.floor(p[1])))
    if not d: return None
    ds, a = d
    try: r, c = ds.index(p[1], p[0]); return float(a[min(max(r, 0), a.shape[0] - 1), min(max(c, 0), a.shape[1] - 1)])
    except Exception: return None

sortie = []
for nom, L, run in traces:
    g, rs = [], defaultdict(int)
    for q, ri in run:
        rs[ri] += 1
        if not g or dist(g[-1], q) >= 80 or (q, ri) == run[-1]: g.append(q)
    z = [alti(p) for p in g]
    if all(v is None for v in z): z = []
    else:
        z = [v if v is not None else 0 for v in z]
        z = [sorted(z[max(0, i - 2):i + 3])[len(z[max(0, i - 2):i + 3]) // 2] for i in range(len(z))]  # médiane glissante (ponts, bruit du relief)
    noms = [routes[ri][1] for ri, _ in sorted(rs.items(), key=lambda x: -x[1]) if routes[ri][1]]
    vus = []; [vus.append(x) for x in noms if x not in vus]
    sortie.append({'n': nom, 'nm': 1 if nom else 0, 'l': round(L), 'g': [[round(a, 5), round(b, 5)] for a, b in g], 'z': [round(v) for v in z], 'r': vus[:3]})
with gzip.open(sys.argv[1], 'wt', encoding='utf-8') as f:
    json.dump({'v': 1, 'date': time.strftime('%Y-%m-%d'), 't': sortie}, f, ensure_ascii=False, separators=(',', ':'))
print('vallées :', len(sortie), 'tracés ·', round(sum(x['l'] for x in sortie) / 1000), 'km ·', os.path.getsize(sys.argv[1]) // 1024, 'Ko', file=sys.stderr)
