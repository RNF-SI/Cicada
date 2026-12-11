import { PressionLight } from '../../../../core/models/enjeu.model';

/**
 * #932 — Pressions d'un objectif opérationnel quand une pression est liée à
 * plusieurs facteurs d'influence (même pression, pas une copie).
 */

export interface PressionOption {
  id_pression: number;
  libelle: string;
}

export interface GroupePressions<P extends PressionOption = PressionOption> {
  label: string;
  pressions: P[];
}

/**
 * Groupes du sélecteur de pressions d'un OO. Une pression présente sous
 * plusieurs facteurs n'est proposée qu'une fois, dans un groupe qui nomme
 * tous ces facteurs (« Fréquentation / Pâturage ») : proposée sous chacun,
 * elle semblait être deux pressions à cocher. Les groupes suivent l'ordre de
 * première rencontre ; un groupe vide est omis.
 */
export function regrouperPressions<P extends PressionOption>(
  entrees: GroupePressions<P>[],
): GroupePressions<P>[] {
  const labelsParPression = new Map<number, string[]>();
  for (const entree of entrees) {
    for (const p of entree.pressions) {
      const labels = labelsParPression.get(p.id_pression) ?? [];
      if (!labels.includes(entree.label)) labels.push(entree.label);
      labelsParPression.set(p.id_pression, labels);
    }
  }

  const groupes = new Map<string, GroupePressions<P>>();
  const vues = new Set<number>();
  for (const entree of entrees) {
    for (const p of entree.pressions) {
      if (vues.has(p.id_pression)) continue;
      vues.add(p.id_pression);
      const label = (labelsParPression.get(p.id_pression) ?? [entree.label]).join(' / ');
      let groupe = groupes.get(label);
      if (!groupe) {
        groupe = { label, pressions: [] };
        groupes.set(label, groupe);
      }
      groupe.pressions.push(p);
    }
  }
  return [...groupes.values()];
}

/**
 * Facteurs d'influence cités dans le résumé d'un OO (#236) : tous ceux de
 * chacune de ses pressions, facteurs liés compris, sans doublon et dans
 * l'ordre de première rencontre.
 */
export function facteursDeOO(oo: { pressions?: PressionLight[] }): string[] {
  const out: string[] = [];
  for (const p of oo.pressions || []) {
    const libelles = p.facteurs_influence_libelles?.length
      ? p.facteurs_influence_libelles
      : p.facteur_influence_libelle ? [p.facteur_influence_libelle] : [];
    for (const lib of libelles) {
      if (lib && !out.includes(lib)) out.push(lib);
    }
  }
  return out;
}
