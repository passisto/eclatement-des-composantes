"""Exemple volontairement limité à Linux pour tester la validation des avertissements."""
import sys

if not sys.platform.startswith('linux'):
    raise RuntimeError('Cet exemple nécessite Linux.')

print('Exemple Linux fictif : aucune modification du système.')
