"""Transport des secrets entre coffres distincts, avec refus avant toute écriture."""
from dataclasses import replace
import json
from pathlib import Path
import secrets
import tempfile
import unittest
from unittest.mock import patch

from eclatement.activation import demander_activation, preparer_activation, installer_activation
from eclatement.contrats import ErreurSecurite
from eclatement.export_securise import exporter
from tests.support_distribution import CoffreMemoire


class ActivationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.base=Path(self.temp.name).resolve()
        self.source=self.base/'source';self.source.mkdir()
        (self.source/'main.py').write_text('print(12)\n')
        self.editeur,self.client=CoffreMemoire(),CoffreMemoire()
        self.rapport=exporter(self.source,self.base/'paquet',self.base/'editeur','main',trousseau=self.editeur)
        self.pub=self.base/'editeur/verification.pub'
        self.demande=self.base/'demande.json';self.reponse=self.base/'activation.json'
        demander_activation(self.demande,self.client)
        self.poste=json.loads(self.demande.read_text())['poste']
        preparer_activation(self.base/'editeur',self.demande,self.reponse,self.editeur)

    def valider(self,cles):
        self.assertEqual(cles,self.editeur.cles)

    def installer(self,coffre=None,validation=None):
        return installer_activation(self.reponse,self.pub,self.rapport['paquet_id'],validation or self.valider,
                                    self.client if coffre is None else coffre)

    def test_import_apres_signature_et_dechiffrement(self):
        r=self.installer()
        self.assertEqual(r['cles_installees'],len(self.editeur.cles))
        self.assertEqual(self.client.cles,self.editeur.cles)
        self.assertNotIn(self.poste,self.client.cles)

    def test_cles_absentes_des_fichiers(self):
        for fichier in (self.demande,self.reponse):
            for cle in self.editeur.cles.values():
                self.assertNotIn(cle,fichier.read_bytes())
                self.assertNotIn(cle.hex(),fichier.read_text())
        self.assertNotIn('privee',self.demande.read_text())

    def test_signature_alteree_avant_lecture_coffre(self):
        d=json.loads(self.reponse.read_text());d['signature']='00'*64;self.reponse.write_text(json.dumps(d))
        with self.assertRaisesRegex(ErreurSecurite,'SIGNATURE_INVALIDE'): self.installer()
        self.assertEqual(self.client.lectures,0)
        self.assertEqual(len(self.client.cles),1)

    def test_autre_poste_sans_prive_refuse(self):
        with self.assertRaisesRegex(ErreurSecurite,'CLE_TROUSSEAU_ABSENTE'): self.installer(CoffreMemoire())

    def test_mauvais_prive_refuse(self):
        self.client.cles[self.poste]=secrets.token_bytes(32)
        with self.assertRaisesRegex(ErreurSecurite,'ACTIVATION_INVALIDE'): self.installer()
        self.assertEqual(len(self.client.cles),1)

    def test_autre_paquet_refuse(self):
        with self.assertRaisesRegex(ErreurSecurite,'ACTIVATION_INVALIDE'):
            installer_activation(self.reponse,self.pub,'a'*32,self.valider,self.client)
        self.assertEqual(self.client.lectures,0)

    def test_validation_des_objets_avant_ecriture(self):
        def refus(cles): raise ErreurSecurite('OBJET_ALTERE')
        with self.assertRaisesRegex(ErreurSecurite,'OBJET_ALTERE'): self.installer(validation=refus)
        self.assertEqual(set(self.client.cles),{self.poste})

    def test_pas_ecrasement_dune_cle_existante_et_retour_arriere(self):
        compte=next(iter(self.editeur.cles));valeur=secrets.token_bytes(32)
        self.client.ajouter(compte,valeur)
        avant=dict(self.client.cles)
        with self.assertRaisesRegex(ErreurSecurite,'CLE_TROUSSEAU_EXISTANTE'): self.installer()
        self.assertEqual(self.client.cles,avant)

    def test_rejeu_refuse_apres_suppression_du_prive_temporaire(self):
        self.installer()
        with self.assertRaisesRegex(ErreurSecurite,'CLE_TROUSSEAU_ABSENTE'): self.installer()
