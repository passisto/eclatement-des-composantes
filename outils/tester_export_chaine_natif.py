"""Valider l'export par défaut avec ses seules clés temporaires du Trousseau."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from eclatement.execution_chainee import MoteurChaine
from eclatement.runtime_securise import ouvrir
from eclatement.trousseau import TrousseauMacOS


def tester():
    outil = Path(__file__).resolve().parents[1]
    coffre, comptes = TrousseauMacOS(), []
    try:
        with tempfile.TemporaryDirectory(prefix='export-chaine-natif-') as temporaire:
            base = Path(temporaire).resolve()
            source, sortie, editeur = base/'sources', base/'client', base/'editeur'
            shutil.copytree(outil/'exemples/groupes_chiffrement/programme', source)
            r = subprocess.run([sys.executable, '-B', '-m', 'eclatement', 'exporter-securise',
                                str(source), str(sortie), '--editeur', str(editeur), '--module', 'fichier1'],
                               cwd=outil, capture_output=True, text=True, timeout=60)
            if r.returncode:
                raise RuntimeError('Export CLI refusé : ' + r.stderr)
            rapport = json.loads((editeur/'rapport_editeur.json').read_text())
            comptes = [rapport['cles_trousseau']['description'], *rapport['cles_trousseau']['groupes'].values()]
            if rapport['format'] != 3 or len({coffre.lire(c) for c in comptes}) != len(comptes):
                raise RuntimeError('Format ou indépendance des clés incorrects.')
            shutil.rmtree(source)
            with ouvrir(sortie, editeur/'verification.pub', coffre) as (moteur, paquet, config):
                if not isinstance(moteur, MoteurChaine):
                    raise RuntimeError('Le contrôle des jetons est absent.')
                import importlib
                calcul = importlib.import_module('fichier2')
                if calcul.choisir(True) != 12 or calcul.choisir(False) != 90:
                    raise RuntimeError('Résultat métier incorrect.')
                transitions = moteur.chaines.bilan()['transitions']
                racine = next(i for i in moteur.elements.values() if i['source'] == 'fichier1.py')
                oid = paquet.document['fragments'][racine['fichier']]
                groupe_requis = paquet.document['cles_objets'][oid]
            commande = [sys.executable, '-B', str(sortie/'lancer.py'), '--verification', str(editeur/'verification.pub')]
            def lancer(*arguments):
                return subprocess.run([*commande, *arguments], cwd=base, capture_output=True, text=True, timeout=60)
            for choix, attendu in (('oui', '12\n'), ('non', '90\n')):
                r = lancer('--', choix)
                if r.returncode or r.stdout != attendu:
                    raise RuntimeError('Lancement autonome incorrect : ' + r.stderr)
            r = lancer('--controler')
            if r.returncode or not json.loads(r.stdout).get('orchestration'):
                raise RuntimeError('Le contrôle autonome ne confirme pas le chaînage.')
            coffre.supprimer(groupe_requis)
            r = lancer('--', 'oui')
            if r.returncode == 0 or 'CLE_TROUSSEAU_ABSENTE' not in r.stderr:
                raise RuntimeError('Un groupe requis absent n’a pas bloqué le lancement.')
            resultat = {'fabrication_cli': 'reussie', 'format': 3, 'groupes_aleatoires': len(comptes)-1,
                        'cles_independantes': len(comptes), 'chainage_actif': True,
                        'transitions_observees': transitions, 'branches_autonomes_reussies': 2,
                        'controle_autonome': 'reussi', 'absence_cle_requise_refusee': True,
                        'sources_absentes_pendant_execution': True, 'serveur_demarre': False}
    finally:
        erreurs = []
        for compte in comptes:
            try:
                coffre.supprimer(compte)
            except Exception:
                erreurs.append(compte)
        if erreurs:
            raise RuntimeError('Nettoyage incomplet des seules entrées du test.')
    return {**resultat, 'entrees_trousseau_test_nettoyees': len(comptes)}


if __name__ == '__main__':
    print(json.dumps(tester(), ensure_ascii=False))
