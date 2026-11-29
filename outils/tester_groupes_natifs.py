"""Test réel sur cinq sources fictives ; les quatre entrées créées sont retirées."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from eclatement.trousseau import TrousseauMacOS


def tester():
    outil = Path(__file__).resolve().parents[1]
    coffre, comptes = TrousseauMacOS(), []
    try:
        with tempfile.TemporaryDirectory(prefix='groupes-natifs-') as temporaire:
            base = Path(temporaire).resolve()
            source, sortie, editeur = base/'sources', base/'client', base/'editeur'
            exemple = outil/'exemples/groupes_chiffrement'
            shutil.copytree(exemple/'programme', source)
            fabrication = subprocess.run(
                [sys.executable, '-B', '-m', 'eclatement', 'exporter-securise', str(source), str(sortie),
                 '--editeur', str(editeur), '--module', 'fichier1', '--groupes', str(exemple/'groupes.json')],
                cwd=outil, capture_output=True, text=True, timeout=30)
            if fabrication.returncode != 0:
                raise RuntimeError('Fabrication CLI incorrecte : ' + fabrication.stderr)
            rapport = json.loads((editeur/'rapport_editeur.json').read_text())
            comptes = [rapport['cles_trousseau']['description'], *rapport['cles_trousseau']['groupes'].values()]
            if len(comptes) != 4 or len({coffre.lire(c) for c in comptes}) != 4:
                raise RuntimeError('Les quatre clés ne sont pas indépendantes.')
            shutil.rmtree(source)
            commande = [sys.executable, '-B', str(sortie/'lancer.py'), '--verification', str(editeur/'verification.pub')]
            def lancer(*args):
                return subprocess.run([*commande, *args], cwd=base, capture_output=True, text=True, timeout=30)
            for choix, attendu in (('oui', '12\n'), ('non', '90\n')):
                r = lancer('--', choix)
                if r.returncode != 0 or r.stdout != attendu:
                    raise RuntimeError('Résultat incorrect : ' + r.stderr)
            r = lancer('--controler')
            if r.returncode != 0 or json.loads(r.stdout).get('groupes_verifies') != 3:
                raise RuntimeError('Contrôle autonome incorrect : ' + r.stderr)
            coffre.supprimer(rapport['cles_trousseau']['groupes']['K3'])
            r = lancer('--', 'non')
            if r.returncode != 0 or r.stdout != '90\n':
                raise RuntimeError('Le groupe inutilisé a bloqué la branche : ' + r.stderr)
            r = lancer('--', 'oui')
            if r.returncode == 0 or 'CLE_TROUSSEAU_ABSENTE' not in r.stderr:
                raise RuntimeError('Le groupe manquant requis n’a pas bloqué la branche.')
            r = lancer('--controler')
            if r.returncode == 0 or 'CLE_TROUSSEAU_ABSENTE' not in r.stderr:
                raise RuntimeError('Le contrôle complet n’a pas détecté la clé absente.')
        resultat = {'fabrication_cli': 'reussie', 'cles_independantes': 4,
                    'branches_sous_processus_reussies': 2, 'controle_complet': 'reussi',
                    'groupe_absent_inutilise_tolere': True, 'groupe_absent_requis_refuse': True,
                    'controle_refuse_si_cle_absente': True, 'sources_absentes_pendant_execution': True,
                    'serveur_demarre': False}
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
