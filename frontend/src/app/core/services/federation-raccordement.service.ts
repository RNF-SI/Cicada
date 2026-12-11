import { Injectable, inject } from '@angular/core';
import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import { Observable, tap } from 'rxjs';

import { ExplorationService } from './exploration.service';

/**
 * #696 / #698 — État du raccordement de l'instance au hub d'exploration.
 *
 * Contrat servi par `GET /api/federation/raccordement/` (super admin). Aucun
 * jeton ni empreinte n'y figure : on ne sait que s'ils sont définis.
 */
export type SourceJetons = 'environnement' | 'saisie' | 'adhesion' | null;
/** Origine d'une valeur : le `.env` du serveur (prime, non modifiable ici), la base, ou absente. */
export type OrigineValeur = 'environnement' | 'base' | null;
/** `envoi_incertain` (#923) : demande envoyée, réponse de RNF non reçue. */
export type StatutAdhesion = '' | 'envoi_incertain' | 'en_attente' | 'code_envoye' | 'acceptee' | 'refusee';
export type NiveauDiagnostic = 'erreur' | 'attention' | 'info' | 'ok';

export type CleDiagnostic =
  | 'identite_manquante'
  | 'adhesion_refusee'
  | 'adhesion_code_envoye'
  | 'adhesion_en_attente'
  | 'non_raccorde'
  | 'jeton_depot_absent'
  | 'retrait_en_attente'
  | 'partage_inactif'
  | 'derniere_publication_echec'
  | 'aucune_publication'
  /** #701 — plus de 48 h sans publication réussie. */
  | 'publication_en_retard'
  | 'ok';

/** Clés d'erreur renvoyées par le backend (ou déduites côté client). */
export const CLES_ERREUR_RACCORDEMENT = [
  'identite_manquante',
  'identite_invalide',
  'identite_verrouillee',
  'identifiant_pris',
  'suivi_indisponible',
  'jeton_suivi_absent',
  'deja_acceptee',
  'jetons_environnement',
  'jetons_saisis',
  'valeur_environnement',
  'configuration_invalide',
  'hub_injoignable',
  'jeton_refuse',
  'contact_invalide',
  'code_invalide',
  'code_expire',
  'trop_d_essais',
  'pas_de_code',
  // #923 — confirmation sans réponse ; code collé dans un champ de jeton.
  'reponse_non_recue',
  'code_au_mauvais_endroit',
  'erreur_inconnue',
] as const;
export type CleErreurRaccordement = (typeof CLES_ERREUR_RACCORDEMENT)[number];

export interface ConfigurationRaccordement {
  instance_id: string;
  instance_libelle: string;
  /** Adresse publique de l'instance, ou chaîne vide. */
  url_publique: string;
  identite_valide: boolean;
  /** L'identifiant est engagé dans une adhésion : il ne se modifie plus. */
  identifiant_verrouille: boolean;
  hub_url: string;
  source_jetons: SourceJetons;
  jeton_depot_defini: boolean;
  jeton_lecture_defini: boolean;
  /** Source effective de l'exploration (réglage de l'interface, sinon `.env`). */
  exploration_source: 'local' | 'hub' | string;
  /** Ce que dit `CICADA_EXPLORATION_SOURCE` (choix « selon le serveur »). */
  exploration_source_serveur: 'local' | 'hub' | string;
  /** URL du hub RNF, pour pré-remplir la saisie (#695). */
  hub_url_defaut: string;
  origines: {
    hub_url: OrigineValeur;
    jeton_depot: OrigineValeur;
    jeton_lecture: OrigineValeur;
    exploration_source: 'environnement' | 'base';
    instance_id: OrigineValeur;
    instance_libelle: OrigineValeur;
    url_publique: OrigineValeur;
  };
  relais_actif: boolean;
  publication_auto: boolean;
  partage: boolean;
  suivi_disponible: boolean;
}

export interface AdhesionHub {
  statut: StatutAdhesion;
  demandee_le: string | null;
  /** Échéance du code de confirmation envoyé par RNF (statut `code_envoye`). */
  code_expire_le: string | null;
  /** Adresse de contact donnée dans la demande (RNF y écrit). */
  contact_email: string;
  motif: string;
  possible: boolean;
  erreur_suivi: string | null;
}

export interface PublicationHub {
  date: string;
  origine: 'nuit' | 'manuelle' | 'relance';
  resultat: 'reussie' | 'echec' | 'ignoree' | 'retrait';
  plans: number;
  documents: number;
  depublies: number;
  message: string;
}

export interface DiagnosticRaccordement {
  niveau: NiveauDiagnostic;
  cle: CleDiagnostic;
  parametres: Record<string, string | number>;
}

export interface EtatRaccordement {
  configuration: ConfigurationRaccordement;
  adhesion: AdhesionHub;
  publications: PublicationHub[];
  /** #701 — date de la dernière publication réussie (ISO), ou null. */
  derniere_publication_reussie?: string | null;
  diagnostic: DiagnosticRaccordement;
}

/** Corps de `POST /api/federation/raccordement/adhesion/` : qui RNF doit contacter. */
export interface DemandeAdhesion {
  contact_nom: string;
  contact_email: string;
  contact_telephone: string;
  message: string;
}

/** Corps de `POST /api/federation/raccordement/contact/` (nom et e-mail : l'utilisateur connecté, côté serveur). */
export interface MessageContactRnf {
  sujet: string;
  message: string;
}

