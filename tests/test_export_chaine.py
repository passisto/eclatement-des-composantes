"""Le mode par défaut chiffre par composante ET contrôle les étapes exécutées."""
import asyncio
from dataclasses import replace
import contextlib
import importlib
import io
import json
from pathlib import Path
import secrets
import tempfile
import unittest
from unittest.mock import patch

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from eclatement.contrats import ErreurSecurite
from eclatement.execution_chainee import MoteurChaine
from eclatement.export_securise import exporter
from eclatement.groupes import preparer_groupes_aleatoires
from eclatement.orchestration import ArretOrchestration, SessionOrchestration
from eclatement.programme_protege import FORMAT_COMPOSANTES, associees, verifier_document
from eclatement.runtime_securise import ouvrir, controler, executer
from tests.support_distribution import CoffreMemoire


class GroupesAleatoiresTests(unittest.TestCase):
    def description(self, nombre):
        return {'composantes': {f'c{i}': {} for i in range(nombre)}}

    def test_nombre_minimal_un_groupe(self):
        with patch('eclatement.groupes.secrets.randbelow', return_value=0):
            groupes, cles = preparer_groupes_aleatoires(self.description(12), secrets.token_bytes(32))
        self.assertEqual(len(groupes), 1)
        self.assertEqual(len(next(iter(groupes.values()))['composantes']), 12)
        self.assertEqual(len(cles), 1)

    def test_nombre_maximal_un_groupe_par_composante(self):
        with patch('eclatement.groupes.secrets.randbelow', side_effect=lambda n: n-1):
            groupes, cles = preparer_groupes_aleatoires(self.description(12), secrets.token_bytes(32))
        self.assertEqual(len(groupes), 12)
        self.assertTrue(all(len(g['composantes']) == 1 for g in groupes.values()))
        self.assertEqual(len(set(cles.values())), 12)

    def test_nombre_borne_a_256_et_affectations_completes(self):
        with patch('eclatement.groupes.secrets.randbelow', side_effect=lambda n: n-1):
            groupes, _ = preparer_groupes_aleatoires(self.description(300), secrets.token_bytes(32))
        affectations = [c for g in groupes.values() for c in g['composantes']]
        self.assertEqual(len(groupes), 256)
        self.assertEqual(len(affectations), 300)
        self.assertEqual(len(set(affectations)), 300)

    def test_permutation_change_repartition(self):
        description = self.description(2)
        with patch('eclatement.groupes.secrets.randbelow', side_effect=lambda n: n-1):
            with patch('eclatement.groupes.secrets.SystemRandom.shuffle', lambda self, x: None):
                groupes1, _ = preparer_groupes_aleatoires(description, secrets.token_bytes(32))
            with patch('eclatement.groupes.secrets.SystemRandom.shuffle', lambda self, x: x.reverse()):
                groupes2, _ = preparer_groupes_aleatoires(description, secrets.token_bytes(32))
        self.assertNotEqual([g['composantes'] for g in groupes1.values()], [g['composantes'] for g in groupes2.values()])

    def test_projet_vide_aucun_groupe(self):
        groupes, cles = preparer_groupes_aleatoires(self.description(0), secrets.token_bytes(32))
        self.assertEqual((groupes, cles), ({}, {}))


class ExportChaineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='export-chaine-')
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.source, self.client, self.editeur = self.base/'source', self.base/'client', self.base/'editeur'
        self.source.mkdir()
        self.coffre = CoffreMemoire()
        self.publique = self.editeur/'verification.pub'

    def fichier(self, nom, code):
        cible = self.source/nom
        cible.parent.mkdir(parents=True, exist_ok=True)
        cible.write_text(code, encoding='utf-8')

    def simple(self):
        self.fichier('principal.py', 'from fonctions import A\nprint(A(True))\n')
        self.fichier('fonctions.py', 'def A(x):\n    if x:\n        return B()+1\n    return C()+1\ndef B():\n    return 10\ndef C():\n    return 20\n')

    def exporter(self, **options):
        self.rapport = exporter(self.source, self.client, self.editeur, 'principal', trousseau=self.coffre, **options)
        return self.rapport

    def ouvrir(self):
        return ouvrir(self.client, self.publique, self.coffre)

    def resultat(self):
        resultat = io.StringIO()
        with contextlib.redirect_stdout(resultat):
            executer(self.client, self.publique, trousseau=self.coffre)
        return resultat.getvalue()

    def test_mode_par_defaut_v3_et_orchestration_active(self):
        self.simple()
        self.exporter()
        self.assertEqual(self.rapport['format'], 3)
        self.assertEqual(self.rapport['mode_groupes'], 'composantes_aleatoires')
        with self.ouvrir() as (moteur, paquet, config):
            self.assertIsInstance(moteur, MoteurChaine)
            self.assertEqual(config['orchestration'], 1)
            self.assertEqual(paquet.index['format'], FORMAT_COMPOSANTES)
            module = importlib.import_module('fonctions')
            self.assertEqual(module.A(True), 11)
            self.assertGreater(moteur.chaines.bilan()['transitions'], 0)

    def test_jeton_sortie_exactement_entree_transition_suivante(self):
        self.simple()
        self.exporter()
        origine = SessionOrchestration.transition
        transitions = []
        def observer(session, entree, composante, genre, phase):
            sortie = origine(session, entree, composante, genre, phase)
            transitions.append((id(session), entree, sortie, composante, genre, phase))
            return sortie
        with patch.object(SessionOrchestration, 'transition', observer):
            self.assertEqual(self.resultat(), '11\n')
        derniers = {}
        for session, entree, sortie, *_ in transitions:
            if session in derniers:
                self.assertIs(entree, derniers[session])
            derniers[session] = sortie
        self.assertGreater(len(transitions), 10)

    def test_appels_imbriques_et_deux_branches_sans_charger_corps_inutile(self):
        self.simple()
        self.exporter()
        with self.ouvrir() as (moteur, paquet, config):
            module = importlib.import_module('fonctions')
            self.assertEqual(module.A(True), 11)
            self.assertNotIn('C', [i['nom'] for i in moteur.trace['fonctions_chargees']])
            self.assertEqual(module.A(False), 21)
            self.assertEqual(moteur.chaines.bilan()['cles']['autorisations_en_cours'], 0)

    def test_jeton_entree_falsifie_refuse_avant_appel(self):
        self.simple()
        self.exporter()
        with self.assertRaisesRegex(ArretOrchestration, 'JETON_INVALIDE'):
            with self.ouvrir() as (moteur, paquet, config):
                module = importlib.import_module('fonctions')
                session = moteur.chaines.session()
                session._jeton = replace(session.jeton, preuve='0'*64)
                module.B()

    def test_jeton_sortie_falsifie_refuse_avant_retour(self):
        self.simple()
        self.exporter()
        origine = SessionOrchestration.transition
        def falsifier(session, entree, composante, genre, phase):
            if phase == 'sortie' and genre == 'appel':
                entree = replace(entree, preuve='0'*64)
            return origine(session, entree, composante, genre, phase)
        with patch.object(SessionOrchestration, 'transition', falsifier):
            with self.assertRaisesRegex(ArretOrchestration, 'JETON_INVALIDE'):
                self.resultat()

    def test_ancien_jeton_rejoue_refuse(self):
        self.simple()
        self.exporter()
        with self.assertRaisesRegex(ArretOrchestration, 'JETON_INVALIDE'):
            with self.ouvrir() as (moteur, paquet, config):
                module = importlib.import_module('fonctions')
                session = moteur.chaines.session()
                ancien = session.jeton
                module.B()
                session._jeton = ancien
                module.B()

    def test_jeton_autre_contexte_refuse(self):
        self.simple()
        self.exporter()
        from concurrent.futures import ThreadPoolExecutor
        with self.assertRaisesRegex(ArretOrchestration, 'JETON_INVALIDE'):
            with self.ouvrir() as (moteur, paquet, config):
                module = importlib.import_module('fonctions')
                principal = moteur.chaines.session()
                with ThreadPoolExecutor(max_workers=1) as pool:
                    autre = pool.submit(lambda: moteur.chaines.session().jeton).result()
                principal._jeton = autre
                module.B()

    def test_threads_concurrents_conservent_fonctionnement_et_chaines(self):
        self.simple()
        self.exporter()
        from concurrent.futures import ThreadPoolExecutor
        with self.ouvrir() as (moteur, paquet, config):
            module = importlib.import_module('fonctions')
            with ThreadPoolExecutor(max_workers=4) as pool:
                resultats = list(pool.map(module.A, [True, False]*20))
            self.assertEqual(resultats, [11, 21]*20)
            self.assertGreater(moteur.chaines.bilan()['contextes_crees'], 1)
            self.assertEqual(moteur.chaines.bilan()['cles']['autorisations_en_cours'], 0)

    def test_coroutines_concurrentes_await_et_annulation(self):
        self.fichier('principal.py', 'pass\n')
        self.fichier('fonctions.py', 'import asyncio\nasync def double(x):\n    await asyncio.sleep(0)\n    return x*2\nasync def A(x):\n    return 1+await double(x)\nasync def attendre():\n    await asyncio.sleep(10)\n')
        self.exporter()
        with self.ouvrir() as (moteur, paquet, config):
            module = importlib.import_module('fonctions')
            async def scenario():
                resultats = await asyncio.gather(*(module.A(i) for i in range(10)))
                tache = asyncio.create_task(module.attendre())
                await asyncio.sleep(0)
                tache.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await tache
                return resultats
            self.assertEqual(asyncio.run(scenario()), list(range(1, 20, 2)))
            self.assertEqual(moteur.chaines.bilan()['cles']['autorisations_en_cours'], 0)

    def test_coroutine_reprise_manuellement_avec_autre_appel_entre_temps(self):
        self.fichier('principal.py', 'pass\n')
        self.fichier('fonctions.py', 'import asyncio\nasync def A():\n    await asyncio.sleep(0)\n    return 7\ndef B():\n    return 10\n')
        self.exporter()
        with self.ouvrir() as (moteur, paquet, config):
            module = importlib.import_module('fonctions')
            coro = module.A()
            self.assertIsNone(coro.send(None))
            self.assertEqual(module.B(), 10)
            with self.assertRaises(StopIteration) as resultat:
                coro.send(None)
            self.assertEqual(resultat.exception.value, 7)
            self.assertEqual(moteur.chaines.bilan()['cles']['autorisations_en_cours'], 0)

    def test_generateurs_entrelaces_send_throw_retour_et_close(self):
        self.fichier('principal.py', 'pass\n')
        self.fichier('fonctions.py', 'evenements=[]\ndef flux():\n    try:\n        x=yield 1\n        try:\n            yield x+2\n        except ValueError:\n            yield 9\n    finally:\n        evenements.append("ferme")\n    return 42\n')
        self.exporter()
        with self.ouvrir() as (moteur, paquet, config):
            module = importlib.import_module('fonctions')
            a, b = module.flux(), module.flux()
            self.assertEqual(next(a), 1)
            self.assertEqual(next(b), 1)
            self.assertEqual(a.send(3), 5)
            self.assertEqual(a.throw(ValueError('test')), 9)
            b.close()
            with self.assertRaises(StopIteration) as resultat:
                next(a)
            self.assertEqual(resultat.exception.value, 42)
            self.assertEqual(module.evenements, ['ferme', 'ferme'])
            self.assertEqual(moteur.chaines.bilan()['cles']['autorisations_en_cours'], 0)

    def test_generateur_change_de_thread_entre_deux_reprises(self):
        from concurrent.futures import ThreadPoolExecutor
        self.fichier('principal.py', 'pass\n')
        self.fichier('fonctions.py', 'def flux():\n    for i in range(3):\n        yield i\n')
        self.exporter()
        with self.ouvrir() as (moteur, paquet, config):
            g = importlib.import_module('fonctions').flux()
            self.assertEqual(next(g), 0)
            with ThreadPoolExecutor(max_workers=1) as pool:
                self.assertEqual(pool.submit(next, g).result(), 1)
            self.assertEqual(next(g), 2)
            g.close()
            self.assertEqual(moteur.chaines.bilan()['cles']['autorisations_en_cours'], 0)

    def test_recursion_classes_fermetures_exceptions_et_decorateurs(self):
        self.fichier('principal.py', 'from fonctions import calculer\nprint(calculer())\n')
        self.fichier('fonctions.py', 'def deco(f):\n    def enveloppe():\n        return f()+1\n    return enveloppe\nclass Base:\n    def valeur(self):\n        return 2\nclass Calcul(Base):\n    def valeur(self):\n        return super().valeur()+1\ndef factorielle(n):\n    if n<2:\n        return 1\n    return n*factorielle(n-1)\n@deco\ndef calculer():\n    try:\n        raise ValueError("attendu")\n    except ValueError:\n        return Calcul().valeur()+factorielle(4)\n')
        self.exporter()
        self.assertEqual(self.resultat(), '28\n')

    def test_repartition_par_composante_meme_fichier(self):
        self.simple()
        with patch('eclatement.groupes.secrets.randbelow', side_effect=lambda n: n-1):
            self.exporter()
        with self.ouvrir() as (moteur, paquet, config):
            groupes = paquet.document['groupes']
            self.assertEqual(len(groupes), len(moteur.elements))
            self.assertTrue(all(len(g['composantes']) == 1 for g in groupes.values()))
            affectations = [c for g in groupes.values() for c in g['composantes']]
            self.assertEqual(set(affectations), set(moteur.elements))
            self.assertEqual(len(set(paquet.document['cles_objets'].values())), len(moteur.elements))

    def test_isolation_cles_groupes_et_description(self):
        self.simple()
        with patch('eclatement.groupes.secrets.randbelow', side_effect=lambda n: n-1):
            self.exporter()
        with self.ouvrir() as (moteur, paquet, config):
            oid, gid = next(iter(paquet.document['cles_objets'].items()))
            chiffre = paquet.lire_chiffre(oid)
            autre = next(g for g in paquet.document['groupes'] if g != gid)
            for cle in (self.coffre.cles[autre], self.coffre.cles[paquet.index['paquet_id']]):
                with self.assertRaises(InvalidTag):
                    AESGCM(cle).decrypt(chiffre[:12], chiffre[12:], associees(paquet.index, oid, gid))

    def test_affectation_dupliquee_ou_manquante_refusee(self):
        import copy
        self.simple()
        with patch('eclatement.groupes.secrets.randbelow', side_effect=lambda n: n-1):
            self.exporter()
        with self.ouvrir() as (moteur, paquet, config):
            doc = copy.deepcopy(paquet.document)
            groupes = list(doc['groupes'].values())
            groupes[1]['composantes'] += groupes[0]['composantes']
            with self.assertRaisesRegex(ErreurSecurite, 'GROUPES_INVALIDES'):
                verifier_document(doc)

    def test_controle_complet_sans_execution_verifie_groupes_et_chainage(self):
        self.simple()
        self.exporter()
        resultat = controler(self.client, self.publique, self.coffre)
        self.assertTrue(resultat['orchestration'])
        self.assertFalse(resultat['execution_metier'])
        self.assertEqual(resultat['groupes_verifies'], len(self.rapport['groupes']))

    def test_mode_cle_unique_et_groupes_manuels_conservent_chainage(self):
        self.simple()
        self.exporter(cle_unique=True)
        self.assertEqual(self.rapport['format'], 1)
        self.assertEqual(len(self.coffre.cles), 1)
        with self.ouvrir() as (moteur, paquet, config):
            self.assertIsInstance(moteur, MoteurChaine)
        self.assertEqual(self.resultat(), '11\n')

    def test_groupe_absent_refuse_sans_repli(self):
        self.simple()
        self.exporter()
        for compte in self.rapport['cles_trousseau']['groupes'].values():
            self.coffre.supprimer(compte)
        with self.assertRaisesRegex(ErreurSecurite, 'CLE_TROUSSEAU_ABSENTE'):
            self.resultat()

    def test_projet_entierement_vide_refuse_sans_inscrire_de_cle(self):
        self.fichier('principal.py', '')
        with self.assertRaisesRegex(ErreurSecurite, 'SOURCE_NON_PROTEGEABLE'):
            self.exporter()
        self.assertFalse(self.coffre.cles)
        self.assertFalse(self.client.exists())

    def test_cles_et_jetons_absents_des_fichiers_livres_et_diagnostics(self):
        self.simple()
        self.exporter()
        with self.ouvrir() as (moteur, paquet, config):
            module = importlib.import_module('fonctions')
            module.A(True)
            diagnostic = json.dumps(moteur.chaines.bilan()) + json.dumps(moteur.chaines.trace)
            for champ in ('preuve', 'alea', 'precedent'):
                self.assertNotIn(champ, diagnostic)
        for fichier in self.client.rglob('*'):
            if fichier.is_file():
                for cle in self.coffre.cles.values():
                    self.assertNotIn(cle, fichier.read_bytes())

    def test_recu_sortie_altere_refuse_par_le_moteur(self):
        from eclatement.chainage import ChainesExecution
        self.simple()
        self.exporter()
        origine = ChainesExecution.executer_composante
        def alterer(chaines, *args, **kwargs):
            sortie = origine(chaines, *args, **kwargs)
            return replace(sortie, jeton=replace(sortie.jeton, preuve='0'*64))
        with patch.object(ChainesExecution, 'executer_composante', alterer):
            with self.assertRaisesRegex(ArretOrchestration, 'JETON_INVALIDE'):
                self.resultat()

    def test_fermeture_implicite_generateur_garde_le_finally(self):
        import gc
        self.fichier('principal.py', 'pass\n')
        self.fichier('fonctions.py', 'evenements=[]\ndef flux():\n    try:\n        yield 1\n    finally:\n        evenements.append("ferme")\n')
        self.exporter()
        with self.ouvrir() as (moteur, paquet, config):
            module = importlib.import_module('fonctions')
            g = module.flux()
            next(g)
            del g
            gc.collect()
            self.assertEqual(module.evenements, ['ferme'])
            self.assertEqual(moteur.chaines.bilan()['cles']['autorisations_en_cours'], 0)

    def test_docstrings_et_future_conservent_leur_position(self):
        self.fichier('principal.py', 'pass\n')
        self.fichier('fonctions.py', '"doc module"\nfrom __future__ import annotations\nclass C:\n    "doc classe"\n    def methode(self, x: Inconnu):\n        "doc methode"\n        return x\n')
        self.exporter()
        with self.ouvrir() as (moteur, paquet, config):
            module = importlib.import_module('fonctions')
            self.assertEqual(module.__doc__, 'doc module')
            self.assertEqual(module.C.__doc__, 'doc classe')
            self.assertEqual(module.C.methode.__doc__, 'doc methode')
            self.assertEqual(module.C().methode(12), 12)
            self.assertEqual(module.C.methode.__annotations__['x'], 'Inconnu')

    def test_v3_refuse_si_declaration_chainage_signee_absente(self):
        from eclatement.programme_protege import ecrire_programme
        self.simple()
        def retirer(destination, description, *args, **kwargs):
            description['execution'].pop('orchestration')
            return ecrire_programme(destination, description, *args, **kwargs)
        with patch('eclatement.export_securise.ecrire_programme', retirer):
            self.exporter()
        with self.assertRaisesRegex(ErreurSecurite, 'DESCRIPTION_INVALIDE'):
            self.resultat()

    def test_paquet_historique_sans_chainage_reste_lisible_et_controlable(self):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from eclatement.distribution import TECHNIQUES_HISTORIQUES
        from eclatement.extraction import extraire_projet
        from eclatement.programme_protege import ecrire_programme, empreinte
        self.simple()
        archive = self.base/'archive'
        extraire_projet(self.source, archive)
        description = json.loads((archive/'dependances.json').read_text())
        description['execution'] = {'module': 'principal', 'flask': False, 'commandes': [], 'ressources': []}
        self.client.mkdir()
        for relatif in TECHNIQUES_HISTORIQUES:
            cible = self.client/relatif
            cible.parent.mkdir(parents=True, exist_ok=True)
            cible.write_text('# Ressource technique factice de paquet historique.\n')
        inventaire = {r: empreinte(self.client/r) for r in TECHNIQUES_HISTORIQUES}
        fragments = {i['fichier']: (archive/i['fichier']).read_bytes() for i in description['composantes'].values()}
        cle, signature = secrets.token_bytes(32), Ed25519PrivateKey.generate()
        ecrire_programme(self.client/'.eclatement', description, fragments, inventaire,
                         {p.name: {'mode':'eclate'} for p in self.source.iterdir()}, cle, signature.private_bytes_raw())
        self.editeur.mkdir()
        self.publique.write_bytes(signature.public_key().public_bytes_raw())
        index = json.loads((self.client/'.eclatement/index.json').read_bytes())
        self.coffre.ajouter(index['paquet_id'], cle)
        with self.ouvrir() as (moteur, paquet, config):
            self.assertNotIsInstance(moteur, MoteurChaine)
        self.assertEqual(self.resultat(), '11\n')
        self.assertFalse(controler(self.client, self.publique, self.coffre)['orchestration'])

    def test_renouvellement_durant_appel_long_conserve_retour_valide(self):
        from eclatement.gestion_cles import GestionnaireCles
        maintenant = [1000]
        gestionnaire = GestionnaireCles(horloge=lambda: maintenant[0], automatique=False)
        self.simple()
        self.exporter()
        from eclatement.chainage import ChainesExecution
        with self.ouvrir() as (moteur, paquet, config):
            moteur.chaines.fermer()
            moteur.chaines = ChainesExecution(set(moteur.elements) | {'module:'+n for n in moteur.modules}, gestionnaire)
            module = importlib.import_module('fonctions')
            with moteur.chaines.etape('module:fonctions', 'module'):
                maintenant[0] += 4000
                self.assertEqual(module.B(), 10)
            self.assertEqual(gestionnaire.bilan()['autorisations_en_cours'], 0)
            self.assertGreater(gestionnaire.bilan()['renouvellements'], 0)
