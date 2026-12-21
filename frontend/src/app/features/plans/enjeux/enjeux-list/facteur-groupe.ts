import { Enjeu, FacteurInfluence } from '../../../../core/models/enjeu.model';
import { ApercuEnjeu, ApercuPression } from '../../../../shared/components/arbo-apercu/arbo-apercu.component';

/**
 * #953 — Un facteur d'influence lié à plusieurs enjeux, aux pressions propres à
 * certains d'entre eux.
 *
 * Pour l'utilisateur c'est UN facteur. Le serveur le sert en plusieurs lignes
 * du même `groupe` quand ses pressions diffèrent d'un enjeu à l'autre ; chaque
 * enjeu de l'arborescence porte la sienne. Ces fonctions relisent
 * l'arborescence chargée pour retrouver le facteur entier et pour montrer, avant
 * de l'enregistrer, ce qu'une modification changera sous chaque enjeu.
 */

/** Le facteur sous un de ses enjeux. */
export interface LigneFacteur {
  enjeu: Enjeu;
  facteur: FacteurInfluence;
}

export function cle(facteur: FacteurInfluence): string {
  return facteur.groupe ?? `facteur-${facteur.id_facteur_influence}`;
}

/** Le facteur sous chacun de ses enjeux, dans l'ordre de l'arborescence. */
export function lignesDuFacteur(enjeux: Enjeu[], facteur: FacteurInfluence): LigneFacteur[] {
  const groupe = cle(facteur);
  const lignes: LigneFacteur[] = [];
  for (const enjeu of enjeux) {
    const ligne = (enjeu.facteurs_influence || []).find((f) => cle(f) === groupe);
    if (ligne) lignes.push({ enjeu, facteur: ligne });
  }
  return lignes;
}

/** Enjeux sous lesquels le facteur apparaît, toutes lignes confondues. */
export function enjeuIdsDuFacteur(enjeux: Enjeu[], facteur: FacteurInfluence): number[] {
  const ids = lignesDuFacteur(enjeux, facteur).map((l) => l.enjeu.id_enjeu);
  // Arborescence partielle (un seul enjeu chargé) : ce que dit la ligne.
  for (const id of facteur.enjeu_ids || []) {
    if (!ids.includes(id)) ids.push(id);
  }
  return ids;
}

/** Enjeux du facteur sous lesquels la pression apparaît. */
export function enjeuIdsDeLaPression(enjeux: Enjeu[], facteur: FacteurInfluence, pressionId: number): number[] {
  return lignesDuFacteur(enjeux, facteur)
    .filter((l) => (l.facteur.pressions || []).some((p) => p.id_pression === pressionId))
    .map((l) => l.enjeu.id_enjeu);
}

/** Nombre d'endroits (un facteur sous un enjeu) où la pression apparaît. */
export function endroitsDeLaPression(enjeux: Enjeu[], pressionId: number): number {
  let total = 0;
  for (const enjeu of enjeux) {
    for (const facteur of enjeu.facteurs_influence || []) {
      if ((facteur.pressions || []).some((p) => p.id_pression === pressionId)) total += 1;
    }
  }
  return total;
}

/**
 * Nombre de facteurs DISTINCTS qui portent la pression : les lignes d'un même
 * facteur n'en font qu'un (#932 — « liée à N facteurs d'influence »).
 */
export function nbFacteursDeLaPression(enjeux: Enjeu[], pressionId: number): number {
  const groupes = new Set<string>();
  for (const enjeu of enjeux) {
    for (const facteur of enjeu.facteurs_influence || []) {
      if ((facteur.pressions || []).some((p) => p.id_pression === pressionId)) groupes.add(cle(facteur));
    }
  }
  return groupes.size;
}

/** Pressions du facteur, toutes lignes confondues, sans doublon. */
export function pressionsDuFacteur(lignes: LigneFacteur[]): { id_pression: number; libelle: string }[] {
  const vues = new Set<number>();
  const pressions: { id_pression: number; libelle: string }[] = [];
  for (const ligne of lignes) {
    for (const p of ligne.facteur.pressions || []) {
      if (vues.has(p.id_pression)) continue;
      vues.add(p.id_pression);
      pressions.push({ id_pression: p.id_pression, libelle: p.libelle });
    }
  }
  return pressions;
}

function libelleEnjeu(enjeu: Enjeu): string {
  return enjeu.intitule_court || enjeu.libelle;
}

/** L'arborescence actuelle du facteur : ses pressions sous chaque enjeu. */
export function apercuActuel(lignes: LigneFacteur[]): ApercuEnjeu[] {
  return lignes.map((l) => ({
    enjeu: libelleEnjeu(l.enjeu),
    facteur: l.facteur.libelle,
    pressions: (l.facteur.pressions || []).map((p) => ({ libelle: p.libelle })),
  }));
}

/**
 * L'arborescence proposée quand la pression est répartie sous `enjeuIds` :
 * elle est marquée ajoutée ou retirée là où sa présence change.
 */
export function apercuRepartition(
  lignes: LigneFacteur[],
  pression: { id_pression: number; libelle: string },
  enjeuIds: number[],
): ApercuEnjeu[] {
  const voulus = new Set(enjeuIds);
  return lignes.map((l) => {
    const pressions: ApercuPression[] = [];
    let presente = false;
    for (const p of l.facteur.pressions || []) {
      if (p.id_pression !== pression.id_pression) {
        pressions.push({ libelle: p.libelle });
        continue;
      }
      presente = true;
      pressions.push(voulus.has(l.enjeu.id_enjeu)
        ? { libelle: p.libelle }
        : { libelle: p.libelle, etat: 'retiree' });
    }
    if (!presente && voulus.has(l.enjeu.id_enjeu)) {
      pressions.push({ libelle: pression.libelle, etat: 'ajoutee' });
    }
    return { enjeu: libelleEnjeu(l.enjeu), facteur: l.facteur.libelle, pressions };
  });
}

