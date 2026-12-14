import { Injectable, inject, signal, computed } from '@angular/core';
import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import { Router } from '@angular/router';
import { Observable, BehaviorSubject, throwError, of } from 'rxjs';
import { tap, catchError, map, switchMap, finalize, shareReplay } from 'rxjs/operators';
import {
  User,
  AuthTokens,
  LoginRequest,
  LoginMode,
  LoginModeCode,
  LoginResponse,
  RefreshResponse,
  UserRole,
  ImpersonationInfo,
  ImpersonationResponse,
  StopImpersonationResponse
} from '../models/user.model';

/**
 * #856 — Le serveur refuse la session (jeton expiré, révoqué, compte
 * désactivé) : 400 / 401 / 403. Tout le reste (statut 0 = réseau, 5xx) est
 * transitoire et ne doit jamais déconnecter.
 */
export function sessionRefusee(err: unknown): boolean {
  const statut = (err as { status?: number } | null)?.status;
  return statut === 400 || statut === 401 || statut === 403;
}

const TOKEN_KEY = 'auth_tokens';
const USER_KEY = 'current_user';
const TOKEN_TIMESTAMP_KEY = 'auth_token_timestamp';
/** #690 — adresse de fin de session chez le fournisseur d'identité (connexion par Keycloak…). */
const SSO_LOGOUT_KEY = 'auth_sso_logout';
const IMPERSONATION_KEY = 'impersonation_info';
const ORIGINAL_TOKENS_KEY = 'original_auth_tokens';
const ORIGINAL_USER_KEY = 'original_user';

/*
 * #864 — Accès au stockage du navigateur qui ne lève jamais. Une valeur
 * illisible (non JSON) ou un stockage bloqué par le navigateur faisaient
 * échouer le service à chaque injection (gardes, intercepteurs) : application
 * inutilisable jusqu'à l'effacement manuel des données du site. Désormais, la
 * valeur illisible est purgée et l'application démarre déconnectée ; sans
 * stockage, la session ne survit pas au rechargement, rien de plus.
 */
function lire(cle: string): string | null {
  try {
    return localStorage.getItem(cle);
  } catch {
    return null;
  }
}

function ecrire(cle: string, valeur: string): void {
  try {
    localStorage.setItem(cle, valeur);
  } catch {
    // stockage indisponible : la session reste en mémoire
  }
}

function retirer(cle: string): void {
  try {
    localStorage.removeItem(cle);
  } catch {
    // stockage indisponible : rien à retirer
  }
}

function lireJson<T>(cle: string): T | null {
  const valeur = lire(cle);
  if (!valeur) return null;
  try {
    return JSON.parse(valeur) as T;
  } catch {
    retirer(cle);
    return null;
  }
}

@Injectable({
  providedIn: 'root'
})
export class AuthService {
  private readonly http = inject(HttpClient);
  private readonly router = inject(Router);

  private readonly apiUrl = '/api/auth';

  // State management with signals
  /** Appel /refresh/ en cours, partagé entre les requêtes concurrentes (#103). */
  private refreshInFlight$: Observable<string> | null = null;

  private currentUserSignal = signal<User | null>(null);
  private isLoadingSignal = signal<boolean>(false);
  private isInitializedSignal = signal<boolean>(false);
  private impersonationInfoSignal = signal<ImpersonationInfo | null>(null);

  // Public readonly signals
  readonly currentUser = this.currentUserSignal.asReadonly();
  readonly isLoading = this.isLoadingSignal.asReadonly();
  readonly isInitialized = this.isInitializedSignal.asReadonly();
  readonly isAuthenticated = computed(() => this.currentUserSignal() !== null);
  readonly impersonationInfo = this.impersonationInfoSignal.asReadonly();
  readonly isImpersonating = computed(() => this.impersonationInfoSignal()?.isImpersonating === true);

