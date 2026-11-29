"""Exécuter des tests gardés par l'éditeur contre le code métier chiffré.

Les tests ne sont jamais ajoutés au paquet distribué. Ils sont eux-mêmes extraits
et chargés depuis un répertoire temporaire séparé. Ce programme exécute de vrais
tests Python : ils doivent être de confiance et utiliser des données temporaires.
"""
import argparse
from contextlib import contextmanager
import copy
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from eclatement.execution import Moteur
from eclatement.execution_chainee import MoteurChaine
from eclatement.extraction import extraire_projet
from eclatement.runtime_securise import index_authentifie, configuration
from eclatement.programme_protege import ProgrammeProtege
from eclatement.protection import lire_limite, chemin_interne
from eclatement.trousseau import TrousseauMacOS


class StockageTestsEditeur:
    """Les fragments métier restent ceux du paquet authentifié, sans remplacement."""
    def __init__(self, paquet, archive):
        self.paquet, self.archive = paquet, archive
        tests = json.loads((archive/'dependances.json').read_text())
        self.description = copy.deepcopy(paquet.lire_description())
        if set(self.description['composantes']) & set(tests['composantes']) or set(self.description['modules']) & set(tests['modules']):
            raise ValueError('Les tests et le programme utilisent des modules communs.')
        self.description['modules'].update(tests['modules'])
        self.description['composantes'].update(tests['composantes'])
        self.tests = set(tests['composantes'])

    def lire_description(self):
        return self.description

    def preparer_information(self, info):
        if info['id'] in self.tests:
            return info
        return self.paquet.preparer_information(info)

    def lire_fragment(self, info):
        if info['id'] in self.tests:
            return chemin_interne(self.archive, info['fichier']).read_text(encoding='utf-8')
        return self.paquet.lire_fragment(info)


def tester(dossier, verification, tests, trousseau=None):
    dossier, verification, tests = Path(dossier).resolve(), Path(verification).resolve(), Path(tests).resolve()
    if verification.is_relative_to(dossier) or not tests.is_dir():
        raise ValueError('Clé publique externe et dossier de tests existant requis.')
    publique = lire_limite(verification, 32)
    index = index_authentifie(dossier, publique)
    coffre = trousseau if trousseau is not None else TrousseauMacOS()
    cle = coffre.lire(index['paquet_id'])
    paquet = ProgrammeProtege(dossier, cle, publique, fournisseur_groupes=coffre.lire)
    moteur = None
    try:
        config = configuration(paquet.lire_description())
        with tempfile.TemporaryDirectory(prefix='tests-editeur-') as temporaire:
            base = Path(temporaire).resolve()
            source = base/'source'
            source.mkdir()
            shutil.copytree(tests, source/'tests', ignore=shutil.ignore_patterns('__pycache__', '.venv', '.git'))
            archive = base/'archive'
            extraire_projet(source, archive)
            stockage = StockageTestsEditeur(paquet, archive)
            classe = MoteurChaine if config.get('orchestration') == 1 else Moteur
            moteur = classe(dossier, stockage=stockage)
            modules = sorted(n for n in moteur.modules if n.startswith('tests.test_'))
            if not modules:
                raise ValueError('Aucun module tests.test_ trouvé.')
            with moteur.activer():
                suite = unittest.defaultTestLoader.loadTestsFromNames(modules)
                resultat = unittest.TextTestRunner(verbosity=1).run(suite)
                metier = [n for n in moteur.trace['modules_initialises'] if not n.startswith('tests')]
                for nom in metier:
                    if sys.modules[nom].__dict__.get('_eclatement_runtime') is not moteur:
                        raise RuntimeError('Un module métier ne provient pas des fragments.')
            bilan = moteur.chaines.bilan() if isinstance(moteur, MoteurChaine) else {'actif': False}
            if isinstance(moteur, MoteurChaine):
                moteur.chaines.verifier_fin()
                moteur.fermer()
            return {'orchestration': bilan, 'tests': resultat.testsRun, 'reussis': resultat.testsRun-len(resultat.failures)-len(resultat.errors)-len(resultat.skipped),
                    'echecs': len(resultat.failures), 'erreurs': len(resultat.errors), 'ignores': len(resultat.skipped),
                    'succes': resultat.wasSuccessful(), 'modules_metier_chiffres_charges': len(metier),
                    'tests_distribues': False, 'serveur_demarre': False}
    finally:
        if isinstance(moteur, MoteurChaine):
            moteur.fermer()
        paquet.fermer()
        cle = None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dossier')
    parser.add_argument('--verification', required=True)
    parser.add_argument('--tests', required=True)
    parser.add_argument('--rapport', help='Nouveau fichier de bilan, hors du paquet')
    args = parser.parse_args()
    rapport = Path(args.rapport).resolve() if args.rapport else None
    if rapport and (rapport.exists() or rapport.is_relative_to(Path(args.dossier).resolve()) or not rapport.parent.is_dir()):
        parser.error('Le rapport doit être nouveau, hors du paquet, avec un parent existant.')
    bilan = tester(args.dossier, args.verification, args.tests)
    if rapport:
        with rapport.open('x', encoding='utf-8') as f:
            json.dump(bilan, f, ensure_ascii=False, indent=2)
            f.write('\n')
    print(json.dumps(bilan, ensure_ascii=False))
    return 0 if bilan['succes'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
