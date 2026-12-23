/* Sillage — assistant web en quatre étapes (sans framework, sans dépendance).
 *
 * Le navigateur ne fait que préparer les fichiers (FileReader) et afficher les
 * diagnostics renvoyés par /api/analyse. Toute la comparaison a lieu côté
 * serveur local, dans les lentilles du paquet sillage.
 */

'use strict';

const etat = {
  etape: 1,
  lentilles: [],
  exemples: [],
  parNom: new Map(),
  reference: null,        // {nom, texte}
  candidats: [],          // [{nom, texte, actif}]
  lentille: 'texte',
  parametres: {},
  rapport: null,
  indexSelectionne: 0,
  blocActif: 0,
};

const LIBELLES_PARAMETRES = {
  shingle: ['Taille des shingles', 'Nombre de caractères (texte) ou de jetons (signature)'],
  fenetre: ['Largeur de fenêtre', 'Nombre de lignes regroupées pour la carte de chaleur'],
  pas: ['Pas de glissement', 'Décalage entre deux fenêtres consécutives'],
  permutations: ['Permutations MinHash', 'Précision de l\'estimation de similarité'],
  bandes: ['Bandes LSH', 'Découpage de la signature en bandes de collision'],
  segment: ['Segment minimal', 'Nombre minimal de jetons identiques pour Rabin-Karp'],
  tours: ['Tours de raffinement', 'Profondeur du noyau de graphe 1-WL'],
};

function $(id) { return document.getElementById(id); }

