import { Injectable, inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';

/** #690 — fournisseur d'identité OpenID Connect (Keycloak, Entra ID…). */
export interface FournisseurIdentite {
  id: number;
  /** Court et stable : il entre dans l'adresse de retour déclarée chez le fournisseur. */
  code: string;
  libelle: string;
  issuer: string;
  client_id: string;
  /** Le secret n'est jamais renvoyé : on sait seulement s'il est défini. */
  secret_defini: boolean;
  scopes: string;
  role_requis: string;
  nouveaux_comptes: 'refuser' | 'creer';
  /** Un compte sans organisme reçoit, une fois, celui que transmet le fournisseur. */
  reprendre_organisme: boolean;
  /** Créer l'organisme transmis quand CICADA ne le connaît pas. */
  creer_organismes: boolean;
  /** Le compte est rattaché, une seule fois, aux sites que transmet le fournisseur. */
  reprendre_sites: boolean;
  /** Revendication du jeton qui liste les sites (« groups »). */
  revendication_sites: string;
  /** Forme d'une valeur qui rattache à un site ; {code} tient la place du code. */
  modele_site: string;
  /** Forme d'une valeur qui nomme référent ; vide = aucun référent par le fournisseur. */
  modele_site_referent: string;
  /** Champ du site auquel le code est comparé. */
  champ_site: 'id_local' | 'id_inpn';
  deconnexion_fournisseur: boolean;
  actif: boolean;
  ordre: number;
  comptes_lies: number;
  /** À déclarer chez le fournisseur (« Valid redirect URIs »). */
  adresse_retour: string;
  /** À déclarer chez le fournisseur (« Valid post logout redirect URIs »). */
  adresse_apres_deconnexion: string;
}

export type SaisieFournisseur = Partial<Omit<FournisseurIdentite,
  'id' | 'secret_defini' | 'comptes_lies' | 'adresse_retour' | 'adresse_apres_deconnexion'>> & {
  /** Vide ou absent = inchangé. */
  client_secret?: string;
};

export interface TestFournisseur {
  ok: boolean;
  code?: string;
  detail?: string;
  deconnexion_possible?: boolean;
}

@Injectable({ providedIn: 'root' })
export class FournisseursIdentiteService {
  private readonly http = inject(HttpClient);
  private readonly apiUrl = '/api/auth/fournisseurs-identite/';

  liste(): Observable<FournisseurIdentite[]> {
    return this.http.get<FournisseurIdentite[]>(this.apiUrl);
  }

  creer(saisie: SaisieFournisseur): Observable<FournisseurIdentite> {
    return this.http.post<FournisseurIdentite>(this.apiUrl, saisie);
  }

  modifier(id: number, saisie: SaisieFournisseur): Observable<FournisseurIdentite> {
    return this.http.patch<FournisseurIdentite>(`${this.apiUrl}${id}/`, saisie);
  }

  supprimer(id: number): Observable<void> {
    return this.http.delete<void>(`${this.apiUrl}${id}/`);
  }

  tester(id: number): Observable<TestFournisseur> {
    return this.http.post<TestFournisseur>(`${this.apiUrl}${id}/tester/`, {});
  }

  /** Afficher ou masquer le formulaire identifiant / mot de passe de la page de connexion. */
  formulaireMotDePasse(affiche: boolean): Observable<{ affiche: boolean }> {
    return this.http.patch<{ affiche: boolean }>('/api/auth/formulaire-mot-de-passe/', { affiche });
  }
}