  // Computed properties for role checks
  readonly isSuperAdmin = computed(() => this.currentUser()?.niveau_role === 'super_admin');
  readonly isRedacteurPrincipal = computed(() => this.currentUser()?.niveau_role === 'redacteur_principal');
  /** #700 — Rédacteur externe (bureau d'étude…) : n'accède qu'aux plans auxquels
   *  il a été rattaché sur demande, et jamais à leurs suivis. */
  readonly isRedacteur = computed(() => this.currentUser()?.niveau_role === 'redacteur');
  readonly isAdminOrganisme = computed(() => {
    const role = this.currentUser()?.niveau_role;
    return role === 'admin_og' || role === 'redacteur_principal' || role === 'super_admin';
  });
  readonly hasGlobalAccess = computed(() => this.isSuperAdmin() || this.isRedacteurPrincipal());
  readonly isReferent = computed(() => {
    const user = this.currentUser();
    // is_referent is computed by backend: true if user is site or plan referent
    return user?.is_referent === true || user?.niveau_role === 'admin_og' || user?.niveau_role === 'redacteur_principal' || user?.niveau_role === 'super_admin';
  });
  readonly canAccessAdmin = computed(() => {
    const user = this.currentUser();
    // Referents can access admin for managing plans/validations
    return user?.is_referent === true || user?.niveau_role === 'admin_og' || user?.niveau_role === 'redacteur_principal' || user?.niveau_role === 'super_admin';
  });

  // Original user info (when impersonating)
  readonly originalUser = computed(() => {
    const info = this.impersonationInfoSignal();
    return info?.impersonator ?? null;
  });

  constructor() {
    // Initialize from localStorage on service creation
    this.initializeFromStorage();
  }

  /**
   * Initialize auth state from localStorage
   * Uses cached user data immediately, only verifies token if stale (>30 min)
   */
  private initializeFromStorage(): void {
    const tokens = this.getStoredTokens();
    const user = this.getStoredUser();
    const impersonationInfo = this.getStoredImpersonationInfo();

    if (tokens && user) {
      // Set user immediately from cache (synchronous - no race condition)
      this.currentUserSignal.set(user);
      this.isInitializedSignal.set(true);

      // Restore impersonation state if any
      if (impersonationInfo) {
        this.impersonationInfoSignal.set(impersonationInfo);
      }

      // Only verify token if it's been more than 30 minutes since last verification
      // This avoids unnecessary API calls on every page load/new window
      const lastVerified = lire(TOKEN_TIMESTAMP_KEY);
      const thirtyMinutesAgo = Date.now() - (30 * 60 * 1000);
      // #746 — Un profil mis en cache avant l'arrivée des CGU ne dit pas s'il
      // faut les accepter : on le relit sans attendre.
      const cguInconnues = user.cgu_a_accepter === undefined;

      if (cguInconnues || !lastVerified || parseInt(lastVerified, 10) < thirtyMinutesAgo) {
        // #364 — Vérification de fond NON destructive : un échec transitoire
        // (token d'accès expiré + course de rotation, hoquet backend pendant un
        // déploiement, blip réseau) ne doit pas déconnecter ni rediriger vers
        // l'accueil. On garde la session en cache ; l'intercepteur tranchera sur
        // un vrai 401 lors de la prochaine action utilisateur.
        this.verifyToken(true).subscribe();
      }
    } else {
      this.isInitializedSignal.set(true);
    }
  }

  /**
   * Verify current token by calling the /me endpoint.
   *
   * @param background Vérification de fond (bootstrap au rafraîchissement de
   *   page). Dans ce mode, un échec n'est JAMAIS destructif : on conserve la
   *   session en cache, sans appeler `clearAuthData()` ni rediriger (#364).
   *   La déconnexion réelle reste pilotée par l'intercepteur HTTP sur un 401
   *   d'une requête déclenchée par l'utilisateur.
   */
  verifyToken(background = false): Observable<User | null> {
    const tokens = this.getStoredTokens();
    if (!tokens) {
      return of(null);
    }

    return this.http.get<User>(`${this.apiUrl}/me/`).pipe(
      tap(user => {
        this.currentUserSignal.set(user);
        this.storeUser(user);
        this.updateVerificationTimestamp();
      }),
      map(user => user as User | null),
      catchError(() => {
        // #364 — En mode fond, ne pas déclencher de logout/redirection sur un
        // échec transitoire : on garde l'utilisateur en cache tel quel.
        if (background) {
          return of(this.currentUserSignal());
        }

        // Token invalid (chemin explicite), try refresh or logout
        return this.refreshToken().pipe(
          switchMap(() => this.http.get<User>(`${this.apiUrl}/me/`)),
          tap(user => {
            this.currentUserSignal.set(user);
            this.storeUser(user);
            this.updateVerificationTimestamp();
          }),
          map(user => user as User | null),
          catchError((err) => {
            // #856 — coupure réseau ou serveur indisponible : la session reste.
            if (!sessionRefusee(err)) {
              return of(this.currentUserSignal());
            }
            this.clearAuthData('expiree');
            return of(null);
          })
        );
      })
    );
  }

