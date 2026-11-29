"""Décisions conservatrices d'éclatement : aucun code utilisateur exécuté."""

import ast
from collections import deque
import fnmatch
from pathlib import Path
import sys
import tokenize

from .dependances import creer_description
from .extraction import composantes

CONCURRENCE = {'asyncio','threading','_thread','concurrent','multiprocessing',
               'gevent','greenlet','eventlet','flask','django','fastapi','starlette',
               'uvicorn','tornado','twisted','aiohttp','tkinter','PyQt5','PyQt6','PySide6'}
DYNAMIQUES = {'importlib','inspect','runpy','ctypes'}


def analyser(fichiers, motifs=()):
    sources = {}
    codes = {}
    decisions = {}
    propager = set()
    globales = []
    for relatif,fichier in sorted(fichiers.items()):
        raisons = []
        if any(fnmatch.fnmatchcase(relatif,motif) for motif in motifs):
            raisons.append('Conservation demandée explicitement.')
            propager.add(relatif)
        try:
            with tokenize.open(fichier) as f:
                texte = f.read()
            code = compile(texte,relatif,'exec',dont_inherit=True)
            arbre = ast.parse(texte,filename=relatif)
            codes[relatif] = code
        except (SyntaxError,UnicodeError,LookupError) as erreur:
            arbre = ast.Module(body=[],type_ignores=[])
            code = compile('',relatif,'exec')
            raisons.append('Fichier non analysable avec cette version de Python : '+type(erreur).__name__)
        sources[relatif] = (arbre,code.co_flags)
        for node in ast.walk(arbre):
            if isinstance(node,(ast.AsyncFunctionDef,ast.AsyncFor,ast.AsyncWith,ast.Await)):
                raisons.append('Exécution asynchrone conservée entière.')
                propager.add(relatif)
            if isinstance(node,(ast.Yield,ast.YieldFrom,ast.GeneratorExp)):
                raisons.append('Générateur conservé entier.')
            imports = []
            if isinstance(node,ast.Import):
                imports = [a.name.split('.')[0] for a in node.names]
            elif isinstance(node,ast.ImportFrom) and not node.level and node.module:
                imports = [node.module.split('.')[0]]
            if set(imports) & CONCURRENCE:
                raisons.append('Concurrence, boucle événementielle ou callbacks de framework.')
                propager.add(relatif)
            if set(imports) & DYNAMIQUES:
                globales.append('Code dynamique ou introspection dans '+relatif)
            if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id in {'exec','eval','compile','__import__','globals','locals'}:
                globales.append('Contexte dynamique dans '+relatif)
            if isinstance(node,ast.Attribute) and node.attr in {'__code__','__globals__','__closure__','_getframe','currentframe','getsource'}:
                globales.append('Introspection dans '+relatif)
        decisions[relatif] = {'mode':'eclate','raisons':raisons}

    try:
        complet = creer_description(sources,[])
    except ValueError as erreur:
        # Les imports Python normaux restent responsables d'une arborescence ambiguë.
        globales.append('Arborescence non représentable sans ambiguïté : '+str(erreur))
        complet = {'modules':{},'imports':[]}
    par_module = {nom:m['source'] for nom,m in complet['modules'].items() if m['source'] is not None}
    for nom,info in complet['modules'].items():
        relatif = info['source']
        if relatif is None:
            continue
        decisions[relatif]['raisons'].extend(info['limites_execution'])
        if nom.split('.')[0] in set(sys.builtin_module_names)|{'eclatement'}:
            decisions[relatif]['raisons'].append('Nom réservé par le moteur : conservation du module.')
            propager.add(relatif)

    graphe = {r:set() for r in fichiers}
    def relier(a,b):
        if a in graphe and b in graphe and a!=b:
            graphe[a].add(b)
            graphe[b].add(a)
    for liaison in complet['imports']:
        relier(liaison['source'],par_module.get(liaison['module_local']))
    for nom,relatif in par_module.items():
        morceaux = nom.split('.')
        for i in range(1,len(morceaux)):
            relier(relatif,par_module.get('.'.join(morceaux[:i])))
        if '' in par_module and nom:
            relier(relatif,par_module[''])

    if globales:
        for decision in decisions.values():
            decision['raisons'].extend(sorted(set(globales)))
    else:
        attente = deque(sorted(propager))
        visites = set(propager)
        while attente:
            courant = attente.popleft()
            for voisin in sorted(graphe[courant]):
                if voisin not in visites:
                    visites.add(voisin)
                    decisions[voisin]['raisons'].append('Conservé avec un groupe de modules lié à '+courant)
                    attente.append(voisin)

    rapport = []
    retenues = {}
    for relatif,decision in decisions.items():
        decision['raisons'] = sorted(set(decision['raisons']))
        if decision['raisons']:
            decision['mode'] = 'conserve'
            continue
        arbre,flags = sources[relatif]
        try:
            extraits = composantes(arbre,codes[relatif])
        except ValueError as erreur:
            decision['mode'] = 'conserve'
            decision['raisons'] = ['Isolation impossible : '+str(erreur)]
            continue
        for i,extrait in enumerate(extraits,1):
            prefixe = relatif+':'
            extrait['id'] = prefixe+extrait['id']
            if extrait['parent_id'] is not None:
                extrait['parent_id'] = prefixe+extrait['parent_id']
            extrait['enfants'] = [prefixe+e for e in extrait['enfants']]
            extrait['source'] = relatif
            extrait['fichier'] = f'composantes/{relatif}/{i:04d}_{extrait["type"]}.py'
            rapport.append(extrait)
        retenues[relatif] = (arbre,flags)
    description = creer_description(retenues,rapport)
    fragments = {r['fichier']:r['code'].encode('utf-8') for r in rapport}
    return decisions,description,fragments
