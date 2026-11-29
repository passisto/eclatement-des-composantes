"""Expiration, rotation, pannes, révocation et entretien en arrière-plan."""

from dataclasses import replace
import json
import secrets
import threading
import unittest

from eclatement.contrats import ErreurSecurite
from eclatement.gestion_cles import GestionnaireCles, HorlogeLocale, PolitiqueCles
from tests.support_cles import HorlogeFictive


class GenerationFictive:
    def __init__(self):
        self.appels = 0
        self.panne_apres = None

    def __call__(self, taille):
        self.appels += 1
        if self.panne_apres is not None and self.appels > self.panne_apres:
            raise OSError('DETAIL_PRIVE')
        return secrets.token_bytes(taille)


class GestionClesTests(unittest.TestCase):
    def preparer(self, noms=('A','B'), **kwargs):
        horloge = HorlogeFictive()
        gestionnaire = GestionnaireCles(horloge=horloge, automatique=False, **kwargs)
        self.addCleanup(gestionnaire.fermer)
        gestionnaire.configurer(noms)
        return gestionnaire,horloge

    def test_valeurs_par_defaut_et_cles_distinctes(self):
        g,h = self.preparer()
        a,b = g.ouvrir('A','session',1),g.ouvrir('B','session',2)
        self.assertEqual(a.expiration,h()+3600)
        self.assertEqual(g._prochain,h()+900)
        self.assertNotEqual(g._versions[1]['cles']['A'],g._versions[1]['cles']['B'])
        self.assertEqual(len(g._versions[1]['cles']['A']),32)
        g.verifier(a)
        g.verifier(b)

    def test_renouvellement_exactement_a_quinze_minutes(self):
        g,h = self.preparer()
        a = g.ouvrir('A','s',1)
        h.avancer(899)
        g.entretenir()
        self.assertEqual(g.bilan()['generations'],1)
        h.avancer(1)
        g.entretenir()
        nouveau = g.ouvrir('A','s',2)
        self.assertEqual(nouveau.version,2)
        self.assertNotEqual(g._versions[1]['cles']['A'],g._versions[2]['cles']['A'])
        g.verifier(a)
        self.assertEqual(a.expiration,4600)

    def test_expiration_interdit_nouvelle_entree_mais_autorise_fin_existante(self):
        g,h = self.preparer()
        a = g.ouvrir('A','s',1)
        h.avancer(3600)
        with self.assertRaisesRegex(ErreurSecurite,'^CLE_EXPIREE$'):
            g.verifier(a)
        g.verifier(a,pour_sortie=True)
        nouveau = g.ouvrir('A','s',2)
        self.assertGreater(nouveau.version,a.version)
        g.terminer(a)
        self.assertNotIn(a.version,g._versions)

    def test_autorisation_modifiee_refusee(self):
        g,h = self.preparer()
        a = g.ouvrir('A','s',1)
        for faux in (replace(a,composante='B'),replace(a,expiration=a.expiration+3600),
                     replace(a,session='autre'),replace(a,preuve='0'*64)):
            with self.subTest(faux=faux),self.assertRaisesRegex(ErreurSecurite,'^AUTORISATION_INVALIDE$'):
                g.verifier(faux)

    def test_autorisation_terminee_non_reutilisable(self):
        g,h = self.preparer()
        a = g.ouvrir('A','s',1)
        g.terminer(a)
        with self.assertRaisesRegex(ErreurSecurite,'^AUTORISATION_INVALIDE$'):
            g.verifier(a,pour_sortie=True)

    def test_composante_inconnue_refusee(self):
        g,h = self.preparer()
        with self.assertRaisesRegex(ErreurSecurite,'^COMPOSANTE_INTERDITE$'):
            g.ouvrir('C','s',1)
        with self.assertRaisesRegex(ErreurSecurite,'^COMPOSANTE_INTERDITE$'):
            g.configurer(('A','B','C'))

    def test_reconfiguration_identique_ne_renouvelle_pas(self):
        g,h = self.preparer()
        g.configurer(('B','A'))
        self.assertEqual(g.bilan()['generations'],1)

    def test_rotation_incomplete_ne_remplace_pas_lot_precedent(self):
        generateur = GenerationFictive()
        g,h = self.preparer(generateur=generateur)
        avant = dict(g._versions[1]['cles'])
        generateur.panne_apres = generateur.appels+1
        h.avancer(900)
        g.entretenir()
        self.assertEqual(g.bilan()['generations'],1)
        self.assertEqual(g._versions[1]['cles'],avant)
        self.assertEqual(g.ouvrir('B','s',1).version,1)
        self.assertEqual(g.bilan()['echecs_renouvellement'],1)
        generateur.panne_apres = None
        h.avancer(5)
        g.entretenir()
        self.assertEqual(g.ouvrir('B','s',2).version,2)

    def test_reprises_progressives_bornees(self):
        generateur = GenerationFictive()
        g,h = self.preparer(noms=('A',),generateur=generateur)
        generateur.panne_apres = generateur.appels
        h.avancer(900)
        for delai in (5,30,60,300,300):
            maintenant = h()
            g.entretenir()
            self.assertEqual(g._prochain,maintenant+delai)
            h.avancer(delai)
        self.assertEqual(g.bilan()['generations'],1)

    def test_cles_expirees_et_panne_refusent_nouveaux_appels(self):
        generateur = GenerationFictive()
        g,h = self.preparer(generateur=generateur)
        generateur.panne_apres = generateur.appels
        h.avancer(3600)
        with self.assertRaisesRegex(ErreurSecurite,'^CLES_INDISPONIBLES$'):
            g.ouvrir('A','s',1)
        self.assertEqual(g.bilan()['autorisations_en_cours'],0)

    def test_expiration_pendant_un_renouvellement_lent_refuse_entree(self):
        g,h = self.preparer()
        def panne_lente(n):
            h.avancer(3600)
            raise OSError('panne simulee')
        g.generateur = panne_lente
        h.avancer(900)
        with self.assertRaisesRegex(ErreurSecurite,'^CLES_INDISPONIBLES$'):
            g.ouvrir('A','s',1)
        self.assertEqual(g.bilan()['autorisations_en_cours'],0)
        self.assertEqual(g._prochain,h()+5)

    def test_retour_generateur_restaure_le_renouvellement(self):
        generateur = GenerationFictive()
        g,h = self.preparer(generateur=generateur)
        generateur.panne_apres = generateur.appels
        h.avancer(900)
        g.entretenir()
        generateur.panne_apres = None
        h.avancer(5)
        g.entretenir()
        self.assertEqual(g.ouvrir('A','s',1).version,2)

    def test_generateur_de_cles_identiques_refuse(self):
        g = GestionnaireCles(generateur=lambda n:b'x'*32,automatique=False)
        self.addCleanup(g.fermer)
        with self.assertRaisesRegex(ErreurSecurite,'^CLES_INDISPONIBLES$'):
            g.configurer(('A','B'))
        self.assertEqual(g.bilan()['generations'],0)

    def test_versions_expirees_purgees_sur_huit_heures(self):
        g,h = self.preparer()
        for i in range(32):
            h.avancer(900)
            g.entretenir()
            self.assertLessEqual(g.bilan()['versions_conservees'],4)
        self.assertEqual(g.bilan()['renouvellements'],32)

    def test_cle_appel_long_conservee_puis_liberee(self):
        g,h = self.preparer()
        a = g.ouvrir('A','s',1)
        for i in range(12):
            h.avancer(900)
            g.entretenir()
        self.assertIn(a.version,g._versions)
        g.verifier(a,pour_sortie=True)
        g.terminer(a)
        self.assertNotIn(a.version,g._versions)
        self.assertLessEqual(g.bilan()['versions_conservees'],4)

    def test_revocation_arrete_aussi_appel_en_cours(self):
        g,h = self.preparer()
        a = g.ouvrir('A','s',1)
        g.revoquer(a.version)
        with self.assertRaisesRegex(ErreurSecurite,'^CLE_REVOQUEE$'):
            g.verifier(a,pour_sortie=True)
        g.revoquer_tout()
        with self.assertRaisesRegex(ErreurSecurite,'^CLE_REVOQUEE$'):
            g.ouvrir('B','s',2)

    def test_horloge_locale_ne_recule_pas_et_continue_apres_saut(self):
        murale,mono = HorlogeFictive(1000),HorlogeFictive(50)
        horloge = HorlogeLocale(murale,mono)
        murale.avancer(-50)
        mono.avancer(5)
        self.assertEqual(horloge(),1005)
        murale.avancer(10000)
        self.assertEqual(horloge(),10950)
        murale.avancer(-10000)
        mono.avancer(1)
        self.assertEqual(horloge(),10951)

    def test_horloge_injectee_invalide_refusee(self):
        g,h = self.preparer()
        h.avancer(-1)
        with self.assertRaisesRegex(ErreurSecurite,'^HORLOGE_INVALIDE$'):
            g.ouvrir('A','s',1)

    def test_politique_invalide_refusee(self):
        for kwargs in ({'validite':0},{'validite':True},{'renouvellement':3600},
                       {'reprises':()},{'renouvellement':float('nan')}):
            with self.subTest(kwargs=kwargs),self.assertRaisesRegex(ErreurSecurite,'^POLITIQUE_CLES_INVALIDE$'):
                PolitiqueCles(**kwargs)

    def test_entretien_reel_en_arriere_plan_et_arret_thread(self):
        h = HorlogeFictive()
        renouvellement = threading.Event()
        compte = []
        def generer(n):
            compte.append(1)
            if len(compte)>=2:
                renouvellement.set()
            return secrets.token_bytes(n)
        g = GestionnaireCles(horloge=h,generateur=generer)
        self.addCleanup(g.fermer)
        g.configurer(('A',))
        h.avancer(900)
        g.reveiller()
        self.assertTrue(renouvellement.wait(2))
        self.assertEqual(g.bilan()['generations'],2)
        g.fermer()
        self.assertFalse(g._thread.is_alive())

    def test_fermeture_et_diagnostics_sans_secret(self):
        g,h = self.preparer()
        a = g.ouvrir('A','s',1)
        cle = g._versions[1]['cles']['A']
        bilan = json.dumps(g.bilan())
        for interdit in (cle.hex(),a.preuve,a.appel):
            self.assertNotIn(interdit,bilan)
        g.fermer()
        self.assertEqual(g._versions,{})
        with self.assertRaisesRegex(ErreurSecurite,'^GESTIONNAIRE_FERME$'):
            g.ouvrir('A','s',2)
