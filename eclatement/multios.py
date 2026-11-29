"""Une sortie par cible, après validation distincte des avertissements de chacune."""
from pathlib import Path
import tempfile

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from .compatibilite import analyser_compatibilite
from .contrats import ErreurSecurite, octets_json
from .export_securise import exporter, _emplacements, _ecrire_prive, _ressources
from .programme_protege import empreinte
from .publication import publier
from .trousseau import coffre_systeme


class AvertissementsAValider(ErreurSecurite):
    def __init__(self, rapport):
        super().__init__('AVERTISSEMENTS_A_VALIDER')
        self.rapport = rapport


class CoffreSuivi:
    """Retirer uniquement les entrées insérées par cette opération en cas d'échec."""
    def __init__(self, coffre):
        self.coffre, self.inscrits = coffre, []

    def ajouter(self, identifiant, cle):
        self.coffre.ajouter(identifiant, cle)
        self.inscrits.append(identifiant)

    def lire(self, identifiant):
        return self.coffre.lire(identifiant)

    def supprimer(self, identifiant):
        resultat = self.coffre.supprimer(identifiant)
        if identifiant in self.inscrits:
            self.inscrits.remove(identifiant)
        return resultat

    def annuler(self):
        erreurs = []
        for identifiant in list(reversed(self.inscrits)):
            try:
                self.supprimer(identifiant)
            except Exception:
                erreurs.append(identifiant)
        if erreurs:
            raise ErreurSecurite('NETTOYAGE_TROUSSEAU_INCOMPLET')


def fabriquer_multios(source, sortie, editeur, module, cibles, validations=(),
                      ressources=(), exclusions=(), flask=False, commandes=(),
                      groupes=None, cle_unique=False, trousseau=None, empreinte_validee=None):
    source, sortie, editeur = Path(source).resolve(), Path(sortie).absolute(), Path(editeur).resolve()
    _emplacements(source, sortie, editeur)
    rapport = analyser_compatibilite(source, cibles, exclusions)
    if empreinte_validee is not None and rapport['empreinte_sources'] != empreinte_validee:
        raise ErreurSecurite('SOURCE_NON_PROTEGEABLE')
    connus = {c.identifiant for c in cibles}
    if not set(validations) <= connus:
        raise ErreurSecurite('CIBLE_INVALIDE')
    if any(c['avertissements'] and c['identifiant'] not in validations for c in rapport['cibles']):
        raise AvertissementsAValider(rapport)
    ressources_initiales = _ressources(source, ressources)
    coffre = CoffreSuivi(trousseau if trousseau is not None else coffre_systeme(editeur=True))
    editeur_publie = False
    attendus_prives = {}
    try:
        with tempfile.TemporaryDirectory(prefix='.multi-os-', dir=sortie.parent) as tmp, tempfile.TemporaryDirectory(prefix='.editeur-multi-', dir=editeur.parent) as prive:
            travail, identites = Path(tmp).resolve()/'sorties', Path(prive).resolve()/'identites'
            travail.mkdir()
            identites.mkdir(mode=0o700)
            for cible, diagnostic in zip(cibles, rapport['cibles']):
                dossier = travail/cible.identifiant
                dossier.mkdir()
                bilan = exporter(source, dossier/'application', identites/cible.identifiant, module,
                                 ressources, exclusions, flask, commandes, trousseau=coffre,
                                 groupes=groupes, cle_unique=cle_unique, cible=cible.document(), usage_coffre="editeur")
                inventaire = {p.relative_to(dossier/'application').as_posix(): empreinte(p)
                              for p in (dossier/'application').rglob('*') if p.is_file()}
                construction = {'format': 1, 'cible': cible.document(), 'python': rapport['python_analyse'],
                                'paquet_id': bilan['paquet_id'], 'inventaire_application': inventaire,
                                'imports_tiers': bilan['imports_tiers'],
                                'imports_externes': bilan['imports_externes'],
                                'mode': 'moteur_compile_fragments_chiffres', 'tests_cible': 'non_effectues'}
                brut = octets_json(construction)
                (dossier/'construction.json').write_bytes(brut)
                cle = Ed25519PrivateKey.from_private_bytes((identites/cible.identifiant/'signature.key').read_bytes())
                (dossier/'construction.sig').write_bytes(cle.sign(brut))
                diagnostic['validation_avertissements'] = cible.identifiant in validations
                diagnostic['decomposition'] = 'effectuee'
                diagnostic['construction_native'] = 'a_effectuer_sur_la_cible'
                diagnostic['activation'] = 'requise_sur_le_poste_final'
                diagnostic['application'] = cible.identifiant + '/application'
            if (analyser_compatibilite(source, cibles, exclusions)['empreinte_sources'] != rapport['empreinte_sources']
                    or _ressources(source, ressources) != ressources_initiales):
                raise ErreurSecurite('SOURCE_NON_PROTEGEABLE')
            # Le diagnostic détaillé reste chez l'éditeur, hors des distributions.
            _ecrire_prive(identites, 'compatibilite.json', octets_json(rapport))
            bilan_public = {'format': 1, 'cibles': [{k: c[k] for k in (
                'identifiant', 'decomposition', 'construction_native', 'tests_cible', 'activation', 'application')}
                for c in rapport['cibles']], 'compatibilite_certifiee': False}
            (travail/'bilan.json').write_bytes(octets_json(bilan_public))
            attendus_prives = {p.relative_to(identites).as_posix(): empreinte(p) for p in identites.rglob('*') if p.is_file()}
            publier(identites, editeur)
            editeur_publie = True
            publier(travail, sortie)
    except BaseException:
        coffre.annuler()
        if editeur_publie:
            presents = {p.relative_to(editeur).as_posix(): empreinte(p) for p in editeur.rglob('*') if p.is_file() and not p.is_symlink()}
            if presents == attendus_prives:
                for p in sorted(editeur.rglob('*'), key=lambda p: len(p.parts), reverse=True):
                    if p.is_file(): p.unlink()
                    elif p.is_dir(): p.rmdir()
                editeur.rmdir()
        raise
    return {**rapport, 'sortie': str(sortie), 'editeur': str(editeur)}
