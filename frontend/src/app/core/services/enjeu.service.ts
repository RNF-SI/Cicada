/**
 * Service pour la gestion des Enjeux, FCR et Responsabilites.
 */
import { Injectable, inject, signal, computed } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { Router } from '@angular/router';
import { referenceDistante } from '../interceptors/plan-distant.interceptor';
import { Observable, of, tap, catchError, throwError, map } from 'rxjs';

import {
  Enjeu,
  EnjeuDocument,
  EnjeuCreatePayload,
  FcrCreatePayload,
  EnjeuUpdatePayload,
  PlanEnjeuxResponse,
  EnjeuStats,
  EnjeuFilters,
  PaginatedEnjeuxResponse,
  FacteurInfluence,
  FacteurInfluenceCreatePayload,
  Pression,
  PressionCreatePayload,
  ObjectifLongTerme,
  ObjectifLongTermeCreatePayload,
  NiveauExigence,
  NiveauExigenceCreatePayload,
  ObjectifOperationnel,
  ObjectifOperationnelCreatePayload,
  ResultatAttendu,
  ResultatAttenduCreatePayload,
  Indicateur,
  IndicateurCreatePayload,
  Metrique,
  MetriqueCreatePayload,
  Mesure,
  MesureCreatePayload,
  Operation,
  OperationCreatePayload,
  VentilationDefaults,
  Responsabilite,
  ResponsabiliteCreatePayload,
  SiteResponsabilitesResponse,
  ResponsabiliteStats,
  TaxonRef,
  HabitatRef
} from '../models/enjeu.model';
import { MindmapNode } from '../models/mindmap.model';

/** #355 — Réponse de l'endpoint de surcharge du niveau de réalisation global. */
export interface GlobalRealisationResponse {
  id_operation: number;
  niveau_realisation_global_mnemonique: string | null;
  niveau_realisation_global_label: string | null;
  niveau_realisation_global_manuel: boolean;
  niveau_realisation_global_commentaire?: string | null;
}

/** #356 — Réponse de l'endpoint de surcharge d'évaluation globale d'un indicateur. */
export interface IndicateurGlobalEvalResponse {
  id_indicateur: number;
  score_override: number | null;
  commentaire: string | null;
  manuel: boolean;
}

/** #355 — Évaluation globale d'un indicateur (tableau de bord). */
export interface IndicateurMetriqueGlobal {
  id_metrique: number;
  nom_metrique: string;
  etat_reference: string | null;
  sens_variation: string | null;
  series: { annee: number; valeur: string | null; score: number | null }[];
  etat_courant: { annee: number; score: number } | null;
  moyenne: number | null;
  tendance: 'hausse' | 'baisse' | 'stable';
}

export interface IndicateurGlobalResponse {
  id_indicateur: number;
  nom_indicateur: string;
  type_indicateur: string | null;
  type_indicateur_label: string | null;
  metriques: IndicateurMetriqueGlobal[];
  serie: { annee: number; score: number }[];
  etat_courant_score: number | null;
  moyenne_score: number | null;
  tendance: 'hausse' | 'baisse' | 'stable';
  // #356 — Surcharge manuelle d'interprétation (icône forcée + commentaire).
  score_override?: number | null;
  commentaire?: string | null;
  etat_courant_effectif?: number | null;
  manuel?: boolean;
}

/** #741 — réglages effectifs du suivi d'une action. */
/** #761 — réglages du 1er suivi saisi du plan (null : aucun suivi dans le plan). */
export interface SuiviDefaults {
  plan_id: number;
  source_operation_id: number | null;
  declinaison_par_type_cout_realise: boolean | null;
  declinaison_par_poste_realise: boolean | null;
}

export interface SuiviReglages {
  id_operation: number;
  declinaison_par_type_cout_realise: boolean;
  cout_salarial_auto_realise: boolean;
  /** Cochée d'office : la programmation est déclinée par type de coût. */
  declinaison_verrouillee: boolean;
  /** #760 — temps réalisé décliné par type de poste. */
  declinaison_par_poste_realise: boolean;
  /** #760 — cochée d'office : la programmation est déclinée par poste. */
  declinaison_poste_verrouillee: boolean;
}

@Injectable({
  providedIn: 'root'
})
export class EnjeuService {
  private readonly http = inject(HttpClient);
  private readonly router = inject(Router);

  /**
   * #861 — Le numéro d'un plan est une séquence locale : le plan n° 42 de
   * cette instance et un plan distant n° 42 (exploration, `/plans/rnf:slug/…`,
   * relayé par `planDistantInterceptor`) ont le même `plan_id`. La clé du
   * cache porte donc aussi la provenance, lue comme le fait l'intercepteur.
   */
  private cleCacheCourante: string | null = null;

  private cleCache(planId: number): string {
    return `${referenceDistante(this.router.url) ?? 'local'}#${planId}`;
  }
  private readonly apiUrl = '/api/plans';

  // Signals for reactive state
  private loadingSignal = signal<boolean>(false);
  private errorSignal = signal<string | null>(null);
  private currentPlanEnjeuxSignal = signal<PlanEnjeuxResponse | null>(null);

  // Public readonly signals
  readonly loading = this.loadingSignal.asReadonly();
  readonly error = this.errorSignal.asReadonly();
  readonly currentPlanEnjeux = this.currentPlanEnjeuxSignal.asReadonly();

  // Computed signals
  readonly hasEnjeux = computed(() => {
    const data = this.currentPlanEnjeuxSignal();
    return data ? (data.total_enjeux + data.total_fcr) > 0 : false;
  });

  readonly totalCount = computed(() => {
    const data = this.currentPlanEnjeuxSignal();
    return data ? data.total_enjeux + data.total_fcr : 0;
  });

