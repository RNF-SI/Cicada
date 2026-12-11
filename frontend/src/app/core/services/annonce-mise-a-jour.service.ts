import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import { Injectable, OnDestroy, computed, inject, signal } from '@angular/core';

/** Annonce posée par le super admin (#938). */
export interface AnnonceMiseAJour {
  debut: string;
  fin: string;
  duree_minutes: number;
  message: string;
  commencee: boolean;
}

export interface EtatAnnonceMiseAJour {
  annonce: AnnonceMiseAJour | null;
  /** Version qui tourne sur le serveur. */
  version: string;
  mise_a_jour_lancee: boolean;
}

/**
 * Ce que le bandeau affiche :
 * - `prevue`   : mise à jour annoncée, pas encore commencée ;
 * - `en_cours` : l'heure est passée, ou le serveur ne répond plus pendant une annonce ;
 * - `faite`    : une autre version répond que celle chargée par cet onglet.
 */
export type EtapeMiseAJour = 'prevue' | 'en_cours' | 'faite';

const SERVEUR_INDISPONIBLE = new Set([0, 502, 503, 504]);
const MINUTE = 60_000;
/** Rythme des appels : rare au repos, serré à l'approche et pendant la mise à jour. */
export const DELAI_REPOS_MS = 2 * MINUTE;
export const DELAI_APPROCHE_MS = 30_000;
export const DELAI_EN_COURS_MS = 15_000;
/** En deçà, la mise à jour est « imminente » : appels serrés, bandeau appuyé. */
export const SEUIL_IMMINENT_MS = 15 * MINUTE;

/**
 * #938 — Suit l'annonce d'une mise à jour, pour le bandeau de chaque écran.
 *
 * Chaque onglet interroge `GET /api/system/annonce/` (public, sans limite de
 * débit) : un onglet ouvert depuis le matin apprend l'annonce sans recharger
 * la page. L'annonce reste connue quand le serveur ne répond plus : c'est
 * justement pendant la mise à jour qu'il faut la montrer. Une autre version
 * qui répond = mise à jour faite, l'onglet doit être rechargé.
 */
@Injectable({ providedIn: 'root' })
export class AnnonceMiseAJourService implements OnDestroy {
  private readonly http = inject(HttpClient);

  /** Dernière annonce connue, gardée quand le serveur ne répond plus. */
  readonly annonce = signal<AnnonceMiseAJour | null>(null);
  /** La mise à jour est lancée (déclencheur déposé, ou annonce commencée). */
  readonly lancee = signal(false);
  /** Le dernier appel n'a pas abouti faute de serveur. */
  readonly injoignable = signal(false);
  /** Version qui répond, quand elle diffère de celle chargée par l'onglet. */
  readonly nouvelleVersion = signal<string | null>(null);
  /** Horloge du bandeau (minutes restantes, passage à « en cours »). */
  readonly maintenant = signal(Date.now());

  private versionChargee: string | null = null;
  private minuterie: ReturnType<typeof setTimeout> | null = null;
  private horloge: ReturnType<typeof setInterval> | null = null;
  private demarre = false;
  private readonly surVisibilite = () => {
    if (document.visibilityState === 'visible') this.rafraichir();
  };

  readonly etape = computed<EtapeMiseAJour | null>(() => {
    if (this.nouvelleVersion()) return 'faite';
    const a = this.annonce();
    if (this.lancee()) return 'en_cours';
    if (!a) return null;
    if (a.commencee || this.maintenant() >= Date.parse(a.debut)) return 'en_cours';
    // Serveur muet juste avant l'heure : la mise à jour a été lancée un peu en
    // avance. Plus loin de l'heure, une coupure réseau n'en est pas une.
    if (this.injoignable() && this.imminente()) return 'en_cours';
    return 'prevue';
  });

  /** Minutes avant le début annoncé (au moins 1), ou `null`. */
  readonly minutesAvantDebut = computed<number | null>(() => {
    const a = this.annonce();
    if (!a) return null;
    const reste = Date.parse(a.debut) - this.maintenant();
    return reste > 0 ? Math.max(1, Math.ceil(reste / MINUTE)) : null;
  });

  readonly imminente = computed(() => {
    const m = this.minutesAvantDebut();
    return m !== null && m * MINUTE <= SEUIL_IMMINENT_MS;
  });

  demarrer(): void {
    if (this.demarre) return;
    this.demarre = true;
    document.addEventListener('visibilitychange', this.surVisibilite);
    this.horloge = setInterval(() => this.maintenant.set(Date.now()), 30_000);
    this.rafraichir();
  }

  rafraichir(): void {
    this.http.get<EtatAnnonceMiseAJour>('/api/system/annonce/').subscribe({
      next: etat => {
        this.injoignable.set(false);
        this.maintenant.set(Date.now());
        if (this.versionChargee === null) {
          this.versionChargee = etat.version;
        } else if (etat.version !== this.versionChargee) {
          this.nouvelleVersion.set(etat.version);
        }
        this.annonce.set(etat.annonce);
        this.lancee.set(etat.mise_a_jour_lancee);
        this.programmer();
      },
      error: (err: unknown) => {
        if (err instanceof HttpErrorResponse && SERVEUR_INDISPONIBLE.has(err.status)) {
          this.injoignable.set(true);
        }
        this.programmer();
      },
    });
  }

  /** Recharge l'onglet dans la nouvelle version. */
  recharger(): void {
    window.location.reload();
  }

  private delai(): number {
    const etape = this.etape();
    if (etape === 'faite') return DELAI_REPOS_MS;
    if (etape === 'en_cours' || this.injoignable()) return DELAI_EN_COURS_MS;
    if (this.imminente()) return DELAI_APPROCHE_MS;
    return DELAI_REPOS_MS;
  }

  private programmer(): void {
    if (!this.demarre) return;
    if (this.minuterie) clearTimeout(this.minuterie);
    this.minuterie = setTimeout(() => this.rafraichir(), this.delai());
  }

  ngOnDestroy(): void {
    if (this.minuterie) clearTimeout(this.minuterie);
    if (this.horloge) clearInterval(this.horloge);
    document.removeEventListener('visibilitychange', this.surVisibilite);
  }
}
