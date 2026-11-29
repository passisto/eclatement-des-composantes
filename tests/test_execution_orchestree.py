"""Préservation des branches, de la pile et des résultats du prototype synchrone."""

from pathlib import Path
import tempfile
import unittest

from eclatement.extraction import extraire_projet
from eclatement.execution_orchestree import MoteurOrchestre
from eclatement.orchestration import ArretOrchestration, SessionOrchestration
from eclatement.gestion_cles import GestionnaireCles
from eclatement.controleur import Controleur
from eclatement.contrats import ErreurSecurite
from tests.support_securite import AvecPaquet


class ExecutionOrchestreeTests(unittest.TestCase):
    def preparer(self, code=None):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        if code is None:
            source = Path(__file__).resolve().parents[1]/'exemples/orchestration/programme'
        else:
            source = base/'source'
            source.mkdir()
            (source/'principal.py').write_text(code)
        archive = base/'archive'
        extraire_projet(source, archive)
        session = SessionOrchestration()
        self.addCleanup(session.fermer)
        return MoteurOrchestre(archive, session), session

    def test_branches_exactes_et_corps_inutile_non_charge(self):
        for x, branche, valeur, interdit in ((True,'B',11,'C'),(False,'C',21,'B')):
            with self.subTest(X=x):
                moteur, session = self.preparer()
                self.assertEqual(moteur.executer('principal','A',{'X':x}),{'branche':branche,'valeur':valeur})
                noms = [i['nom'] for i in moteur.trace['fonctions_chargees']]
                self.assertEqual(noms, ['A',branche])
                self.assertNotIn(interdit,noms)
                appels = [(moteur.elements[e['composante']]['nom'],e['phase']) for e in session.trace if e['genre']=='appel']
                self.assertEqual(appels,[('A','entree'),(branche,'entree'),(branche,'sortie'),('A','sortie')])

    def test_recursion_et_reprise_des_appels(self):
        moteur, _ = self.preparer('def f(n):\n if n == 0:\n  return 1\n return n * f(n-1)\n')
        self.assertEqual(moteur.executer('principal','f',{'n':4}),24)

    def test_programme_depasse_ancienne_limite_sans_interruption(self):
        moteur,session = self.preparer('def f():\n total=0\n for i in range(100):\n  total += g(i)\n return total\ndef g(i):\n return i\n')
        self.assertEqual(moteur.executer('principal','f'),4950)
        self.assertGreater(session.bilan()['transitions'],256)
        self.assertEqual(len(session.trace),256)
        self.assertEqual(session.bilan()['cles']['autorisations_en_cours'],0)

    def test_fonction_imbriquee_et_variable_capturee(self):
        moteur, _ = self.preparer('def f(x):\n def g(y):\n  return x+y\n return g(2)\n')
        self.assertEqual(moteur.executer('principal','f',{'x':3}),5)

    def test_boucle_exceptions_et_finally(self):
        code = '''def f():
 total = 0
 for x in range(4):
  try:
   total += g(x)
  except ValueError:
   total += 10
  finally:
   total += 1
 return total
def g(x):
 if x == 2:
  raise ValueError('exemple')
 return x
'''
        moteur, _ = self.preparer(code)
        self.assertEqual(moteur.executer('principal','f'),18)

    def test_classes_docstrings_et_methodes(self):
        code = '''"""Module exemple."""
from __future__ import annotations
class Parent:
 """Classe exemple."""
 def calcul(self):
  return 10
class Enfant(Parent):
 def calcul(self):
  return super().calcul()+1
def f():
 return (Enfant().calcul(), Parent.__doc__, __doc__)
'''
        moteur, _ = self.preparer(code)
        self.assertEqual(moteur.executer('principal','f'),(11,'Classe exemple.','Module exemple.'))

    def test_suspendus_refuses_avant_effet_module(self):
        for definition in ('async def f():\n return 1\n','def f():\n yield 1\n'):
            with self.subTest(definition=definition), self.assertRaisesRegex(ArretOrchestration,'^ORCHESTRATION_NON_SUPPORTEE$'):
                self.preparer(definition+"\nraise RuntimeError('ne pas executer')\n")

    def test_refus_non_absorbe_par_except_exception_metier(self):
        moteur, session = self.preparer('def f():\n try:\n  return g()\n except Exception:\n  return 999\ndef g():\n return 1\n')
        refuser_id = next(i for i,c in moteur.elements.items() if c.get('nom')=='g')
        original = session.transition
        def transition(jeton, composante, genre, phase):
            if composante==refuser_id and genre=='appel':
                session._arreter('ORCHESTRATION_REFUSEE')
            return original(jeton,composante,genre,phase)
        session.transition=transition
        with self.assertRaisesRegex(ArretOrchestration,'^ORCHESTRATION_REFUSEE$'):
            moteur.executer('principal','f')


class ProtectionOrchestreeTests(AvecPaquet, unittest.TestCase):
    def test_paquet_chiffre_et_sortie_projetee(self):
        p = self.construire_code('def operation():\n return {"public":42,"secret":"interdit"}\n')
        with SessionOrchestration() as session:
            resultat=Controleur(p).executer('{"operation":"tester","arguments":{}}',session=session)
            self.assertEqual(resultat,{'public':42})
            self.assertGreater(session.bilan()['transitions'],0)

    def test_refus_renvoye_comme_code_fixe(self):
        p = self.construire_code('def operation():\n return {"public":42}\n')
        gestionnaire = GestionnaireCles(generateur=lambda n: b'invalide', automatique=False)
        with SessionOrchestration(gestionnaire=gestionnaire) as session:
            with self.assertRaisesRegex(ErreurSecurite,'^CLES_INDISPONIBLES$'):
                Controleur(p).executer('{"operation":"tester","arguments":{}}',session=session)
