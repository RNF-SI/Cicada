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
    this.sessionExpiree.set(this.route.snapshot.queryParams['raison'] === 'session-expiree');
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
