/**
 * Service pour la gestion des modules applicatifs.
 */
import { Injectable, inject, signal } from '@angular/core';
import { HttpBackend, HttpClient } from '@angular/common/http';
import { Observable, tap, map, catchError, of } from 'rxjs';

import {
  Module,
  ModuleCreateUpdate,
  ModuleAccessStatus,
  DockerStatus,
  DockerLocalImage,
  DockerInstallModuleRequest,
  DockerUpdateModuleRequest,
  DockerLogsResponse,
  AllowedRegistriesState,
  ModuleCatalogResponse,
  ModuleLaunchSessionResponse,
} from '../models/module.model';

@Injectable({
  providedIn: 'root'
})
export class ModuleService {
  private readonly http = inject(HttpClient);
  private readonly rawHttp = new HttpClient(inject(HttpBackend));
  private readonly apiUrl = '/api/modules';

  // Cache des modules accessibles
  private readonly _accessibleModules = signal<Module[]>([]);
  private readonly _allModules = signal<Module[]>([]);
  private readonly _modulesRequiringAccess = signal<Module[]>([]);
  private readonly _isLoading = signal(false);
  private readonly _loadError = signal(false);

  // Signaux publics en lecture seule
  readonly accessibleModules = this._accessibleModules.asReadonly();
  readonly allModules = this._allModules.asReadonly();
  readonly modulesRequiringAccess = this._modulesRequiringAccess.asReadonly();
  readonly isLoading = this._isLoading.asReadonly();
  readonly loadError = this._loadError.asReadonly();

  /**
   * Recupere tous les modules actifs.
   */
  getModules(): Observable<Module[]> {
    return this.http.get<Module[]>(`${this.apiUrl}/`);
  }

  /**
   * Recupere un module par son ID.
   */
  getModule(id: number): Observable<Module> {
    return this.http.get<Module>(`${this.apiUrl}/${id}/`);
  }

  /**
   * Recupere un module par son code.
   */
  getModuleByCode(code: string): Observable<Module | undefined> {
    return this.http.get<Module[]>(`${this.apiUrl}/`).pipe(
      map(modules => modules.find(m => m.code === code)),
      catchError(() => of(undefined))
    );
  }

  /**
   * Cree un nouveau module (super_admin).
   */
  createModule(data: ModuleCreateUpdate): Observable<Module> {
    return this.http.post<Module>(`${this.apiUrl}/`, data);
  }

  /**
   * Met a jour un module (super_admin).
   */
  updateModule(id: number, data: Partial<ModuleCreateUpdate>): Observable<Module> {
    return this.http.patch<Module>(`${this.apiUrl}/${id}/`, data);
  }

  /**
   * Supprime un module (super_admin).
   */
  deleteModule(id: number): Observable<void> {
    return this.http.delete<void>(`${this.apiUrl}/${id}/`);
  }

  /**
   * Recupere tous les modules y compris inactifs (super_admin).
   */
  getAllModules(): Observable<Module[]> {
    return this.http.get<Module[]>(`${this.apiUrl}/all/`).pipe(
      tap(modules => this._allModules.set(modules))
    );
  }

  /**
   * Recupere les modules necessitant un acces.
   */
  getModulesRequiringAccess(): Observable<Module[]> {
    return this.http.get<Module[]>(`${this.apiUrl}/requiring_access/`).pipe(
      tap(modules => this._modulesRequiringAccess.set(modules))
    );
  }

  /**
   * Recupere les modules accessibles par l'utilisateur connecte.
   * C'est l'endpoint principal pour la page d'accueil.
   */
  getMyAccessibleModules(): Observable<Module[]> {
    this._isLoading.set(true);
    this._loadError.set(false);
    return this.http.get<Module[]>(`${this.apiUrl}/my_accessible/`).pipe(
      tap(modules => {
        this._accessibleModules.set(modules);
        this._isLoading.set(false);
      }),
      catchError(error => {
        console.error('Erreur chargement modules accessibles:', error);
        this._isLoading.set(false);
        this._loadError.set(true);
        return of([]);
      })
    );
  }

  /**
   * Recupere le statut d'acces pour un module specifique.
   */
  getModuleAccessStatus(moduleId: number): Observable<ModuleAccessStatus> {
    return this.http.get<ModuleAccessStatus>(`${this.apiUrl}/${moduleId}/access_status/`);
  }

  /**
   * Récupère un module actif par son code (avec vérification des droits côté serveur).
   */
  getModuleDetailByCode(code: string): Observable<Module> {
    return this.http.get<Module>(`${this.apiUrl}/by-code/${encodeURIComponent(code)}/`);
  }

  /**
   * Ouvre la session proxy HttpOnly pour charger l'interface d'un module Docker.
   */
  launchModuleSession(moduleId: number): Observable<ModuleLaunchSessionResponse> {
    return this.http.post<ModuleLaunchSessionResponse>(`${this.apiUrl}/${moduleId}/launch-session/`, {});
  }

