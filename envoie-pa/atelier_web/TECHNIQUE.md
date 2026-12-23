# Note technique — Sillage

## 1. Pourquoi ces algorithmes ?

Le projet antérieur utilise une chaîne textuelle (`SequenceMatcher`, Levenshtein
ligne à ligne, Jaccard de n-grammes, LCS), une normalisation de jetons en
catégories fixes (`ID/NUM/STR/BOOL`), du Winnowing / GST, un appariement
glouton de fonctions par Jaccard de séquences canoniques et une comparaison
d'arbres AST par Jaccard de sous-arbres ou Zhang-Shasha simplifiée.

Sillage remplace **toute cette chaîne** par trois stratégies indépendantes
implémentées comme des plugins (`Lentille`), qui ne partagent ni les sous-scores,
ni les pondérations, ni les structures de données du projet existant :

| Technique retenue | Remplace | Raison du choix |
| --- | --- | --- |
| TF-IDF + cosinus sur shingles de caractères | `SequenceMatcher`, Levenshtein, Jaccard de lignes, LCS | Mesure angulaire d'empreintes creuses : insensible à la longueur, calculable avec la bibliothèque standard |
| MinHash (Hamming sur 128 permutations) + LSH (32 bandes) | Winnowing, GST, Jaccard de sous-arbres AST | Estime la similarité de Jaccard de shingles **de jetons bruts** sans fenêtre glissante à minimum |
| Rabin-Karp (hachage roulant vérifié) | Séquence canonique + LCS, GST | Localise exactement les segments de jetons identiques en temps linéaire moyen |
| Forme morphologique (casse + classe de longueur) | Normalisation `ID/NUM/STR/BOOL`, renommage bijectif positionnel | Canal secondaire faible : tolère les renommages sans effacer la longueur ni la casse |
| CFG simplifié + noyau de graphe 1-WL | AST + Jaccard, Zhang-Shasha, regex de motifs | Compare la **topologie du flot** indépendamment des noms et de la syntaxe du langage |
| Métriques logicielles + distance euclidienne normalisée | Descripteur structurel par TV/cosinus, `LEVEL3_SCALE_FACTOR` | Profil scalaire interprétable (complexité, Halstead, profondeur, appels, densité) sans facteur d'échelle arbitraire |

*Aucune* des techniques interdites n'est importée ni réimplémentée : pas de
`difflib`, pas de Levenshtein, pas de LCS sur lignes, pas de Winnowing, pas de
GST, pas de normalisation `ID/NUM/STR`, pas de regex d'algorithmes
(bulle, PGCD, Fibonacci…), pas de pondérations héritées.

## 2. Principe de chaque lentille

### 2.1 `texte` — empreinte textuelle

1. Les commentaires sont masqués (remplacés par des espaces, sauts de ligne
   conservés) afin qu'un commentaire ajouté ne modifie pas l'empreinte.
2. Les blancs sont retirés et la chaîne est découpée en *shingles de
   caractères* de taille `shingle` (5 par défaut), comptés dans un `Counter`.
3. Un IDF lissé est calculé **sur la paire** :
   `idf(s) = ln(3 / (1 + 1_{s∈ref} + 1_{s∈cand})) + 1`, puis chaque vecteur
   est `tf(s)/Σtf · idf(s)` normalisé à la norme L2.
4. La similarité globale est le produit scalaire `cosinus_global`.
5. Le fichier est découpé en fenêtres de `fenetre` lignes avec un pas de `pas` ;
   la matrice des cosinus entre fenêtres alimente la carte de chaleur et la
   liste des zones (seuil 0,45, sans chevauchement de lignes).
6. `couverture_fenetres` = part des fenêtres de la référence dont le meilleur
   cosinus dépasse 0,40.

**Formule :** `score = 0,72 · cosinus_global + 0,28 · couverture_fenetres`.

### 2.2 `signature` — empreinte lexicale

1. `lexing.decouper` produit des jetons **bruts** (commentaires écartés,
   identifiants et littéraux conservés tels quels) avec leur numéro de ligne.
2. Des shingles ordonnés de `shingle` jetons (4 par défaut) sont hachés en
   empreintes BLAKE2b 64 bits.
3. MinHash applique `permutations` (128) fonctions universelles `(a·x+b) mod p`
   sur `p = 2⁶¹−1` ; la similarité est la part de permutations dont les deux
   minima coïncident (distance de Hamming normalisée), ce qui estime la
   similarité de Jaccard des ensembles de shingles.
4. Le LSH découpe la signature en `bandes` (32) bandes et mesure la part de
   bandes identiques.
5. Un canal indépendant applique MinHash (64 permutations) à des shingles de
   **formes morphologiques** : pour un identifiant, initiale majuscule/minuscule
   + longueur plafonnée à 9 ; pour un littéral, `#` + longueur plafonnée ; pour
   les opérateurs et ponctuations, le texte exact. Ce n'est **pas** une
   normalisation en catégories fixes.
