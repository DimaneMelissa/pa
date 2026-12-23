# Factorielle : fonction renommée et appels mis à jour (même algorithme)


def compute_factorial(value):
    if value <= 1:
        return 1

    return value * compute_factorial(value - 1)
