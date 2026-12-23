"""Algorithme sans relation avec le tri à bulles : factorielle."""


def factorial(n):
    if n <= 1:
        return 1
    return n * factorial(n - 1)