/**
 * Corps de `PATCH /api/federation/raccordement/configuration/` (#695). Tous les
 * champs sont facultatifs : seuls ceux envoyés sont modifiés. Les jetons
 * remplacent la valeur en place et ne sont jamais relus. `exploration_source`
 * vide = suivre la configuration du serveur.
 */
export interface SaisieRaccordement {
  hub_url?: string;
  jeton_depot?: string;
  jeton_lecture?: string;
  effacer_jetons?: boolean;
  exploration_source?: '' | 'local' | 'hub';
}

/**
 * Corps de `PATCH /api/federation/raccordement/identite/`. Seuls les champs
 * envoyés sont modifiés ; un champ fixé par le `.env` du serveur est refusé.
 */
export interface SaisieIdentite {
  instance_id?: string;
  instance_libelle?: string;
  url_publique?: string;
}

/** Résultat de `POST /api/federation/raccordement/verifier/`. */
export interface VerificationHub {
  hub_joignable: boolean;
  instance_reconnue: boolean | null;
  active: boolean | null;
  derniere_publication: string | null;
  plans: number | null;
  contenus: number | null;
  erreur: string | null;
}

/**
 * Extrait la clé d'erreur d'une réponse HTTP du raccordement.
 *
 * Le backend la place dans le corps (`erreur`, `code` ou `cle` selon la vue,
 * voire `detail`). Toute valeur hors de la liste connue retombe sur
 * `erreur_inconnue` : afficher une clé i18n inexistante montrerait la clé brute
 * à l'utilisateur.
 */
export function cleErreurRaccordement(err: unknown): CleErreurRaccordement {
  const corps = err instanceof HttpErrorResponse ? err.error : (err as { error?: unknown })?.error;
  if (corps && typeof corps === 'object') {
    const c = corps as Record<string, unknown>;
    for (const champ of ['erreur', 'code', 'cle', 'detail']) {
      const valeur = c[champ];
      if (typeof valeur === 'string' && (CLES_ERREUR_RACCORDEMENT as readonly string[]).includes(valeur)) {
        return valeur as CleErreurRaccordement;
      }
    }
  }
  return 'erreur_inconnue';
}

/**
 * Essais restants renvoyés avec l'erreur `code_invalide`, ou `null` si absents.
 */
export function essaisRestants(err: unknown): number | null {
  const corps = err instanceof HttpErrorResponse ? err.error : (err as { error?: unknown })?.error;
  const valeur = corps && typeof corps === 'object' ? (corps as Record<string, unknown>)['essais_restants'] : null;
  return typeof valeur === 'number' ? valeur : null;
}

/**
 * Code tel que saisi → forme envoyée : majuscules, sans espaces ni tirets.
 * Le serveur normalise de son côté ; on le fait aussi pour juger qu'un code est
 * complet avant d'activer le bouton.
 */
export function normaliserCode(code: string): string {
  return (code ?? '').toUpperCase().replace(/[\s-]/g, '');
}

@Injectable({ providedIn: 'root' })
export class FederationRaccordementService {
  private readonly http = inject(HttpClient);
  private readonly exploration = inject(ExplorationService);
  private readonly apiUrl = '/api/federation/raccordement/';

  /** État complet (actualise l'adhésion en attente auprès du suivi côté serveur). */
  etat(): Observable<EtatRaccordement> {
    return this.http.get<EtatRaccordement>(this.apiUrl);
  }

  /** Vérification en direct du hub : joignable ? instance reconnue et active ? */
  verifier(): Observable<VerificationHub> {
    return this.http.post<VerificationHub>(`${this.apiUrl}verifier/`, {});
  }

  /** Tire les jetons, envoie la demande d'adhésion au suivi RNF, renvoie l'état. */
  demanderAdhesion(demande: DemandeAdhesion): Observable<EtatRaccordement> {
    return this.http.post<EtatRaccordement>(`${this.apiUrl}adhesion/`, demande);
  }

  /**
   * Saisit le code de confirmation envoyé par RNF. Succès ⇒ adhésion acceptée et
   * enrôlement sur le hub, l'état complet est renvoyé. Le code n'est ni stocké ni
   * journalisé : il ne transite que dans cette requête.
   */
  confirmerCode(code: string): Observable<EtatRaccordement> {
    return this.http.post<EtatRaccordement>(`${this.apiUrl}confirmation/`, { code })
      // #703 — l'adhésion acceptée peut ouvrir le relais vers le hub.
      .pipe(tap(() => this.exploration.oublierInstances()));
  }

  /** Saisie manuelle de l'URL, des jetons et du relais (#695) ; renvoie l'état. */
  configurer(saisie: SaisieRaccordement): Observable<EtatRaccordement> {
    return this.http.patch<EtatRaccordement>(`${this.apiUrl}configuration/`, saisie)
      // #703 — le relais a pu basculer : l'exploration ne doit pas garder la
      // liste des structures de l'ancien mode.
      .pipe(tap(() => this.exploration.oublierInstances()));
  }

  /** Identifiant, nom et adresse publique de l'instance ; renvoie l'état. */
  definirIdentite(saisie: SaisieIdentite): Observable<EtatRaccordement> {
    return this.http.patch<EtatRaccordement>(`${this.apiUrl}identite/`, saisie)
      // Le nom de la structure s'affiche dans l'exploration (provenance, filtre).
      .pipe(tap(() => this.exploration.oublierInstances()));
  }

  /** Écrit à RNF (si@rnfrance.org) via l'API de suivi. */
  contacterRnf(message: MessageContactRnf): Observable<void> {
    return this.http.post<void>(`${this.apiUrl}contact/`, message);
  }
}
