import { HttpErrorResponse } from '@angular/common/http';

/**
 * Message lisible d'une erreur de l'API (DRF) : `detail`, `error`, ou les
 * messages par champ ({ champ: ['…'] }) mis bout à bout. `null` si aucun.
 */
export function messageErreurApi(err: unknown): string | null {
  const corps = (err as { error?: unknown } | null)?.error;
  if (!corps) return null;
  // Une page d'erreur HTML (proxy, 502) n'est pas un motif lisible.
  if (typeof corps === 'string') return corps.trim() && !corps.trim().startsWith('<') ? corps.trim() : null;
  if (typeof corps !== 'object') return null;
  const objet = corps as Record<string, unknown>;
  for (const cle of ['detail', 'error', 'message']) {
    if (typeof objet[cle] === 'string' && (objet[cle] as string).trim()) return objet[cle] as string;
  }
  const messages = Object.entries(objet)
    .filter(([cle]) => cle !== 'correlation_id' && cle !== 'code')
    .flatMap(([, v]) => (Array.isArray(v) ? v : [v]))
    .filter((v): v is string => typeof v === 'string' && v.trim() !== '');
  return messages.length ? messages.join(' ') : null;
}

/**
 * #860 — Message à montrer pour l'échec d'un appel : le motif renvoyé par
 * l'API (`messageErreurApi`), sinon le message d'une erreur déjà mise en
 * forme par un service (`AdminService.handleError`…), sinon `repli` (texte
 * traduit). Jamais le texte technique d'Angular (« Http failure response for
 * …: 400 Bad Request »).
 */
export function messageErreur(err: unknown, repli: string): string {
  if (err instanceof HttpErrorResponse) {
    return messageErreurApi(err) ?? repli;
  }
  if (err instanceof Error && err.message && !err.message.startsWith('Http failure')) {
    return err.message;
  }
  return messageErreurApi(err) ?? repli;
}
