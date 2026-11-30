import { TranslateService } from '@ngx-translate/core';

/**
 * #899 — « à l'instant », « il y a 10 min »… pour la cloche et la fenêtre des
 * notifications (textes dans `fr.json`, `common.relativeTime.*`). Au-delà
 * d'une semaine : la date courte (« 12 nov. »).
 */
export function tempsRelatif(dateIso: string, translate: TranslateService, maintenant = new Date()): string {
  const date = new Date(dateIso);
  const ecartMs = maintenant.getTime() - date.getTime();
  const minutes = Math.floor(ecartMs / 60000);
  const heures = Math.floor(ecartMs / 3600000);
  const jours = Math.floor(ecartMs / 86400000);

  if (minutes < 1) return translate.instant('common.relativeTime.justNow');
  if (minutes < 60) return translate.instant('common.relativeTime.minutesAgo', { count: minutes });
  if (heures < 24) return translate.instant('common.relativeTime.hoursAgo', { count: heures });
  if (jours < 7) return translate.instant('common.relativeTime.daysAgo', { count: jours });
  return date.toLocaleDateString('fr-FR', { day: 'numeric', month: 'short' });
}