  // ==========================================================================
  // Enjeux CRUD
  // ==========================================================================

  /**
   * Build HttpParams from filters.
   */
  private buildEnjeuParams(filters?: EnjeuFilters): HttpParams {
    let params = new HttpParams();

    if (filters) {
      if (filters.id_pg) params = params.set('id_pg', filters.id_pg.toString());
      if (filters.categorie) params = params.set('categorie', filters.categorie);
      if (filters.is_enjeu !== undefined) params = params.set('is_enjeu', filters.is_enjeu.toString());
      if (filters.is_fcr !== undefined) params = params.set('is_fcr', filters.is_fcr.toString());
      if (filters.rang) params = params.set('rang', filters.rang.toString());
      if (filters.rang_min) params = params.set('rang_min', filters.rang_min.toString());
      if (filters.rang_max) params = params.set('rang_max', filters.rang_max.toString());
      if (filters.categorie_ecologique !== undefined) {
        params = params.set('categorie_ecologique', filters.categorie_ecologique.toString());
      }
      if (filters.habitat !== undefined) params = params.set('habitat', filters.habitat.toString());
      if (filters.espece !== undefined) params = params.set('espece', filters.espece.toString());
      if (filters.processus !== undefined) params = params.set('processus', filters.processus.toString());
      if (filters.categorie_fcr) params = params.set('categorie_fcr', filters.categorie_fcr);
      if (filters.has_taxons !== undefined) params = params.set('has_taxons', filters.has_taxons.toString());
      if (filters.has_habitats !== undefined) params = params.set('has_habitats', filters.has_habitats.toString());
      if (filters.search) params = params.set('search', filters.search);
      if (filters.page) params = params.set('page', filters.page.toString());
    }

    return params;
  }

  /**
   * Get paginated list of enjeux.
   */
  getEnjeux(filters?: EnjeuFilters): Observable<PaginatedEnjeuxResponse> {
    this.loadingSignal.set(true);
    this.errorSignal.set(null);
    const params = this.buildEnjeuParams(filters);

    return this.http.get<PaginatedEnjeuxResponse>(`${this.apiUrl}/enjeux/`, { params }).pipe(
      tap(() => this.loadingSignal.set(false)),
      catchError(err => {
        this.loadingSignal.set(false);
        this.errorSignal.set(err.message || 'Error loading enjeux');
        return throwError(() => err);
      })
    );
  }

  /**
   * Get enjeux and FCR for a specific plan.
   * Uses cached data if already loaded for the same plan.
   */
  getPlanEnjeux(planId: number, forceRefresh = false): Observable<PlanEnjeuxResponse> {
    const cached = this.currentPlanEnjeuxSignal();
    const cle = this.cleCache(planId);
    if (!forceRefresh && cached && cached.plan_id === planId && this.cleCacheCourante === cle) {
      return of(cached);
    }

    this.loadingSignal.set(true);
    this.errorSignal.set(null);

    return this.http.get<PlanEnjeuxResponse>(`${this.apiUrl}/enjeux/by-plan/${planId}/`).pipe(
      tap(response => {
        this.cleCacheCourante = cle;
        this.currentPlanEnjeuxSignal.set(response);
        this.loadingSignal.set(false);
      }),
      catchError(err => {
        this.loadingSignal.set(false);
        this.errorSignal.set(err.message || 'Error loading plan enjeux');
        return throwError(() => err);
      })
    );
  }

  /**
   * #355 — Surcharge manuelle du niveau de réalisation GLOBAL d'une action.
   * `mnemonique = null` retire la surcharge (retour au calcul automatique).
   */
  setGlobalRealisation(
    operationId: number,
    niveauId: number | null,
    commentaire?: string
  ): Observable<GlobalRealisationResponse> {
    const url = `${this.apiUrl}/realisations/global-realisation/${operationId}/`;
    // Effacement complet : ni niveau, ni commentaire fourni → retour au calcul auto.
    if (niveauId === null && commentaire === undefined) {
      return this.http.delete<GlobalRealisationResponse>(url);
    }
    // #356 — Le niveau peut être null (commentaire seul) : le mode manuel reste off.
    return this.http.post<GlobalRealisationResponse>(url, {
      id_niveau_realisation: niveauId,
      commentaire_override: commentaire ?? '',
    });
  }

  /**
   * #741 — réglages du tableau budgétaire du SUIVI d'une action (réalisé
   * décliné par type de coût, coût salarial réalisé calculé ou saisi).
   */
  setSuiviReglages(
    operationId: number,
    reglages: {
      declinaison_par_type_cout_realise?: boolean;
      cout_salarial_auto_realise?: boolean;
      declinaison_par_poste_realise?: boolean;
    },
  ): Observable<SuiviReglages> {
    return this.http.post<SuiviReglages>(
      `${this.apiUrl}/realisations/suivi-reglages/${operationId}/`, reglages,
    );
  }

  /**
   * #355 — Évaluation globale d'un indicateur (série annuelle, état courant,
   * moyenne, tendance) pour la page globale du tableau de bord.
   */
  getIndicateurGlobal(indicateurId: number): Observable<IndicateurGlobalResponse> {
    return this.http.get<IndicateurGlobalResponse>(
      `${this.apiUrl}/indicateurs/${indicateurId}/global/`
    );
  }