  /**
   * Update the last verification timestamp
   */
  private updateVerificationTimestamp(): void {
    ecrire(TOKEN_TIMESTAMP_KEY, Date.now().toString());
  }

  /**
   * Login with email and password
   */
  login(credentials: LoginRequest, mode: LoginModeCode = 'local'): Observable<User> {
    this.isLoadingSignal.set(true);

    // #689 — connexion GeoNature : le backend relaie à GeoNature et renvoie
    // les mêmes jetons CICADA, la suite est identique.
    const request$ = mode === 'geonature'
      ? this.http.post<LoginResponse>(`${this.apiUrl}/login-geonature/`, {
          login: credentials.username,
          password: credentials.password,
        })
      : this.http.post<LoginResponse>(`${this.apiUrl}/login/`, credentials);

    return request$.pipe(
      tap(response => {
        this.storeTokens({ access: response.access, refresh: response.refresh });
        this.storeUser(response.user);
        this.updateVerificationTimestamp();
        this.currentUserSignal.set(response.user);
        this.isInitializedSignal.set(true);
        this.isLoadingSignal.set(false);
      }),
      map(response => response.user),
      catchError(error => {
        this.isLoadingSignal.set(false);
        return this.handleError(error);
      })
    );
  }

  /**
   * #690 — Adresse qui démarre la connexion chez un fournisseur d'identité.
   * Navigation complète (pas un appel HTTP) : le fournisseur reprend la main.
   */
  adresseConnexionFournisseur(code: string, suite?: string | null): string {
    const params = suite && /^\/(?!\/)/.test(suite) ? `?suite=${encodeURIComponent(suite)}` : '';
    return `${this.apiUrl}/oidc/${encodeURIComponent(code)}/connexion/${params}`;
  }

  /**
   * #690 — Retour du fournisseur d'identité : échange le ticket à usage unique
   * contre la session CICADA (mêmes jetons qu'une connexion par mot de passe).
   * Le ticket est lié à ce navigateur par un cookie posé au retour.
   */
  connexionParTicket(ticket: string): Observable<User> {
    this.isLoadingSignal.set(true);
    return this.http
      .post<LoginResponse & { deconnexion?: string }>(`${this.apiUrl}/oidc/ticket/`, { ticket })
      .pipe(
        tap(response => {
          this.storeTokens({ access: response.access, refresh: response.refresh });
          this.storeUser(response.user);
          this.updateVerificationTimestamp();
          if (response.deconnexion) {
            ecrire(SSO_LOGOUT_KEY, response.deconnexion);
          } else {
            retirer(SSO_LOGOUT_KEY);
          }
          this.currentUserSignal.set(response.user);
          this.isInitializedSignal.set(true);
          this.isLoadingSignal.set(false);
        }),
        map(response => response.user),
        catchError(error => {
          this.isLoadingSignal.set(false);
          return this.handleError(error);
        })
      );
  }

  /**
   * #689 — Mode de connexion de l'instance (public, un seul à la fois).
   * Lu une fois par session : il ne change qu'au redémarrage du serveur.
   */
  private loginMode$?: Observable<LoginMode>;

  getLoginMode(): Observable<LoginMode> {
    this.loginMode$ ??= this.http.get<LoginMode>(`${this.apiUrl}/mode/`).pipe(
      catchError(() => {
        // Un échec ne se garde pas : le repli « local » masquerait le bouton du
        // fournisseur (Keycloak…) jusqu'au rechargement complet de la page.
        this.loginMode$ = undefined;
        return of<LoginMode>({ mode: 'local' });
      }),
      shareReplay(1)
    );
    return this.loginMode$;
  }