6. Rabin-Karp indexe toutes les fenêtres de `segment` jetons de la référence
   par hachage roulant mod `p`, confirme chaque collision par comparaison
   effective, puis prolonge le segment à gauche et à droite pour obtenir des
   segments maximaux non chevauchants. `couverture_rabin_karp` = part des jetons
   de la référence couverts par ces segments.
7. La carte de chaleur compare des fenêtres de 6 lignes par MinHash (32
   permutations) ; les segments Rabin-Karp fournissent les blocs prioritaires.

**Formule :** `score = 0,50 · minhash + 0,10 · lsh + 0,20 · couverture_rabin_karp + 0,20 · forme`.

### 2.3 `graphe` — flot de contrôle et métriques

1. Le flux de jetons est découpé en instructions abstraites étiquetées dans un
   vocabulaire de 9 classes : `definition`, `affectation`, `boucle`,
   `branche`, `appel`, `declaration`, `calcul`, `retour`, `instruction`.
   L'indentation Python est convertie en niveaux entiers ; en C/Java/JS/C++,
   les blocs `{}` et les `;` délimitent les instructions, et les trois parties
   d'un `for (...)` sont fusionnées en une seule instruction de boucle.
2. Les en-têtes `definition` sont exclus du graphe (ils décrivent l'emballage
   du langage, pas l'algorithme) ; un nœud `retour` implicite ferme le flot.
3. Les arêtes sont `seq` (séquence) et `sortie` (d'un `branche`/`boucle` vers
   la première instruction de niveau d'imbrication inférieur ou égal).
4. **Noyau 1-WL** : les couleurs des deux graphes sont raffinées conjointement
   sur `tours` (3) passes à partir des étiquettes ; à chaque passe, la nouvelle
   couleur d'un sommet est le triplet `(couleur, voisins entrants triés,
   voisins sortants triés)`. Des histogrammes de couleurs sont accumulés à
   chaque tour avec un poids croissant `tour + 1` (les tours profonds portent
   la topologie), puis comparés par cosinus.
5. Sept métriques logicielles indépendantes des noms sont calculées :
   complexité cyclomatique, volume de Halstead, profondeur maximale, nombre
   d'instructions, nombre d'appels, densité d'opérateurs, diversité lexicale.
   Leur écart relatif moyen est converti en similarité euclidienne normalisée :
   `profil = 1 − √( (1/7)·Σ ((aᵢ−bᵢ)/max(aᵢ,bᵢ,1))² )`.
6. La carte de chaleur compare les couleurs 1-WL finales présentes dans chaque
   paire de fenêtres de 6 lignes ; les meilleures cellules deviennent des blocs.

**Formule :** `score = 0,60 · noyau_wl + 0,40 · profil_metriques`.

## 3. Résultats observés sur le corpus fourni

Référence : `tri_bulles_ref.py`. Scores en pourcentage.

| Candidat | `texte` | `signature` | `graphe` |
| --- | ---: | ---: | ---: |
| `tri_bulles_copie.py` (identique + commentaire) | 100,00 | 100,00 | 100,00 |
| `tri_bulles_renomme.py` (identifiants changés) | 1,50 | 5,78 | **100,00** |
| `bubble_sort.js` (inter-langages) | 75,32 | 19,28 | 95,75 |
| `TriBolles.java` (inter-langages) | 69,90 | 16,55 | 94,25 |
| `bubble_sort.c` (inter-langages) | 72,78 | 18,11 | 80,10 |
| `factorielle.py` (autre algorithme) | 2,27 | 2,73 | 47,84 |
| `recherche_binaire.py` (autre algorithme) | 14,66 | 0,31 | 41,15 |
| `pgcd.py` (autre algorithme) | 0,49 | 0,00 | 39,80 |

Lecture : aucun score ne constitue une preuve. La lentille `graphe` est faite
pour détecter un même flot de contrôle sous d'autres noms, ce qui explique
qu'un algorithme très court (`factorielle`, `pgcd`) puisse atteindre ~40–48 %
parce que son profil de métriques et son squelette de boucle sont proches.
À l'inverse, `texte` et `signature` sont volontairement sensibles aux
renommages : les combiner avec `graphe` permet de distinguer copie littérale,
copie renommée et simple parenté structurelle.

## 4. Limites connues

- `texte` et `signature` réagissent peu aux renommages ; seule la lentille
  `graphe` est conçue pour y être insensible. Aucun score unique ne suffit.
- La découpe Python par ligne fragmente les déclarations multi-lignes entre
  parenthèses ; le CFG est donc une approximation (pas de PDG ni de sémantique
  de données).
- MinHash estime la similarité de Jaccard des shingles de jetons : il mesure
  des ensembles, pas l'ordre, sauf pour le canal Rabin-Karp qui exige au moins
  `segment` jetons strictement consécutifs et identiques.
- Les fenêtres de lignes sont fixes (6 lignes, pas 3) pour la carte de chaleur ;
  elles ne s'ajustent pas aux longueurs de fonctions.
- Le serveur limite le corps d'une requête à 8 Mo et n'écoute que sur
  `127.0.0.1` : outil local mono-poste, sans authentification.
- L'analyse ne détecte pas l'équivalence sémantique (ex. `while` réécrit en
  `for` avec une structure de graphe différente).
