"""Mesurer deux modèles de menace sur un programme fictif éphémère.

La capture autorisée est volontaire et doit réussir : elle expose la limite du
chiffrement local. Aucun texte capturé ni clé n'est écrit dans le rapport.
"""
import argparse
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import secrets
import sys
import tempfile
import time
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from eclatement.contrats import ErreurSecurite
from eclatement.export_securise import exporter
from eclatement.programme_protege import ProgrammeProtege
from eclatement.runtime_securise import executer, controler, ouvrir
from eclatement.trousseau import TrousseauMacOS

MARQUEUR = 'REGLE_METIER_FICTIVE_MESURE_CONFIDENTIALITE'


class SansCle:
    def lire(self, identifiant):
        raise ErreurSecurite('CLE_TROUSSEAU_ABSENTE')


class MauvaiseCle:
    def lire(self, identifiant):
        return secrets.token_bytes(32)


def evaluer(trousseau=None):
    coffre = trousseau if trousseau is not None else TrousseauMacOS()
    paquet_id = None
    with tempfile.TemporaryDirectory(prefix='evaluation-distribution-') as temporaire:
        base = Path(temporaire).resolve()
        source, sortie, editeur = base/'source', base/'client', base/'editeur'
        source.mkdir()
        (source/'principal.py').write_text('from metier import A\nprint(A(True))\n')
        (source/'metier.py').write_text('MARQUEUR = '+repr(MARQUEUR)+'\ndef A(x):\n    if x:\n        return B()\n    return C()\ndef B():\n    return 12\ndef C():\n    return 99\n')
        debut = time.perf_counter()
        try:
            fabrication = exporter(source, sortie, editeur, 'principal', trousseau=coffre, cle_unique=True)
            paquet_id = fabrication['paquet_id']
            duree_export = time.perf_counter() - debut
            publique = editeur/'verification.pub'
            audit = controler(sortie, publique, coffre)
            visibles = sum(MARQUEUR.encode() in p.read_bytes() for p in sortie.rglob('*') if p.is_file())
            refus = {}
            for nom, fournisseur in (('sans_cle', SansCle()), ('mauvaise_cle', MauvaiseCle())):
                try:
                    executer(sortie, publique, trousseau=fournisseur)
                except ErreurSecurite as exc:
                    refus[nom] = str(exc)
                else:
                    raise RuntimeError('Une exécution non autorisée a été acceptée.')
            origine = ProgrammeProtege.lire_fragment
            capture = {'fragments': 0, 'octets': 0, 'marqueur_recupere': False}
            def intercepter(lecteur, info):
                texte = origine(lecteur, info)
                capture['fragments'] += 1
                capture['octets'] += len(texte.encode())
                capture['marqueur_recupere'] |= MARQUEUR in texte
                return texte
            debut = time.perf_counter()
            stdout = io.StringIO()
            with patch.object(ProgrammeProtege, 'lire_fragment', intercepter), redirect_stdout(stdout):
                executer(sortie, publique, trousseau=coffre)
            duree_capture = time.perf_counter() - debut
            if stdout.getvalue() != '12\n' or not capture['marqueur_recupere'] or visibles:
                raise RuntimeError('L’expérience ne correspond pas au comportement attendu.')
            # Une autorisation de déchiffrement n'est pas limitée aux branches exécutées.
            with ouvrir(sortie, publique, coffre) as (moteur, paquet, config):
                complets = sum(bool(paquet.lire_fragment(info)) for info in moteur.elements.values())
                total = len(moteur.elements)
            return {'format': 1, 'programme': 'fictif_et_ephemere',
                    'distribution': audit, 'marqueurs_en_clair_sur_disque': visibles,
                    'refus': refus, 'execution_autorisee_resultat_identique': True,
                    'capture_pendant_execution_autorisee': capture,
                    'lecture_complete_autorisee': {'fragments': complets, 'total': total, 'tous_lisibles': complets == total},
                    'duree_export_secondes': round(duree_export, 6),
                    'duree_execution_instrumentee_secondes': round(duree_capture, 6),
                    'conclusion': 'Fichiers protégés sans clé ; capture en mémoire possible pour un processus autorisé.',
                    'limite_mesure': 'Ces durées locales ne sont pas un temps de résistance à un attaquant.'}
        finally:
            if paquet_id:
                coffre.supprimer(paquet_id)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rapport', help='Nouveau fichier JSON, aucun code ni clé capturé')
    args = parser.parse_args()
    rapport = Path(args.rapport).resolve() if args.rapport else None
    if rapport and (rapport.exists() or not rapport.parent.is_dir()):
        parser.error('Choisir un nouveau rapport avec un parent existant.')
    bilan = evaluer()
    if rapport:
        with rapport.open('x', encoding='utf-8') as fichier:
            json.dump(bilan, fichier, ensure_ascii=False, indent=2)
            fichier.write('\n')
    print(json.dumps(bilan, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
