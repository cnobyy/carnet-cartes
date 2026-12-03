#!/usr/bin/env python3
# Rassemble les meta-*.json d'une fabrication dans index.json (garde les pays déjà fabriqués), lu par le carnet.
# Usage : python3 index.py <dossier des meta> <index.json> <catalogue.json>
import sys, json, glob, os, time
d, sortie, catf = sys.argv[1], sys.argv[2], sys.argv[3]
try: idx = json.load(open(sortie))
except Exception: idx = {'pays': {}}
cat = {c['id']: c for c in json.load(open(catf))} if os.path.exists(catf) else {}
for f in glob.glob(os.path.join(d, '**', 'meta-*.json'), recursive=True):
    m = json.load(open(f)); p = idx['pays'].setdefault(m['id'], {'id': m['id'], 'iso': m['iso'], 'nom': cat.get(m['id'], {}).get('nom', m['id']), 'versions': {}})
    p['bbox'] = m['bbox'] or p.get('bbox')
    p['versions'][m['version']] = {'fichier': m['id'].replace('/', '_') + '-' + m['version'] + '.bin', 'taille': m['taille'], 'morceaux': m['morceaux'], 'date': m['date']}
idx['maj'] = time.strftime('%Y-%m-%d %H:%M')
idx['url'] = 'https://github.com/cnobyy/carnet-cartes/releases/download/cartes/'
json.dump(idx, open(sortie, 'w'), ensure_ascii=False, indent=1)
print(len(idx['pays']), 'pays dans index.json')