/**
 * Les deux arborescences proposées à la modification d'un facteur lié :
 * `meme` — le même facteur, modifié sous tous ses enjeux ;
 * `duplique` — un facteur à part sous `enjeuId`, les autres enjeux inchangés.
 */
export function apercuModification(
  lignes: LigneFacteur[],
  enjeuId: number,
  libelle: string,
): { meme: ApercuEnjeu[]; duplique: ApercuEnjeu[] } {
  const actuel = apercuActuel(lignes);
  return {
    meme: actuel.map((a) => ({ ...a, facteur: libelle, modifie: a.facteur !== libelle })),
    duplique: actuel.map((a, i) => (lignes[i].enjeu.id_enjeu === enjeuId
      ? { ...a, facteur: libelle, modifie: a.facteur !== libelle, duplique: true }
      : a)),
  };
}

/**
 * Le facteur sous chacun des enjeux de tous les facteurs qui portent la
 * pression : son facteur lié à plusieurs enjeux, et ses autres facteurs (#932).
 */
export function lignesDeLaPression(enjeux: Enjeu[], pressionId: number): LigneFacteur[] {
  const groupes = new Set<string>();
  for (const enjeu of enjeux) {
    for (const facteur of enjeu.facteurs_influence || []) {
      if ((facteur.pressions || []).some((p) => p.id_pression === pressionId)) groupes.add(cle(facteur));
    }
  }
  const lignes: LigneFacteur[] = [];
  for (const enjeu of enjeux) {
    for (const facteur of enjeu.facteurs_influence || []) {
      if (groupes.has(cle(facteur))) lignes.push({ enjeu, facteur });
    }
  }
  return lignes;
}

/** Les deux arborescences proposées par un dialogue de suppression. */
export interface ApercusSuppression {
  actuel: ApercuEnjeu[];
  /** Retrait de l'endroit affiché seulement. */
  unlink: ApercuEnjeu[];
  /** Suppression partout. */
  delete: ApercuEnjeu[];
}

/**
 * Suppression d'une pression présente à plusieurs endroits : retirée du seul
 * endroit affiché (`facteur` sous `enjeuId`), ou supprimée partout.
 */
export function apercuSuppressionPression(
  lignes: LigneFacteur[],
  pressionId: number,
  enjeuId: number,
  facteur: FacteurInfluence,
): ApercusSuppression {
  const groupe = cle(facteur);
  const propose = (ici: (l: LigneFacteur) => boolean): ApercuEnjeu[] => lignes.map((l) => ({
    enjeu: libelleEnjeu(l.enjeu),
    facteur: l.facteur.libelle,
    pressions: (l.facteur.pressions || []).map((p): ApercuPression => (
      p.id_pression === pressionId && ici(l) ? { libelle: p.libelle, etat: 'retiree' } : { libelle: p.libelle })),
  }));
  return {
    actuel: apercuActuel(lignes),
    unlink: propose((l) => l.enjeu.id_enjeu === enjeuId && cle(l.facteur) === groupe),
    delete: propose(() => true),
  };
}

/**
 * Suppression d'un facteur lié à plusieurs enjeux : retiré de `enjeuId`
 * seulement, ou supprimé sous tous ses enjeux.
 */
export function apercuSuppressionFacteur(lignes: LigneFacteur[], enjeuId: number): ApercusSuppression {
  const actuel = apercuActuel(lignes);
  const retire = (a: ApercuEnjeu): ApercuEnjeu => ({
    ...a, retire: true, pressions: a.pressions.map((p): ApercuPression => ({ ...p, etat: 'retiree' })),
  });
  return {
    actuel,
    unlink: actuel.map((a, i) => (lignes[i].enjeu.id_enjeu === enjeuId ? retire(a) : a)),
    delete: actuel.map(retire),
  };
}

/** Index de l'arborescence, calculé une fois par chargement. */
export interface IndexFacteurs {
  /** Enjeux de chaque facteur (par clé de groupe). */
  enjeuxDuFacteur: Map<string, number[]>;
  /** Clé de groupe de chaque ligne de facteur. */
  groupeDeLaLigne: Map<number, string>;
  /** Par pression, puis par facteur (clé de groupe) : enjeux où elle apparaît. */
  enjeuxDeLaPression: Map<number, Map<string, number[]>>;
}

export function indexerFacteurs(enjeux: Enjeu[]): IndexFacteurs {
  const index: IndexFacteurs = {
    enjeuxDuFacteur: new Map(), groupeDeLaLigne: new Map(), enjeuxDeLaPression: new Map(),
  };
  for (const enjeu of enjeux) {
    for (const facteur of enjeu.facteurs_influence || []) {
      const groupe = cle(facteur);
      index.groupeDeLaLigne.set(facteur.id_facteur_influence, groupe);
      const sesEnjeux = index.enjeuxDuFacteur.get(groupe) ?? [];
      if (!sesEnjeux.includes(enjeu.id_enjeu)) sesEnjeux.push(enjeu.id_enjeu);
      index.enjeuxDuFacteur.set(groupe, sesEnjeux);
      for (const pression of facteur.pressions || []) {
        const parFacteur = index.enjeuxDeLaPression.get(pression.id_pression) ?? new Map<string, number[]>();
        const ou = parFacteur.get(groupe) ?? [];
        if (!ou.includes(enjeu.id_enjeu)) ou.push(enjeu.id_enjeu);
        parFacteur.set(groupe, ou);
        index.enjeuxDeLaPression.set(pression.id_pression, parFacteur);
      }
    }
  }
  return index;
}
