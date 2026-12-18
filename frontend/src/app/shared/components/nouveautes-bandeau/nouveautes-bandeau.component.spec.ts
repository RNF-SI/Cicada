import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { Component, computed, signal } from '@angular/core';
import { Router, provideRouter } from '@angular/router';
import { TranslateModule } from '@ngx-translate/core';

import { AuthService } from '../../../core/services/auth.service';
import { Nouveautes, URL_NOUVEAUTES } from '../../../core/services/nouveautes.service';
import { NouveautesBandeauComponent } from './nouveautes-bandeau.component';

@Component({ standalone: true, template: '' })
class PageVide {}

const ETAT: Nouveautes = {
  version_en_service: '1.0.8',
  a_voir: true,
  versions: [{ version: '1.0.8', resume: '- Nouveau', lien: 'https://github.com/RNF-SI/Cicada/releases/tag/v1.0.8' }],
};

/** #974 — « Quoi de neuf dans la version X.Y.Z ? », une fois par compte et par version. */
describe('NouveautesBandeauComponent (#974)', () => {
  let fixture: ComponentFixture<NouveautesBandeauComponent>;
  let http: HttpTestingController;
  const user = signal<{ id: number } | null>(null);
  const isImpersonating = signal(false);

  function creer(): void {
    TestBed.configureTestingModule({
      imports: [NouveautesBandeauComponent, TranslateModule.forRoot()],
      providers: [
        provideHttpClient(), provideHttpClientTesting(),
        provideRouter([{ path: '**', component: PageVide }]),
        { provide: AuthService, useValue: {
          currentUser: user, isAuthenticated: computed(() => user() !== null), isImpersonating } },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(NouveautesBandeauComponent);
    fixture.detectChanges();
  }
  const bandeau = () => fixture.nativeElement.querySelector('[data-testid="nouveautes-bandeau"]') as HTMLElement | null;
  const repondre = (etat: Nouveautes) => {
    http.expectOne(URL_NOUVEAUTES).flush(etat);
    fixture.detectChanges();
  };

  beforeEach(() => {
    user.set(null);
    isImpersonating.set(false);
  });
  afterEach(() => http.verify());

  it('non connecté : aucun appel, aucun bandeau', () => {
    creer();
    http.expectNone(URL_NOUVEAUTES);
    expect(bandeau()).toBeNull();
  });

  it('nouvelle version pas encore vue : bandeau avec la version et le lien vers la page', () => {
    user.set({ id: 1 });
    creer();
    repondre(ETAT);
    expect(bandeau()).not.toBeNull();
    expect(bandeau()!.textContent).toContain('nouveautes.bandeau.titre');
    const lien = bandeau()!.querySelector('[data-testid="nouveautes-bandeau-lien"]') as HTMLAnchorElement;
    expect(lien.getAttribute('href')).toBe('/nouveautes');
  });

  it('déjà vue : rien', () => {
    user.set({ id: 1 });
    creer();
    repondre({ ...ETAT, a_voir: false });
    expect(bandeau()).toBeNull();
  });

  it('refermé : disparaît et le compte est noté', () => {
    user.set({ id: 1 });
    creer();
    repondre(ETAT);
    (bandeau()!.querySelector('[data-testid="nouveautes-bandeau-fermer"]') as HTMLButtonElement).click();
    fixture.detectChanges();
    expect(bandeau()).toBeNull();
    const vues = http.expectOne(`${URL_NOUVEAUTES}vues/`);
    expect(vues.request.method).toBe('POST');
    vues.flush(null, { status: 204, statusText: 'No Content' });
  });

  it('pas sur la page « Nouveautés » elle-même, ni pendant une impersonation', async () => {
    user.set({ id: 1 });
    creer();
    repondre(ETAT);
    await TestBed.inject(Router).navigateByUrl('/nouveautes');
    fixture.detectChanges();
    expect(bandeau()).toBeNull();
    await TestBed.inject(Router).navigateByUrl('/accueil');
    fixture.detectChanges();
    expect(bandeau()).not.toBeNull();
    isImpersonating.set(true);
    fixture.detectChanges();
    expect(bandeau()).toBeNull();
  });

  it('autre compte : relu pour lui', () => {
    user.set({ id: 1 });
    creer();
    repondre({ ...ETAT, a_voir: false });
    user.set({ id: 2 });
    fixture.detectChanges();
    repondre(ETAT);
    expect(bandeau()).not.toBeNull();
  });

  it('appel en échec : rien', () => {
    user.set({ id: 1 });
    creer();
    http.expectOne(URL_NOUVEAUTES).flush('', { status: 500, statusText: 'Erreur' });
    fixture.detectChanges();
    expect(bandeau()).toBeNull();
  });
});
