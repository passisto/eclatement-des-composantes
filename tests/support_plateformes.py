"""Contrôles de permissions adaptés à l'OS ; aucun affaiblissement en faux chmod Windows."""
import ctypes
import os
import re


def assert_prive(test, chemin, mode):
    if os.name != 'nt':
        test.assertEqual(chemin.stat().st_mode & 0o777, mode)
        return
    advapi=ctypes.WinDLL('Advapi32.dll',use_last_error=True)
    kernel=ctypes.WinDLL('Kernel32.dll',use_last_error=True)
    advapi.GetFileSecurityW.argtypes=[ctypes.c_wchar_p,ctypes.c_uint32,ctypes.c_void_p,ctypes.c_uint32,ctypes.POINTER(ctypes.c_uint32)]
    advapi.GetFileSecurityW.restype=ctypes.c_int
    advapi.ConvertSecurityDescriptorToStringSecurityDescriptorW.argtypes=[ctypes.c_void_p,ctypes.c_uint32,ctypes.c_uint32,ctypes.POINTER(ctypes.c_wchar_p),ctypes.c_void_p]
    advapi.ConvertSecurityDescriptorToStringSecurityDescriptorW.restype=ctypes.c_int
    kernel.LocalFree.argtypes=[ctypes.c_void_p];kernel.LocalFree.restype=ctypes.c_void_p
    taille=ctypes.c_uint32()
    advapi.GetFileSecurityW(str(chemin),4,None,0,ctypes.byref(taille))
    test.assertGreater(taille.value,0)
    tampon=ctypes.create_string_buffer(taille.value)
    test.assertTrue(advapi.GetFileSecurityW(str(chemin),4,tampon,taille,ctypes.byref(taille)))
    texte=ctypes.c_wchar_p()
    test.assertTrue(advapi.ConvertSecurityDescriptorToStringSecurityDescriptorW(tampon,1,4,ctypes.byref(texte),None))
    try:
        ace=[a.split(';') for a in re.findall(r'\(([^)]*)\)',texte.value)]
        test.assertTrue(ace)
        test.assertTrue(all(a[0]=='A' and a[-1] in {'SY','OW','S-1-5-18','S-1-3-4'} for a in ace))
    finally:
        kernel.LocalFree(texte)


def creer_lien(test, lien, cible, target_is_directory=False):
    try:
        lien.symlink_to(cible,target_is_directory=target_is_directory)
    except OSError as erreur:
        if os.name=='nt' and getattr(erreur,'winerror',None)==1314:
            test.skipTest('Windows requiert le mode développeur ou le privilège de création de liens symboliques.')
        raise
