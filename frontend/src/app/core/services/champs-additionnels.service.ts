import { Injectable, inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable, shareReplay, tap } from 'rxjs';

import {
  ChampAdditionnel,
  EmplacementChamp,
  SaisieChampAdditionnel,
  ValeurAffichee,
  ValeursChamps,
} from '../models/champ-additionnel.model';

/**
 * #126 — Champs additionnels définis par l'instance.
 *
 * Les définitions actives d'un formulaire sont lues une fois puis gardées :
 * elles changent rarement, et chaque formulaire de plan les demande.
 * `oublier()` les fait relire (après une modification dans l'administration).
 */
@Injectable({ providedIn: 'root' })
export class ChampsAdditionnelsService {
  private readonly http = inject(HttpClient);
  private readonly apiUrl = '/api/champs-additionnels/';
  private readonly gardes = new Map<EmplacementChamp, Observable<ChampAdditionnel[]>>();

  /** Champs actifs d'un formulaire, dans l'ordre d'affichage. */
  definitions(emplacement: EmplacementChamp): Observable<ChampAdditionnel[]> {
    let garde = this.gardes.get(emplacement);
    if (!garde) {
      garde = this.http
        .get<ChampAdditionnel[]>(this.apiUrl, { params: { emplacement } })
        .pipe(shareReplay({ bufferSize: 1, refCount: false }));
      this.gardes.set(emplacement, garde);
    }
    return garde;
  }

  oublier(): void {
    this.gardes.clear();
  }

  /** Administration : tous les champs, désactivés compris, avec `nb_valeurs`. */
  tous(): Observable<ChampAdditionnel[]> {
    return this.http.get<ChampAdditionnel[]>(this.apiUrl, { params: { tous: 'true' } });
  }

  creer(saisie: SaisieChampAdditionnel): Observable<ChampAdditionnel> {
    return this.http.post<ChampAdditionnel>(this.apiUrl, saisie).pipe(tap(() => this.oublier()));
  }

  modifier(id: number, saisie: SaisieChampAdditionnel): Observable<ChampAdditionnel> {
    return this.http.patch<ChampAdditionnel>(`${this.apiUrl}${id}/`, saisie).pipe(tap(() => this.oublier()));
  }

  supprimer(id: number): Observable<void> {
    return this.http.delete<void>(`${this.apiUrl}${id}/`).pipe(tap(() => this.oublier()));
  }

  /**
   * Renseigne les champs additionnels d'un plan hors du formulaire du plan —
   * sur un plan validé, seuls les champs « modifiables sur un plan validé ».
   */
  enregistrerSurPlan(
    planId: number,
    valeurs: ValeursChamps,
  ): Observable<{ champs_additionnels: ValeursChamps; champs_additionnels_affiches: ValeurAffichee[] }> {
    return this.http.patch<{ champs_additionnels: ValeursChamps; champs_additionnels_affiches: ValeurAffichee[] }>(
      `/api/plans/plans/${planId}/champs-additionnels/`,
      { valeurs },
    );
  }
}
