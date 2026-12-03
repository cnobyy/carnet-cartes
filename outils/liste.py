#!/usr/bin/env python3
# Liste des pays à fabriquer (sortie : JSON pour la matrice GitHub Actions) + catalogue.json (tout Geofabrik, pour le carnet).
# Usage : python3 liste.py <index-v1-nogeom.json> <pays demandé ou « europe »>
import sys, json
idx = json.load(open(sys.argv[1])); demande = (sys.argv[2] or 'europe').strip()
f = [x['properties'] for x in idx['features']]
cat = [{'id': p['id'], 'nom': p.get('name', p['id']), 'parent': p.get('parent', ''), 'iso': (p.get('iso3166-1:alpha2') or [''])[0],
        'pbf': p.get('urls', {}).get('pbf', '')} for p in f if p.get('urls', {}).get('pbf')]
json.dump(cat, open('catalogue.json', 'w'), ensure_ascii=False, separators=(',', ':'))
if demande == 'europe': l = [c for c in cat if c['parent'] == 'europe' and c['iso']]
else: l = [c for c in cat if c['id'] == demande.split('/')[-1]]  # « europe/spain » ou « spain »
print(json.dumps([{'id': c['id'], 'iso': c['iso'] or c['id'].split('/')[-1], 'pbf': c['pbf'], 'slug': c['id'].replace('/', '_')} for c in l]))
