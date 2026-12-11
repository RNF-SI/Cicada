/**
 * Inclusivité des bornes d'un palier d'une grille numérique — source unique
 * côté écran, pendant de `inclusivite_palier()` (`apps/plans/metrique_seuils.py`).
 *
 * Seule la borne **supérieure** d'un palier porte un drapeau
 * (`score_N_sup_inclusive`). La borne inférieure d'un palier est la limite
 * qu'il partage avec son voisin de valeur inférieure : son inclusivité se lit
 * donc sur le drapeau de ce voisin — le niveau précédent en sens croissant, le
 * suivant en sens décroissant.
 *
 * #917 — ce voisin est le premier niveau **actif** dans cette direction. Quand
 * un niveau « non utilisé » sépare deux niveaux actifs, l'éditeur pose le
 * « inclus dans » de leur limite sur le niveau actif de valeur inférieure ; le
 * lire sur le niveau décoché laissait la valeur limite sans aucun niveau.
 *
 * Une borne absente, ou sans voisin actif (palier extrême), est inclusive.
 */
type Grille = Record<string, any>;

function estInactif(met: Grille, niveau: number): boolean {
  const inactifs = Array.isArray(met?.['inactive_levels']) ? met['inactive_levels'] : [];
  return inactifs.some((n: unknown) => Number(n) === niveau);
}

/** Niveau actif de valeur immédiatement inférieure, ou `null` (palier extrême). */
export function voisinActifInferieur(met: Grille, niveau: number): number | null {
  const pas = met?.['sens_variation'] === 'DECROISSANT' ? 1 : -1;
  for (let n = niveau + pas; n >= 1 && n <= 5; n += pas) {
    if (!estInactif(met, n)) return n;
  }
  return null;
}

/** Bornes inférieure et supérieure du palier : incluses dans le palier ? */
export function inclusiviteBornes(met: Grille, niveau: number): { inf: boolean; sup: boolean } {
  const voisin = voisinActifInferieur(met, niveau);
  const inf = met[`score_${niveau}_inf`] == null || voisin === null
    ? true
    : met[`score_${voisin}_sup_inclusive`] === false;
  const sup = met[`score_${niveau}_sup`] == null
    ? true
    : met[`score_${niveau}_sup_inclusive`] !== false;
  return { inf, sup };
}
