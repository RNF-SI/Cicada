export interface MindmapNode {
  name: string;
  entityType: MindmapEntityType;
  id?: number;
  /** Slug exposé pour les types `enjeu` et `fcr` (route `/enjeux/:enjeuSlug`). */
  slug?: string;
  /**
   * Branche de l'arborescence à laquelle appartient un indicateur / une métrique (#591).
   * `etat` = branche état actuel → OLT → NE ; `pression` = branche facteur → pression → OO → RA.
   * Sert à colorer et libeller distinctement les colonnes « indicateur d'état » et
   * « indicateur de pression », qui partagent le même `entityType`. Les indicateurs
   * de réponse, propres à une action, ne figurent pas dans ces colonnes.
   */
  branche?: MindmapBranche;
  children?: MindmapNode[];
  _children?: MindmapNode[];
  /**
   * #948 — Couples facteur / pression d'un OO rattaché à plusieurs pressions
   * (nœud `liens_oo`) : affichés empilés à gauche de l'OO, qui n'apparaît
   * qu'une fois (au lieu d'être répété sous chaque pression).
   */
  liens?: MindmapLien[];
}

export interface MindmapLien {
  facteur: MindmapNode;
  pression: MindmapNode;
}

export type MindmapBranche = 'etat' | 'pression';

export type MindmapEntityType =
  | 'plan' | 'enjeu' | 'fcr' | 'facteur' | 'pression'
  | 'olt' | 'etat_enjeu' | 'niveau_exigence'
  | 'oo' | 'resultat_attendu'
  | 'indicateur' | 'metrique' | 'mesure'
  | 'operation' | 'operation_annee' | 'finance'
  | 'suivi' | 'protocole'
  | 'liens_oo';

/**
 * Clé de style d'une case : le `entityType`, sauf pour les indicateurs et
 * métriques de la branche « pression » qui ont leur propre couleur / libellé.
 */
export type MindmapStyleKey =
  | MindmapEntityType
  | 'indicateur_pression'
  | 'metrique_pression';

/** Résout la clé de style d'un nœud (cf. `MindmapStyleKey`). */
export function mindmapStyleKey(node: Pick<MindmapNode, 'entityType' | 'branche'>): MindmapStyleKey {
  if (node.branche === 'pression' && (node.entityType === 'indicateur' || node.entityType === 'metrique')) {
    return `${node.entityType}_pression`;
  }
  return node.entityType;
}

/**
 * Palette du tableau d'arborescence (#591).
 *
 * Les couleurs sont définies par colonne : toutes les cases d'une même colonne
 * partagent un fond, ce qui fait lire le tableau horizontalement. Elles sont
 * fournies telles quelles par la maquette de l'issue #591 ; `#F8CAB8` et
 * `#FED4A6` sont des teintes claires respectivement de `$secondary-orange-salmon`
 * et `$secondary-yellow`, qui n'existent pas encore comme tokens du design system.
 *
 * Note : ces valeurs sont consommées depuis le TypeScript (styles inline sur les
 * cases), pas depuis le SCSS — d'où la table de constantes plutôt que des
 * variables SCSS.
 */
export const MINDMAP_COLORS: Record<MindmapStyleKey, string> = {
  // Colonne 1 — enjeu / FCR
  plan: '#025359',
  enjeu: '#025359',
  fcr: '#025359',
  // Colonne 2-3 — état actuel (2 cases) / facteur d'influence + pression
  etat_enjeu: '#C0E3CF',
  facteur: '#C0E3CF',
  pression: '#C0E3CF',
  // Colonne 4-5 — OLT + niveau d'exigence (branche état) / OO + RA (branche pression)
  olt: '#F5B399',
  niveau_exigence: '#F5B399',
  oo: '#FEC180',
  resultat_attendu: '#FEC180',
  // Colonne 6-7 — indicateurs et métriques, par branche
  indicateur: '#F8CAB8',
  metrique: '#F8CAB8',
  indicateur_pression: '#FED4A6',
  metrique_pression: '#FED4A6',
  // Colonne 8 — action
  operation: '#B74D5D',
  // Hors tableau principal (vue inverse, sous-niveaux)
  mesure: '#746F6E',
  operation_annee: '#C6C6C6',
  finance: '#FEC180',
  suivi: '#04854B',
  protocole: '#C0E3CF',
  liens_oo: '#C0E3CF',
};