  /**
   * #356 — Surcharge manuelle de l'évaluation globale d'un indicateur.
   * `score = null` retire l'icône forcée (le commentaire reste si fourni).
   * Si `score = null` ET `commentaire = undefined` → suppression complète.
   */
  setIndicateurGlobalEval(
    indicateurId: number,
    score: number | null,
    commentaire?: string
  ): Observable<IndicateurGlobalEvalResponse> {
    const url = `${this.apiUrl}/indicateur-mesures/global-evaluation/${indicateurId}/`;
    if (score === null && commentaire === undefined) {
      return this.http.delete<IndicateurGlobalEvalResponse>(url);
    }
    return this.http.post<IndicateurGlobalEvalResponse>(url, {
      score_override: score,
      commentaire_override: commentaire ?? '',
    });
  }

  /**
   * Get a single enjeu by ID.
   */
  getEnjeu(id: number): Observable<Enjeu> {
    return this.http.get<Enjeu>(`${this.apiUrl}/enjeux/${id}/`);
  }

  /**
   * Create a new enjeu.
   */
  createEnjeu(payload: EnjeuCreatePayload): Observable<Enjeu> {
    this.loadingSignal.set(true);
    this.errorSignal.set(null);

    return this.http.post<Enjeu>(`${this.apiUrl}/enjeux/`, payload).pipe(
      tap(() => this.loadingSignal.set(false)),
      catchError(err => {
        this.loadingSignal.set(false);
        this.errorSignal.set(err.message || 'Error creating enjeu');
        return throwError(() => err);
      })
    );
  }

  /**
   * Create a new FCR.
   */
  createFcr(payload: FcrCreatePayload): Observable<Enjeu> {
    this.loadingSignal.set(true);
    this.errorSignal.set(null);

    return this.http.post<Enjeu>(`${this.apiUrl}/enjeux/`, payload).pipe(
      tap(() => this.loadingSignal.set(false)),
      catchError(err => {
        this.loadingSignal.set(false);
        this.errorSignal.set(err.message || 'Error creating FCR');
        return throwError(() => err);
      })
    );
  }

  /**
   * Update an existing enjeu or FCR.
   */
  updateEnjeu(id: number, payload: EnjeuUpdatePayload): Observable<Enjeu> {
    this.loadingSignal.set(true);
    this.errorSignal.set(null);

    return this.http.patch<Enjeu>(`${this.apiUrl}/enjeux/${id}/`, payload).pipe(
      tap(() => this.loadingSignal.set(false)),
      catchError(err => {
        this.loadingSignal.set(false);
        this.errorSignal.set(err.message || 'Error updating enjeu');
        return throwError(() => err);
      })
    );
  }

  // ════════════════════════════════════════════════════════════════
  // #237 — Documents du patrimoine « Documents » d'un enjeu
  // ════════════════════════════════════════════════════════════════

  /** Téléverse un document numérique (fichier) rattaché à un enjeu. */
  uploadEnjeuDocument(enjeuId: number, file: File, titre?: string): Observable<EnjeuDocument> {
    const form = new FormData();
    form.append('id_enjeu', String(enjeuId));
    form.append('support', 'numerique');
    form.append('fichier', file);
    if (titre) form.append('titre', titre);
    return this.http.post<EnjeuDocument>(`${this.apiUrl}/enjeux-fichiers/`, form);
  }

  /** Ajoute une référence de document papier (sans fichier). */
  addEnjeuPaperDocument(enjeuId: number, titre: string, description?: string): Observable<EnjeuDocument> {
    return this.http.post<EnjeuDocument>(`${this.apiUrl}/enjeux-fichiers/`, {
      id_enjeu: enjeuId,
      support: 'papier',
      titre,
      description: description || '',
    });
  }

  /** Supprime un document (numérique ou papier) d'un enjeu. */
  deleteEnjeuDocument(documentId: number): Observable<void> {
    return this.http.delete<void>(`${this.apiUrl}/enjeux-fichiers/${documentId}/`);
  }

  /** Télécharge le fichier d'un document numérique sous forme de blob. */
  downloadEnjeuDocumentBlob(documentId: number): Observable<Blob> {
    return this.http.get(`${this.apiUrl}/enjeux-fichiers/${documentId}/download/`, {
      responseType: 'blob',
    });
  }

  /**
   * Delete an enjeu or FCR.
   */
  deleteEnjeu(id: number): Observable<void> {
    this.loadingSignal.set(true);
    this.errorSignal.set(null);

    return this.http.delete<void>(`${this.apiUrl}/enjeux/${id}/`).pipe(
      tap(() => this.loadingSignal.set(false)),
      catchError(err => {
        this.loadingSignal.set(false);
        this.errorSignal.set(err.message || 'Error deleting enjeu');
        return throwError(() => err);
      })
    );
  }

  /**
   * Get enjeu statistics.
   */
  getEnjeuStats(): Observable<EnjeuStats> {
    return this.http.get<EnjeuStats>(`${this.apiUrl}/enjeux/stats/`);
  }

  // ==========================================================================
  // Taxon operations
  // ==========================================================================

  /**
   * Add a taxon to an enjeu.
   */
  addTaxon(enjeuId: number, taxon: TaxonRef): Observable<TaxonRef> {
    return this.http.post<TaxonRef>(
      `${this.apiUrl}/enjeux/${enjeuId}/add_taxon/`,
      taxon
    );
  }

  /**
   * Remove a taxon from an enjeu.
   */
  removeTaxon(enjeuId: number, cdNom: number): Observable<void> {
    return this.http.delete<void>(
      `${this.apiUrl}/enjeux/${enjeuId}/remove_taxon/${cdNom}/`
    );
  }

  // ==========================================================================
  // Habitat operations
  // ==========================================================================

  /**
   * Add a habitat to an enjeu.
   */
  addHabitat(enjeuId: number, habitat: HabitatRef): Observable<HabitatRef> {
    return this.http.post<HabitatRef>(
      `${this.apiUrl}/enjeux/${enjeuId}/add_habitat/`,
      habitat
    );
  }

