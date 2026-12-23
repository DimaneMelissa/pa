"""Factorielle récursive — référence du jeu « modifiés »."""


def factorial(n):
    if n <= 1:
        return 1
    return n * factorial(n - 1)
