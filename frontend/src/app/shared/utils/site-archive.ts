/**
 * #961 — Site archivé : mise en forme de sa date de fin.
 *
 * L'API rend une date `AAAA-MM-JJ` ; on l'affiche `JJ/MM/AAAA` sans passer par
 * `Date` (pas de décalage de fuseau sur une date sans heure).
 */
export function dateArchivage(iso: string | null | undefined): string {
  const morceaux = (iso ?? '').slice(0, 10).split('-');
  if (morceaux.length !== 3 || morceaux.some(m => !m)) return '';
  const [annee, mois, jour] = morceaux;
  return `${jour}/${mois}/${annee}`;
}