  /**
   * Remove a habitat from an enjeu.
   */
  removeHabitat(enjeuId: number, cdHab: string): Observable<void> {
    return this.http.delete<void>(
      `${this.apiUrl}/enjeux/${enjeuId}/remove_habitat/${encodeURIComponent(cdHab)}/`
    );
  }

  // ==========================================================================
  // Facteurs d'Influence CRUD
  // ==========================================================================

  /**
   * Create a new facteur d'influence.
   */
  createFacteurInfluence(payload: FacteurInfluenceCreatePayload): Observable<FacteurInfluence> {
    return this.http.post<FacteurInfluence>(`${this.apiUrl}/facteurs-influence/`, payload);
  }

  /**
   * Update a facteur d'influence.
   */
  updateFacteurInfluence(id: number, payload: Partial<FacteurInfluenceCreatePayload>): Observable<FacteurInfluence> {
    return this.http.patch<FacteurInfluence>(`${this.apiUrl}/facteurs-influence/${id}/`, payload);
  }

  /**
   * Delete a facteur d'influence.
   */
  deleteFacteurInfluence(id: number, partout = false): Observable<void> {
    // #953 — `partout` : sous tous ses enjeux, y compris là où ses pressions
    // diffèrent (le serveur regroupe ses lignes avant de supprimer).
    return this.http.delete<void>(`${this.apiUrl}/facteurs-influence/${id}/`, {
      ...(partout ? { params: { variantes: '1' } } : {}),
    });
  }

  /**
   * #552 — Lie (partage) ce facteur à un enjeu supplémentaire. Entité UNIQUE :
   * toute modification se répercute sous tous les enjeux liés.
   */
  linkFacteurToEnjeu(id: number, enjeuId: number, pressionIds?: number[]): Observable<FacteurInfluence> {
    // #953 — `pressionIds` : les pressions du facteur qui le suivent sous cet
    // enjeu (absent : toutes).
    return this.http.post<FacteurInfluence>(`${this.apiUrl}/facteurs-influence/${id}/link/`, {
      enjeu_id: enjeuId,
      ...(pressionIds ? { pression_ids: pressionIds } : {}),
    });
  }

  /**
   * #953 — « Dupliquer pour cet enjeu » : sous `enjeuId`, le facteur devient un
   * facteur à part, qui prend l'intitulé et la description donnés. Ses
   * pressions restent les mêmes (liées), les autres enjeux ne changent pas.
   */
  detacherFacteur(
    id: number, enjeuId: number, champs: { libelle?: string; description?: string | null },
  ): Observable<FacteurInfluence> {
    return this.http.post<FacteurInfluence>(`${this.apiUrl}/facteurs-influence/${id}/detacher/`, {
      enjeu_id: enjeuId, ...champs,
    });
  }

  /**
   * #953 — Enjeux sous lesquels la pression apparaît, parmi ceux du facteur
   * `facteurId`. C'est la même pression sous chacun.
   */
  repartirPression(id: number, facteurId: number, enjeuIds: number[]): Observable<Pression> {
    return this.http.post<Pression>(`${this.apiUrl}/pressions/${id}/repartir/`, {
      facteur_id: facteurId, enjeu_ids: enjeuIds,
    });
  }

  /**
   * #552 — Retire le partage de ce facteur pour un enjeu (le facteur reste sous
   * les autres enjeux liés ; supprimé si c'était le dernier).
   */
  unlinkFacteurFromEnjeu(id: number, enjeuId: number): Observable<FacteurInfluence | void> {
    return this.http.post<FacteurInfluence | void>(`${this.apiUrl}/facteurs-influence/${id}/unlink/`, { enjeu_id: enjeuId });
  }

  /**
   * #552 — Copie ce facteur (et tout son sous-arbre) vers un enjeu. Duplicata
   * INDÉPENDANT, modifiable sans impacter l'original.
   */
  copyFacteurToEnjeu(id: number, enjeuId: number): Observable<FacteurInfluence> {
    return this.http.post<FacteurInfluence>(`${this.apiUrl}/facteurs-influence/${id}/copy/`, { enjeu_id: enjeuId });
  }

  /** #932 — Lie une pression à un autre facteur d'influence du plan (élément unique). */
  linkPressionToFacteur(id: number, facteurId: number): Observable<Pression> {
    return this.http.post<Pression>(`${this.apiUrl}/pressions/${id}/link/`, { facteur_id: facteurId });
  }

  /**
   * #932 — Retire une pression d'un de ses facteurs (elle reste sous les
   * autres ; supprimée si c'était le dernier).
   */
  unlinkPressionFromFacteur(id: number, facteurId: number): Observable<Pression | void> {
    return this.http.post<Pression | void>(`${this.apiUrl}/pressions/${id}/unlink/`, { facteur_id: facteurId });
  }

  /** #932 — Copie une pression (et ses objectifs) sous un autre facteur : copie indépendante. */
  copyPressionToFacteur(id: number, facteurId: number): Observable<Pression> {
    return this.http.post<Pression>(`${this.apiUrl}/pressions/${id}/copy/`, { facteur_id: facteurId });
  }

  // ==========================================================================
  // Pressions CRUD
  // ==========================================================================

  /**
   * Create a new pression.
   */
  createPression(payload: PressionCreatePayload): Observable<Pression> {
    return this.http.post<Pression>(`${this.apiUrl}/pressions/`, payload);
  }

  /**
   * Update a pression.
   */
  updatePression(id: number, payload: Partial<PressionCreatePayload>): Observable<Pression> {
    return this.http.patch<Pression>(`${this.apiUrl}/pressions/${id}/`, payload);
  }

