def choisir(condition):
    if condition:
        return branche_b() + 1
    return branche_c() + 1


def branche_b():
    return 10


def branche_c():
    return 20
