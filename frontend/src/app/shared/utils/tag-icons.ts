import { TagVariant } from '../components/tag/tag.component';

/**
 * Apparence d'un tag : variante de couleur + icône Flaticon optionnelle.
 * `icon` absent = tag sans icône (variante neutre de la maquette).
 */
export interface TagAppearance {
  variant: TagVariant;
  icon?: string;
}

/**
 * Source de vérité unique de l'apparence des tags, d'après Figma
 * « 🧩 Tags » (node 4487:30877).
 *
 * Règle de la maquette : icône + couleur seulement pour les statuts principaux
 * où les deux font sens. Tout le reste (type d'aire protégée, référence de site
 * ou d'organisme, libellés annexes) est soit un tag `neutral` sans icône, soit
 * du texte simple sans tag du tout — cf. les annotations de la maquette.
 */

/** Statut d'un plan de gestion. */
export const PLAN_STATUS_TAG: Record<string, TagAppearance> = {
  draft: { variant: 'draft', icon: 'fi-rr-edit' },
  valide: { variant: 'success', icon: 'fi-rr-check' },
  // La maquette nomme cette icône `fi-rr-file-check` (document coché), mais ce
  // glyphe n'existe pas dans le set Uicons Rounded Regular 2.6.0 chargé par
  // index.html. `fi-rr-memo-circle-check` est l'équivalent disponible.
  modifie: { variant: 'info', icon: 'fi-rr-memo-circle-check' },
  mi_parcours: { variant: 'info', icon: 'fi-rr-memo-circle-check' },
  archive: { variant: 'muted', icon: 'fi-rr-box' },
  // #277 — étapes CSRPN : libellés neutres, sans icône (cf. « Avis CSRPN
  // demandé » dans la maquette).
  avis_csrpn: { variant: 'neutral' },
  comite_consultatif: { variant: 'neutral' },
  arrete_pref: { variant: 'neutral' },
};

/** Statut d'une demande de validation. */
export const VALIDATION_STATUS_TAG: Record<string, TagAppearance> = {
  approved: { variant: 'success', icon: 'fi-rr-check' },
  rejected: { variant: 'error', icon: 'fi-rr-cross' },
  cancelled: { variant: 'error', icon: 'fi-rr-cross' },
  expired: { variant: 'error', icon: 'fi-rr-cross' },
  pending: { variant: 'warning', icon: 'fi-rr-edit' },
};

/** Rôle d'un utilisateur. */
export const USER_ROLE_TAG: Record<string, TagAppearance> = {
  super_admin: { variant: 'error', icon: 'fi-rr-admin-alt' },
  admin_og: { variant: 'error', icon: 'fi-rr-admin-alt' },
  referent: { variant: 'warning', icon: 'fi-rr-star' },
  redacteur_principal: { variant: 'warning', icon: 'fi-rr-pencil' },
  redacteur: { variant: 'info', icon: 'fi-rr-pencil' },
  user: { variant: 'info', icon: 'fi-rr-user' },
};

/** Statut d'un compte utilisateur. */
export const USER_STATUS_TAG: Record<string, TagAppearance> = {
  active: { variant: 'success', icon: 'fi-rr-check' },
  inactive: { variant: 'error', icon: 'fi-rr-cross' },
  rgpd_pending: { variant: 'warning', icon: 'fi-rr-edit' },
  anonymized: { variant: 'neutral' },
};

/** Niveau d'un log technique. */
export const LOG_LEVEL_TAG: Record<string, TagAppearance> = {
  critical: { variant: 'neutral', icon: 'fi-rr-megaphone' },
  error: { variant: 'error', icon: 'fi-rr-cross' },
  warning: { variant: 'warning', icon: 'fi-rr-shield-exclamation' },
  info: { variant: 'info', icon: 'fi-rr-info' },
};

/** Repli neutre : tag saumon sans icône. */
export const NEUTRAL_TAG: TagAppearance = { variant: 'neutral' };

/**
 * #794 — Statut de programmation d'une action pour une année (planification
 * annuelle ajustée). `reportee_partiel` : l'année reste planifiée, le reste à
 * faire est reporté sur une année suivante.
 */