  /**
   * Delete a pression.
   */
  deletePression(id: number): Observable<void> {
    return this.http.delete<void>(`${this.apiUrl}/pressions/${id}/`);
  }

  // ==========================================================================
  // Objectifs à Long Terme CRUD
  // ==========================================================================

  createObjectifLongTerme(payload: ObjectifLongTermeCreatePayload): Observable<ObjectifLongTerme> {
    return this.http.post<ObjectifLongTerme>(`${this.apiUrl}/objectifs-long-terme/`, payload);
  }

  updateObjectifLongTerme(id: number, payload: Partial<ObjectifLongTermeCreatePayload>): Observable<ObjectifLongTerme> {
    return this.http.patch<ObjectifLongTerme>(`${this.apiUrl}/objectifs-long-terme/${id}/`, payload);
  }

  deleteObjectifLongTerme(id: number): Observable<void> {
    return this.http.delete<void>(`${this.apiUrl}/objectifs-long-terme/${id}/`);
  }

  // ==========================================================================
  // Niveaux d'Exigence CRUD
  // ==========================================================================

  createNiveauExigence(payload: NiveauExigenceCreatePayload): Observable<NiveauExigence> {
    return this.http.post<NiveauExigence>(`${this.apiUrl}/niveaux-exigence/`, payload);
  }

  updateNiveauExigence(id: number, payload: Partial<NiveauExigenceCreatePayload>): Observable<NiveauExigence> {
    return this.http.patch<NiveauExigence>(`${this.apiUrl}/niveaux-exigence/${id}/`, payload);
  }

  deleteNiveauExigence(id: number): Observable<void> {
    return this.http.delete<void>(`${this.apiUrl}/niveaux-exigence/${id}/`);
  }

  // ==========================================================================
  // Objectifs Opérationnels CRUD
  // ==========================================================================

  createObjectifOperationnel(payload: ObjectifOperationnelCreatePayload): Observable<ObjectifOperationnel> {
    return this.http.post<ObjectifOperationnel>(`${this.apiUrl}/objectifs-operationnels/`, payload);
  }

  updateObjectifOperationnel(id: number, payload: Partial<ObjectifOperationnelCreatePayload>): Observable<ObjectifOperationnel> {
    return this.http.patch<ObjectifOperationnel>(`${this.apiUrl}/objectifs-operationnels/${id}/`, payload);
  }

  deleteObjectifOperationnel(id: number): Observable<void> {
    return this.http.delete<void>(`${this.apiUrl}/objectifs-operationnels/${id}/`);
  }

  /**
   * #552 — Lie (partage) cet OO à une pression d'un autre enjeu. Entité UNIQUE :
   * tout le sous-arbre suit et toute modification se répercute partout.
   */
  linkOoToPression(id: number, pressionId: number): Observable<ObjectifOperationnel> {
    return this.http.post<ObjectifOperationnel>(`${this.apiUrl}/objectifs-operationnels/${id}/link/`, { pression_id: pressionId });
  }

  /**
   * #552 — Retire le partage de cet OO pour une pression (supprimé s'il ne reste
   * plus aucun rattachement).
   */
  unlinkOoFromPression(id: number, pressionId: number): Observable<ObjectifOperationnel | void> {
    return this.http.post<ObjectifOperationnel | void>(`${this.apiUrl}/objectifs-operationnels/${id}/unlink/`, { pression_id: pressionId });
  }

  /**
   * #552 — Copie cet OO (et son sous-arbre) vers une pression (cas Enjeu) ou
   * directement vers un enjeu (cas FCR). Duplicata INDÉPENDANT.
   */
  copyOo(id: number, target: { pressionId?: number; enjeuId?: number }): Observable<ObjectifOperationnel> {
    const body = target.pressionId != null
      ? { pression_id: target.pressionId }
      : { enjeu_id: target.enjeuId };
    return this.http.post<ObjectifOperationnel>(`${this.apiUrl}/objectifs-operationnels/${id}/copy/`, body);
  }

  // ==========================================================================
  // Résultats Attendus CRUD
  // ==========================================================================

  createResultatAttendu(payload: ResultatAttenduCreatePayload): Observable<ResultatAttendu> {
    return this.http.post<ResultatAttendu>(`${this.apiUrl}/resultats-attendus/`, payload);
  }

  updateResultatAttendu(id: number, payload: Partial<ResultatAttenduCreatePayload>): Observable<ResultatAttendu> {
    return this.http.patch<ResultatAttendu>(`${this.apiUrl}/resultats-attendus/${id}/`, payload);
  }

  deleteResultatAttendu(id: number): Observable<void> {
    return this.http.delete<void>(`${this.apiUrl}/resultats-attendus/${id}/`);
  }

  /**
   * #585 — Partage ce résultat attendu avec un objectif opérationnel de plus.
   * C'est la MÊME entité, avec ses indicateurs, qui apparaît sous les deux.
   */
  linkRaToOo(id: number, ooId: number): Observable<ResultatAttendu> {
    return this.http.post<ResultatAttendu>(`${this.apiUrl}/resultats-attendus/${id}/link/`, { oo_id: ooId });
  }

  /**
   * #585 — Retire le partage de ce résultat attendu pour un objectif. L'objectif
   * PORTEUR (celui sous lequel il a été créé) est refusé par le serveur.
   */
  unlinkRaFromOo(id: number, ooId: number): Observable<ResultatAttendu> {
    return this.http.post<ResultatAttendu>(`${this.apiUrl}/resultats-attendus/${id}/unlink/`, { oo_id: ooId });
  }

  /**
   * #585 — Copie ce résultat attendu (et ses indicateurs) vers un objectif.
   * Duplicata INDÉPENDANT, modifiable sans impacter l'original.
   */
  copyRaToOo(id: number, ooId: number): Observable<ResultatAttendu> {
    return this.http.post<ResultatAttendu>(`${this.apiUrl}/resultats-attendus/${id}/copy/`, { oo_id: ooId });
  }

