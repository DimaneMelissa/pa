# Recherche dichotomique : variables renommées, commentaires et espaces changés
def find_index(items, wanted):
    left = 0
    right = len(items) - 1

    while left <= right:
        pivot = (left + right) // 2

        if items[pivot] == wanted:
            return pivot
        elif items[pivot] < wanted:
            left = pivot + 1
        else:
            right = pivot - 1

    return -1
