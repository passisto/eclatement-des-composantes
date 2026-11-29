"""À lancer sur CHAQUE OS réel ; les coffres natifs ne sont touchés que sur demande."""
import argparse
import json
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from eclatement.plateformes import cible_locale
from eclatement.trousseau import coffre_systeme
from eclatement.construction import compiler_maitre


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--coffre-reel',action='store_true',help='Créer, lire et supprimer uniquement une clé éphémère de test')
    parser.add_argument('--compiler-maitre',action='store_true')
    parser.add_argument('--python-construction')
    args=parser.parse_args()
    racine=Path(__file__).resolve().parents[1]
    resultat={'cible_reelle':cible_locale().document(),'coffre_reel':'non_teste','compilation':'non_effectuee'}
    tests=subprocess.run([sys.executable,'-B','-m','unittest','discover','-q'],cwd=racine,check=False)
    resultat['tests_automatises']= 'reussis' if tests.returncode==0 else 'echoues'
    if tests.returncode: raise SystemExit(tests.returncode)
    if args.coffre_reel:
        coffre=coffre_systeme();compte=secrets.token_hex(16);cle=secrets.token_bytes(32);inscrit=False
        try:
            coffre.ajouter(compte,cle);inscrit=True
            if coffre.lire(compte)!=cle: raise RuntimeError('Valeur lue incorrecte.')
            resultat['coffre_reel']='verifie'
        finally:
            if inscrit: coffre.supprimer(compte)
    if args.compiler_maitre:
        with tempfile.TemporaryDirectory(prefix='agent-compile-') as nom:
            base=Path(nom).resolve()
            bilan=compiler_maitre(base/'maitre',base/'construction.log',args.python_construction)
            r=subprocess.run([str(base/'maitre'/bilan['executable']),'--help'],capture_output=True,text=True,timeout=30)
            if r.returncode: raise RuntimeError('Le maître compilé ne démarre pas.')
            resultat['compilation']='maitre_compile_et_demarre'
    print(json.dumps(resultat,ensure_ascii=False,indent=2))


if __name__=='__main__': main()
