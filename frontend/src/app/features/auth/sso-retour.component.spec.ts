import { ComponentFixture, TestBed } from '@angular/core/testing';
import { ActivatedRoute, Router, convertToParamMap, provideRouter } from '@angular/router';
import { TranslateModule } from '@ngx-translate/core';
import { of, throwError } from 'rxjs';

import { SsoRetourComponent, suiteSure } from './sso-retour.component';
import { AuthService } from '../../core/services/auth.service';

describe('suiteSure (#690)', () => {
  it.each([
    ['/plans/camargue', '/plans/camargue'],
    ['//evil.example', '/accueil'],
    ['https://evil.example', '/accueil'],
    ['/auth/login', '/accueil'],
    ['/\\evil', '/accueil'],
    [null, '/accueil'],
  ])('%s → %s', (suite, attendu) => {
    expect(suiteSure(suite)).toBe(attendu);
  });
});

describe('SsoRetourComponent (#690)', () => {
  let fixture: ComponentFixture<SsoRetourComponent>;
  let connexionParTicket: jest.Mock;
  let router: Router;

  async function creer(params: Record<string, string>): Promise<void> {
    await TestBed.configureTestingModule({
      imports: [SsoRetourComponent, TranslateModule.forRoot()],
      providers: [
        provideRouter([]),
        { provide: AuthService, useValue: { connexionParTicket } },
        { provide: ActivatedRoute, useValue: { snapshot: { queryParamMap: convertToParamMap(params) } } },
      ],
    }).compileComponents();
    router = TestBed.inject(Router);
    jest.spyOn(router, 'navigateByUrl').mockResolvedValue(true);
    jest.spyOn(router, 'navigate').mockResolvedValue(true);
    fixture = TestBed.createComponent(SsoRetourComponent);
    fixture.detectChanges();
  }

  beforeEach(() => {
    connexionParTicket = jest.fn();
  });

  it('échange le ticket puis ouvre la page demandée, sans garder le ticket dans l’historique', async () => {
    connexionParTicket.mockReturnValue(of({ id: 1 }));
    await creer({ ticket: 'T', suite: '/plans/camargue' });
    expect(connexionParTicket).toHaveBeenCalledWith('T');
    expect(router.navigateByUrl).toHaveBeenCalledWith('/plans/camargue', { replaceUrl: true });
  });

  it('n’ouvre jamais une adresse hors de l’application', async () => {
    connexionParTicket.mockReturnValue(of({ id: 1 }));
    await creer({ ticket: 'T', suite: '//evil.example' });
    expect(router.navigateByUrl).toHaveBeenCalledWith('/accueil', { replaceUrl: true });
  });

  it('sans ticket : retour à la connexion', async () => {
    await creer({});
    expect(connexionParTicket).not.toHaveBeenCalled();
    expect(router.navigate).toHaveBeenCalledWith(['/auth/login'], { queryParams: { sso_erreur: 'session_expiree' } });
  });

  it('ticket refusé : le message du serveur et un lien vers la connexion', async () => {
    connexionParTicket.mockReturnValue(throwError(() => new Error('La connexion a expiré. Recommencez.')));
    await creer({ ticket: 'T' });
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('[data-testid="sso-retour-erreur"]')!.textContent).toContain('La connexion a expiré');
    expect(el.querySelector('a[href="/auth/login"]')).not.toBeNull();
  });
});