  /** #690 — relu au serveur (après un changement dans les paramètres). */
  getLoginModeFrais(): Observable<LoginMode> {
    this.loginMode$ = undefined;
    return this.getLoginMode();
  }

  /**
   * #329 — Demande de réinitialisation de mot de passe.
   * Le backend renvoie toujours un message neutre (il ne révèle pas si un
   * compte correspond), que l'on relaie tel quel.
   */
  requestPasswordReset(email: string): Observable<string> {
    return this.http
      .post<{ detail: string }>(`${this.apiUrl}/password-reset/`, { email })
      .pipe(
        map(response => response.detail),
        catchError(error => this.handleError(error))
      );
  }

  /**
   * #329 — Confirme la réinitialisation avec le jeton reçu par email et
   * applique le nouveau mot de passe.
   */
  confirmPasswordReset(uid: string, token: string, newPassword: string): Observable<string> {
    return this.http
      .post<{ detail: string }>(`${this.apiUrl}/password-reset/confirm/`, {
        uid,
        token,
        new_password: newPassword,
      })
      .pipe(
        map(response => response.detail),
        catchError((error: HttpErrorResponse) => {
          const fieldError = error.error?.new_password?.[0];
          if (fieldError) {
            return throwError(() => new Error(fieldError));
          }
          return this.handleError(error);
        })
      );
  }

  /**
   * Logout - blacklist refresh token and clear local data
   */
  logout(): Observable<void> {
    const tokens = this.getStoredTokens();
    // #690 — connecté par un fournisseur d'identité : sa session aussi se ferme,
    // sinon « Se connecter avec … » rouvrirait CICADA sans rien demander.
    const finFournisseur = lire(SSO_LOGOUT_KEY);
    retirer(SSO_LOGOUT_KEY);
    const quitterLeFournisseur = () => {
      if (finFournisseur && /^https?:\/\//.test(finFournisseur)) {
        this.quitterVers(finFournisseur);
      }
    };

    if (tokens?.refresh) {
      return this.http.post<void>(`${this.apiUrl}/logout/`, { refresh: tokens.refresh }).pipe(
        tap(() => {
          this.clearAuthData();
          quitterLeFournisseur();
        }),
        catchError(() => {
          // Even if API call fails, clear local data
          this.clearAuthData();
          quitterLeFournisseur();
          return of(undefined);
        })
      );
    }

    this.clearAuthData();
    quitterLeFournisseur();
    return of(undefined);
  }

  /** #690 — navigation hors de l'application (fin de session chez le fournisseur). */
  quitterVers(url: string): void {
    window.location.assign(url);
  }

  /**
   * Refresh access token
   */
  refreshToken(): Observable<string> {
    // Dédoublonnage des refresh concurrents : au rafraîchissement d'une page,
    // plusieurs requêtes peuvent recevoir un 401 simultanément. Sans cela, on
    // déclenchait autant d'appels /refresh/ en parallèle — problématique avec
    // ROTATE_REFRESH_TOKENS + BLACKLIST_AFTER_ROTATION (le 1er invalide le token
    // des suivants → logout intempestif). On partage donc un seul appel en vol.
    if (this.refreshInFlight$) {
      return this.refreshInFlight$;
    }

    const tokens = this.getStoredTokens();

    if (!tokens?.refresh) {
      return throwError(() => new Error('No refresh token available'));
    }

    this.refreshInFlight$ = this.http.post<RefreshResponse>(`${this.apiUrl}/refresh/`, {
      refresh: tokens.refresh
    }).pipe(
      tap(response => {
        const newTokens: AuthTokens = {
          access: response.access,
          // ROTATE_REFRESH_TOKENS=True : le backend renvoie un refresh token
          // *renouvelé*. On DOIT le stocker (sinon, une fois le blacklist activé,
          // le prochain refresh réutilise un token invalidé → déconnexion).
          refresh: response.refresh ?? tokens.refresh
        };
        this.storeTokens(newTokens);
      }),
      map(response => response.access),
      catchError(error => {
        // Un autre onglet a renouvelé la session entre-temps : il a stocké un
        // nouveau jeton et révoqué celui-ci (liste de révocation). Ce n'est pas
        // une déconnexion : on reprend la session qu'il a ouverte.
        const actuels = this.getStoredTokens();
        if (actuels?.refresh && actuels.refresh !== tokens.refresh && actuels.access) {
          return of(actuels.access);
        }
        // #856 — seul un refus du serveur clôt la session (échéance, compte
        // désactivé, mot de passe changé). Une coupure réseau ou une erreur
        // 5xx (redémarrage, mise à jour) laisse l'utilisateur sur sa page,
        // sa saisie intacte : la requête d'origine échoue, sans plus.
        if (sessionRefusee(error)) {
          this.clearAuthData('expiree');
        }
        return throwError(() => error);
      }),
      finalize(() => { this.refreshInFlight$ = null; }),
      shareReplay(1)
    );

    return this.refreshInFlight$;
  }

