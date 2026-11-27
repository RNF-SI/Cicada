/**
 * User model matching the backend API response
 */
export interface User {
  id: number;
  email: string;
  nom_role?: string;
  prenom_role?: string;
  identifiant?: string;
  organisme?: Organisme;
  niveau_role: UserRole;
  is_staff: boolean;
  is_active: boolean;
  active?: boolean;  // Backend field
  is_referent?: boolean;  // Computed: true if user is site or plan referent
  date_joined?: string;
  last_login?: string;
  // RGPD fields
  deletion_requested_at?: string | null;
  is_anonymized?: boolean;
  anonymized_at?: string | null;
  /** #746 — Vrai tant que la version en vigueur des CGU n'est pas acceptée. */
  cgu_a_accepter?: boolean;
  cgu_acceptees_le?: string | null;
}

export interface Organisme {
  id_organisme: number;
  uuid_organisme?: string;
  nom_organisme: string;
  adresse_organisme?: string;
  cp_organisme?: string;
  ville_organisme?: string;
  tel_organisme?: string;
  email_organisme?: string;
  type_organisme_code?: string;
  type_organisme_label?: string;
}

/**
 * User role levels - matches backend permission system
 * Note: Le role 'referent' a ete supprime. Un utilisateur est considere comme
 * "referent" s'il est referent d'au moins un site ou plan de gestion.
 * Ceci est verifie cote backend via is_referent().
 */
export type UserRole = 'utilisateur' | 'redacteur' | 'admin_og' | 'redacteur_principal' | 'super_admin';

/**
 * Authentication tokens from JWT
 */
export interface AuthTokens {
  access: string;
  refresh: string;
}

/**
 * Login request payload
 * Accepts either email or username (identifiant)
 */
export interface LoginRequest {
  username: string;  // Can be email or identifiant
  password: string;
}

/**
 * #689 — Mode de connexion de l'instance : comptes CICADA, OU comptes d'un
 * GeoNature / UsersHub. Un seul à la fois, jamais les deux.
 */
export type LoginModeCode = 'local' | 'geonature';

export interface LoginMode {
  mode: LoginModeCode;
  /** Nom affiché du système de connexion externe (« RNF »…). */
  libelle?: string;
  /** #690 — formulaire identifiant / mot de passe proposé (absent = oui). */
  mot_de_passe?: boolean;
  /** #690 — fournisseurs d'identité actifs (Keycloak…), un bouton chacun. */
  fournisseurs?: FournisseurConnexion[];
}

/** #690 — fournisseur d'identité proposé sur la page de connexion. */
export interface FournisseurConnexion {
  code: string;
  libelle: string;
}

/**
 * Login response from backend
 */
export interface LoginResponse {
  access: string;
  refresh: string;
  user: User;
}

/**
 * Token refresh response
 */
export interface RefreshResponse {
  access: string;
  /** Présent quand ROTATE_REFRESH_TOKENS est actif côté backend. */
  refresh?: string;
}

/**
 * Impersonation info stored in localStorage
 */
export interface ImpersonationInfo {
  isImpersonating: boolean;
  impersonator: {
    id: number;
    email: string;
    nom_role?: string;
    prenom_role?: string;
  };
  logId: number;
  startedAt: string;
}

/**
 * Response from impersonation start endpoint
 */
export interface ImpersonationResponse {
  access: string;
  refresh: string;
  user: User;
  impersonation: ImpersonationInfo;
}

/**
 * Response from stop impersonation endpoint
 */
export interface StopImpersonationResponse {
  access: string;
  refresh: string;
  user: User;
  message: string;
}
