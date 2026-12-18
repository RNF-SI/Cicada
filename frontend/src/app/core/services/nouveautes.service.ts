import { HttpClient } from '@angular/common/http';
import { Injectable, computed, inject, signal } from '@angular/core';

/** Une version et son résumé pour les utilisateurs (`resume` nul : rien de visible). */
export interface VersionNouveautes {
  version: string;
  resume: string | null;
  lien: string;
}

export interface Nouveautes {
  version_en_service: string;
  /** Le compte n'a pas encore vu les nouveautés de la version en service. */
  a_voir: boolean;
  /** Les dernières versions installées, celle en service en tête. */
  versions: VersionNouveautes[];
}

export const URL_NOUVEAUTES = '/api/system/nouveautes/';

/**
 * #974 — Ce qu'apporte chaque version : page « Nouveautés » et bandeau
 * « Quoi de neuf dans la version X.Y.Z ? », une fois par compte et par
 * version. Les résumés sont livrés avec le code : aucun appel hors de
 * l'instance. Un échec de l'appel ne montre rien.
 */
@Injectable({ providedIn: 'root' })
export class NouveautesService {
  private readonly http = inject(HttpClient);

  readonly etat = signal<Nouveautes | null>(null);
  private readonly refermee = signal(false);
  private enCours = false;

  /** Le bandeau est à montrer. */
  readonly aVoir = computed(() => !!this.etat()?.a_voir && !this.refermee());
  readonly versionEnService = computed(() => this.etat()?.version_en_service ?? null);

  /** Interroge le serveur, une fois tant que le compte ne change pas. */
  charger(): void {
    if (this.enCours || this.etat()) return;
    this.enCours = true;
    this.http.get<Nouveautes>(URL_NOUVEAUTES).subscribe({
      next: etat => { this.enCours = false; this.etat.set(etat); },
      error: () => { this.enCours = false; },
    });
  }

  /**
   * Bandeau refermé, ou page ouverte : retenu pour le compte. Le bandeau
   * disparaît tout de suite, même si l'enregistrement échoue (impersonation,
   * en lecture seule) : il reviendra à la prochaine session.
   */
  marquerVues(): void {
    const etat = this.etat();
    this.refermee.set(true);
    if (!etat?.a_voir) return;
    this.etat.set({ ...etat, a_voir: false });
    this.http.post<void>(`${URL_NOUVEAUTES}vues/`, null).subscribe({ error: () => undefined });
  }

  /** Déconnexion, changement de compte : rien n'est gardé de l'ancien. */
  oublier(): void {
    this.etat.set(null);
    this.refermee.set(false);
  }
}