  /**
   * Get current access token
   */
  getAccessToken(): string | null {
    const tokens = this.getStoredTokens();
    return tokens?.access ?? null;
  }

  /**
   * Check if user has minimum required role/access level
   * Note: 'referent' is handled as an access level (is_referent computed field),
   * not as a role level since it was removed from ROLE_CHOICES.
   */
  hasRole(requiredRole: UserRole | 'referent'): boolean {
    const user = this.currentUser();
    if (!user) return false;

    // Special case: 'referent' is an access level, not a role
    if (requiredRole === 'referent') {
      return user.is_referent === true || user.niveau_role === 'admin_og' || user.niveau_role === 'redacteur_principal' || user.niveau_role === 'super_admin';
    }

    const roleHierarchy: UserRole[] = ['utilisateur', 'redacteur', 'admin_og', 'redacteur_principal', 'super_admin'];
    const userRoleIndex = roleHierarchy.indexOf(user.niveau_role);
    const requiredRoleIndex = roleHierarchy.indexOf(requiredRole);

    return userRoleIndex >= requiredRoleIndex;
  }

  /**
   * Get user display name
   */
  getUserDisplayName(): string {
    const user = this.currentUser();
    if (!user) return '';

    if (user.prenom_role && user.nom_role) {
      return `${user.prenom_role} ${user.nom_role}`;
    }
    return user.identifiant || user.email;
  }

  // Private storage methods
  private storeTokens(tokens: AuthTokens): void {
    ecrire(TOKEN_KEY, JSON.stringify(tokens));
  }

  private getStoredTokens(): AuthTokens | null {
    return lireJson<AuthTokens>(TOKEN_KEY);
  }

  private storeUser(user: User): void {
    ecrire(USER_KEY, JSON.stringify(user));
  }

  private getStoredUser(): User | null {
    return lireJson<User>(USER_KEY);
  }

  /**
   * Efface la session locale. `expiree` (#856) : la session a été refusée par
   * le serveur — retour à la connexion avec la page quittée (`returnUrl`) et
   * le motif, affiché par la page de connexion. Sinon (déconnexion voulue) :
   * l'accueil.
   */
  private clearAuthData(raison?: 'expiree'): void {
    retirer(TOKEN_KEY);
    retirer(USER_KEY);
    retirer(TOKEN_TIMESTAMP_KEY);
    this.clearImpersonationData();
    this.impersonationInfoSignal.set(null);
    this.currentUserSignal.set(null);
    const quittee = this.router.url;
    if (raison === 'expiree' && quittee && !quittee.startsWith('/auth/')) {
      this.router.navigate(['/auth/login'], {
        queryParams: { returnUrl: quittee, raison: 'session-expiree' },
      });
      return;
    }
    this.router.navigate(['/accueil']);
  }

  /**
   * #856 — Échéance absolue de la session (ms depuis l'epoch), lue dans le
   * claim `session_fin` du jeton d'accès ; `null` si inconnue (jeton ancien,
   * illisible, ou pas de session).
   */
  finDeSession(): number | null {
    const acces = this.getStoredTokens()?.access;
    const charge = acces?.split('.')[1];
    if (!charge) return null;
    try {
      const json = atob(charge.replace(/-/g, '+').replace(/_/g, '/'));
      const fin = Number(JSON.parse(json)?.session_fin);
      return Number.isFinite(fin) && fin > 0 ? fin * 1000 : null;
    } catch {
      return null;
    }
  }

