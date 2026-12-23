# Copie conforme, agrémentée d'un commentaire qui doit être ignoré.
def tri_bulles(valeurs):
    n = len(valeurs)
    for i in range(n):
        for j in range(0, n - i - 1):
            if valeurs[j] > valeurs[j + 1]:
                temp = valeurs[j]
                valeurs[j] = valeurs[j + 1]
                valeurs[j + 1] = temp
    return valeurs