export const PLANIFICATION_STATUT_TAG: Record<string, TagAppearance> = {
  planifiee: { variant: 'success', icon: 'fi-rr-check' },
  reportee: { variant: 'warning', icon: 'fi-rr-time-forward' },
  reportee_partiel: { variant: 'info', icon: 'fi-rr-time-forward' },
  non_prevue: { variant: 'muted' },
};

/** Statut d'exécution d'un conteneur de module Docker. */
export const MODULE_CONTAINER_STATUS_TAG: Record<string, TagAppearance> = {
  running: { variant: 'success', icon: 'fi-rr-check' },
  stopped: { variant: 'muted', icon: 'fi-rr-box' },
  installed: { variant: 'info', icon: 'fi-rr-info' },
  error: { variant: 'error', icon: 'fi-rr-cross' },
  none: { variant: 'neutral' },
};

/** Niveau de priorité d'une action de gestion (1 = plus prioritaire). */
export type PrioriteLevel = 1 | 2 | 3;

/**
 * Niveau de priorité déduit d'un libellé (« Priorité 1 »…), ou `null` si absent.
 *
 * Format et palette conformes au kit UI Figma « 🧩 Tags » (« Priorité d'un
 * enjeu », nodes 4487:30880 / 30907 / 30934) : le libellé « Priorité » en gris
 * suivi d'une **pastille ronde** portant le chiffre, colorée selon le niveau —
 * 1 → rouge (#FF7579), 2 → jaune (#F7D35C), 3 → bleu (#81C9D8), chiffre en noir.
 * Rendu par `PriorityBadgeComponent` (`app-priority-badge`). Cf. #566.
 */
export function getPrioriteLevel(prioriteLabel: string | null | undefined): PrioriteLevel | null {
  const label = prioriteLabel ?? '';
  if (label.includes('1')) return 1;
  if (label.includes('2')) return 2;
  if (label.includes('3')) return 3;
  return null;
}

/** Apparence d'un statut de plan, avec repli neutre si inconnu. */
export function getPlanStatusTag(statut: string | null | undefined): TagAppearance {
  return PLAN_STATUS_TAG[statut ?? ''] ?? NEUTRAL_TAG;
}

/** Apparence d'un statut de demande de validation, avec repli neutre si inconnu. */
export function getValidationStatusTag(statut: string | null | undefined): TagAppearance {
  return VALIDATION_STATUS_TAG[statut ?? ''] ?? NEUTRAL_TAG;
}

/**
 * Alias des libellés d'accès renvoyés par l'API vers la clé de rôle du kit.
 * La maquette ne connaît qu'un seul tag « Utilisateur » : un membre d'un site
 * ou d'un plan doit donc s'afficher comme tel, quel que soit l'écran.
 * Les niveaux qui ne sont pas un rôle (`conservateur`, `organisme`, `plan`…)
 * ne sont volontairement PAS aliasés : ils retombent sur le tag neutre.
 */
const USER_ROLE_ALIASES: Record<string, string> = {
  utilisateur: 'user',
  membre: 'user',
};

/**
 * Apparence du rôle d'un utilisateur, avec repli neutre si inconnu.
 *
 * L'API expose le niveau de rôle sous la forme `utilisateur` (alias de `user`).
 * Le statut « référent » n'est pas un rôle : c'est un niveau d'accès porté par
 * `is_referent`, qui prime sur le rôle de base `utilisateur`.
 */
export function getUserRoleTag(
  niveauRole: string | null | undefined,
  isReferent = false,
): TagAppearance {
  const role = niveauRole ?? '';
  const normalized = USER_ROLE_ALIASES[role] ?? role;
  if (isReferent && normalized === 'user') {
    return USER_ROLE_TAG['referent'];
  }
  return USER_ROLE_TAG[normalized] ?? NEUTRAL_TAG;
}

/**
 * Apparence du niveau d'un log technique, avec repli neutre si inconnu.
 * L'API renvoie le niveau en majuscules (`WARNING`, `ERROR`, `CRITICAL`).
 */
export function getLogLevelTag(level: string | null | undefined): TagAppearance {
  return LOG_LEVEL_TAG[(level ?? '').toLowerCase()] ?? NEUTRAL_TAG;
}

/** Apparence du statut d'un conteneur de module Docker, avec repli neutre si inconnu. */
export function getModuleContainerStatusTag(status: string | null | undefined): TagAppearance {
  return MODULE_CONTAINER_STATUS_TAG[status ?? ''] ?? NEUTRAL_TAG;
}
