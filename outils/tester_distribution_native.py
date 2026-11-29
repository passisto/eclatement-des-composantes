"""Vérifier un lancement autonome réel sur un programme fictif, puis nettoyer sa clé."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from eclatement.export_securise import exporter
from eclatement.trousseau import TrousseauMacOS


def tester():
    coffre = TrousseauMacOS()
    identifiant = None
    try:
        with tempfile.TemporaryDirectory(prefix='distribution-native-') as temporaire:
            base = Path(temporaire).resolve()
            source, sortie, editeur = base/'source', base/'client', base/'editeur'
            source.mkdir()
            (source/'principal.py').write_text('import sys\nfrom metier import double\nprint(double(int(sys.argv[1])))\n')
            (source/'metier.py').write_text('def double(x):\n    return x*2\n')
            outil = Path(__file__).resolve().parents[1]
            fabrication = subprocess.run([sys.executable, '-B', '-m', 'eclatement', 'exporter-securise',
                                          str(source), str(sortie), '--editeur', str(editeur), '--module', 'principal', '--cle-unique'],
                                         cwd=outil, capture_output=True, text=True, timeout=30)
            if fabrication.returncode != 0:
                raise RuntimeError('Fabrication CLI incorrecte : ' + fabrication.stderr)
            identifiant = json.loads((editeur/'rapport_editeur.json').read_text())['paquet_id']
            commande = [sys.executable, '-B', str(sortie/'lancer.py'), '--verification', str(editeur/'verification.pub')]
            r = subprocess.run([*commande, '--', '5'], cwd=base, capture_output=True, text=True, timeout=30)
            if r.returncode != 0 or r.stdout != '10\n':
                raise RuntimeError('Lancement autonome incorrect : ' + r.stderr)
            r = subprocess.run([*commande, '--controler'], cwd=base, capture_output=True, text=True, timeout=30)
            if r.returncode != 0 or json.loads(r.stdout)['signature'] != 'valide':
                raise RuntimeError('Contrôle autonome incorrect : ' + r.stderr)
            coffre.supprimer(identifiant)
            r = subprocess.run([*commande, '--', '5'], cwd=base, capture_output=True, text=True, timeout=30)
            if r.returncode == 0 or 'CLE_TROUSSEAU_ABSENTE' not in r.stderr:
                raise RuntimeError('Une clé retirée n’a pas bloqué le lancement.')
        return {'fabrication_cli': 'reussie', 'lancement_sous_processus': 'reussi', 'controle_autonome': 'reussi',
                'absence_cle_refusee': True, 'element_trousseau_test_supprime': True,
                'projet_existant_exporte': False}
    finally:
        if identifiant:
            coffre.supprimer(identifiant)


if __name__ == '__main__':
    print(json.dumps(tester(), ensure_ascii=False))
