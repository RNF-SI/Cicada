/**
 * Lecture du refus « porte du suivi » (409 `porte_du_suivi`, #829) : la
 * suppression d'un élément de l'arborescence effacerait du suivi saisi.
 *
 * Sans dépendance : `suiviEmporteInterceptor`, chargé au démarrage, s'en sert
 * pour reconnaître un refus qui se confirme (#919) sans embarquer la fenêtre,
 * qu'il ne charge qu'au moment de l'ouvrir.
 */
type ErreurHttp = { status?: number; error?: unknown } | null;

/** Corps du refus « porte du suivi », ou `null` si l'erreur en est une autre. */
export function refusPorteDuSuivi(err: unknown): Record<string, unknown> | null {
  const corps = err as ErreurHttp;
  const e = corps?.error as Record<string, unknown> | null | undefined;
  return corps?.status === 409 && e && typeof e === 'object' && e['code'] === 'porte_du_suivi' ? e : null;
}

/**
 * #919 — Nom du paramètre d'URL qui confirme la suppression, quand le refus
 * se confirme ; `null` sinon (remplacement de l'arborescence par import).
 */
export function parametreDeConfirmation(err: unknown): string | null {
  const parametre = refusPorteDuSuivi(err)?.['confirmation'];
  return typeof parametre === 'string' && parametre ? parametre : null;
}
