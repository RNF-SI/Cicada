import { Component, computed, inject, signal, ChangeDetectionStrategy } from '@angular/core';

import { FormBuilder, FormGroup, Validators, ReactiveFormsModule } from '@angular/forms';
import { Router, ActivatedRoute, RouterLink } from '@angular/router';
import { MatButtonModule } from '@angular/material/button';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { TranslateModule } from '@ngx-translate/core';
import { AuthService } from '../../core/services/auth.service';
import { SettingsService } from '../../core/services/settings.service';
import { LoginMode, LoginModeCode } from '../../core/models/user.model';
import { FormFieldComponent } from '../../shared/components/form-field/form-field.component';

/** #690 — raisons d'échec renvoyées par le retour du fournisseur d'identité. */
export const SSO_ERREURS = [
  'fournisseur_inconnu', 'fournisseur_injoignable', 'configuration_invalide', 'refus_fournisseur',
  'session_expiree', 'echange_refuse', 'jeton_invalide', 'acces_refuse', 'email_absent',
  'email_non_verifie', 'compte_deja_lie', 'compte_inconnu', 'compte_desactive', 'compte_en_attente',
];

/** #952 — raison d'un refus rendue par la déconnexion du fournisseur (`PREFIXE_ETAT_REFUS` côté serveur). */
const SSO_ETAT_REFUS = 'sso_erreur.';

@Component({
  selector: 'app-login',
  standalone: true,
  imports: [
    ReactiveFormsModule,
    RouterLink,
    MatButtonModule,
    MatProgressSpinnerModule,
    TranslateModule,
    FormFieldComponent
],
  templateUrl: './login.component.html',
  changeDetection: ChangeDetectionStrategy.Eager,
  styleUrl: './login.component.scss'
})
export class LoginComponent {
  private readonly fb = inject(FormBuilder);
  private readonly authService = inject(AuthService);
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);
  private readonly settingsService = inject(SettingsService);

  loginForm: FormGroup;
  hidePassword = signal(true);
  errorMessage = signal<string | null>(null);
  /** #856 — arrivée ici parce que la session a expiré (page quittée en returnUrl). */
  sessionExpiree = signal(false);
  isLoading = this.authService.isLoading;
  /** #710 — Logo de la structure (paramètres de l'instance, chargés par AppComponent). */
  readonly structureLogoUrl = computed(() => this.settingsService.getStructureLogoUrl());
  /** #724 — Inscription confiée à une plateforme externe (null = formulaire local). */
  readonly inscriptionExterne = computed(() => this.settingsService.inscriptionUrlExterne());

  /** #689 — mode de connexion imposé par l'instance (un seul à la fois). */
  loginMode = signal<LoginMode>({ mode: 'local' });
  mode = computed<LoginModeCode>(() => this.loginMode().mode);
  libelle = computed(() => this.loginMode().libelle ?? '');
  /** #690 — fournisseurs d'identité (Keycloak…), un bouton chacun. */
  fournisseurs = computed(() => this.loginMode().fournisseurs ?? []);
  /** #690 — formulaire identifiant / mot de passe (masquable depuis les paramètres). */
  motDePasse = computed(() => this.loginMode().mot_de_passe !== false);
  /** #690 — retour du fournisseur en échec : clé du message (`auth.login.sso.erreurs.*`). */
  ssoErreur = signal<string | null>(null);

  constructor() {
    this.loginForm = this.fb.group({
      username: ['', [Validators.required]],
      password: ['', [Validators.required]]
    });

    this.authService.getLoginMode().subscribe(mode => this.loginMode.set(mode));
    this.lireMotif();
  }

  togglePasswordVisibility(): void {
    this.hidePassword.update(value => !value);
  }

  /** Motif d'arrivée sur la page (#856). */
  private lireMotif(): void {
    const params = this.route.snapshot.queryParams;
    this.sessionExpiree.set(params['raison'] === 'session-expiree');
    // #952 — une personne identifiée mais refusée revient par la déconnexion du
    // fournisseur, qui rend la raison dans `state` (« sso_erreur.<raison> »).
    const etat = params['state'];
    const erreur = params['sso_erreur']
      ?? (typeof etat === 'string' && etat.startsWith(SSO_ETAT_REFUS) ? etat.slice(SSO_ETAT_REFUS.length) : undefined);
    this.ssoErreur.set(typeof erreur === 'string' && SSO_ERREURS.includes(erreur) ? erreur : erreur ? 'inconnue' : null);
  }

  /** #690 — adresse du bouton « Se connecter avec … » : retour à la page demandée. */
  adresseFournisseur(code: string): string {
    return this.authService.adresseConnexionFournisseur(code, this.route.snapshot.queryParams['returnUrl']);
  }

  onSubmit(): void {
    if (this.loginForm.invalid) {
      this.loginForm.markAllAsTouched();
      return;
    }

    this.errorMessage.set(null);

    const { username, password } = this.loginForm.value;

    this.authService.login({ username, password }, this.mode()).subscribe({
      next: () => {
        // Redirect to return URL or home
        // Chemin interne seulement (« /plans/… ») : jamais « //domaine » ni une URL.
        const demande = this.route.snapshot.queryParams['returnUrl'];
        const returnUrl = typeof demande === 'string' && /^\/(?!\/)/.test(demande) ? demande : '/accueil';
        this.router.navigateByUrl(returnUrl);
      },
      error: (error: Error) => {
        this.errorMessage.set(error.message);
      }
    });
  }
}
