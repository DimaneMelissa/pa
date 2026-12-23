# Jeux d'échantillons

Ces fichiers servent à valider le détecteur, à illustrer les trois niveaux et à
reproduire les résultats de `evaluate.py`. Ils sont volontairement courts et
lisibles, écrits en **UTF-8**.

> Les scores ci-dessous sont des mesures sur ces échantillons précis. Ils ne
> constituent pas des seuils universels.

---

## 1. Arborescence

```
samples/
├── identical/                  # copies exactes, une paire par algorithme
│   ├── bubble_sort_ref.py
│   ├── bubble_sort_copy.py
│   ├── fibonacci_ref.py
│   ├── fibonacci_copy.py
│   ├── binary_search_ref.py
│   ├── binary_search_copy.py
│   ├── factorial_ref.py
│   └── factorial_copy.py
├── modified/                   # même algorithme, code remanié
│   ├── bubble_sort_ref.py
│   ├── bubble_sort_modified.py
│   ├── fibonacci_ref.py
│   ├── fibonacci_modified.py
│   ├── binary_search_ref.py
│   ├── binary_search_modified.py
│   ├── factorial_ref.py
│   └── factorial_modified.py
├── unrelated/                  # algorithmes sans relation avec le tri à bulles
│   ├── bubble_sort_ref.py
│   ├── fibonacci.py
│   ├── binary_search.py
│   └── factorial.py
└── cross_language/             # même algorithme en Python, Java, C, JavaScript
    ├── bubble_sort/
    │   ├── bubble_sort.py
    │   ├── BubbleSort.java
    │   ├── bubble_sort.c
    │   └── bubble_sort.js
    ├── fibonacci/
    │   ├── fibonacci.py
    │   ├── Fibonacci.java
    │   ├── fibonacci.c
    │   └── fibonacci.js
    ├── binary_search/
    │   ├── binary_search.py
    │   ├── BinarySearch.java
    │   ├── binary_search.c
    │   └── binary_search.js
    └── factorial/
        ├── factorial.py
        ├── Factorial.java
        ├── factorial.c
        └── factorial.js
```

---

## 2. Algorithmes

| Algorithme | Principe | Structures dominantes |
|---|---|---|
| **Tri à bulles** (`bubble_sort`) | compare et échange les voisins, double boucle | 2 boucles imbriquées, 1 condition, accès indexés, appels |
| **Fibonacci** (`fibonacci`) | version itérative avec deux accumulateurs | 1 condition, 1 boucle, affectations, additions |
| **Recherche binaire** (`binary_search`) | divise l'intervalle de recherche | 1 boucle `while`, conditions imbriquées, accès indexés |
| **Factorielle** (`factorial`) | récursion | 1 condition, appel récursif, multiplication |

Le jeu `unrelated/` ne signifie pas « fichiers sans rapport entre eux » : il
contient trois algorithmes **sans relation avec le tri à bulles**, utilisés
comme référence négative face à `unrelated/bubble_sort_ref.py`.

---

## 3. Catégories et objectifs

### 3.1 `identical/` — copies exactes

Chaque paire `*_ref.py` / `*_copy.py` a le même contenu (aux fins de ligne
près). Attendu : **100 % aux trois niveaux**, avec un fragment couvrant tout le
fichier.

### 3.2 `modified/` — versions remaniées

| Algorithme | Modifications |
|---|---|
| Tri à bulles | fonctions et variables renommées, fonctions réordonnées, `swap` → `exchange` |
| Fibonacci | fonction et variables renommées, lignes vides et commentaires ajoutés |
| Recherche binaire | fonction et variables renommées, commentaires et espacement modifiés |
| Factorielle | fonction et paramètre renommés, appel récursif mis à jour |

Ces versions tester la robustesse au **renommage** et au **reformatage**. Le
niveau 1 chute, les niveaux 2 et 3 restent élevés.

### 3.3 `unrelated/` — algorithmes sans relation

Référence : `bubble_sort_ref.py`. Candidats : Fibonacci, recherche binaire,
factorielle. Attendu : scores faibles, mais non nuls, car tous partagent des
boucles, des conditions et des affectations.

