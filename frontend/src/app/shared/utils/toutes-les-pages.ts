import { Observable, forkJoin, map, of, switchMap } from 'rxjs';

/** Réponse paginée de l'API : format imbriqué (`pagination.count`) ou DRF (`count`). */
export interface PageApi<T> {
  results: T[];
  count?: number;
  pagination?: { count: number; total_pages?: number };
}

/**
 * #840 — Charge **toutes** les pages d'une liste, au lieu d'une seule page
 * de 200 à 1 000 éléments : au-delà, les suivants étaient absents de la liste
 * (et introuvables par la recherche), sans aucun message. La première page
 * donne le total ; les suivantes partent en parallèle. Le résultat garde la
 * forme d'une réponse paginée (`results`, `count`, `pagination.count`).
 *
 * `taille` reste sous le plafond de l'API (`max_page_size`).
 */
export function toutesLesPages<R extends PageApi<unknown>, P extends object = Record<string, unknown>>(
  // Paramètres libres : chaque service a son propre type de filtres.
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  charger: (params: any) => Observable<R>,
  params: P = {} as P,
  taille = 500,
): Observable<R & { count: number }> {
  const page = (n: number) => charger({ ...params, page: n, page_size: taille });
  return page(1).pipe(
    switchMap((premiere) => {
      const total = premiere.pagination?.count ?? premiere.count ?? premiere.results.length;
      const pages = Math.max(1, Math.ceil(total / taille));
      const suivantes = Array.from({ length: pages - 1 }, (_, i) => page(i + 2));
      return (suivantes.length ? forkJoin(suivantes) : of([] as R[])).pipe(
        map((autres) => ({
          ...premiere,
          results: [premiere, ...autres].flatMap((p) => p.results) as R['results'],
          count: total,
          pagination: { ...premiere.pagination, count: total, total_pages: 1 },
        })),
      );
    }),
  );
}
