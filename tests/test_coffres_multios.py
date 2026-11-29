"""Contrats des coffres simulés ; ces tests ne certifient pas les API sur un autre OS."""
import ctypes
import secrets
import subprocess
import unittest
from unittest.mock import patch

from eclatement.contrats import ErreurSecurite
from eclatement.trousseau import CoffreLinux, CoffreWindows, coffre_systeme, SERVICE


class CoffreLinuxTests(unittest.TestCase):
    def coffre(self):
        with patch('sys.platform','linux'),patch('shutil.which',return_value='/usr/bin/secret-tool'):
            return CoffreLinux()

    def test_absence_service_ne_produit_pas_fichier_de_repli(self):
        with patch('sys.platform','linux'),patch('shutil.which',return_value=None):
            with self.assertRaisesRegex(ErreurSecurite,'TROUSSEAU_INDISPONIBLE'): CoffreLinux()

    def test_secret_sur_stdin_et_jamais_en_arguments(self):
        coffre=self.coffre();compte=secrets.token_hex(16);cle=secrets.token_bytes(32)
        appels=[]
        def run(args,**kwargs):
            appels.append((args,kwargs))
            return subprocess.CompletedProcess(args,1 if args[1]=='lookup' else 0,b'',b'')
        with patch('subprocess.run',run): coffre.ajouter(compte,cle)
        self.assertEqual(appels[-1][1]['input'],cle.hex().encode()+b'\n')
        self.assertNotIn(cle.hex(),' '.join(appels[-1][0]))
        self.assertEqual(appels[-1][0][-4:],['service',SERVICE,'account',compte])

    def test_lecture_hex_exacte(self):
        coffre=self.coffre();cle=secrets.token_bytes(32)
        with patch('subprocess.run',return_value=subprocess.CompletedProcess([],0,cle.hex().encode()+b'\n',b'')):
            self.assertEqual(coffre.lire('a'*32),cle)

    def test_lecture_malformee_refusee(self):
        coffre=self.coffre()
        for valeur in (b'pas-une-cle',b'00',b'\xff'):
            with patch('subprocess.run',return_value=subprocess.CompletedProcess([],0,valeur,b'')):
                with self.assertRaisesRegex(ErreurSecurite,'CLE_INVALIDE'): coffre.lire('a'*32)

    def test_service_verrouille_ne_passe_pas_pour_une_cle_absente(self):
        with patch('subprocess.run',return_value=subprocess.CompletedProcess([],1,b'',b'locked')):
            with self.assertRaisesRegex(ErreurSecurite,'TROUSSEAU_ACCES_REFUSE'): self.coffre().lire('a'*32)

    def test_timeout_explicite(self):
        with patch('subprocess.run',side_effect=subprocess.TimeoutExpired('secret-tool',10)):
            with self.assertRaisesRegex(ErreurSecurite,'TROUSSEAU_INTERACTION_REQUISE'): self.coffre().lire('a'*32)

    def test_pas_ecrasement(self):
        with patch('subprocess.run',return_value=subprocess.CompletedProcess([],0,b'aa'*32,b'')) as appel:
            with self.assertRaisesRegex(ErreurSecurite,'CLE_TROUSSEAU_EXISTANTE'): self.coffre().ajouter('a'*32,b'x'*32)
        self.assertEqual(appel.call_count,1)

    def test_identifiant_traversant_refuse_avant_commande(self):
        with patch('subprocess.run') as appel:
            with self.assertRaises(ErreurSecurite): self.coffre().lire('../secret')
        appel.assert_not_called()


class FonctionAPI:
    def __init__(self,fonction): self.fonction=fonction
    def __call__(self,*args): return self.fonction(*args)


class APICredentials:
    def __init__(self):
        self.cles={};self.erreur=0;self.references=[];self.libertes=0
        for nom in ('CredReadW','CredWriteW','CredDeleteW','CredFree'):
            setattr(self,nom,FonctionAPI(getattr(self,'_'+nom)))
    def _CredReadW(self,nom,genre,flags,sortie):
        if nom not in self.cles: self.erreur=1168;return 0
        tampon=(ctypes.c_ubyte*32).from_buffer_copy(self.cles[nom])
        valeur=self.coffre.structure(CredentialBlobSize=32,CredentialBlob=tampon)
        pointeur=ctypes.pointer(valeur);self.references += [tampon,valeur,pointeur]
        sortie._obj.contents=valeur
        return 1
    def _CredWriteW(self,valeur,flags):
        valeur=valeur._obj
        self.cles[valeur.TargetName]=ctypes.string_at(valeur.CredentialBlob,valeur.CredentialBlobSize)
        return 1
    def _CredDeleteW(self,nom,genre,flags):
        if nom not in self.cles: self.erreur=1168;return 0
        del self.cles[nom];return 1
    def _CredFree(self,pointeur): self.libertes+=1


class CoffreWindowsTests(unittest.TestCase):
    def setUp(self):
        self.api=APICredentials()
        self.patches=[patch('sys.platform','win32'),patch('ctypes.WinDLL',return_value=self.api,create=True),
                      patch('ctypes.get_last_error',side_effect=lambda:self.api.erreur,create=True)]
        for p in self.patches: p.start();self.addCleanup(p.stop)
        self.coffre=CoffreWindows();self.api.coffre=self.coffre

    def test_stockage_lecture_suppression_exacte(self):
        cle=secrets.token_bytes(32);compte=secrets.token_hex(16)
        self.coffre.ajouter(compte,cle)
        self.assertEqual(self.coffre.lire(compte),cle)
        self.assertEqual(set(self.api.cles),{SERVICE+':'+compte})
        self.assertTrue(self.coffre.supprimer(compte))
        self.assertFalse(self.coffre.supprimer(compte))
        self.assertEqual(self.api.libertes,1)

    def test_pas_ecrasement(self):
        self.coffre.ajouter('a'*32,b'x'*32)
        with self.assertRaisesRegex(ErreurSecurite,'CLE_TROUSSEAU_EXISTANTE'): self.coffre.ajouter('a'*32,b'y'*32)
        self.assertEqual(self.coffre.lire('a'*32),b'x'*32)

    def test_absence_code_clair(self):
        with self.assertRaisesRegex(ErreurSecurite,'CLE_TROUSSEAU_ABSENTE'): self.coffre.lire('b'*32)

    def test_namespace_editeur_distinct(self):
        editeur=CoffreWindows(SERVICE+'.editeur');self.api.coffre=editeur
        editeur.ajouter('a'*32,b'x'*32)
        self.api.coffre=self.coffre
        with self.assertRaisesRegex(ErreurSecurite,'CLE_TROUSSEAU_ABSENTE'): self.coffre.lire('a'*32)