  private handleError(error: HttpErrorResponse): Observable<never> {
    let errorMessage = 'Une erreur est survenue';

    if (error.error instanceof ErrorEvent) {
      // Client-side error
      errorMessage = error.error.message;
    } else {
      // Server-side error - utiliser le message du backend si disponible
      if (error.error?.detail) {
        errorMessage = error.error.detail;
      } else if (error.error?.non_field_errors) {
        errorMessage = error.error.non_field_errors[0];
      } else if (error.status === 401) {
        errorMessage = 'Email ou mot de passe incorrect';
      } else if (error.status === 0) {
        errorMessage = 'Impossible de se connecter au serveur';
      }
    }

    return throwError(() => new Error(errorMessage));
  }

  // ==================== IMPERSONATION METHODS ====================

  /**
   * Start impersonating another user (super_admin only).
   *
   * Les jetons du super admin ne sont pas gardés dans le navigateur pendant
   * l'impersonation : son jeton de rafraîchissement est révoqué par le serveur,
   * et `stop-impersonation` lui en délivre de nouveaux. Gardés dans
   * `localStorage`, ils survivaient à la déconnexion et faisaient du prochain
   * utilisateur du poste (ou d'un script injecté) un super admin.
   */
  startImpersonation(userId: number, reason?: string): Observable<ImpersonationResponse> {
    const currentTokens = this.getStoredTokens();
    const body: { reason?: string; refresh?: string } = reason ? { reason } : {};
    if (currentTokens?.refresh) {
      body.refresh = currentTokens.refresh;
    }

    return this.http.post<ImpersonationResponse>(`${this.apiUrl}/impersonate/${userId}/`, body).pipe(
      tap(response => {
        // Store new tokens for impersonated user
        this.storeTokens({ access: response.access, refresh: response.refresh });
        this.storeUser(response.user);
        this.updateVerificationTimestamp();

        // Store impersonation info
        this.storeImpersonationInfo(response.impersonation);
        this.impersonationInfoSignal.set(response.impersonation);

        // Update current user signal
        this.currentUserSignal.set(response.user);
      }),
      catchError(error => this.handleError(error))
    );
  }

  /**
   * Stop impersonation and return to original admin account.
   * En cas d'échec, la session est fermée : le super admin se reconnecte.
   */
  stopImpersonation(): Observable<StopImpersonationResponse> {
    return this.http.post<StopImpersonationResponse>(`${this.apiUrl}/stop-impersonation/`, {}).pipe(
      tap(response => {
        // Clear impersonation data
        this.clearImpersonationData();

        // Restore admin tokens
        this.storeTokens({ access: response.access, refresh: response.refresh });
        this.storeUser(response.user);
        this.updateVerificationTimestamp();

        // Update signals
        this.impersonationInfoSignal.set(null);
        this.currentUserSignal.set(response.user);
      }),
      catchError(error => {
        this.clearAuthData();
        return throwError(() => error);
      })
    );
  }

  /**
   * Get display name of original admin (when impersonating)
   */
  getOriginalUserDisplayName(): string {
    const info = this.impersonationInfoSignal();
    if (!info?.impersonator) return '';

    const impersonator = info.impersonator;
    if (impersonator.prenom_role && impersonator.nom_role) {
      return `${impersonator.prenom_role} ${impersonator.nom_role}`;
    }
    return impersonator.email;
  }

  // Private impersonation storage methods
  private storeImpersonationInfo(info: ImpersonationInfo): void {
    ecrire(IMPERSONATION_KEY, JSON.stringify(info));
  }

  private getStoredImpersonationInfo(): ImpersonationInfo | null {
    return lireJson<ImpersonationInfo>(IMPERSONATION_KEY);
  }

