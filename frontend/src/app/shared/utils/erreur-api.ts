import { HttpErrorResponse } from '@angular/common/http';

/**
 * Libellés à l'écran des champs de l'API (`{ taxon_taxref: 'Taxon(s) référé(s)' }`),
 * pour nommer le champ refusé. Un champ sans libellé garde son seul message.
 */
export type LibellesChamps = Record<string, string>;

const CLES_IGNOREES = new Set(['correlation_id', 'code']);
const CLES_SANS_CHAMP = new Set(['non_field_errors', 'detail', 'error', 'message']);

/**
 * Messages d'un corps d'erreur DRF, à toute profondeur : une erreur d'un
 * serializer imbriqué (`{ suivi_inventaire: { taxon_taxref: ['…'] } }`) ou
 * d'une liste (`{ operation_annees: [{}, { rh_lignes: ['…'] }] }`) n'est
 * plus perdue. Chaque message est précédé du chemin de ses champs connus
 * (« Inventaire ou suivi › Taxon(s) référé(s) : … »).
 */
function messagesDuCorps(valeur: unknown, libelles: LibellesChamps, chemin: string[] = []): string[] {
  if (typeof valeur === 'string') {
    const texte = valeur.trim();
    if (!texte) return [];
    return [chemin.length ? `${chemin.join(' › ')} : ${texte}` : texte];
  }
  if (Array.isArray(valeur)) {
    return valeur.flatMap(v => messagesDuCorps(v, libelles, chemin));
  }
  if (valeur && typeof valeur === 'object') {
    return Object.entries(valeur as Record<string, unknown>)
      .filter(([cle]) => !CLES_IGNOREES.has(cle))
      .flatMap(([cle, v]) => {
        const libelle = CLES_SANS_CHAMP.has(cle) ? undefined : libelles[cle];
        return messagesDuCorps(v, libelles, libelle ? [...chemin, libelle] : chemin);
      });
  }
  return [];
}

/**
 * Message lisible d'une erreur de l'API (DRF) : `detail`, `error`, ou les
 * messages par champ, imbriqués compris, mis bout à bout. `null` si aucun.
 */
export function messageErreurApi(err: unknown, libelles: LibellesChamps = {}): string | null {
  const corps = (err as { error?: unknown } | null)?.error;
  if (!corps) return null;
  // Une page d'erreur HTML (proxy, 502) n'est pas un motif lisible.
  if (typeof corps === 'string') return corps.trim() && !corps.trim().startsWith('<') ? corps.trim() : null;
  if (typeof corps !== 'object') return null;
  const objet = corps as Record<string, unknown>;
  for (const cle of ['detail', 'error', 'message']) {
    if (typeof objet[cle] === 'string' && (objet[cle] as string).trim()) return objet[cle] as string;
  }
  const messages = [...new Set(messagesDuCorps(objet, libelles))];
  return messages.length ? messages.join(' ') : null;
}

/**
 * #860 — Message à montrer pour l'échec d'un appel : le motif renvoyé par
 * l'API (`messageErreurApi`), sinon le message d'une erreur déjà mise en
 * forme par un service (`AdminService.handleError`…), sinon `repli` (texte
 * traduit). Jamais le texte technique d'Angular (« Http failure response for
 * …: 400 Bad Request »).
 */
export function messageErreur(err: unknown, repli: string, libelles: LibellesChamps = {}): string {
  if (err instanceof HttpErrorResponse) {
    return messageErreurApi(err, libelles) ?? repli;
  }
  if (err instanceof Error && err.message && !err.message.startsWith('Http failure')) {
    return err.message;
  }
  return messageErreurApi(err, libelles) ?? repli;
}