  /**
   * #963 — Partage ce niveau d'exigence avec un objectif à long terme de plus.
   * C'est la MÊME entité, avec ses indicateurs, qui apparaît sous les deux.
   */
  linkNeToOlt(id: number, oltId: number): Observable<NiveauExigence> {
    return this.http.post<NiveauExigence>(`${this.apiUrl}/niveaux-exigence/${id}/link/`, { olt_id: oltId });
  }

  /**
   * #963 — Retire le partage de ce niveau d'exigence pour un OLT. L'OLT PORTEUR
   * (celui sous lequel il a été créé) est refusé par le serveur.
   */
  unlinkNeFromOlt(id: number, oltId: number): Observable<NiveauExigence> {
    return this.http.post<NiveauExigence>(`${this.apiUrl}/niveaux-exigence/${id}/unlink/`, { olt_id: oltId });
  }

  /** #963 — Copie ce niveau d'exigence (et ses indicateurs) vers un OLT : duplicata indépendant. */
  copyNeToOlt(id: number, oltId: number): Observable<NiveauExigence> {
    return this.http.post<NiveauExigence>(`${this.apiUrl}/niveaux-exigence/${id}/copy/`, { olt_id: oltId });
  }

  // ==========================================================================
  // Indicateurs CRUD
  // ==========================================================================

  /** Détail d'un indicateur (inclut ses métriques avec seuils, mesures, etc.). */
  getIndicateur(id: number): Observable<Indicateur> {
    return this.http.get<Indicateur>(`${this.apiUrl}/indicateurs/${id}/`);
  }

  createIndicateur(payload: IndicateurCreatePayload): Observable<Indicateur> {
    return this.http.post<Indicateur>(`${this.apiUrl}/indicateurs/`, payload);
  }

  updateIndicateur(id: number, payload: Partial<IndicateurCreatePayload>): Observable<Indicateur> {
    return this.http.patch<Indicateur>(`${this.apiUrl}/indicateurs/${id}/`, payload);
  }

  deleteIndicateur(id: number): Observable<void> {
    return this.http.delete<void>(`${this.apiUrl}/indicateurs/${id}/`);
  }

  /**
   * #585 — Partage cet indicateur d'état avec un niveau d'exigence de plus.
   * C'est le MÊME indicateur (métriques et actions comprises) qui apparaît
   * alors sous les deux : toute modification se répercute des deux côtés.
   */
  linkIndicateurToNe(id: number, neId: number): Observable<Indicateur> {
    return this.http.post<Indicateur>(`${this.apiUrl}/indicateurs/${id}/link/`, { ne_id: neId });
  }

  /**
   * #585 — Retire le partage de cet indicateur d'état pour un niveau
   * d'exigence. Le niveau PORTEUR (celui sous lequel il a été créé) est refusé
   * par le serveur : ce serait un déplacement, pas un départage.
   */
  unlinkIndicateurFromNe(id: number, neId: number): Observable<Indicateur> {
    return this.http.post<Indicateur>(`${this.apiUrl}/indicateurs/${id}/unlink/`, { ne_id: neId });
  }

  /**
   * #585 — Partage cet indicateur de pression avec un résultat attendu de plus.
   * Pendant de `linkIndicateurToNe` sur l'autre branche de l'arborescence.
   */
  linkIndicateurToRa(id: number, raId: number): Observable<Indicateur> {
    return this.http.post<Indicateur>(`${this.apiUrl}/indicateurs/${id}/link/`, { ra_id: raId });
  }

  /** #585 — Retire le partage de cet indicateur de pression pour un résultat attendu. */
  unlinkIndicateurFromRa(id: number, raId: number): Observable<Indicateur> {
    return this.http.post<Indicateur>(`${this.apiUrl}/indicateurs/${id}/unlink/`, { ra_id: raId });
  }

  /**
   * Duplique un indicateur (avec ses métriques et liens taxonomiques) sur
   * un ou plusieurs niveaux d'exigence et/ou résultats attendus cibles
   * (#262). Les mesures (données dans le temps) ne sont pas copiées.
   */
  duplicateIndicateur(id: number, payload: { ne_ids: number[]; ra_ids: number[] }):
    Observable<{ created_ids: number[]; count: number }> {
    return this.http.post<{ created_ids: number[]; count: number }>(
      `${this.apiUrl}/indicateurs/${id}/duplicate/`,
      payload,
    );
  }

  // ==========================================================================
  // Metriques CRUD
  // ==========================================================================

  createMetrique(payload: MetriqueCreatePayload): Observable<Metrique> {
    return this.http.post<Metrique>(`${this.apiUrl}/metriques/`, payload);
  }

  updateMetrique(id: number, payload: Partial<MetriqueCreatePayload>): Observable<Metrique> {
    return this.http.patch<Metrique>(`${this.apiUrl}/metriques/${id}/`, payload);
  }

  deleteMetrique(id: number): Observable<void> {
    return this.http.delete<void>(`${this.apiUrl}/metriques/${id}/`);
  }

  // ==========================================================================
  // Mesures CRUD
  // ==========================================================================

  /** Liste les mesures d'une métrique (toutes années). */
  getMesuresByMetrique(metriqueId: number): Observable<Mesure[]> {
    return this.http.get<any>(`${this.apiUrl}/mesures/`, {
      params: { id_metrique: String(metriqueId), page_size: '100' },
    }).pipe(
      map(res => (res?.results ?? res ?? []) as Mesure[]),
    );
  }

