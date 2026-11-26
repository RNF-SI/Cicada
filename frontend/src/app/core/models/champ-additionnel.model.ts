/**
 * #126 — Champs additionnels définis par l'instance.
 *
 * Une structure ajoute elle-même au formulaire du plan les informations qui lui
 * sont propres. La définition (ce fichier) vit sur l'instance ; les valeurs
 * sont gardées sur le plan, indexées par `code`.
 */
export type EmplacementChamp = 'plan';

export type TypeChamp = 'texte' | 'texte_long' | 'nombre' | 'date' | 'booleen' | 'liste' | 'lien';

export const TYPES_CHAMP: TypeChamp[] = ['texte', 'texte_long', 'nombre', 'date', 'booleen', 'liste', 'lien'];

export interface ChoixChamp {
  /** Ce qui est enregistré. */
  code: string;
  /** Ce qui est affiché. */
  libelle: string;
}

export interface ChampAdditionnel {
  id: number;
  /** Nom technique : clé des valeurs et de l'API, fixé à la création. */
  code: string;
  emplacement: EmplacementChamp;
  libelle: string;
  aide: string;
  /** Fixé à la création. */
  type_champ: TypeChamp;
  choix: ChoixChamp[];
  obligatoire: boolean;
  ordre: number;
  actif: boolean;
  /** Décoché : la valeur n'est pas recopiée dans une nouvelle version du plan. */
  repris_nouvelle_version: boolean;
  api_publique: boolean;
  /** Coché : le champ se renseigne aussi sur un plan validé. */
  modifiable_plan_valide: boolean;
  /** Nombre d'éléments qui portent une valeur (écran d'administration). */
  nb_valeurs: number;
}

/** Ce qu'on envoie pour créer ou modifier un champ. */
export type SaisieChampAdditionnel = Partial<Omit<ChampAdditionnel, 'id' | 'nb_valeurs'>>;

export type ValeurChamp = string | number | boolean | null;

/** Valeurs d'un objet, indexées par le code du champ. */
export type ValeursChamps = Record<string, ValeurChamp>;

/** Une valeur renseignée, prête à afficher (libellé du champ, valeur en clair). */
export interface ValeurAffichee {
  code: string;
  libelle: string;
  type: TypeChamp;
  valeur: ValeurChamp;
  affichage: string;
}

/** Erreurs du serveur, par code de champ. */
export type ErreursChamps = Record<string, string>;
