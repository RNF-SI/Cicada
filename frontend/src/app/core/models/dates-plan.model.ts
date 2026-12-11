/**
 * #954 — Changer les dates d'un plan qui a déjà des actions.
 *
 * `GET /api/plans/plans/{id}/apercu-dates/?debut=&fin=` décrit, pour chaque
 * choix, ce qui sera effacé ; la modification du plan porte ensuite le choix
 * (`programmation_dates`) et, si du suivi est effacé, `?effacer_suivi=1`.
 */
export type ModeDatesPlan = 'decaler' | 'conserver';

export interface ElementSuiviEfface {
  type: 'action' | 'metrique' | 'indicateur' | 'planification';
  libelle: string;
  /** Ce qui est saisi (« suivi saisi en 2025 », « 2 mesures (2025) »…). */
  suivi: string;
}

export interface EffetDatesPlan {
  /** Années dont la programmation avance (négatif : recule) ; 0 sans décalage. */
  decalage: number;
  /** Actions dont des années de programmation saisie sont effacées. */
  programmation_perdue: { libelle: string; annees: string }[];
  suivi: ElementSuiviEfface[];
  /** Du suivi est effacé, mais l'utilisateur ne peut pas le lire. */
  suivi_masque: boolean;
  porte_du_suivi: boolean;
}

export interface ApercuDatesPlan {
  /** La première année change et des actions ont de la programmation saisie. */
  choix_requis: boolean;
  modes: Partial<Record<ModeDatesPlan, EffetDatesPlan>>;
}

export interface ChoixDatesPlan {
  mode: ModeDatesPlan;
  /** Le suivi listé est effacé : confirmé deux fois (case + « Êtes-vous sûr ? »). */
  effacerSuivi: boolean;
}

/** Rien à demander : pas de choix, rien d'effacé. */
export function apercuSansEffet(apercu: ApercuDatesPlan): boolean {
  const effet = apercu.modes.conserver;
  return !apercu.choix_requis && !!effet
    && !effet.programmation_perdue.length && !effet.porte_du_suivi;
}
