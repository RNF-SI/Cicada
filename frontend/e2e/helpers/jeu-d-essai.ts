/**
 * #871 — Une donnée attendue du jeu d'essai (seed déterministe) manque : le
 * test ÉCHOUE au lieu de se sauter. Un saut laissait la CI verte quand le jeu
 * d'essai changeait, sans que plus rien ne soit vérifié.
 *
 * Seul un saut lié à l'environnement (instance relayée vers le hub, banc de
 * fédération absent…) reste un `test.skip`, et il est alors inscrit dans
 * `e2e/sauts_relus.txt` (sinon le rapporteur `sauts-et-relances` fait échouer
 * la suite).
 */
export function jeuDEssai(present: unknown, manque: string): asserts present {
  if (!present) jeuDEssaiManquant(manque);
}

export function jeuDEssaiManquant(manque: string): never {
  throw new Error(`Jeu d'essai incomplet : ${manque} — relancer « seed_testdata --reset », `
    + 'ou mettre le test à jour si le jeu d\'essai a changé.');
}