function echapper(texte) {
  return String(texte ?? '').replace(/[&<>"']/g, (c) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[c]));
}

let minuteurErreur = null;
function avertir(message) {
  const bandeau = $('bandeau-erreur');
  bandeau.textContent = message;
  bandeau.hidden = false;
  clearTimeout(minuteurErreur);
  minuteurErreur = setTimeout(() => { bandeau.hidden = true; }, 6500);
}

async function requete(url, options = {}) {
  const reponse = await fetch(url, options);
  const donnees = await reponse.json().catch(() => ({}));
  if (!reponse.ok) {
    throw new Error(donnees.erreur || `Erreur HTTP ${reponse.status}`);
  }
  return donnees;
}

function lireFichier(fichier) {
  return new Promise((resoudre, rejeter) => {
    const lecteur = new FileReader();
    lecteur.onload = () => resoudre({ nom: fichier.name, texte: String(lecteur.result || '') });
    lecteur.onerror = () => rejeter(new Error(`Lecture impossible : ${fichier.name}`));
    lecteur.readAsText(fichier, 'utf-8');
  });
}

/* ------------------------------------------------------------------ *
 * Initialisation : catalogue des lentilles et corpus de démonstration *
 * ------------------------------------------------------------------ */

async function initialiser() {
  try {
    const [lentilles, exemples] = await Promise.all([
      requete('/api/lentilles'),
      requete('/api/exemples'),
    ]);
    etat.lentilles = lentilles.lentilles || [];
    etat.exemples = exemples.documents || [];
    for (const erreur of exemples.erreurs || []) avertir(erreur);
    for (const doc of etat.exemples) etat.parNom.set(doc.nom, doc);

    remplitCorpus();
    rendreLentilles();
    rendreParametres();
    rendreCandidats();
    if (etat.lentilles.length) {
      etat.lentille = etat.lentilles[0].nom;
      etat.parametres = { ...etat.lentilles[0].parametres };
    }
  } catch (exc) {
    avertir(`Initialisation impossible : ${exc.message}`);
  }
  allerEtape(1);
}

function remplitCorpus() {
  const select = $('ref-exemple');
  const catalogue = $('catalogue-exemples');
  for (const doc of etat.exemples) {
    const option = document.createElement('option');
    option.value = doc.nom;
    option.textContent = `${doc.nom} (${doc.langage})`;
    select.appendChild(option);

    const label = document.createElement('label');
    const cases = document.createElement('input');
    cases.type = 'checkbox';
    cases.value = doc.nom;
    cases.addEventListener('change', () => basculerExemple(doc, cases.checked));
    label.appendChild(cases);
    label.appendChild(document.createTextNode(doc.nom));
    const langue = document.createElement('span');
    langue.className = 'langue';
    langue.textContent = doc.langage;
    label.appendChild(langue);
    catalogue.appendChild(label);
  }
}

function selectionnerReference(doc) {
  etat.reference = { nom: doc.nom, texte: doc.texte };
  $('ref-nom').textContent = `${doc.nom} · ${doc.langage}`;
  const select = $('ref-exemple');
  select.value = etat.exemples.some((d) => d.nom === doc.nom) ? doc.nom : '';
}

function ajouterCandidats(docs, source = 'fichier') {
  for (const doc of docs) {
    if (!etat.candidats.some((c) => c.nom === doc.nom)) {
      etat.candidats.push({ nom: doc.nom, texte: doc.texte, actif: true, source });
    }
  }
  rendreCandidats();
}

function basculerExemple(doc, coche) {
  if (coche) {
    ajouterCandidats([doc], 'exemple');
    return;
  }
  // Les fichiers déposés par l'utilisateur restent dans la liste même si un
  // exemple porte le même nom : on ne retire ici que les entrées du corpus.
  etat.candidats = etat.candidats.filter(
    (c) => !(c.source === 'exemple' && c.nom === doc.nom),
  );
  synchroniserCases();
  rendreCandidats();
}

function synchroniserCases() {
  for (const cases of $('catalogue-exemples').querySelectorAll('input[type="checkbox"]')) {
    cases.checked = etat.candidats.some(
      (c) => c.source === 'exemple' && c.nom === cases.value && c.actif,
    );
  }
}

function rendreCandidats() {
  const liste = $('liste-candidats');
  liste.textContent = '';
  const actifs = etat.candidats.filter((c) => c.actif).length;
  $('nb-candidats').textContent = `${actifs} sélectionné${actifs > 1 ? 's' : ''}`;
  if (!etat.candidats.length) {
    const p = document.createElement('p');
    p.className = 'vide';
    p.textContent = 'Aucun candidat pour l\'instant.';
    liste.appendChild(p);
    synchroniserCases();
    return;
  }
  for (const cand of etat.candidats) {
    const ligne = document.createElement('div');
    ligne.className = 'puce';
    const gauche = document.createElement('label');
    const cases = document.createElement('input');
    cases.type = 'checkbox';
    cases.checked = cand.actif;
    cases.addEventListener('change', () => { cand.actif = cases.checked; rendreCandidats(); });
    gauche.appendChild(cases);
    gauche.appendChild(document.createTextNode(` ${cand.nom}`));
    const retirer = document.createElement('button');
    retirer.type = 'button';
    retirer.title = 'Retirer ce candidat';
    retirer.textContent = '×';
    retirer.addEventListener('click', () => {
      etat.candidats = etat.candidats.filter((c) => c !== cand);
      rendreCandidats();
    });
    ligne.appendChild(gauche);
    ligne.appendChild(retirer);
    liste.appendChild(ligne);
  }
  synchroniserCases();
}

/* -------------------------------------------------- *
 * Étape 2 : sélection de la lentille et des réglages *
 * -------------------------------------------------- */

function rendreLentilles() {
  const grille = $('grille-lentilles');
  grille.textContent = '';
  etat.lentilles.forEach((lentille, index) => {
    const carte = document.createElement('article');
    carte.className = 'lentille-carte' + (lentille.nom === etat.lentille ? ' selectionnee' : '');
    carte.tabIndex = 0;
    carte.innerHTML =
      `<span class="numero">LENTILLE 0${index + 1}</span>` +
      `<h3>${echapper(lentille.titre)}</h3>` +
      `<p>${echapper(lentille.description)}</p>`;
    const choisir = () => {
      etat.lentille = lentille.nom;
      etat.parametres = { ...lentille.parametres };
      rendreLentilles();
      rendreParametres();
    };
    carte.addEventListener('click', choisir);
    carte.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); choisir(); }
    });
    grille.appendChild(carte);
  });
}

function rendreParametres() {
  $('lentille-active').textContent = etat.lentille;
  const conteneur = $('champs-parametres');
  conteneur.textContent = '';
  const lentille = etat.lentilles.find((l) => l.nom === etat.lentille);
  if (!lentille) return;
  for (const [cle, defaut] of Object.entries(lentille.parametres)) {
    const [libelle, aide] = LIBELLES_PARAMETRES[cle] || [cle, ''];
    const champ = document.createElement('label');
    champ.className = 'champ';
    const titre = document.createElement('span');
    titre.textContent = libelle;
    const entree = document.createElement('input');
    entree.type = 'number';
    entree.min = '1';
    entree.value = String(etat.parametres[cle] ?? defaut);
    entree.addEventListener('change', () => {
      const valeur = Number.parseInt(entree.value, 10);
      entree.value = Number.isFinite(valeur) && valeur > 0 ? String(valeur) : String(defaut);
      etat.parametres[cle] = Number.parseInt(entree.value, 10);
    });
    const note = document.createElement('small');
    note.textContent = aide;
    champ.appendChild(titre);
    champ.appendChild(entree);
    champ.appendChild(note);
    conteneur.appendChild(champ);
  }
}