  /**
   * Échange le ticket éphémère à usage unique contre un cookie HttpOnly host-only
   * sur l'origine dédiée des modules (sans passer par l'intercepteur JWT).
   */
  bootstrapModuleCookie(bootstrapUrl: string, ticket: string): Observable<void> {
    return this.rawHttp.post<void>(
      bootstrapUrl,
      { ticket },
      { withCredentials: true }
    );
  }

  /**
   * Vérifie la disponibilité du démon Docker (super_admin).
   */
  getDockerStatus(): Observable<DockerStatus> {
    return this.http.get<DockerStatus>(`${this.apiUrl}/docker-status/`);
  }

  /**
   * Récupère le catalogue distant des modules officiels GHCR + état d'installation local (super_admin).
   */
  getModuleCatalog(refresh = false): Observable<ModuleCatalogResponse> {
    const params: Record<string, string> = refresh ? { refresh: '1' } : {};
    return this.http.get<ModuleCatalogResponse>(`${this.apiUrl}/catalog/`, { params });
  }

  /**
   * Liste les organisations / registres Docker autorisés sur l'instance (super_admin).
   */
  getAllowedRegistries(): Observable<AllowedRegistriesState> {
    return this.http.get<AllowedRegistriesState>(`${this.apiUrl}/allowed-registries/`);
  }

  /**
   * Autorise une nouvelle organisation GitHub ou un registre Docker (super_admin).
   */
  addAllowedRegistry(registry: string): Observable<AllowedRegistriesState> {
    return this.http.post<AllowedRegistriesState>(`${this.apiUrl}/allowed-registries/`, {
      registry,
    });
  }

  /**
   * Retire une organisation supplémentaire de la liste blanche (super_admin).
   */
  removeAllowedRegistry(registry: string): Observable<AllowedRegistriesState> {
    return this.http.delete<AllowedRegistriesState>(`${this.apiUrl}/allowed-registries/`, {
      params: { registry },
    });
  }

  /**
   * Liste les images Docker locales déclarées comme modules CICADA (super_admin).
   */
  getLocalDockerImages(): Observable<DockerLocalImage[]> {
    return this.http.get<DockerLocalImage[]>(`${this.apiUrl}/local-images/`);
  }

  /**
   * Supprime une image Docker locale de module CICADA non utilisée (super_admin).
   */
  deleteLocalDockerImage(imageRef: string): Observable<void> {
    return this.http.delete<void>(`${this.apiUrl}/local-images/`, {
      params: { image_ref: imageRef },
    });
  }

  /**
   * Inspecte une image Docker (locale ou téléchargée depuis GHCR si pull=true)
   * et extrait ses métadonnées OCI (super_admin).
   */
  inspectLocalDockerImage(imageRef: string, pull = false): Observable<DockerLocalImage> {
    return this.http.post<DockerLocalImage>(`${this.apiUrl}/inspect-image/`, {
      image_ref: imageRef,
      pull,
    });
  }

  /**
   * Installe un module externe depuis une image Docker locale (super_admin).
   */
  installDockerModule(data: DockerInstallModuleRequest): Observable<Module> {
    return this.http.post<Module>(`${this.apiUrl}/install-docker/`, data);
  }

  /**
   * Démarre le conteneur d'un module Docker (super_admin).
   */
  startDockerModule(moduleId: number): Observable<Module> {
    return this.http.post<Module>(`${this.apiUrl}/${moduleId}/start/`, {});
  }

  /**
   * Arrête le conteneur d'un module Docker (super_admin).
   */
  stopDockerModule(moduleId: number): Observable<Module> {
    return this.http.post<Module>(`${this.apiUrl}/${moduleId}/stop/`, {});
  }

  /**
   * Met à jour l'image et recrée le conteneur d'un module Docker en conservant ses données (super_admin).
   */
  updateDockerModule(moduleId: number, data: DockerUpdateModuleRequest = {}): Observable<Module> {
    return this.http.post<Module>(`${this.apiUrl}/${moduleId}/update-docker/`, data);
  }

  /**
   * Désinstalle un module Docker et supprime son conteneur (et sa base PG si dropDatabase=true).
   */
  uninstallDockerModule(moduleId: number, dropDatabase = false): Observable<void> {
    const params: Record<string, string> = dropDatabase ? { drop_database: 'true' } : {};
    return this.http.delete<void>(`${this.apiUrl}/${moduleId}/uninstall/`, { params });
  }

  /**
   * Lit les journaux récents du conteneur d'un module Docker (super_admin).
   */
  getDockerModuleLogs(moduleId: number, lines = 80): Observable<DockerLogsResponse> {
    return this.http.get<DockerLogsResponse>(`${this.apiUrl}/${moduleId}/logs/`, {
      params: { lines: String(lines) },
    });
  }

  /**
   * Rafraichit le cache des modules accessibles.
   */
  refreshAccessibleModules(): void {
    this.getMyAccessibleModules().subscribe();
  }

  /**
   * Vide le cache (a appeler lors de la deconnexion).
   */
  clearCache(): void {
    this._accessibleModules.set([]);
    this._allModules.set([]);
    this._modulesRequiringAccess.set([]);
  }
}