  createMesure(payload: MesureCreatePayload): Observable<Mesure> {
    return this.http.post<Mesure>(`${this.apiUrl}/mesures/`, payload);
  }

  // ==========================================================================
  // IndicateurMesure — saisie annuelle au niveau indicateur
  // ==========================================================================

  /** Score auto calculé pour un (indicateur, année). */
  getIndicatorAutoScore(idIndicateur: number, annee: number): Observable<any> {
    return this.http.get<any>(
      `${this.apiUrl}/indicateur-mesures/auto-score/`,
      { params: { id_indicateur: String(idIndicateur), annee: String(annee) } },
    );
  }

  /** Score effectif (override si présent, sinon auto). */
  getIndicatorResolved(idIndicateur: number, annee: number): Observable<any> {
    return this.http.get<any>(
      `${this.apiUrl}/indicateur-mesures/resolved/`,
      { params: { id_indicateur: String(idIndicateur), annee: String(annee) } },
    );
  }

  /** Upsert d'une saisie d'indicateur (override + commentaire). */
  upsertIndicateurMesure(payload: {
    id_indicateur: number; annee: number;
    score_override?: number | null; commentaire_override?: string | null;
  }): Observable<any> {
    return this.http.post<any>(
      `${this.apiUrl}/indicateur-mesures/upsert/`,
      payload,
    );
  }

  /** Supprime un override (passage en mode auto). */
  deleteIndicateurMesure(id: number): Observable<void> {
    return this.http.delete<void>(`${this.apiUrl}/indicateur-mesures/${id}/`);
  }

  /** Crée un nouvel indicateur de réponse + métrique liés à l'opération. */
  createOperationResponseIndicator(
    operationId: number,
    // #452 — `format_metrique` + champs de grille optionnels (passe-plat backend)
    // pour créer en une fois un indicateur de réponse en format GRILLE.
    payload: {
      nom_indicateur: string;
      nom_metrique?: string;
      type_metrique_id?: number | null;
      valeur_cible?: string;
      format_metrique?: number | null;
      [gridField: string]: unknown;
    },
  ): Observable<{
    id_metrique: number; id_indicateur: number;
    nom_indicateur: string; nom_metrique: string;
    etat_reference: string; type_metrique: number | null;
    format_metrique?: number | null;
  }> {
    return this.http.post<any>(
      `${this.apiUrl}/operations/${operationId}/create-indicator/`,
      payload,
    );
  }

  /** Retire le lien entre l'opération et une métrique (n'efface pas l'indicateur). */
  unlinkOperationMetrique(operationId: number, metriqueId: number): Observable<any> {
    return this.http.post<any>(
      `${this.apiUrl}/operations/${operationId}/remove-metrique/`,
      { metrique_id: metriqueId },
    );
  }


  updateMesure(id: number, payload: Partial<MesureCreatePayload>): Observable<Mesure> {
    return this.http.patch<Mesure>(`${this.apiUrl}/mesures/${id}/`, payload);
  }

  deleteMesure(id: number): Observable<void> {
    return this.http.delete<void>(`${this.apiUrl}/mesures/${id}/`);
  }

  // ==========================================================================
  // Operations CRUD
  // ==========================================================================

  getOperation(id: number): Observable<Operation> {
    return this.http.get<Operation>(`${this.apiUrl}/operations/${id}/`);
  }

  createOperation(payload: OperationCreatePayload): Observable<Operation> {
    return this.http.post<Operation>(`${this.apiUrl}/operations/`, payload);
  }

  updateOperation(id: number, payload: Partial<OperationCreatePayload>): Observable<Operation> {
    return this.http.patch<Operation>(`${this.apiUrl}/operations/${id}/`, payload);
  }

  deleteOperation(id: number): Observable<void> {
    return this.http.delete<void>(`${this.apiUrl}/operations/${id}/`);
  }

  /**
   * #642 — Télécharge LA fiche de cette action au format Excel (modèle CICADA,
   * un seul onglet). Réservé aux référents du plan / gestionnaires côté serveur.
   * GET /api/plans/operations/{id}/export-fiche-xlsx/
   */
  /** #727 — fiche de SUIVI de cette action pour une année (Excel). */
  downloadOperationFicheSuiviXlsx(operationId: number, annee: number): Observable<Blob> {
    return this.http.get(`${this.apiUrl}/operations/${operationId}/export-fiche-suivi-xlsx/`, {
      params: { annee: String(annee) }, responseType: 'blob',
    });
  }

  downloadOperationFicheXlsx(operationId: number): Observable<Blob> {
    return this.http.get(`${this.apiUrl}/operations/${operationId}/export-fiche-xlsx/`, {
      responseType: 'blob',
    });
  }

  /**
   * #662 — Télécharge LA fiche de cette action au format Word (même contenu
   * que la fiche Excel). Réservé aux référents du plan / gestionnaires.
   * GET /api/plans/operations/{id}/export-fiche-docx/
   */
  downloadOperationFicheDocx(operationId: number): Observable<Blob> {
    return this.http.get(`${this.apiUrl}/operations/${operationId}/export-fiche-docx/`, {
      responseType: 'blob',
    });
  }

  getOperationsByIndicateur(indicateurId: number): Observable<any> {
    return this.http.get<any>(`${this.apiUrl}/operations/by-indicateur/${indicateurId}/`);
  }

  getOperationsByPlan(planId: number): Observable<any> {
    return this.http.get<any>(`${this.apiUrl}/operations/by-plan/${planId}/`);
  }