async function lancerAnalyse() {
  if (!etat.reference) { avertir('Choisissez d\'abord un fichier de référence.'); return; }
  const candidats = etat.candidats.filter((c) => c.actif);
  if (!candidats.length) { avertir('Cochez au moins un fichier candidat.'); return; }

  const bouton = $('lancer-analyse');
  bouton.disabled = true;
  $('statut-analyse').textContent = 'Analyse en cours…';
  try {
    const resultat = await requete('/api/analyse', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        reference: etat.reference,
        candidats: candidats.map((c) => ({ nom: c.nom, texte: c.texte })),
        lentille: etat.lentille,
        parametres: etat.parametres,
      }),
    });
    etat.rapport = resultat.rapport;
    etat.indexSelectionne = 0;
    etat.blocActif = 0;
    $('statut-analyse').textContent =
      `${etat.rapport.diagnostics.length} candidat(s) comparé(s) avec la lentille « ${etat.lentille} ».`;
    rendreExploration();
    rendreResume();
    allerEtape(3);
  } catch (exc) {
    $('statut-analyse').textContent = 'Échec de l\'analyse.';
    avertir(exc.message);
  } finally {
    bouton.disabled = false;
  }
}

/* ------------------------------------------- *
 * Étape 3 : exploration d'un diagnostic       *
 * ------------------------------------------- */

function couleurChaleur(v) {
  const t = Math.max(0, Math.min(1, Number(v) || 0));
  const a = [241, 236, 225];  // papier
  const b = [15, 118, 110];   // teal
  const c = a.map((x, i) => Math.round(x + (b[i] - x) * t));
  return `rgb(${c[0]},${c[1]},${c[2]})`;
}

function rendreExploration() {
  const bande = $('onglets-candidats');
  const zone = $('contenu-exploration');
  if (!etat.rapport || !etat.rapport.diagnostics.length) {
    bande.textContent = '';
    zone.innerHTML = '<p class="vide">Lancez une analyse à l\'étape 2 pour afficher les résultats.</p>';
    return;
  }
  const diagnostics = etat.rapport.diagnostics;
  if (etat.indexSelectionne >= diagnostics.length) etat.indexSelectionne = 0;

  bande.textContent = '';
  diagnostics.forEach((d, index) => {
    const pille = document.createElement('button');
    pille.type = 'button';
    pille.className = 'pille' + (index === etat.indexSelectionne ? ' actif' : '');
    pille.innerHTML =
      `${echapper(d.nom)} <span class="pct">${d.erreur ? '—' : d.pourcentage.toFixed(1) + ' %'}</span>`;
    pille.addEventListener('click', () => {
      etat.indexSelectionne = index;
      etat.blocActif = 0;
      rendreExploration();
    });
    bande.appendChild(pille);
  });

  const d = diagnostics[etat.indexSelectionne];
  zone.textContent = '';
  if (d.erreur) {
    const carte = document.createElement('article');
    carte.className = 'carte';
    carte.innerHTML = `<h3>${echapper(d.nom)}</h3><p class="garde">${echapper(d.erreur)}</p>`;
    zone.appendChild(carte);
    return;
  }

  const gauche = document.createElement('div');
  gauche.className = 'colonne-gauche';
  gauche.appendChild(carteJauge(d));
  gauche.appendChild(carteSousScores(d));

  const droite = document.createElement('div');
  droite.className = 'colonne-gauche';
  droite.appendChild(carteChaleur(d));
  droite.appendChild(carteZones(d, droite));
  droite.appendChild(carteInline(d));

  zone.appendChild(gauche);
  zone.appendChild(droite);
}

