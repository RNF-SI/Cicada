import { Injectable, inject, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable, catchError, map, of, tap } from 'rxjs';

import { EtatAnnonceMiseAJour } from './annonce-mise-a-jour.service';

/**
 * Issue d'une mise à jour, écrite par le serveur (#796). `retour_demande` :
 * retour à la version d'avant voulu par l'administrateur
 * (`cicada-update rollback`), pas un échec (#800).
 */
export type SystemUpdateOutcome =
  'reussie' | 'a_jour' | 'annulee' | 'echec_retour_fait' | 'echec_sans_retour' | 'retour_demande';

/** #938 — État de l'annonce vu par le super admin. */
export interface GestionAnnonce extends EtatAnnonceMiseAJour {
  /** L'annonce a été notifiée à chaque compte actif. */
  notifiee: boolean;
  /** Personnes passées sur CICADA ces 15 dernières minutes (hors soi). */
  utilisateurs_actifs: number;
  /** Notifications envoyées par la dernière action (publier, retirer). */
  notifies?: number;
}

export interface DemandeAnnonce {
  debut: string;
  duree_minutes: number;
  message: string;
  notifier: boolean;
  email: boolean;
}

export interface SystemUpdateResult {
  success: boolean;
  version?: string;
  error?: string;
  timestamp: string;
  /** Absent pour une mise à jour faite par un paquet antérieur à #796 */
  statut?: SystemUpdateOutcome;
  depart?: string | null;
  cible?: string;
  /** bouton, commande, paquet, reprise, ou retour_version (cicada-restore --avec-sa-version, #800) */
  origine?: string | null;
  /** Vrai si la version précédente et la base d'avant ont été rétablies */
  retour_arriere?: boolean;
  sauvegarde?: string | null;
  journal?: string | null;
  /** Commande à lancer sur le serveur quand l'application est restée arrêtée */
  commande?: string | null;
  /** Service déjà en échec avant la mise à jour, toujours en échec après */
  avertissement?: string | null;
}

/** Sauvegardes de l'instance (#796) : faites chaque nuit et avant chaque mise à jour */
export interface SystemBackupInfo {
  nombre: number;
  dossier: string;
  /** #922 — place réellement occupée par toutes les sauvegardes (fichiers partagés comptés une fois). */
  place_totale?: number;
  derniere: {
    nom: string;
    date: string;
    raison?: string | null;
    version?: string | null;
    /** Contenu de la sauvegarde (base + fichiers déposés). */
    taille: number;
    /** #922 — ce qu'elle ajoute réellement sur le disque. */
    place?: number;
  } | null;
  /** #845 — dernière tentative, réussie ou non (nuit, avant mise à jour, manuelle). */
  derniere_tentative?: {
    date: string;
    raison?: string | null;
    ok: boolean;
    erreur?: string | null;
  } | null;
}

/** #845 — alerte sur les sauvegardes : dernière tentative en échec, ou plus de 48 h sans réussite. */
export interface SystemBackupAlert {
  code: 'echec' | 'ancienne';
  date?: string | null;
  erreur?: string | null;
  heures?: number;
  derniere_reussie?: string | null;
}

export interface SystemVersionInfo {
  current_version: string;
  update_available: boolean;
  latest_version: string | null;
  /** #974 — résumé, pour les utilisateurs, de la version disponible (Markdown à puces), ou nul */
  latest_summary?: string | null;
  /** #974 — notes détaillées de la version disponible (release GitHub), ou nul */
  latest_release_url?: string | null;
  last_check: string | null;
  /** Échec de la dernière interrogation de l'API de suivi, effacé par la suivante qui réussit */
  last_check_error?: string | null;
  /** Vérification demandée par le bouton, pas encore prise par le heartbeat de l'hôte */
  check_pending?: boolean;
  /** Déclencheur déposé par le bouton, pas encore consommé par l'updater de l'hôte */
  update_pending?: boolean;
  /** Dernière mise à jour faite par l'updater (réussie ou non) */
  last_update?: SystemUpdateResult | null;
  /** Dernière sauvegarde connue (#796) */
  last_backup?: SystemBackupInfo | null;
  /** #845 — alerte sur les sauvegardes, ou nul */
  backup_alert?: SystemBackupAlert | null;
  /** #844 — tâches de fond arrêtées (worker Celery ou beat), ou nul */
  taches_alerte?: SystemTachesAlert | null;
}

/** #844 — `worker` : le worker Celery ne répond pas ; `beat` : plus rien n'est programmé. */
export interface SystemTachesAlert {
  code: 'worker' | 'beat';
  /** Dernier passage d'une tâche programmée (null : jamais). */
  depuis: string | null;
  minutes: number | null;
}

/**
 * Ce que le service de suivi RNF sait de la structure (nom, contact), et ce
 * qu'on propose de lui dire. Rien n'est conservé par l'application.
 */
