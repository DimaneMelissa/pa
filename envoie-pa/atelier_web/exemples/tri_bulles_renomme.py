# Même tri, avec des identifiants différents et une mise en forme autre.
def trier_par_echanges(tableau):
    taille = len(tableau)
    for passe in range(taille):
        for position in range(0, taille - passe - 1):
            if tableau[position] > tableau[position + 1]:
                intermediaire = tableau[position]
                tableau[position] = tableau[position + 1]
                tableau[position + 1] = intermediaire
    return tableau