function carteJauge(d) {
  const carte = document.createElement('article');
  carte.className = 'carte';
  const rayon = 42;
  const circonference = 2 * Math.PI * rayon;
  const trait = circonference * (d.score || 0);
  carte.innerHTML =
    `<div class="carte-entete"><h3>${echapper(d.nom)}</h3>` +
    `<span class="badge">${echapper(d.langage)}</span></div>` +
    '<div class="jauge">' +
    `<svg viewBox="0 0 108 108" role="img" aria-label="Score ${d.pourcentage.toFixed(1)} pour cent">` +
    `<circle cx="54" cy="54" r="${rayon}" fill="none" stroke="#ece5d8" stroke-width="11"/>` +
    `<circle cx="54" cy="54" r="${rayon}" fill="none" stroke="#0f766e" stroke-width="11" ` +
    `stroke-dasharray="${trait.toFixed(1)} ${circonference.toFixed(1)}" ` +
    'stroke-linecap="round" transform="rotate(-90 54 54)"/>' +
    `<text x="54" y="59" text-anchor="middle" font-size="18" font-family="Georgia,serif" ` +
    `fill="#0f766e">${d.pourcentage.toFixed(1)}%</text></svg>` +
    '<div><div class="jauge-valeur">Rang ' + (d.rang || '—') + '</div>' +
    `<div class="note">${echapper(etat.rapport.lentille)} · ${d.blocs.length} zone(s)</div></div>` +
    '</div>' +
    `<p class="explication">${echapper(d.explication)}</p>`;
  return carte;
}

function carteSousScores(d) {
  const carte = document.createElement('article');
  carte.className = 'carte';
  carte.innerHTML = '<div class="carte-entete"><h3>Sous-scores</h3></div>';
  for (const [cle, valeur] of Object.entries(d.sous_scores || {})) {
    const pct = (Number(valeur) * 100).toFixed(1);
    const bloc = document.createElement('div');
    bloc.className = 'sous-score';
    bloc.innerHTML =
      `<div class="tete"><span>${echapper(cle)}</span><strong>${pct} %</strong></div>` +
      `<div class="barre"><i style="width:${pct}%"></i></div>`;
    carte.appendChild(bloc);
  }
  return carte;
}

function carteChaleur(d) {
  const carte = document.createElement('article');
  carte.className = 'carte';
  carte.innerHTML = '<div class="carte-entete"><h3>Carte de chaleur</h3>' +
    '<span class="badge">réf. ↓ / cand. →</span></div>';
  const enveloppe = document.createElement('div');
  enveloppe.className = 'carte-chaleur';
  const matrice = d.carte || [];
  if (!matrice.length || !matrice[0].length) {
    const p = document.createElement('p');
    p.className = 'vide';
    p.textContent = 'Aucune carte disponible pour ce diagnostic.';
    enveloppe.appendChild(p);
  } else {
    const grille = document.createElement('div');
    grille.className = 'grille-chaleur';
    grille.style.gridTemplateColumns = `repeat(${matrice[0].length}, 16px)`;
    for (const ligne of matrice) {
      for (const valeur of ligne) {
        const cellule = document.createElement('div');
        cellule.className = 'cellule';
        cellule.style.background = couleurChaleur(valeur);
        cellule.title = `Intensité : ${(Number(valeur) * 100).toFixed(0)} %`;
        grille.appendChild(cellule);
      }
    }
    const legende = document.createElement('div');
    legende.className = 'legendre';
    legende.innerHTML = 'Faible<div class="degrade"></div>Élevée' +
      '<div>Chaque carreau compare une fenêtre de la référence à une fenêtre du candidat.</div>';
    enveloppe.appendChild(grille);
    enveloppe.appendChild(legende);
  }
  carte.appendChild(enveloppe);
  return carte;
}