  private clearImpersonationData(): void {
    retirer(IMPERSONATION_KEY);
    // Anciennes versions : jetons du super admin gardés pendant l'impersonation.
    retirer(ORIGINAL_TOKENS_KEY);
    retirer(ORIGINAL_USER_KEY);
  }

  // ==================== CGU (#746) ====================

  /**
   * Accepte la version des CGU lue (`cgu_version` des paramètres). Refusé en
   * 409 si le texte a changé entre-temps.
   */
  accepterCgu(version: string): Observable<{ cgu_a_accepter: boolean; cgu_acceptees_le: string }> {
    return this.http.post<{ cgu_a_accepter: boolean; cgu_acceptees_le: string }>(
      `${this.apiUrl}/cgu/accepter/`, { version },
    ).pipe(
      tap(reponse => {
        const user = this.currentUserSignal();
        if (user) {
          const majour = { ...user, ...reponse };
          this.currentUserSignal.set(majour);
          this.storeUser(majour);
        }
      }),
    );
  }

  // ==================== MOT DE PASSE (#902) ====================

  /** Le mot de passe CICADA se change-t-il ici (connexion locale active) ? */
  peutChangerSonMotDePasse(): Observable<boolean> {
    return this.http.get<{ mot_de_passe_modifiable?: boolean }>('/api/users/users/auth_provider/').pipe(
      map(r => r.mot_de_passe_modifiable === true),
      catchError(() => of(false)),
    );
  }

  /**
   * Change son propre mot de passe (l'ancien est exigé). Le serveur ferme les
   * autres sessions et renvoie de nouveaux jetons pour celle-ci. Les erreurs
   * (champ par champ) remontent telles quelles.
   */
  changerSonMotDePasse(ancien: string, nouveau: string, confirmation: string): Observable<void> {
    const id = this.currentUserSignal()?.id;
    return this.http.post<{ access?: string; refresh?: string }>(`/api/users/users/${id}/change_password/`, {
      old_password: ancien, password: nouveau, password_confirm: confirmation,
    }).pipe(
      tap(r => {
        if (r.access && r.refresh) this.storeTokens({ access: r.access, refresh: r.refresh });
      }),
      map(() => undefined),
    );
  }

  // ==================== RGPD - ACCOUNT DELETION ====================

  /**
   * Demande de suppression du compte (RGPD) : le compte reste actif, la demande
   * est traitée à la main par un super administrateur (#908).
   */
  requestAccountDeletion(): Observable<{ status: string; message: string }> {
    return this.http.post<{ status: string; message: string }>('/api/users/users/request_deletion/', {}).pipe(
      tap(() => {
        // Update local user state to reflect deletion request
        const user = this.currentUserSignal();
        if (user) {
          this.currentUserSignal.set({ ...user, deletion_requested_at: new Date().toISOString() });
        }
      }),
      catchError(this.handleError)
    );
  }

  /**
   * Cancel a pending account deletion request (RGPD).
   * Can only be done during the 30-day grace period.
   */
  cancelAccountDeletion(): Observable<{ status: string; message: string }> {
    return this.http.post<{ status: string; message: string }>('/api/users/users/cancel_deletion/', {}).pipe(
      tap(() => {
        // Update local user state to reflect cancellation
        const user = this.currentUserSignal();
        if (user) {
          this.currentUserSignal.set({ ...user, deletion_requested_at: null, active: true });
        }
      }),
      catchError(this.handleError)
    );
  }

  /**
   * Check if the current user has a pending deletion request
   */
  hasPendingDeletion(): boolean {
    const user = this.currentUserSignal();
    return user?.deletion_requested_at != null;
  }

  /**
   * Set the current user's identifiant. Only allowed if it's currently empty.
   * The component handles error extraction (backend returns {identifiant: "..."} on 400).
   */
  setIdentifiant(identifiant: string): Observable<{ status: string; identifiant: string }> {
    return this.http
      .post<{ status: string; identifiant: string }>('/api/users/users/set_identifiant/', { identifiant })
      .pipe(
        tap((response) => {
          const user = this.currentUserSignal();
          if (user) {
            const updated = { ...user, identifiant: response.identifiant };
            this.currentUserSignal.set(updated);
            this.storeUser(updated);
          }
        })
      );
  }
}
