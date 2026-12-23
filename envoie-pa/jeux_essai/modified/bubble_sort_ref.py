"""Tri à bulles avec fonction d'échange — référence du jeu « modifiés »."""


def swap(values, i, j):
    temp = values[i]
    values[i] = values[j]
    values[j] = temp


def bubble_sort(values):
    n = len(values)
    for i in range(n):
        for j in range(0, n - i - 1):
            if values[j] > values[j + 1]:
                swap(values, j, j + 1)
    return values