function carteZones(d, conteneurParent) {
  const carte = document.createElement('article');
  carte.className = 'carte';
  carte.innerHTML = '<div class="carte-entete"><h3>Zones ressemblantes</h3>' +
    `<span class="badge">${d.blocs.length} bloc(s)</span></div>`;
  if (!d.blocs.length) {
    const p = document.createElement('p');
    p.className = 'vide';
    p.textContent = 'Aucune zone dépassant le seuil de la lentille.';
    carte.appendChild(p);
    return carte;
  }
  const table = document.createElement('table');
  table.className = 'tableau-zones';
  table.innerHTML =
    '<thead><tr><th>Référence</th><th>Candidat</th><th>Intensité</th><th>Origine</th></tr></thead>';
  const corps = document.createElement('tbody');
  d.blocs.forEach((b, index) => {
    const tr = document.createElement('tr');
    tr.innerHTML =
      `<td>${b.debut_ref}–${b.fin_ref}</td>` +
      `<td>${b.debut_cand}–${b.fin_cand}</td>` +
      `<td>${(b.intensite * 100).toFixed(0)} %</td>` +
      `<td>${echapper(b.origine)}</td>`;
    tr.addEventListener('click', () => {
      etat.blocActif = index;
      // Reconstruit la colonne de droite pour actualiser la comparaison inline.
      conteneurParent.querySelectorAll('.carte').forEach((c, i) => {
        if (i >= 2) c.remove();
      });
      conteneurParent.appendChild(carteInline(d));
    });
    corps.appendChild(tr);
  });
  table.appendChild(corps);
  carte.appendChild(table);
  return carte;
}

function carteInline(d) {
  const carte = document.createElement('article');
  carte.className = 'carte';
  const bloc = (d.blocs || [])[etat.blocActif] || (d.blocs || [])[0];
  carte.innerHTML = '<div class="inline-titre"><h3>Comparaison intégrée</h3>' +
    '<span class="note">panneau unique · surlignage des zones</span></div>';
  if (!bloc) {
    const p = document.createElement('p');
    p.className = 'vide';
    p.textContent = 'Sélectionnez une zone pour afficher les lignes correspondantes.';
    carte.appendChild(p);
    return carte;
  }
  const refTexte = (etat.reference?.texte || '').split('\n');
  const cand = etat.candidats.find((c) => c.nom === d.nom);
  const candTexte = (cand?.texte || '').split('\n');
  carte.appendChild(sectionLignes(
    `Référence · lignes ${bloc.debut_ref}–${bloc.fin_ref}`,
    refTexte, bloc.debut_ref, bloc.fin_ref,
  ));
  carte.appendChild(sectionLignes(
    `Candidat « ${d.nom} » · lignes ${bloc.debut_cand}–${bloc.fin_cand}`,
    candTexte, bloc.debut_cand, bloc.fin_cand,
  ));
  return carte;
}

function sectionLignes(titre, lignes, debut, fin) {
  const boite = document.createElement('div');
  boite.className = 'bloc-lignes';
  const entete = document.createElement('div');
  entete.className = 'entete-bloc';
  entete.textContent = titre;
  boite.appendChild(entete);

  const debutAffiche = Math.max(1, debut - 2);
  const finAffiche = Math.min(lignes.length, fin + 2);
  const maximum = 28;
  const pas = Math.max(1, Math.ceil((finAffiche - debutAffiche + 1) / maximum));
  for (let numero = debutAffiche; numero <= finAffiche; numero += pas) {
    const ligne = document.createElement('div');
    const commun = numero >= debut && numero <= fin;
    ligne.className = 'ligne-code' + (commun ? ' common' : '');
    const num = document.createElement('span');
    num.className = 'num';
    num.textContent = String(numero);
    const texte = document.createElement('span');
    texte.textContent = (lignes[numero - 1] || '').slice(0, 220);
    ligne.appendChild(num);
    ligne.appendChild(texte);
    boite.appendChild(ligne);
  }
  if (pas > 1) {
    const saut = document.createElement('div');
    saut.className = 'ligne-code saut';
    saut.textContent = `… (affichage allégé : 1 ligne sur ${pas})`;
    boite.appendChild(saut);
  }
  return boite;
}

/* --------------------------------- *
 * Étape 4 : synthèse et export       *
 * --------------------------------- */

function rendreResume() {
  const dl = $('resume-campagne');
  if (!etat.rapport) {
    dl.innerHTML = '<dt>État</dt><dd>Aucune analyse</dd>';
    return;
  }
  const valides = etat.rapport.diagnostics.filter((d) => !d.erreur);
  const meilleur = valides[0];
  const moyenne = valides.length
    ? valides.reduce((s, d) => s + d.pourcentage, 0) / valides.length
    : 0;
  const paires = [
    ['Lentille', etat.rapport.lentille],
    ['Référence', etat.rapport.reference],
    ['Candidats analysés', String(valides.length)],
    ['Candidats en erreur', String(etat.rapport.diagnostics.length - valides.length)],
    ['Score maximal', meilleur ? `${meilleur.pourcentage.toFixed(2)} % (${meilleur.nom})` : '—'],
    ['Score moyen', `${moyenne.toFixed(2)} %`],
    ['Paramètres', JSON.stringify(etat.rapport.parametres)],
    ['Mise en garde', etat.rapport.avertissement],
  ];
  dl.textContent = '';
  for (const [cle, valeur] of paires) {
    const dt = document.createElement('dt');
    dt.textContent = cle;
    const dd = document.createElement('dd');
    dd.textContent = valeur;
    dl.appendChild(dt);
    dl.appendChild(dd);
  }
}

