"""Journal en mémoire : décorateur, générateur, with et try/finally."""

from contextlib import contextmanager


@contextmanager
def operation(evenements, identifiant):
    evenements.append(f"debut:{identifiant}")
    try:
        yield
    except Exception:
        evenements.append(f"erreur:{identifiant}")
        raise
    finally:
        evenements.append(f"fin:{identifiant}")
