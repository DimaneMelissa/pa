# Sillage

**Atelier d'empreintes de similarité entre codes sources** — projet autonome,
distinct de l'application Tkinter présente à la racine du dépôt.

Sillage compare un fichier de référence à un lot de candidats au moyen d'un
**pipeline à stratégies remplaçables** (« lentilles ») et propose une
**interface web locale en quatre étapes** (Corpus → Lentille → Exploration →
Rapport), servie par la bibliothèque standard Python sur `127.0.0.1`.

> **Mise en garde éthique** : un score élevé ne prouve pas un plagiat : il
> signale une ressemblance à vérifier par une personne, au regard des
> consignes, du contexte et des sources de chaque travail. Cette mention est
> affichée dans l'interface, la ligne de commande et tous les exports.

## Prérequis

- Python 3.10 ou plus récent (testé avec Python 3.13).
- **Aucune dépendance externe** : ni Flask, ni NumPy, ni Pygments, ni Tkinter
  ne sont nécessaires.

## Installation et lancement

Depuis `C:\projet-PA` :

```powershell
# Interface web locale (assistant en 4 étapes)
python -m sillage web --port 8765 --ouvrir

# Ligne de commande : comparaison directe
python -m sillage analyser --ref sillage/exemples/tri_bulles_ref.py `
  --cands sillage/exemples --lentille graphe --format table

# Export d'un rapport HTML
python -m sillage analyser --ref sillage/exemples/tri_bulles_ref.py `
  --cands sillage/exemples --lentille texte --format html --sortie rapport.html

# Afficher le corpus de démonstration
python -m sillage exemples

# Démonstration et vérifications automatiques
python -m sillage.demonstration
```

L'assistant web peut aussi être lancé depuis le dossier `sillage` avec
`python -m sillage web` si `C:\projet-PA` est dans `PYTHONPATH`.

## Langages pris en charge

| Extension | Langage |
| --- | --- |
| `.py`, `.pyw` | Python |
| `.java` | Java |
| `.c`, `.h` | C |
| `.js`, `.mjs`, `.cjs`, `.jsx` | JavaScript |
| `.cpp`, `.cc`, `.cxx`, `.hpp` | C++ (optionnel) |

Les fichiers vides, binaires, à extension inconnue ou dans un encodage non
reconnu (UTF-8 / UTF-8-BOM / Windows-1252) sont signalés explicitement
sans interrompre l'analyse du reste du lot.

## Les trois lentilles

| Lentille | Principe | Point fort |
| --- | --- | --- |
| `texte` | TF-IDF + cosinus sur shingles de caractères | Détecte les copies quasi littérales, y compris entre langages proches |
| `signature` | MinHash + LSH sur shingles de jetons bruts, forme morphologique, Rabin-Karp | Repère les segments de code identiques et les renommages légers |
| `graphe` | Graphe de flot de contrôle + noyau 1-WL + métriques logicielles | Insensible aux noms de variables et adapté au inter-langages |

Chaque diagnostic fournit un **score en %**, des **sous-scores**, une
**explication en français**, une **carte de chaleur** (fenêtre de référence ×
fenêtre du candidat), une **liste de zones ressemblantes** et une
**comparaison intégrée** (panneau unique surligné, sans vue à deux panneaux
synchronisés).

## Arborescence

```text
sillage/
├── __init__.py             # métadonnées et avertissement éthique
├── __main__.py             # point d'entrée `python -m sillage`
├── console.py              # CLI (web / analyser / exemples)
├── domaine.py              # objets de valeurs (Document, Diagnostic, Rapport)
├── ingest.py               # dépôt de fichiers, encodages, corpus
├── lexing.py               # tokenisation brute sans normalisation ID/NUM/STR
├── moteur.py               # service d'orchestration des lentilles
├── export.py               # sérialisation JSON / CSV / HTML
├── serveur.py              # serveur HTTP local + API JSON
├── demonstration.py        # script de démonstration et de vérification
├── lentilles/
│   ├── __init__.py         # registre des stratégies
│   ├── outils.py           # fenêtres de lignes et cartes de chaleur
│   ├── texte.py            # TF-IDF + cosinus
│   ├── signature.py        # MinHash + LSH + Rabin-Karp
│   └── graphe.py           # CFG + noyau 1-WL + métriques
├── ui/
│   ├── index.html          # assistant 4 étapes
│   ├── style.css           # thème papier / encre / teal / terre
│   └── app.js              # interaction et rendu des résultats
└── exemples/               # 9 fichiers de démonstration multi-langages
```

## API locale (pour information)

| Méthode | Route | Rôle |
| --- | --- | --- |
| `GET` | `/`, `/static/<nom>` | Interface |
| `GET` | `/api/lentilles` | Catalogue des lentilles et paramètres |
| `GET` | `/api/exemples` | Corpus de démonstration |
| `POST` | `/api/analyse` | `{reference, candidats, lentille, parametres}` → `{rapport}` |
| `POST` | `/api/export` | `{rapport, format}` → fichier JSON/CSV/HTML |

Tout reste sur la boucle locale `127.0.0.1` ; aucune donnée ne quitte la
machine.

Voir [`TECHNIQUE.md`](TECHNIQUE.md) pour les algorithmes, les formules de
score et les limites.
