import { ComponentFixture, TestBed, fakeAsync, tick } from '@angular/core/testing';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { Router, ActivatedRoute, provideRouter } from '@angular/router';
import { Component, signal, WritableSignal } from '@angular/core';
import { TranslateModule, TranslateLoader } from '@ngx-translate/core';
import { of, throwError } from 'rxjs';

import { LoginComponent } from './login.component';
import { LoginMode } from '../../core/models/user.model';
import { AuthService } from '../../core/services/auth.service';
import { SettingsService } from '../../core/services/settings.service';

// Dummy component for routes
@Component({ template: '' })
class DummyComponent {}

// Fake translate loader for testing
class FakeTranslateLoader implements TranslateLoader {
  getTranslation(lang: string) {
    return of({
      'auth.login.title': 'Connexion',
      'auth.login.username': 'Email',
      'auth.login.password': 'Mot de passe',
      'auth.login.submit': 'Se connecter',
      'auth.login.register': 'Créer un compte'
    });
  }
}

describe('LoginComponent', () => {
  let component: LoginComponent;
  let fixture: ComponentFixture<LoginComponent>;
  let router: Router;

  let loginMock: jest.Mock;
  let isLoadingSignal: WritableSignal<boolean>;
  /** #710 — Logo de la structure renvoyé par les paramètres de l'instance. */
  const structureLogo = signal<string | null>(null);
  /** #724 — URL d'inscription externe (vide = formulaire local). */
  const inscriptionExterne = signal<string | null>(null);

  const setupTestBed = async (
    returnUrl: string | null = null,
    loginMode: LoginMode = { mode: 'local' },
    autresParametres: Record<string, string> = {}
  ) => {
    loginMock = jest.fn().mockReturnValue(of({ access: 'token', refresh: 'refresh' }));
    isLoadingSignal = signal(false);

    const authServiceMock = {
      login: loginMock,
      getLoginMode: jest.fn().mockReturnValue(of(loginMode)),
      isLoading: isLoadingSignal.asReadonly(),
      adresseConnexionFournisseur: (code: string, suite?: string | null) =>
        `/api/auth/oidc/${code}/connexion/${suite ? '?suite=' + encodeURIComponent(suite) : ''}`,
    };

    const activatedRouteMock = {
      snapshot: {
        queryParams: { ...(returnUrl ? { returnUrl } : {}), ...autresParametres }
      }
    };

    await TestBed.configureTestingModule({
      imports: [
        LoginComponent,
        NoopAnimationsModule,
        TranslateModule.forRoot({
          loader: { provide: TranslateLoader, useClass: FakeTranslateLoader }
        })
      ],
      providers: [
        provideRouter([
          { path: '', component: DummyComponent },
          { path: 'accueil', component: DummyComponent },
          { path: 'auth/login', component: DummyComponent },
          { path: 'auth/register', component: DummyComponent },
          { path: 'admin/users', component: DummyComponent },
          { path: 'sites/:id', component: DummyComponent }
        ]),
        { provide: AuthService, useValue: authServiceMock },
        { provide: SettingsService, useValue: {
          getStructureLogoUrl: () => structureLogo(),
          inscriptionUrlExterne: () => inscriptionExterne(),
        } },
        { provide: ActivatedRoute, useValue: activatedRouteMock }
      ]
    }).compileComponents();

    router = TestBed.inject(Router);
    // Spy on navigateByUrl to verify navigation without actually navigating
    jest.spyOn(router, 'navigateByUrl').mockReturnValue(Promise.resolve(true));

    fixture = TestBed.createComponent(LoginComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  };

  afterEach(() => {
    TestBed.resetTestingModule();
  });

  // ==================== BASIC TESTS ====================

  describe('session expirée (#856)', () => {
    it('annonce la session expirée et ramène à la page quittée', async () => {
      await setupTestBed('/plans/demo/enjeux', { mode: 'local' }, { raison: 'session-expiree' });
      const el: HTMLElement = fixture.nativeElement;
      expect(el.querySelector('[data-testid="session-expiree"]')).not.toBeNull();
      component.loginForm.patchValue({ username: 'u@test.fr', password: 'x' });
      component.onSubmit();
      expect(router.navigateByUrl).toHaveBeenCalledWith('/plans/demo/enjeux');
    });

    it('sans motif, pas de message', async () => {
      await setupTestBed();
      expect(fixture.nativeElement.querySelector('[data-testid="session-expiree"]')).toBeNull();
    });
  });

  describe('Basic Operations', () => {
    beforeEach(async () => {
      await setupTestBed();
    });

    it('should create', () => {
      expect(component).toBeTruthy();
    });

    it('should initialize form with empty values', () => {
      expect(component.loginForm.get('username')?.value).toBe('');
      expect(component.loginForm.get('password')?.value).toBe('');
    });

    it('should start with password hidden', () => {
      expect(component.hidePassword()).toBe(true);
    });

    it('should start with no error message', () => {
      expect(component.errorMessage()).toBeNull();
    });
  });

  // ==================== #724 — INSCRIPTION EXTERNE ====================

  describe('Lien « Créer un compte » (#724)', () => {
    const lien = () => fixture.nativeElement.querySelector('[data-testid="register-link"]') as HTMLAnchorElement;

    afterEach(() => inscriptionExterne.set(null));

    it('mène au formulaire local par défaut', async () => {
      await setupTestBed();
      expect(lien().getAttribute('href')).toBe('/auth/register');
      expect(lien().getAttribute('target')).toBeNull();
    });

    it('ouvre la plateforme externe dans un nouvel onglet quand elle est réglée', async () => {
      inscriptionExterne.set('https://inscription.example.org/cicada');
      await setupTestBed();
      expect(lien().getAttribute('href')).toBe('https://inscription.example.org/cicada');
      expect(lien().getAttribute('target')).toBe('_blank');
      expect(lien().getAttribute('rel')).toContain('noopener');
    });
  });

  // ==================== FORM VALIDATION ====================

  describe('Form Validation', () => {
    beforeEach(async () => {
      await setupTestBed();
    });

    it('should require username', () => {
      const control = component.loginForm.get('username');
      control?.setValue('');
      expect(control?.valid).toBe(false);

      control?.setValue('user@test.fr');
      expect(control?.valid).toBe(true);
    });

    it('should require password', () => {
      const control = component.loginForm.get('password');
      control?.setValue('');
      expect(control?.valid).toBe(false);

      control?.setValue('password123');
      expect(control?.valid).toBe(true);
    });

    it('should be invalid when form is empty', () => {
      expect(component.loginForm.valid).toBe(false);
    });

    it('should be valid when both fields are filled', () => {
      component.loginForm.patchValue({
        username: 'user@test.fr',
        password: 'password123'
      });

      expect(component.loginForm.valid).toBe(true);
    });

    it('should mark form as touched on invalid submit', () => {
      component.loginForm.patchValue({
        username: '',
        password: ''
      });

      component.onSubmit();

      expect(component.loginForm.get('username')?.touched).toBe(true);
      expect(component.loginForm.get('password')?.touched).toBe(true);
    });
  });

  // ==================== PASSWORD VISIBILITY ====================

  describe('Password Visibility', () => {
    beforeEach(async () => {
      await setupTestBed();
    });

    it('should toggle password visibility', () => {
      expect(component.hidePassword()).toBe(true);

      component.togglePasswordVisibility();
      expect(component.hidePassword()).toBe(false);

      component.togglePasswordVisibility();
      expect(component.hidePassword()).toBe(true);
    });
  });

  // ==================== LOGIN SUBMISSION ====================

  describe('Login Submission', () => {
    beforeEach(async () => {
      await setupTestBed();
    });

    it('should not submit when form is invalid', () => {
      component.loginForm.patchValue({
        username: '',
        password: ''
      });

      component.onSubmit();

      expect(loginMock).not.toHaveBeenCalled();
    });

    it('should call authService.login with credentials', fakeAsync(() => {
      component.loginForm.patchValue({
        username: 'user@test.fr',
        password: 'password123'
      });

      component.onSubmit();
      tick();

      expect(loginMock).toHaveBeenCalledWith({
        username: 'user@test.fr',
        password: 'password123'
      }, 'local');
    }));

    it('should clear error message before submitting', fakeAsync(() => {
      component.errorMessage.set('Previous error');

      component.loginForm.patchValue({
        username: 'user@test.fr',
        password: 'password123'
      });

      component.onSubmit();

      expect(component.errorMessage()).toBeNull();

      tick();
    }));
  });

  // ==================== NAVIGATION AFTER LOGIN ====================

  describe('Navigation after login', () => {
    it('should navigate to /accueil after successful login (no return URL)', async () => {
      await setupTestBed(); // No return URL

      component.loginForm.patchValue({
        username: 'user@test.fr',
        password: 'password123'
      });

      component.onSubmit();
      await fixture.whenStable();

      expect(router.navigateByUrl).toHaveBeenCalledWith('/accueil');
    });

    it('should navigate to return URL after successful login', async () => {
      await setupTestBed('/admin/users'); // With return URL

      component.loginForm.patchValue({
        username: 'user@test.fr',
        password: 'password123'
      });

      component.onSubmit();
      await fixture.whenStable();

      expect(router.navigateByUrl).toHaveBeenCalledWith('/admin/users');
    });

    it('should navigate to custom return URL after successful login', async () => {
      await setupTestBed('/sites/123'); // Custom return URL

      component.loginForm.patchValue({
        username: 'user@test.fr',
        password: 'password123'
      });

      component.onSubmit();
      await fixture.whenStable();

      expect(router.navigateByUrl).toHaveBeenCalledWith('/sites/123');
    });
  });

  // ==================== ERROR HANDLING ====================

  describe('Error Handling', () => {
    beforeEach(async () => {
      await setupTestBed();
    });

    it('should display error message on login failure', fakeAsync(() => {
      loginMock.mockReturnValue(throwError(() => new Error('Invalid credentials')));

      component.loginForm.patchValue({
        username: 'user@test.fr',
        password: 'wrongpassword'
      });

      component.onSubmit();
      tick();

      expect(component.errorMessage()).toBe('Invalid credentials');
    }));

    it('should not navigate on login failure', fakeAsync(() => {
      loginMock.mockReturnValue(throwError(() => new Error('Invalid credentials')));

      component.loginForm.patchValue({
        username: 'user@test.fr',
        password: 'wrongpassword'
      });

      component.onSubmit();
      tick();

      expect(router.navigateByUrl).not.toHaveBeenCalled();
    }));

    it('should handle network errors', fakeAsync(() => {
      loginMock.mockReturnValue(throwError(() => new Error('Network error')));

      component.loginForm.patchValue({
        username: 'user@test.fr',
        password: 'password123'
      });

      component.onSubmit();
      tick();

      expect(component.errorMessage()).toBe('Network error');
    }));
  });

  // ==================== LOADING STATE ====================

  describe('Loading State', () => {
    beforeEach(async () => {
      await setupTestBed();
    });

    it('should expose isLoading from authService', () => {
      expect(component.isLoading()).toBe(false);

      isLoadingSignal.set(true);
      expect(component.isLoading()).toBe(true);

      isLoadingSignal.set(false);
      expect(component.isLoading()).toBe(false);
    });
  });

  // ==================== MODE DE CONNEXION (#689) ====================

  describe('Mode de connexion (#689) — un seul par instance', () => {
    const geonature: LoginMode = { mode: 'geonature', libelle: 'RNF' };

    it('connexion CICADA par défaut, avec mot de passe oublié et inscription', async () => {
      await setupTestBed();
      expect(component.mode()).toBe('local');
      expect(fixture.nativeElement.querySelector('[data-testid="login-mode-geonature"]')).toBeNull();
      expect(fixture.nativeElement.querySelector('a[href="/auth/forgot-password"]')).not.toBeNull();
    });

    it('en mode GeoNature : aucun choix, pas de mot de passe oublié ni d\'inscription', async () => {
      await setupTestBed(null, geonature);
      fixture.detectChanges();
      const el: HTMLElement = fixture.nativeElement;
      expect(component.mode()).toBe('geonature');
      expect(el.querySelector('[data-testid="login-mode-geonature"]')).not.toBeNull();
      expect(el.querySelector('[data-testid="login-mode-local"]')).toBeNull();
      expect(el.querySelector('a[href="/auth/forgot-password"]')).toBeNull();
      expect(el.querySelector('a[href="/auth/register"]')).toBeNull();
    });

    it('envoie la connexion en mode GeoNature', async () => {
      await setupTestBed(null, geonature);
      component.loginForm.patchValue({ username: 'cdupont', password: 'secret' });
      component.onSubmit();
      expect(loginMock).toHaveBeenCalledWith({ username: 'cdupont', password: 'secret' }, 'geonature');
    });
  });
  describe('Logo de la structure (#710)', () => {
    afterEach(() => structureLogo.set(null));

    it('affiche le logo de la structure à côté de celui de CICADA', async () => {
      structureLogo.set('/api/settings/structure-logo/?v=logo.png');
      await setupTestBed();

      const img: HTMLImageElement | null =
        fixture.nativeElement.querySelector('[data-testid="login-structure-logo"]');
      expect(img).not.toBeNull();
      expect(img!.getAttribute('src')).toBe('/api/settings/structure-logo/?v=logo.png');
      expect(fixture.nativeElement.querySelector('img[alt="CICADA"]')).not.toBeNull();
    });

    it("n'affiche que le logo CICADA quand l'instance n'a pas de logo", async () => {
      await setupTestBed();

      expect(fixture.nativeElement.querySelector('[data-testid="login-structure-logo"]')).toBeNull();
      expect(fixture.nativeElement.querySelector('img[alt="CICADA"]')).not.toBeNull();
    });
  });

  // #690 — fournisseurs d'identité (Keycloak…).
  describe('fournisseurs d’identité (#690)', () => {
    const el = () => fixture.nativeElement as HTMLElement;
    const KEYCLOAK: LoginMode = {
      mode: 'local', mot_de_passe: true, fournisseurs: [{ code: 'rnf', libelle: 'Compte RNF' }],
    };

    it('sans fournisseur, la page reste celle d’avant', async () => {
      await setupTestBed();
      expect(el().querySelector('[data-testid="sso-fournisseurs"]')).toBeNull();
      expect(el().querySelector('form.login-form')).not.toBeNull();
    });

    it('un bouton par fournisseur, qui ramène à la page demandée', async () => {
      await setupTestBed('/plans/camargue', KEYCLOAK);
      const bouton = el().querySelector('[data-testid="sso-rnf"]') as HTMLAnchorElement;
      expect(bouton).not.toBeNull();
      expect(bouton.getAttribute('href')).toBe('/api/auth/oidc/rnf/connexion/?suite=%2Fplans%2Fcamargue');
      expect(el().querySelector('form.login-form')).not.toBeNull();
    });

    it('formulaire masqué : seuls les boutons restent, ni mot de passe oublié ni inscription locale', async () => {
      await setupTestBed(null, { ...KEYCLOAK, mot_de_passe: false });
      expect(el().querySelector('form.login-form')).toBeNull();
      expect(el().querySelector('[data-testid="sso-rnf"]')).not.toBeNull();
      expect(el().querySelector('.forgot-password-link')).toBeNull();
      expect(el().querySelector('[data-testid="register-link"]')).toBeNull();
    });

    it('l’inscription sur une plateforme externe reste proposée, formulaire masqué', async () => {
      inscriptionExterne.set('https://plateformes.reserves-naturelles.org/inscription');
      await setupTestBed(null, { ...KEYCLOAK, mot_de_passe: false });
      const lien = el().querySelector('[data-testid="register-link"]') as HTMLAnchorElement;
      expect(lien.getAttribute('href')).toBe('https://plateformes.reserves-naturelles.org/inscription');
      inscriptionExterne.set(null);
    });

    it('affiche la raison d’un retour en échec', async () => {
      await setupTestBed(null, KEYCLOAK, { sso_erreur: 'acces_refuse' });
      expect(component.ssoErreur()).toBe('acces_refuse');
      expect(el().querySelector('[data-testid="sso-erreur"]')).not.toBeNull();
    });

    it('affiche la raison d’un refus revenue par la déconnexion du fournisseur (#952)', async () => {
      await setupTestBed(null, KEYCLOAK, { state: 'sso_erreur.acces_refuse' });
      expect(component.ssoErreur()).toBe('acces_refuse');
      expect(el().querySelector('[data-testid="sso-erreur"]')).not.toBeNull();
    });

    it('un état de déconnexion sans raison de refus n’affiche rien (#952)', async () => {
      await setupTestBed(null, KEYCLOAK, { state: 'autre-chose' });
      expect(component.ssoErreur()).toBeNull();
    });

    it('une raison inconnue n’affiche pas une clé de traduction inventée', async () => {
      await setupTestBed(null, KEYCLOAK, { sso_erreur: '<script>' });
      expect(component.ssoErreur()).toBe('inconnue');
    });
  });
});
