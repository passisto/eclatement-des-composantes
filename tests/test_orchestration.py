"""Jetons à usage unique et continuité au-delà des renouvellements de clés."""

from dataclasses import replace
import json
import unittest

from eclatement.gestion_cles import GestionnaireCles
from eclatement.orchestration import ArretOrchestration, SessionOrchestration, SortieComposante
from tests.support_cles import HorlogeFictive


class OrchestrationTests(unittest.TestCase):
    def session(self, **kwargs):
        gestionnaire = kwargs.pop('gestionnaire',GestionnaireCles(automatique=False))
        session = SessionOrchestration(gestionnaire=gestionnaire,composantes=('A','B'),**kwargs)
        self.addCleanup(session.fermer)
        return session

    def test_sortie_est_exactement_entree_suivante(self):
        s = self.session()
        debut = s.jeton
        a = s.executer_composante(debut,'A',lambda:10)
        b = s.executer_composante(a.jeton,'B',lambda:a.valeur+1)
        self.assertEqual(b.valeur,11)
        self.assertNotEqual(debut,a.jeton)
        self.assertNotEqual(a.jeton,b.jeton)
        self.assertEqual(s.bilan()['transitions'],4)
        s.verifier_fin()

    def test_entree_fausse_bloquee_avant_action(self):
        s = self.session()
        effets = []
        with self.assertRaisesRegex(ArretOrchestration,'^JETON_INVALIDE$'):
            s.executer_composante(replace(s.jeton,preuve='0'*64),'A',lambda:effets.append(1))
        self.assertEqual(effets,[])

    def test_sortie_fausse_bloquee(self):
        s = self.session()
        sortie = s.executer_composante(s.jeton,'A',lambda:10)
        with self.assertRaisesRegex(ArretOrchestration,'^JETON_INVALIDE$'):
            s.verifier_sortie(SortieComposante(10,replace(sortie.jeton,alea='altere')))

    def test_sortie_corrompue_pendant_execution(self):
        s = self.session()
        def action():
            s._jeton = replace(s.jeton,preuve='0'*64)
        with self.assertRaisesRegex(ArretOrchestration,'^JETON_INVALIDE$'):
            s.executer_composante(s.jeton,'A',action)

    def test_rejeu_ancien_jeton_refuse(self):
        s = self.session()
        ancien = s.jeton
        s.executer_composante(ancien,'A',lambda:1)
        with self.assertRaisesRegex(ArretOrchestration,'^JETON_INVALIDE$'):
            s.executer_composante(ancien,'B',lambda:self.fail())

    def test_autre_session_refusee(self):
        a,b = self.session(),self.session()
        with self.assertRaisesRegex(ArretOrchestration,'^JETON_INVALIDE$'):
            b.executer_composante(a.jeton,'B',lambda:self.fail())

    def test_retour_sans_entree_refuse(self):
        s = self.session()
        with self.assertRaisesRegex(ArretOrchestration,'^ORDRE_INVALIDE$'):
            s.transition(s.jeton,'A','appel','sortie')

    def test_retours_dans_ordre_inverse_des_appels(self):
        s = self.session()
        s.transition(s.jeton,'A','appel','entree')
        s.transition(s.jeton,'B','appel','entree')
        with self.assertRaisesRegex(ArretOrchestration,'^ORDRE_INVALIDE$'):
            s.transition(s.jeton,'A','appel','sortie')

    def test_exception_metier_conserve_son_type_et_ferme_cadre(self):
        s = self.session()
        def erreur():
            raise LookupError('metier')
        with self.assertRaises(LookupError):
            s.executer_composante(s.jeton,'A',erreur)
        self.assertEqual(s.trace[-1]['phase'],'exception')
        self.assertEqual(s.bilan()['cles']['autorisations_en_cours'],0)
        s.verifier_fin()

    def test_limite_facultative_avant_action_supplementaire(self):
        s = self.session(limite=2)
        s.executer_composante(s.jeton,'A',lambda:1)
        with self.assertRaisesRegex(ArretOrchestration,'^LIMITE_TRANSITIONS$'):
            s.executer_composante(s.jeton,'B',lambda:self.fail())

    def test_aucune_limite_arbitraire_et_trace_bornee(self):
        s = self.session()
        for i in range(300):
            s.executer_composante(s.jeton,'A',lambda:i)
        self.assertEqual(s.bilan()['transitions'],600)
        self.assertEqual(len(s.trace),256)
        self.assertEqual(s.bilan()['cles']['autorisations_en_cours'],0)
        s.verifier_fin()

    def test_fermeture_interdit_reutilisation(self):
        s = self.session()
        jeton = s.jeton
        s.fermer()
        with self.assertRaisesRegex(ArretOrchestration,'^SESSION_TERMINEE$'):
            s.verifier_jeton(jeton)

    def test_diagnostics_sans_jetons_ni_donnees_metier(self):
        s = self.session()
        avant = s.jeton
        sortie = s.executer_composante(avant,'A',lambda:'DONNEE_METIER')
        texte = json.dumps([s.trace,s.bilan()])
        for interdit in (avant.alea,avant.preuve,sortie.jeton.alea,sortie.jeton.preuve,'DONNEE_METIER'):
            self.assertNotIn(interdit,texte)

    def test_composante_non_autorisee_refusee(self):
        s = self.session()
        with self.assertRaisesRegex(ArretOrchestration,'^COMPOSANTE_INTERDITE$'):
            s.executer_composante(s.jeton,'C',lambda:self.fail())

    def test_renouvellement_pendant_appel_et_versions_coherentes(self):
        h = HorlogeFictive()
        g = GestionnaireCles(horloge=h,automatique=False)
        s = self.session(gestionnaire=g)
        def a():
            h.avancer(7200)
            g.entretenir()
            return s.executer_composante(s.jeton,'B',lambda:10).valeur+1
        self.assertEqual(s.executer_composante(s.jeton,'A',a).valeur,11)
        self.assertEqual([(e['composante'],e['phase'],e['version']) for e in s.trace],
                         [('A','entree',1),('B','entree',2),('B','sortie',2),('A','sortie',1)])
        self.assertEqual(g.bilan()['autorisations_en_cours'],0)
        self.assertNotIn(1,g._versions)

    def test_reprise_apres_longue_pause_avec_cles_fraiches(self):
        h = HorlogeFictive()
        s = self.session(gestionnaire=GestionnaireCles(horloge=h,automatique=False))
        a = s.executer_composante(s.jeton,'A',lambda:1)
        h.avancer(10000)
        b = s.executer_composante(a.jeton,'B',lambda:2)
        self.assertEqual(b.valeur,2)
        self.assertEqual(s.trace[-1]['version'],2)

    def test_revocation_arrete_reprise_appel(self):
        s = self.session()
        def action():
            s.gestionnaire.revoquer(1)
        with self.assertRaisesRegex(ArretOrchestration,'^CLE_REVOQUEE$'):
            s.executer_composante(s.jeton,'A',action)
        with self.assertRaisesRegex(ArretOrchestration,'^CLE_REVOQUEE$'):
            s.verifier_fin()

    def test_panne_transitoire_continue_sur_version_valide(self):
        h = HorlogeFictive()
        panne = [False]
        import secrets
        def generer(n):
            if panne[0]:
                raise OSError('indisponibilite simulee')
            return secrets.token_bytes(n)
        s = self.session(gestionnaire=GestionnaireCles(horloge=h,generateur=generer,automatique=False))
        panne[0] = True
        h.avancer(900)
        a = s.executer_composante(s.jeton,'A',lambda:10)
        self.assertEqual(a.valeur,10)
        self.assertEqual(s.trace[-1]['version'],1)
        panne[0] = False
        h.avancer(5)
        b = s.executer_composante(a.jeton,'B',lambda:a.valeur+1)
        self.assertEqual(b.valeur,11)
        self.assertEqual(s.trace[-1]['version'],2)

    def test_expiration_pendant_panne_bloque_avant_nouvelle_action(self):
        h = HorlogeFictive()
        g = GestionnaireCles(horloge=h,automatique=False)
        s = self.session(gestionnaire=g)
        s.executer_composante(s.jeton,'A',lambda:10)
        def panne(n):
            raise OSError('indisponibilite simulee')
        g.generateur = panne
        h.avancer(3600)
        effets = []
        with self.assertRaisesRegex(ArretOrchestration,'^CLES_INDISPONIBLES$'):
            s.executer_composante(s.jeton,'B',lambda:effets.append(1))
        self.assertEqual(effets,[])

    def test_revocation_avant_publication_resultat_refusee(self):
        s = self.session()
        s.executer_composante(s.jeton,'A',lambda:10)
        s.gestionnaire.revoquer_tout()
        with self.assertRaisesRegex(ArretOrchestration,'^CLE_REVOQUEE$'):
            s.verifier_fin()
