"""Construction locale du moteur avec Nuitka ; aucun faux exécutable d'un autre OS."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from .contrats import ErreurSecurite, json_strict, octets_json
from .plateformes import cible_locale, verifier_cible_document
from .programme_protege import empreinte
from .protection import MAX_INDEX, chemin_interne, lire_limite
from .publication import publier


class CompilationError(ErreurSecurite):
    def __init__(self, code, journal=None):
        super().__init__(code)
        self.journal = journal


def verifier_job(dossier, verification):
    dossier, verification = Path(dossier).resolve(), Path(verification).resolve()
    if verification.is_relative_to(dossier):
        raise ErreurSecurite('CLES_DANS_PAQUET_INTERDITES')
    publique = lire_limite(verification, 32)
    brut = lire_limite(dossier/'construction.json', MAX_INDEX)
    try:
        Ed25519PublicKey.from_public_bytes(publique).verify(lire_limite(dossier/'construction.sig', 64), brut)
    except (InvalidSignature, ValueError):
        raise ErreurSecurite('SIGNATURE_INVALIDE') from None
    job = json_strict(brut)
    if (type(job) is not dict or job.get('format') != 1
            or job.get('mode') != 'moteur_compile_fragments_chiffres'
            or type(job.get('inventaire_application')) is not dict):
        raise ErreurSecurite('PAQUET_INVALIDE')
    cible = verifier_cible_document(job['cible'])
    if cible != cible_locale():
        raise ErreurSecurite('ENVIRONNEMENT_CONSTRUCTION_ABSENT')
    if job.get('python') != list(sys.version_info[:2]):
        raise ErreurSecurite('VERSION_INVALIDE')
    application = dossier/'application'
    for relatif, attendu in job['inventaire_application'].items():
        p = chemin_interne(application, relatif)
        if (application/relatif).is_symlink() or not p.is_file() or empreinte(p) != attendu:
            raise ErreurSecurite('OBJET_ALTERE')
    reels = {p.relative_to(application).as_posix() for p in application.rglob('*') if p.is_file()}
    if reels != set(job['inventaire_application']) or any(p.is_symlink() for p in application.rglob('*')):
        raise ErreurSecurite('DISTRIBUTION_CONTENU_INTERDIT')
    return job, publique


def commande_nuitka(entree, sortie, executable, python=None):
    return [python or sys.executable, '-m', 'nuitka', '--mode=standalone', '--disable-ccache',
            '--python-flag=isolated', '--python-flag=no_site', '--jobs=2',
            '--include-package=cryptography', '--include-package=cffi',
            '--output-dir=' + str(sortie), '--output-filename=' + executable,
            '--include-package=_support_protege', str(entree)]


def compiler_job(dossier, sortie, verification, cle_signature, journal, python=None):
    dossier, sortie, journal = Path(dossier).resolve(), Path(sortie).absolute(), Path(journal).absolute()
    job, publique = verifier_job(dossier, verification)
    python = python_construction(python)
    inclusions = dependances_construction(python, job.get('imports_externes', job.get('imports_tiers', [])))
    if sortie.exists() or not sortie.parent.is_dir() or sortie.resolve().is_relative_to(dossier):
        raise ErreurSecurite('DESTINATION_INVALIDE')
    if journal.exists() or not journal.parent.is_dir() or journal.resolve().is_relative_to(sortie.resolve()):
        raise ErreurSecurite('DESTINATION_INVALIDE')
    privee = Ed25519PrivateKey.from_private_bytes(lire_limite(Path(cle_signature), 32))
    if privee.public_key().public_bytes_raw() != publique:
        raise ErreurSecurite('CLE_INVALIDE')
    application = dossier/'application'
    executable = 'application.exe' if job['cible']['os'] == 'windows' else 'application.bin'
    with tempfile.TemporaryDirectory(prefix='.compilation-', dir=sortie.parent) as temporaire:
        travail = Path(temporaire).resolve()
        entree = travail/'source'
        shutil.copytree(application, entree)
        commande = commande_nuitka(entree/'lancer.py', travail/'build', executable, python)
        commande[-1:-1] = inclusions
        # Le journal est externe à la distribution et créé sans écrasement.
        with journal.open('xb') as log:
            resultat = subprocess.run(commande, cwd=entree, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, check=False)
        if resultat.returncode:
            raise CompilationError('COMPILATION_ECHOUEE', str(journal))
        resultat = travail/'build/lancer.dist'
        if not (resultat/executable).is_file():
            raise CompilationError('COMPILATION_ECHOUEE', str(journal))
        # Les ressources restent à leur place ; les .py du moteur ne sont pas livrés.
        for relatif in job['inventaire_application']:
            if relatif == 'lancer.py' or relatif.startswith('_support_protege/'):
                continue
            p = resultat/relatif
            p.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(application/relatif, p)
        notice = resultat/'README_UTILISATION.md'
        texte_notice = notice.read_text().replace('python lancer.py', './'+executable)
        texte_notice = texte_notice.replace(
            'Installer les dépendances de l’application et de requirements_moteur.txt dans un\n'
            'Python compatible. Aucun environnement ni secret n’est livré dans ce dossier.',
            'Le Python et les bibliothèques nécessaires sont embarqués dans cette livraison native.\n'
            'Ne pas installer les requirements pour la lancer. Les secrets restent au coffre du poste.')
        notice.write_text(texte_notice, encoding='utf-8')
        # Vérifier à nouveau avant de signer : le compilateur n'autorise pas un changement de source.
        verifier_job(dossier, verification)
        inventaire = {p.relative_to(resultat).as_posix(): empreinte(p) for p in resultat.rglob('*')
                      if p.is_file() and not p.relative_to(resultat).as_posix().startswith('.eclatement/')}
        manifeste = {'format': 1, 'index_sha256': empreinte(resultat/'.eclatement/index.json'),
                     'inventaire': inventaire, 'cible': job['cible'], 'compilation': 'moteur_uniquement'}
        brut = octets_json(manifeste)
        (resultat/'natif.json').write_bytes(brut)
        (resultat/'natif.sig').write_bytes(privee.sign(brut))
        publier(resultat, sortie)
    return {'sortie': str(sortie), 'cible': job['cible'], 'executable': executable,
            'moteur_compile': True, 'metier_compile': False, 'signature_systeme': 'non_configuree',
            'tests_fonctionnels_cible': 'a_effectuer', 'journal': str(journal)}


def python_construction(python=None):
    import json
    if python is None and '__compiled__' in globals():
        raise ErreurSecurite('OUTIL_COMPILATION_ABSENT')
    # Conserver le chemin du venv : résoudre son lien symbolique perdrait pyvenv.cfg.
    python = str(Path(python).absolute()) if python else sys.executable
    code = ('import json,sys,sysconfig,platform,nuitka;'
            'p=sysconfig.get_platform().lower();a=platform.machine().lower();'
            'a=("x86_64" if "amd64" in p else "arm64" if "arm64" in p else a) if sys.platform=="win32" else a;'
            'print(json.dumps({"python":list(sys.version_info[:2]),"os":sys.platform,"architecture":a}))')
    try:
        r = subprocess.run([python, '-I', '-c', code], capture_output=True, text=True, timeout=15, check=False)
        if r.returncode:
            raise ErreurSecurite('OUTIL_COMPILATION_ABSENT')
        infos = json.loads(r.stdout)
        if infos['python'] != list(sys.version_info[:2]):
            raise ErreurSecurite('VERSION_INVALIDE')
        architecture = {'aarch64':'arm64','amd64':'x86_64'}.get(infos['architecture'],infos['architecture'])
        if infos['os'] != sys.platform or architecture != cible_locale().architecture:
            raise ErreurSecurite('ENVIRONNEMENT_CONSTRUCTION_ABSENT')
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
        raise ErreurSecurite('OUTIL_COMPILATION_ABSENT') from None
    return python


def compiler_maitre(sortie, journal, python=None):
    from .modeles import source_moteur
    python = python_construction(python)
    sortie, journal = Path(sortie).absolute(), Path(journal).absolute()
    if sortie.exists() or journal.exists() or not sortie.parent.is_dir() or not journal.parent.is_dir():
        raise ErreurSecurite('DESTINATION_INVALIDE')
    with tempfile.TemporaryDirectory(prefix='.maitre-', dir=sortie.parent) as temporaire:
        base = Path(temporaire).resolve()
        source = base/'sources'
        source.mkdir()
        paquet = source/'eclatement'
        paquet.mkdir()
        # En version compilée, les modèles embarqués rendent la fabrication autonome.
        origine = Path(__file__).parent
        origine = origine if (origine/'__main__.py').is_file() else origine.parent/'_sources_moteur'
        for p in origine.glob('*.py'):
            shutil.copy2(p, paquet/p.name)
        (source/'maitre.py').write_text('from eclatement.__main__ import main\nmain()\n')
        executable = 'eclatement.exe' if sys.platform == 'win32' else 'eclatement.bin'
        commande = commande_nuitka(source/'maitre.py', base/'build', executable, python)
        commande = [a for a in commande if a != '--include-package=_support_protege']
        commande.insert(-1, '--include-package=eclatement')
        with journal.open('xb') as log:
            r = subprocess.run(commande, cwd=source, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, check=False)
        resultat = base/'build/maitre.dist'
        if r.returncode or not (resultat/executable).is_file():
            raise CompilationError('COMPILATION_ECHOUEE', str(journal))
        modeles = resultat/'_sources_moteur'
        shutil.copytree(paquet, modeles)
        shutil.copy2(Path(__file__).resolve().parents[1]/'requirements.txt', resultat/'requirements.txt')
        publier(resultat, sortie)
    return {'sortie': str(sortie), 'executable': executable, 'cible': cible_locale().document(),
            'modeles_export_embarques': True, 'signature_systeme': 'non_configuree'}


def dependances_construction(python, modules):
    """Inclure aussi la bibliothèque standard importée depuis les fragments chiffrés.

    Seules les racines d'imports statiques authentifiées sont acceptées. La sonde
    isolée repère paquets/modules sans importer le code métier ni installer quoi que ce soit.
    """
    import json
    import re
    if type(modules) is not list or any(type(m) is not str or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',m) for m in modules):
        raise ErreurSecurite('PAQUET_INVALIDE')
    code = ("import importlib.util,json,sys\n"
            "resultat={}\n"
            "for nom in sys.argv[1:]:\n"
            " spec=importlib.util.find_spec(nom)\n"
            " resultat[nom]=None if spec is None else ('builtin' if spec.origin=='built-in' else 'package' if spec.submodule_search_locations is not None else 'module')\n"
            "print(json.dumps(resultat))")
    try:
        r = subprocess.run([python,'-I','-c',code,*sorted(set(modules))],capture_output=True,text=True,timeout=15)
        infos = json.loads(r.stdout) if r.returncode == 0 else None
    except (OSError, ValueError, subprocess.TimeoutExpired):
        raise ErreurSecurite('DEPENDANCE_CONSTRUCTION_ABSENTE') from None
    if (type(infos) is not dict or set(infos) != set(modules)
            or any(v not in {'builtin', 'module', 'package'} for v in infos.values())):
        raise ErreurSecurite('DEPENDANCE_CONSTRUCTION_ABSENTE')
    return ['--include-' + infos[n] + '=' + n for n in sorted(infos) if infos[n] != 'builtin']