### 3.4 `cross_language/` — même algorithme, autres langages

Chaque dossier contient une implémentation Python et ses équivalents Java, C
et JavaScript. Les versions Java et C incluent un `main` de démonstration :

- au niveau 2, `main` est filtré de l'appariement des fonctions ;
- au niveau 3, `main` est **entièrement ignoré** dans l'AST abstrait.

Attendu : niveau 1 et 2 faibles (syntaxes différentes), niveau 3 élevé pour un
même algorithme et faible pour des algorithmes différents.

---

## 4. Résultats observés

Moyennes par catégorie (pourcentages, min–max entre parenthèses) :

| Catégorie | Paires | Niveau 1 | Niveau 2 | Niveau 3 |
|---|---:|---|---|---|
| Copies identiques | 4 | 100,00 | 100,00 | 100,00 |
| Versions modifiées | 4 | 14,98 (7,66–23,11) | 98,01 (95,41–99,38) | 97,02 (89,79–99,69) |
| Sans relation, même langage | 3 | 7,62 (6,88–8,06) | 17,49 (9,63–22,31) | 20,56 (11,37–29,62) |
| Inter-langages, même algorithme | 12 | 14,03 (8,16–23,60) | 22,97 (10,54–37,86) | 91,20 (76,26–100,00) |
| Inter-langages, algorithmes différents | 4 | 4,31 (3,55–5,96) | 2,97 (1,17–5,26) | 17,25 (12,85–20,83) |

Détail inter-langages, niveau 3 :

| Algorithme | Java | C | JavaScript |
|---|---:|---:|---:|
| Tri à bulles | 91,36 | 79,66 | 91,36 |
| Fibonacci | 100,00 | 100,00 | 100,00 |
| Recherche binaire | 78,26 | 77,51 | 76,26 |
| Factorielle | 100,00 | 100,00 | 100,00 |

Détail des versions modifiées :

| Algorithme | Niveau 1 | Niveau 2 | Niveau 3 |
|---|---:|---:|---:|
| Tri à bulles | 7,66 | 95,41 | 89,79 |
| Fibonacci | 8,54 | 99,38 | 99,69 |
| Recherche binaire | 20,62 | 98,38 | 99,17 |
| Factorielle | 23,11 | 98,85 | 99,43 |

Le tri à bulles modifié obtient le score structurel le plus bas (89,79 %)
parce que l'ordre des fonctions est inversé et que `swap` devient `exchange` :
l'appariement des fonctions reste correct, mais la séquence globale diffère
davantage.

---

## 5. Reproduire les mesures

```powershell
# Depuis la racine du projet, avec le paquet installé ou PYTHONPATH=src
python scripts/evaluate.py
python scripts/calibrate.py

# Une paire précise
code-similarity --ref samples/modified/factorial_ref.py `
                --cands samples/modified/factorial_modified.py --level 3

# Toutes les implémentations d'un algorithme
code-similarity --ref samples/cross_language/fibonacci/fibonacci.py `
                --cands samples/cross_language/fibonacci/ --level 3
```

Les résultats complets sont écrits dans :

- `reports/evaluation_matrix.csv` ;
- `reports/evaluation_summary.csv` ;
- `reports/evaluation_details.csv`.

---

## 6. Ajouter un échantillon

1. Choisir une catégorie (`identical`, `modified`, `unrelated` ou
   `cross_language/<algorithme>/`).
2. Respecter les conventions de nommage : `*_ref.py`, `*_copy.py`,
   `*_modified.py`, ou `<algorithme>.<ext>`.
3. Écrire en UTF-8 et rester sur des algorithmes courts (quelques dizaines de
   lignes) pour que les scores restent interprétables.
4. Si la paire doit entrer dans l'évaluation automatique, l'ajouter à
   `scripts/evaluate.py` (fonction `build_cases`) et, si nécessaire, à
   `EXPECTATIONS`.
5. Relancer `python scripts/evaluate.py`.

Pour un nouveau langage, il faut aussi ajouter la grammaire tree-sitter, les
extensions et les heuristiques de détection dans
`src/similarity/languages.py`, puis les correspondances de nœuds dans
`src/similarity/level3_structure.py`.
