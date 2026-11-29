"""Équiper une extraction en clair avec un moteur et des lanceurs Flask autonomes.

Ce script ne démarre rien, n'installe rien et ne modifie aucun fragment métier.
Les ressources HTML/CSS/SQL doivent déjà être présentes à leur emplacement relatif.
"""
import argparse
import json
from pathlib import Path
import shutil
import tempfile

LANCEUR = '''"""Lancer Flask en gardant le moteur des fragments actif jusqu'à l'arrêt."""
from pathlib import Path
import sys
from _moteur_eclate import Moteur


def main():
    try:
        from flask.cli import cli as flask_cli
    except ModuleNotFoundError as erreur:
        if erreur.name == 'flask':
            raise SystemExit('Flask manque dans ce Python. Utiliser .venv/bin/python ou installer requirements.txt.') from None
        raise
    racine = Path(__file__).resolve().parent
    moteur = Moteur(racine)
    with moteur.activer():
        flask_cli.main(args=['--app', MODULE_APPLICATION, *sys.argv[1:]], prog_name='lancer_application.py')


if __name__ == '__main__':
    main()
'''

TESTEUR = '''"""Exécuter les tests du JSON depuis leurs fragments, sans ouvrir de serveur."""
import argparse
import importlib
import json
from pathlib import Path
import sys
import unittest
from _moteur_eclate import Moteur


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rapport', help='Nouveau fichier JSON de bilan, sans données métier')
    args = parser.parse_args()
    rapport = Path(args.rapport).resolve() if args.rapport else None
    if rapport and (rapport.exists() or not rapport.parent.is_dir()):
        parser.error('Choisir un nouveau fichier de rapport avec un parent existant.')
    racine = Path(__file__).resolve().parent
    moteur = Moteur(racine)
    modules = sorted(n for n in moteur.modules if n.startswith('tests.test_'))
    if not modules:
        parser.error('Aucun module tests.test_ dans les dépendances.')
    with moteur.activer():
        suite = unittest.defaultTestLoader.loadTestsFromNames(modules)
        resultat = unittest.TextTestRunner(verbosity=2).run(suite)
        # Confirmer l'origine des imports, y compris quand un projet source est voisin.
        origines = {}
        for nom in moteur.trace['modules_initialises']:
            module = sys.modules[nom]
            if module.__dict__.get('_eclatement_runtime') is not moteur:
                raise RuntimeError('Un module n’a pas été chargé depuis les fragments : ' + nom)
            if not Path(module.__file__).resolve().is_relative_to(racine):
                raise RuntimeError('Un module provient de l’extérieur : ' + nom)
            origines[nom] = module.__file__
        bilan = {'tests': resultat.testsRun, 'reussis': resultat.testsRun-len(resultat.failures)-len(resultat.errors)-len(resultat.skipped),
                 'echecs': len(resultat.failures), 'erreurs': len(resultat.errors), 'ignores': len(resultat.skipped),
                 'succes': resultat.wasSuccessful(), 'modules': origines,
                 'fonctions_compilees': len(moteur.cache_codes), 'fragments_lus': len(moteur.trace['fragments_lus'])}
    if rapport:
        with rapport.open('x', encoding='utf-8') as fichier:
            json.dump(bilan, fichier, ensure_ascii=False, indent=2)
            fichier.write('\\n')
    return 0 if bilan['succes'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
'''


def preparer(dossier, module):
    dossier = Path(dossier).resolve()
    description = json.loads((dossier/'dependances.json').read_text(encoding='utf-8'))
    if description.get('format') != 2 or module not in description.get('modules', {}):
        raise ValueError('Module absent ou format de dépendances incompatible.')
    if not all(p.isidentifier() for p in module.split('.')):
        raise ValueError('Nom de module invalide.')
    noms = ('_moteur_eclate', 'lancer_application.py', 'tester_application.py')
    if any((dossier/nom).exists() or (dossier/nom).is_symlink() for nom in noms):
        raise FileExistsError('Un lanceur existe déjà ; aucun fichier n’a été remplacé.')
    outil = Path(__file__).resolve().parents[1]
    # Tout préparer avant d'ajouter les trois éléments. Aucun fichier métier remplacé.
    with tempfile.TemporaryDirectory(prefix='.lanceurs-', dir=dossier) as temp:
        base = Path(temp)
        support = base/'_moteur_eclate'
        support.mkdir()
        for nom in ('execution.py', 'dependances.py'):
            shutil.copy2(outil/'eclatement'/nom, support/nom)
        (support/'__init__.py').write_text('from .execution import Moteur\n', encoding='utf-8')
        (base/'lancer_application.py').write_text(LANCEUR.replace('MODULE_APPLICATION', repr(module)), encoding='utf-8')
        (base/'tester_application.py').write_text(TESTEUR, encoding='utf-8')
        for nom in noms[1:]:
            compile((base/nom).read_text(), nom, 'exec')
        # Utiliser la publication exclusive déjà testée de l'outil pour le dossier.
        import sys
        ancien_path = list(sys.path)
        try:
            sys.path.insert(0, str(outil))
            from eclatement.publication import publier
        finally:
            sys.path[:] = ancien_path
        publier(support, dossier/'_moteur_eclate')
        ajoutes = [dossier/'_moteur_eclate']
        try:
            for nom in noms[1:]:
                with (dossier/nom).open('x', encoding='utf-8') as fichier:
                    fichier.write((base/nom).read_text())
                ajoutes.append(dossier/nom)
        except BaseException:
            for cible in reversed(ajoutes):
                if cible.is_dir():
                    shutil.rmtree(cible)
                else:
                    cible.unlink()
            raise
    return [str(dossier/nom) for nom in noms]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dossier')
    parser.add_argument('--module', required=True)
    args = parser.parse_args()
    try:
        chemins = preparer(args.dossier, args.module)
    except (OSError, ValueError) as erreur:
        parser.exit(1, f'Erreur : {erreur}\n')
    for chemin in chemins:
        print(chemin)


if __name__ == '__main__':
    main()
