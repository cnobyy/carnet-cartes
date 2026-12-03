#!/usr/bin/env python3
# Carnet de route — découpe un pays OpenStreetMap (sortie « osmium export -f geojsonseq » sur l'entrée standard) en
# morceaux de 0,25° au format du carnet (🌊 Itinéraires), puis les range dans un seul fichier .bin :
#   b"CARTES1\n" + {"morceaux": [[s, w, n, e], …], …}\n + pour chaque morceau : "<i> <octets>\n" + JSON compressé (gzip)
# Chaque morceau : { w: routes, e: cours d'eau, p: points, a: surfaces (complète), v: villes et villages (complète) }
#   w = { id, h: highway, s: surface, n: nom, r: numéro, v: 1 si vélo, g: [[lat, lon], …] }
#   e = { id, n, g } · p = { k: eau|abri|magasin|gare|wc|pharmacie|carburant, n, g: [lat, lon] }
#   a = { id, k: eau|foret, g: [[lat, lon], …] (contour) } · v = { k: city|town|village|hamlet, n, g: [lat, lon] }
# Usage : osmium export … -o - | python3 decouper.py <allegee|complete> <sortie.bin> <meta.json> <id geofabrik> <iso>
import sys, json, gzip, os, math, time, tempfile

M = 0.25
VERSION, SORTIE, META, ID, ISO = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5]
COMPLETE = VERSION == 'complete'
rd = lambda v, n=5: round(v, n)
tmp = tempfile.mkdtemp(prefix='morceaux-')
tampons, nb_tampon = {}, 0

def case(lat, lon): return (math.floor(lat / M), math.floor(lon / M))

def vider():
    global tampons, nb_tampon
    for k, l in tampons.items():
        with open(os.path.join(tmp, '%d_%d' % k), 'a', encoding='utf-8') as f: f.write(''.join(l))
    tampons, nb_tampon = {}, 0

def ranger(cases, cle, o):
    global nb_tampon
    t = cle + '\t' + json.dumps(o, ensure_ascii=False, separators=(',', ':')) + '\n'
    for k in cases:
        tampons.setdefault(k, []).append(t); nb_tampon += 1
    if nb_tampon > 300000: vider()

def velo(t): return t.get('highway') == 'cycleway' or (t.get('bicycle') in ('designated', 'yes') and t.get('highway') != 'path') or bool(t.get('cycleway')) or bool(t.get('cycleway:both'))

def point_kind(t):
    if t.get('amenity') == 'drinking_water': return 'eau'
    if t.get('amenity') == 'shelter' or t.get('tourism') in ('camp_site', 'alpine_hut', 'wilderness_hut'): return 'abri'
    if not COMPLETE: return None
    if t.get('shop'): return 'magasin'
    if t.get('railway') in ('station', 'halt'): return 'gare'
    if t.get('amenity') == 'toilets': return 'wc'
    if t.get('amenity') == 'pharmacy': return 'pharmacie'
    if t.get('amenity') == 'fuel': return 'carburant'
    return None

def simplifier(g, n=4):
    o = []
    for p in g:
        q = [round(p[0], n), round(p[1], n)]
        if not o or o[-1] != q: o.append(q)
    return o

nb = 0
for ligne in sys.stdin:
    ligne = ligne.strip().lstrip('\x1e')
    if not ligne: continue
    try: f = json.loads(ligne)
    except Exception: continue
    nb += 1
    t = f.get('properties') or {}; g = f.get('geometry') or {}; typ = g.get('type'); co = g.get('coordinates')
    oid = str(t.get('@type', 'x'))[:1] + str(t.get('@id', nb))
    if not co: continue
    if typ == 'Point':
        lon, lat = co
        if COMPLETE and t.get('place') in ('city', 'town', 'village', 'hamlet') and t.get('name'):
            ranger([case(lat, lon)], 'v', {'k': t['place'], 'n': t['name'], 'g': [rd(lat), rd(lon)]})
            continue
        k = point_kind(t)
        if k: ranger([case(lat, lon)], 'p', {'k': k, 'n': t.get('name', ''), 'g': [rd(lat), rd(lon)]})
        continue
    if typ in ('LineString', 'MultiLineString'):
        lignes = [co] if typ == 'LineString' else co
        for li in lignes:
            if len(li) < 2: continue
            pts = [[rd(p[1]), rd(p[0])] for p in li]
            cases = {case(p[0], p[1]) for p in pts}
            h = t.get('highway')
            if t.get('waterway') in ('river', 'stream', 'canal'):
                ranger(cases, 'e', {'id': oid, 'n': t.get('name', ''), 'g': pts})
            elif h:
                if not COMPLETE and h == 'path' and t.get('bicycle') not in ('yes', 'designated', 'permissive'): continue
                ranger(cases, 'w', {'id': oid, 'h': h, 's': t.get('surface', ''), 'n': t.get('name', ''), 'r': t.get('ref', ''), 'v': 1 if velo(t) else 0, 'g': pts})
        continue
    if COMPLETE and typ in ('Polygon', 'MultiPolygon'):
        k = 'eau' if t.get('natural') == 'water' else 'foret' if (t.get('natural') == 'wood' or t.get('landuse') == 'forest') else None
        if not k: continue
        polys = [co] if typ == 'Polygon' else co
        for poly in polys:
            r = simplifier([[p[1], p[0]] for p in poly[0]])
            if len(r) < 4: continue
            la = [p[0] for p in r]; lo = [p[1] for p in r]
            if (max(la) - min(la)) * (max(lo) - min(lo)) < 4e-6: continue  # trop petit pour la carte (< ~3 ha)
            ranger({case(p[0], p[1]) for p in r}, 'a', {'id': oid, 'k': k, 'g': r})
vider()

# rangement : un morceau = un JSON compressé, dans l'ordre (sud → nord, ouest → est)
cles = sorted((tuple(map(int, n.split('_'))) for n in os.listdir(tmp)))
morceaux = [[rd(a * M, 4), rd(b * M, 4), rd((a + 1) * M, 4), rd((b + 1) * M, 4)] for a, b in cles]
with open(SORTIE, 'wb') as s:
    s.write(b'CARTES1\n'); s.write((json.dumps({'id': ID, 'iso': ISO, 'version': VERSION, 'date': time.strftime('%Y-%m-%d'), 'morceaux': morceaux}, separators=(',', ':')) + '\n').encode())
    for i, (a, b) in enumerate(cles):
        o = {'w': [], 'e': [], 'p': [], 'a': [], 'v': []}
        with open(os.path.join(tmp, '%d_%d' % (a, b)), encoding='utf-8') as f:
            for l in f:
                c, j = l.rstrip('\n').split('\t', 1); o[c].append(json.loads(j))
        if not COMPLETE: del o['a'], o['v']
        z = gzip.compress(json.dumps(o, ensure_ascii=False, separators=(',', ':')).encode(), 6)
        s.write(('%d %d\n' % (i, len(z))).encode()); s.write(z)
        os.remove(os.path.join(tmp, '%d_%d' % (a, b)))
la = [m[0] for m in morceaux] + [m[2] for m in morceaux]; lo = [m[1] for m in morceaux] + [m[3] for m in morceaux]
meta = {'id': ID, 'iso': ISO, 'version': VERSION, 'date': time.strftime('%Y-%m-%d'), 'taille': os.path.getsize(SORTIE), 'morceaux': len(morceaux),
        'bbox': [min(la), min(lo), max(la), max(lo)] if morceaux else None, 'objets': nb}
json.dump(meta, open(META, 'w'), separators=(',', ':'))
print(json.dumps(meta))
