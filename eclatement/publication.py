"""Publication atomique d'un dossier sans remplacer même une destination vide."""

import ctypes
import errno
import os
import sys


def publier(preparation,destination):
    if os.name=='nt':
        os.rename(preparation,destination)  # Sous Windows, refuse une cible existante.
        return
    libc = ctypes.CDLL(None,use_errno=True)
    if sys.platform=='darwin':
        fonction = libc.renamex_np
        fonction.argtypes = [ctypes.c_char_p,ctypes.c_char_p,ctypes.c_uint]
        fonction.restype = ctypes.c_int
        resultat = fonction(os.fsencode(preparation),os.fsencode(destination),4)  # RENAME_EXCL
    elif sys.platform.startswith('linux') and hasattr(libc,'renameat2'):
        fonction = libc.renameat2
        fonction.argtypes = [ctypes.c_int,ctypes.c_char_p,ctypes.c_int,ctypes.c_char_p,ctypes.c_uint]
        fonction.restype = ctypes.c_int
        resultat = fonction(-100,os.fsencode(preparation),-100,os.fsencode(destination),1)  # AT_FDCWD, NOREPLACE
    else:
        raise OSError(errno.ENOTSUP,'Publication exclusive non prise en charge sur cette plateforme.')
    if resultat:
        numero = ctypes.get_errno()
        raise OSError(numero,os.strerror(numero),str(destination))