  /**
   * #641 — Réglages de ventilation de la dernière action saisie du plan, servant
   * de valeurs par défaut au formulaire de création d'une nouvelle action.
   */
  /** #761 — réglages du suivi proposés par défaut : ceux du 1er suivi du plan. */
  getSuiviDefaults(planId: number): Observable<SuiviDefaults> {
    return this.http.get<SuiviDefaults>(
      `${this.apiUrl}/operations/suivi-defaults/${planId}/`
    );
  }

  getVentilationDefaults(planId: number): Observable<VentilationDefaults> {
    return this.http.get<VentilationDefaults>(
      `${this.apiUrl}/operations/ventilation-defaults/${planId}/`
    );
  }

  addMetriqueToOperation(operationId: number, metriqueId: number): Observable<Operation> {
    return this.http.post<Operation>(
      `${this.apiUrl}/operations/${operationId}/add-metrique/`,
      { metrique_id: metriqueId }
    );
  }

  /**
   * #552 — Copie cette action (et sa programmation) vers une métrique ou un
   * indicateur cible. Duplicata INDÉPENDANT, à la différence du lien (qui
   * rattache la MÊME action à une autre métrique).
   */
  copyOperation(operationId: number, target: { metriqueId?: number; indicateurId?: number }): Observable<Operation> {
    const body = target.metriqueId != null
      ? { metrique_id: target.metriqueId }
      : { indicateur_id: target.indicateurId };
    return this.http.post<Operation>(`${this.apiUrl}/operations/${operationId}/copy/`, body);
  }

  removeMetriqueFromOperation(operationId: number, metriqueId: number): Observable<Operation> {
    return this.http.post<Operation>(
      `${this.apiUrl}/operations/${operationId}/remove-metrique/`,
      { metrique_id: metriqueId }
    );
  }

  getMetriquesByIndicateur(indicateurId: number): Observable<Metrique[]> {
    return this.http.get<any>(`${this.apiUrl}/indicateurs/${indicateurId}/`).pipe(
      tap(() => {}),
      catchError(err => throwError(() => err))
    );
  }

  // ==========================================================================
  // Responsabilites CRUD
  // ==========================================================================

  /**
   * Get paginated list of responsabilites.
   */
  getResponsabilites(filters?: {
    id_site?: number;
    type_responsabilite?: string;
    niveau_responsabilite?: string;
    search?: string;
    page?: number;
  }): Observable<{ count: number; results: Responsabilite[] }> {
    let params = new HttpParams();

    if (filters) {
      if (filters.id_site) params = params.set('id_site', filters.id_site.toString());
      if (filters.type_responsabilite) params = params.set('type_responsabilite', filters.type_responsabilite);
      if (filters.niveau_responsabilite) params = params.set('niveau_responsabilite', filters.niveau_responsabilite);
      if (filters.search) params = params.set('search', filters.search);
      if (filters.page) params = params.set('page', filters.page.toString());
    }

    return this.http.get<{ count: number; results: Responsabilite[] }>(
      `${this.apiUrl}/responsabilites/`,
      { params }
    );
  }

  /**
   * Get responsabilites for a specific site.
   */
  getSiteResponsabilites(siteId: number): Observable<SiteResponsabilitesResponse> {
    return this.http.get<SiteResponsabilitesResponse>(
      `${this.apiUrl}/responsabilites/by-site/${siteId}/`
    );
  }

  /**
   * Get a single responsabilite by ID.
   */
  getResponsabilite(id: number): Observable<Responsabilite> {
    return this.http.get<Responsabilite>(`${this.apiUrl}/responsabilites/${id}/`);
  }

  /**
   * Create a new responsabilite.
   */
  createResponsabilite(payload: ResponsabiliteCreatePayload): Observable<Responsabilite> {
    return this.http.post<Responsabilite>(`${this.apiUrl}/responsabilites/`, payload);
  }

  /**
   * Update an existing responsabilite.
   */
  updateResponsabilite(
    id: number,
    payload: Partial<ResponsabiliteCreatePayload>
  ): Observable<Responsabilite> {
    return this.http.patch<Responsabilite>(`${this.apiUrl}/responsabilites/${id}/`, payload);
  }

  /**
   * Delete a responsabilite.
   */
  deleteResponsabilite(id: number): Observable<void> {
    return this.http.delete<void>(`${this.apiUrl}/responsabilites/${id}/`);
  }

  /**
   * Get responsabilite statistics.
   */
  getResponsabiliteStats(): Observable<ResponsabiliteStats> {
    return this.http.get<ResponsabiliteStats>(`${this.apiUrl}/responsabilites/stats/`);
  }

  // ==========================================================================
  // Utility methods
  // ==========================================================================

  /**
   * Clear the current plan enjeux cache.
   */
  clearCurrentPlanEnjeux(): void {
    this.cleCacheCourante = null;
    this.currentPlanEnjeuxSignal.set(null);
  }

  updatePlanEnjeuxCache(data: PlanEnjeuxResponse): void {
    this.cleCacheCourante = this.cleCache(data.plan_id);
    this.currentPlanEnjeuxSignal.set(data);
  }

  /**
   * Refresh the current plan enjeux data.
   */
  refreshCurrentPlanEnjeux(): void {
    const current = this.currentPlanEnjeuxSignal();
    if (current) {
      this.getPlanEnjeux(current.plan_id, true).subscribe();
    }
  }

  /**
   * Get the mindmap tree data for a plan.
   */
  getMindmapData(planId: number): Observable<MindmapNode> {
    return this.http.get<MindmapNode>(`${this.apiUrl}/plans/${planId}/mindmap/`);
  }

  /**
   * Get the inverse mindmap tree data for a plan (Actions → Enjeux).
   */
  getMindmapInverseData(planId: number): Observable<MindmapNode> {
    return this.http.get<MindmapNode>(`${this.apiUrl}/plans/${planId}/mindmap-inverse/`);
  }
}
