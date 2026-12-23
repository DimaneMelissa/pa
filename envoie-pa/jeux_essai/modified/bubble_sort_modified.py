# Tri à bulles, version remaniée : noms changés, fonctions réordonnées.
# Le comportement et l'algorithme sont identiques au fichier de référence.


def sort_values(data):
    size = len(data)
    for outer in range(size):
        for inner in range(0, size - outer - 1):
            if data[inner] > data[inner + 1]:
                exchange(data, inner, inner + 1)
    return data


def exchange(sequence, left, right):
    temporary = sequence[left]
    sequence[left] = sequence[right]
    sequence[right] = temporary