/**
 * Couleur de texte imposée par la maquette (#591). Les fonds clairs portent le
 * primary `#025359`, les fonds foncés du blanc — combinaisons validées WCAG AA
 * (cf. CLAUDE.md). Les types absents retombent sur un calcul de luminance.
 */
export const MINDMAP_TEXT_COLORS: Partial<Record<MindmapStyleKey, string>> = {
  plan: '#ffffff',
  enjeu: '#ffffff',
  fcr: '#ffffff',
  operation: '#ffffff',
  etat_enjeu: '#025359',
  facteur: '#025359',
  pression: '#025359',
  olt: '#025359',
  niveau_exigence: '#025359',
  oo: '#025359',
  resultat_attendu: '#025359',
  indicateur: '#025359',
  metrique: '#025359',
  indicateur_pression: '#025359',
  metrique_pression: '#025359',
};

/**
 * Nombre de colonnes occupées par une case (#591). L'état actuel n'a pas
 * d'équivalent de la « pression » dans sa branche : il occupe deux colonnes pour
 * que les OLT s'alignent avec les OO, et donc que les deux branches d'un enjeu
 * se terminent sur la même colonne « Action ».
 */
export const MINDMAP_SPANS: Partial<Record<MindmapStyleKey, number>> = {
  etat_enjeu: 2,
  // #948 — les couples facteur / pression occupent les deux colonnes.
  liens_oo: 2,
};

/**
 * Nombre de colonnes laissées vides avant la case d'un nœud (#931).
 *
 * Un FCR se saisit sans facteur d'influence ni pression : son objectif
 * opérationnel est alors l'enfant direct du FCR. Pour qu'il reste dans la
 * colonne des OO — et que sa branche finisse sur la colonne « Action » comme les
 * autres —, les deux colonnes « facteur » et « pression » restent vides devant
 * lui. Dans la vue par actions, lue dans l'autre sens, c'est l'enjeu ou le FCR
 * qui suit directement l'OO.
 */
export function mindmapOffset(
  node: Pick<MindmapNode, 'entityType'>,
  parent: Pick<MindmapNode, 'entityType'> | null | undefined,
): number {
  if (!parent) return 0;
  const estEnjeu = (n: Pick<MindmapNode, 'entityType'>) =>
    n.entityType === 'enjeu' || n.entityType === 'fcr';
  if (node.entityType === 'oo' && estEnjeu(parent)) return 2;
  if (estEnjeu(node) && parent.entityType === 'oo') return 2;
  return 0;
}

/** Clés i18n des libellés de type (`plans.mindmap.entities.*`). */
export const MINDMAP_LABEL_KEYS: Record<MindmapStyleKey, string> = {
  plan: 'plans.mindmap.entities.plan',
  enjeu: 'plans.mindmap.entities.enjeu',
  fcr: 'plans.mindmap.entities.fcr',
  facteur: 'plans.mindmap.entities.facteur',
  pression: 'plans.mindmap.entities.pression',
  olt: 'plans.mindmap.entities.olt',
  etat_enjeu: 'plans.mindmap.entities.etat_enjeu',
  niveau_exigence: 'plans.mindmap.entities.niveau_exigence',
  oo: 'plans.mindmap.entities.oo',
  resultat_attendu: 'plans.mindmap.entities.resultat_attendu',
  indicateur: 'plans.mindmap.entities.indicateur',
  indicateur_pression: 'plans.mindmap.entities.indicateur_pression',
  metrique: 'plans.mindmap.entities.metrique',
  metrique_pression: 'plans.mindmap.entities.metrique_pression',
  mesure: 'plans.mindmap.entities.mesure',
  operation: 'plans.mindmap.entities.operation',
  operation_annee: 'plans.mindmap.entities.operation_annee',
  finance: 'plans.mindmap.entities.finance',
  suivi: 'plans.mindmap.entities.suivi',
  protocole: 'plans.mindmap.entities.protocole',
  liens_oo: 'plans.mindmap.entities.facteur',
};