export interface DeclarationStructure {
  /** Faux sans jeton de suivi, ou si le suivi ne répond pas (`raison`). */
  disponible: boolean;
  raison: 'jeton_absent' | 'suivi_indisponible' | null;
  /** Le suivi connaît le nom de l'organisme. */
  declaree: boolean;
  structure: string;
  /** Une personne à prévenir est enregistrée au suivi, avec son accord. */
  contact_autorise: boolean;
  contact_nom: string;
  contact_email: string;
  /** Nom de l'instance et compte connecté, pour pré-remplir la saisie. */
  proposition: DemandeDeclaration;
}

/** Sans adresse de contact, l'accord n'est pas donné : le suivi efface le contact qu'il aurait. */
export interface DemandeDeclaration {
  structure: string;
  contact_nom: string;
  contact_email: string;
}

export interface TriggerUpdateResponse {
  success: boolean;
  message?: string;
  error?: string;
}

@Injectable({
  providedIn: 'root'
})
export class SystemUpdateService {
  private readonly http = inject(HttpClient);
  private readonly apiUrl = '/api/system';

  /**
   * #719 — Échéance (ms) jusqu'à laquelle une mise à jour lancée depuis cet
   * onglet est réputée en cours. Pendant ce temps, l'application redémarre :
   * les appels qui échouent faute de serveur ne sont pas des erreurs à
   * signaler (cf. `updateInterceptor`). L'échéance borne le cas où le suivi
   * s'arrête sans conclure (page quittée, updater muet).
   */
  private updateUntil = 0;

  /** Durée maximale d'une mise à jour, au-delà de laquelle on cesse de masquer les erreurs. */
  static readonly UPDATE_MAX_MS = 15 * 60 * 1000;

  markUpdateInProgress(): void {
    this.updateUntil = Date.now() + SystemUpdateService.UPDATE_MAX_MS;
  }

  markUpdateFinished(): void {
    this.updateUntil = 0;
  }

  isUpdateInProgress(): boolean {
    return Date.now() < this.updateUntil;
  }

  /**
   * #957 — Version plus récente publiée (pastille « Mise à jour » du menu),
   * ou null : application à jour, heartbeat absent, appel en échec.
   */
  readonly miseAJourDisponible = signal<string | null>(null);

  rafraichirMiseAJourDisponible(): void {
    this.http.get<Pick<SystemVersionInfo, 'update_available' | 'latest_version'>>(
      `${this.apiUrl}/mise-a-jour-disponible/`).subscribe({
      next: r => this.noterMiseAJour(r),
      error: () => this.miseAJourDisponible.set(null),
    });
  }

  private noterMiseAJour(info: Pick<SystemVersionInfo, 'update_available' | 'latest_version'>): void {
    this.miseAJourDisponible.set(info.update_available ? info.latest_version : null);
  }

  getVersion(): Observable<SystemVersionInfo> {
    return this.http.get<SystemVersionInfo>(`${this.apiUrl}/version/`).pipe(
      tap(info => this.noterMiseAJour(info)),
      catchError(() => of({
        current_version: '?',
        update_available: false,
        latest_version: null,
        last_check: null
      }))
    );
  }

  /**
   * Même appel, sans masquer l'erreur : pendant une mise à jour, « l'API ne
   * répond pas » est une information (l'application redémarre), pas une panne.
   */
  pollVersion(): Observable<SystemVersionInfo> {
    return this.http.get<SystemVersionInfo>(`${this.apiUrl}/version/`);
  }

  /**
   * #646 — Version applicative seule, affichée en pied de sidebar
   * d'administration. Endpoint distinct de `getVersion()`, réservé au super
   * admin : celui-ci est ouvert à tout compte authentifié.
   */
  getAppVersion(): Observable<string | null> {
    return this.http.get<{ version: string }>(`${this.apiUrl}/app-version/`).pipe(
      map(res => res.version),
      catchError(() => of(null))
    );
  }

  /** Demande à l'hôte d'interroger tout de suite l'API de suivi (heartbeat immédiat). */
  checkForUpdate(): Observable<{ success: boolean }> {
    return this.http.post<{ success: boolean }>(`${this.apiUrl}/check-update/`, {});
  }

  triggerUpdate(version: string): Observable<TriggerUpdateResponse> {
    return this.http.post<TriggerUpdateResponse>(`${this.apiUrl}/trigger-update/`, { version });
  }

  /** #938 — Annonce de mise à jour : état, personnes connectées. */
  getAnnonce(): Observable<GestionAnnonce> {
    return this.http.get<GestionAnnonce>(`${this.apiUrl}/annonce/gestion/`);
  }

  publierAnnonce(demande: DemandeAnnonce): Observable<GestionAnnonce> {
    return this.http.put<GestionAnnonce>(`${this.apiUrl}/annonce/gestion/`, demande);
  }

  retirerAnnonce(): Observable<GestionAnnonce> {
    return this.http.delete<GestionAnnonce>(`${this.apiUrl}/annonce/gestion/`);
  }

  /** Déclaration de la structure auprès du service de suivi RNF. */
  getDeclaration(): Observable<DeclarationStructure> {
    return this.http.get<DeclarationStructure>(`${this.apiUrl}/declaration/`);
  }

  declarerStructure(demande: DemandeDeclaration): Observable<DeclarationStructure> {
    return this.http.put<DeclarationStructure>(`${this.apiUrl}/declaration/`, demande);
  }
}