async function telecharger() {
  if (!etat.rapport) { avertir('Lancez une analyse avant d\'exporter un rapport.'); return; }
  const format = document.querySelector('input[name="format"]:checked').value;
  try {
    const reponse = await fetch('/api/export', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ rapport: etat.rapport, format }),
    });
    if (!reponse.ok) {
      const donnees = await reponse.json().catch(() => ({}));
      throw new Error(donnees.erreur || `Erreur HTTP ${reponse.status}`);
    }
    const blob = await reponse.blob();
    const url = URL.createObjectURL(blob);
    const lien = document.createElement('a');
    lien.href = url;
    lien.download = `sillage-${etat.rapport.lentille}.${format}`;
    document.body.appendChild(lien);
    lien.click();
    lien.remove();
    URL.revokeObjectURL(url);
  } catch (exc) {
    avertir(`Export impossible : ${exc.message}`);
  }
}

/* -------------------------------------- *
 * Navigation dans l'assistant            *
 * -------------------------------------- */

function allerEtape(numero) {
  if (numero >= 3 && !etat.rapport) {
    avertir('Lancez d\'abord une analyse à l\'étape 2.');
    return;
  }
  etat.etape = numero;
  for (const bouton of $('etapes').querySelectorAll('button')) {
    const n = Number(bouton.dataset.etape);
    bouton.classList.toggle('actif', n === numero);
    bouton.classList.toggle('fait', n < numero);
  }
  for (let n = 1; n <= 4; n += 1) {
    $(`etape-${n}`).classList.toggle('actif', n === numero);
  }
  $('indication').textContent = `Étape ${numero} sur 4`;
  $('precedent').disabled = numero === 1;
  $('suivant').disabled = numero === 4;
}

function brancherEvenements() {
  for (const bouton of $('etapes').querySelectorAll('button')) {
    bouton.addEventListener('click', () => allerEtape(Number(bouton.dataset.etape)));
  }
  $('precedent').addEventListener('click', () => allerEtape(etat.etape - 1));
  $('suivant').addEventListener('click', () => allerEtape(etat.etape + 1));
  $('lancer-analyse').addEventListener('click', lancerAnalyse);
  $('telecharger').addEventListener('click', telecharger);

  $('ref-fichier').addEventListener('change', async (e) => {
    const fichier = e.target.files[0];
    if (!fichier) return;
    try { selectionnerReference(await lireFichier(fichier)); }
    catch (exc) { avertir(exc.message); }
  });
  $('ref-exemple').addEventListener('change', () => {
    const doc = etat.parNom.get($('ref-exemple').value);
    if (doc) selectionnerReference(doc);
  });
  $('cand-fichiers').addEventListener('change', async (e) => {
    try {
      const lus = await Promise.all(Array.from(e.target.files).map(lireFichier));
      ajouterCandidats(lus);
    } catch (exc) { avertir(exc.message); }
    e.target.value = '';
  });

  $('charger-demo').addEventListener('click', () => {
    if (!etat.exemples.length) { avertir('Corpus de démonstration indisponible.'); return; }
    const ref = etat.exemples.find((d) => d.nom === 'tri_bulles_ref.py') || etat.exemples[0];
    selectionnerReference(ref);
    etat.candidats = etat.exemples
      .filter((d) => d.nom !== ref.nom)
      .map((d) => ({ nom: d.nom, texte: d.texte, actif: true, source: 'exemple' }));
    rendreCandidats();
  });
  $('tout-cocher').addEventListener('click', () => {
    for (const c of etat.candidats) c.actif = true;
    rendreCandidats();
  });
  $('tout-decocher').addEventListener('click', () => {
    for (const c of etat.candidats) c.actif = false;
    rendreCandidats();
  });
}

document.addEventListener('DOMContentLoaded', () => {
  brancherEvenements();
  initialiser();
});
