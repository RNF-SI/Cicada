import { HttpClient } from '@angular/common/http';
import { Injectable, computed, inject, signal } from '@angular/core';

/** Clé de session : le rappel remis à plus tard ne revient pas avant la prochaine session. */
export const CLE_RAPPEL_REPORTE = 'cicada.rappelDeclaration.reporte';

/**
 * Rappel au super administrateur : le service de suivi RNF connaît l'instance
 * mais pas l'organisme qui l'exploite (instance installée avant que le nom
 * soit demandé à tous). Le bandeau `app-rappel-declaration` le montre sur
 * toutes les pages, jusqu'à ce que le nom soit enregistré dans
 * *Administration › Mise à jour*.
 *
 * Le serveur garde en cache la réponse du suivi ; un échec de l'appel ne
 * montre rien — le rappel ne doit pas tenir à une panne.
 */
@Injectable({ providedIn: 'root' })
export class RappelDeclarationService {
  private readonly http = inject(HttpClient);

  private readonly manquant = signal(false);
  private readonly reporte = signal(lireReport());
  private verifie = false;

  /** Le bandeau est à montrer. */
  readonly visible = computed(() => this.manquant() && !this.reporte());

  /** Interroge le serveur, une fois par session de l'onglet (et pas du tout si le rappel est reporté). */
  verifier(): void {
    if (this.verifie || this.reporte()) return;
    this.verifie = true;
    this.http.get<{ a_declarer: boolean }>('/api/system/declaration/rappel/').subscribe({
      next: reponse => this.manquant.set(!!reponse?.a_declarer),
      error: () => { this.verifie = false; },
    });
  }

  /** Le nom vient d'être enregistré : le bandeau disparaît sans recharger. */
  organismeDeclare(): void {
    this.manquant.set(false);
  }

  /** « Plus tard » : plus de bandeau jusqu'à la prochaine session du navigateur. */
  reporter(): void {
    this.reporte.set(true);
    try {
      sessionStorage.setItem(CLE_RAPPEL_REPORTE, '1');
    } catch { /* stockage indisponible : le report vaut pour la page */ }
  }

  /** Le compte n'est plus super administrateur (déconnexion, impersonation). */
  oublier(): void {
    this.verifie = false;
    this.manquant.set(false);
  }
}

function lireReport(): boolean {
  try {
    return sessionStorage.getItem(CLE_RAPPEL_REPORTE) === '1';
  } catch {
    return false;
  }
}
