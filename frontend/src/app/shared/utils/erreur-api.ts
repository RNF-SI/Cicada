/**
 * Message lisible d'une erreur de l'API (DRF) : `detail`, `error`, ou les
 * messages par champ ({ champ: ['…'] }) mis bout à bout. `null` si aucun.
 */
export function messageErreurApi(err: unknown): string | null {
  const corps = (err as { error?: unknown } | null)?.error;
  if (!corps) return null;
  if (typeof corps === 'string') return corps.trim() || null;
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
