"""Comparer les parcours protégés locaux et simuler huit heures de renouvellements."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from eclatement.contrats import json_strict, octets_json
from eclatement.controleur import Controleur
from eclatement.extraction import extraire_projet
from eclatement.gestion_cles import GestionnaireCles, PolitiqueCles
from eclatement.orchestration import SessionOrchestration
from eclatement.protection import PaquetProtege, proteger_archive


def descendants(elements,racine):
    retour=set(elements[racine]['enfants'])
    for enfant in elements[racine]['enfants']:
        retour.update(descendants(elements,enfant))
    return retour


def simuler_continuite():
    temps=[1000.0]
    gestionnaire=GestionnaireCles(horloge=lambda:temps[0],automatique=False)
    debut=time.perf_counter()
    with SessionOrchestration(gestionnaire=gestionnaire,composantes=('A','B')) as session:
        def appel_long():
            for i in range(32):
                temps[0]+=900
                gestionnaire.entretenir()
                sortie=session.executer_composante(session.jeton,'B',lambda:i)
                assert sortie.valeur==i
            return 32
        resultat=session.executer_composante(session.jeton,'A',appel_long).valeur
        session.verifier_fin()
        bilan=session.bilan()
        assert resultat==32 and bilan['cles']['renouvellements']==32
        assert bilan['cles']['autorisations_en_cours']==0
        assert bilan['cles']['versions_conservees']<=4
        return {'heures_simulees':8,'resultat':resultat,**bilan,
                'secondes_test':round(time.perf_counter()-debut,6)}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rapport',type=Path)
    args=parser.parse_args()
    if args.rapport and args.rapport.exists():
        parser.error('Le rapport existe déjà ; choisir un nouveau nom.')
    projet=Path(__file__).resolve().parents[1]
    exemple=projet/'exemples/orchestration'
    mesures=[]
    with tempfile.TemporaryDirectory(prefix='evaluation-cles-locales-') as dossier:
        base=Path(dossier)
        archive=base/'archive'
        extraire_projet(exemple/'programme',archive)
        signature=Ed25519PrivateKey.generate()
        privee=signature.private_bytes(serialization.Encoding.Raw,serialization.PrivateFormat.Raw,serialization.NoEncryption())
        publique=signature.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw)
        cle=AESGCM.generate_key(bit_length=256)
        paquet_path=base/'demo.paquet'
        proteger_archive(archive,paquet_path,json_strict((exemple/'politique.json').read_bytes()),cle,privee)
        for x in (True,False):
            original=subprocess.run([sys.executable,'-B','-c',
                'import json,principal,sys; print(json.dumps(principal.A(sys.argv[1]=="true")))',
                'true' if x else 'false'],cwd=exemple/'programme',capture_output=True,text=True,check=True)
            attendu=json.loads(original.stdout)
            for mode in ('protege','orchestre_local'):
                with PaquetProtege(paquet_path,cle,publique) as paquet:
                    elements=paquet.lire_description()['composantes']
                    inutilise=next(i for i,c in elements.items() if c.get('nom')==('C' if x else 'B'))
                    corps_inutile=descendants(elements,inutilise)
                    intention=octets_json({'operation':'choisir_branche','arguments':{'X':x}})
                    debut=time.perf_counter()
                    if mode=='protege':
                        resultat=Controleur(paquet).executer(intention)
                        bilan={}
                    else:
                        with SessionOrchestration() as session:
                            resultat=Controleur(paquet).executer(intention,session=session)
                            bilan=session.bilan()
                    mesure={'X':x,'mode':mode,'resultat':resultat,'conforme_resultat':resultat==attendu,
                            'secondes_execution':round(time.perf_counter()-debut,6),**bilan,
                            'branche_inutile_non_dechiffree':not(corps_inutile & set(paquet.fragments_dechiffres))}
                    mesures.append(mesure)
                    print(mode,'X='+str(x),'OK' if mesure['conforme_resultat'] else 'ECHEC',flush=True)
    politique=PolitiqueCles()
    rapport={'date_utc':datetime.now(timezone.utc).isoformat(),
             'politique_cles':{'validite_secondes':politique.validite,
                              'renouvellement_secondes':politique.renouvellement,
                              'reprises_secondes':list(politique.reprises)},
             'mesures':mesures,'continuite':simuler_continuite()}
    if args.rapport:
        with args.rapport.open('x',encoding='utf-8') as f:
            f.write(json.dumps(rapport,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(rapport,ensure_ascii=False,indent=2))
    return 0 if all(m['conforme_resultat'] and m['branche_inutile_non_dechiffree'] for m in mesures) else 1


if __name__=='__main__':
    raise SystemExit(main())
