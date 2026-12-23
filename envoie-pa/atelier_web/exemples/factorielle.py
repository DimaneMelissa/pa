def factorielle(n):
    resultat = 1
    for i in range(2, n + 1):
        resultat = resultat * i
    return resultat
