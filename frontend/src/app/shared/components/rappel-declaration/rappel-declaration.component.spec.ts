import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { Component, signal } from '@angular/core';
import { Router, provideRouter } from '@angular/router';
import { TranslateModule } from '@ngx-translate/core';

import { AuthService } from '../../../core/services/auth.service';
import { CLE_RAPPEL_REPORTE, RappelDeclarationService } from '../../../core/services/rappel-declaration.service';
import { RappelDeclarationComponent } from './rappel-declaration.component';

const URL = '/api/system/declaration/rappel/';

@Component({ standalone: true, template: '' })
class PageVide {}

/** Bandeau « RNF ne sait pas quel organisme utilise cette instance », super administrateur seul. */
describe('RappelDeclarationComponent', () => {
  let fixture: ComponentFixture<RappelDeclarationComponent>;
  let http: HttpTestingController;
  const isSuperAdmin = signal(false);

  function creer(): void {
    TestBed.configureTestingModule({
      imports: [RappelDeclarationComponent, TranslateModule.forRoot()],
      providers: [
        provideHttpClient(), provideHttpClientTesting(),
        provideRouter([{ path: '**', component: PageVide }]),
        { provide: AuthService, useValue: { isSuperAdmin } },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(RappelDeclarationComponent);
    fixture.detectChanges();
  }
  const bandeau = () => fixture.nativeElement.querySelector('[data-testid="rappel-declaration"]') as HTMLElement | null;
  const repondre = (aDeclarer: boolean) => {
    http.expectOne(URL).flush({ a_declarer: aDeclarer });
    fixture.detectChanges();
  };

  beforeEach(() => {
    sessionStorage.clear();
    isSuperAdmin.set(false);
  });
  afterEach(() => http.verify());

  it('compte ordinaire : aucun appel, aucun bandeau', () => {
    creer();
    http.expectNone(URL);
    expect(bandeau()).toBeNull();
  });

  it('super administrateur, organisme inconnu de RNF : bandeau avec le lien vers le bloc', () => {
    isSuperAdmin.set(true);
    creer();
    repondre(true);
    expect(bandeau()).not.toBeNull();
    const lien = bandeau()!.querySelector('[data-testid="rappel-declaration-lien"]') as HTMLAnchorElement;
    expect(lien.getAttribute('href')).toBe('/administration/mise-a-jour#declaration');
  });

  it('pages d\'administration : le bandeau s\'écarte de la barre latérale fixe', async () => {
    isSuperAdmin.set(true);
    creer();
    repondre(true);
    expect(bandeau()!.classList).not.toContain('rappel--administration');
    await TestBed.inject(Router).navigateByUrl('/administration/utilisateurs');
    fixture.detectChanges();
    expect(bandeau()!.classList).toContain('rappel--administration');
  });

  it('organisme connu, ou appel en échec : rien', () => {
    isSuperAdmin.set(true);
    creer();
    repondre(false);
    expect(bandeau()).toBeNull();
    TestBed.inject(RappelDeclarationService).oublier();
    TestBed.inject(RappelDeclarationService).verifier();
    http.expectOne(URL).flush('', { status: 502, statusText: 'Bad Gateway' });
    fixture.detectChanges();
    expect(bandeau()).toBeNull();
  });

  it('le compte se connecte après le chargement : le rappel est vérifié à ce moment', () => {
    creer();
    http.expectNone(URL);
    isSuperAdmin.set(true);
    fixture.detectChanges();
    repondre(true);
    expect(bandeau()).not.toBeNull();
    // Déconnexion, ou impersonation d'un autre compte : le bandeau s'efface.
    isSuperAdmin.set(false);
    fixture.detectChanges();
    expect(bandeau()).toBeNull();
  });

  it('le nom est enregistré : le bandeau disparaît sans recharger', () => {
    isSuperAdmin.set(true);
    creer();
    repondre(true);
    TestBed.inject(RappelDeclarationService).organismeDeclare();
    fixture.detectChanges();
    expect(bandeau()).toBeNull();
  });

  it('« Plus tard » : le bandeau disparaît jusqu\'à la prochaine session', () => {
    isSuperAdmin.set(true);
    creer();
    repondre(true);
    (bandeau()!.querySelector('[data-testid="rappel-declaration-plus-tard"]') as HTMLButtonElement).click();
    fixture.detectChanges();
    expect(bandeau()).toBeNull();
    expect(sessionStorage.getItem(CLE_RAPPEL_REPORTE)).toBe('1');
  });

  it('rappel déjà reporté dans cette session : aucun appel', () => {
    sessionStorage.setItem(CLE_RAPPEL_REPORTE, '1');
    isSuperAdmin.set(true);
    creer();
    http.expectNone(URL);
    expect(bandeau()).toBeNull();
  });
});

/** Le lien du bandeau doit mener à une page qui existe : son adresse est celle du menu d'administration. */
describe('RappelDeclarationComponent — adresse du lien', () => {
  it('reprend la route de la page « Mise à jour » du menu d\'administration', () => {
    const fs = require('fs');
    const path = require('path');
    const racine = path.resolve(__dirname, '../../..');
    const gabarit = fs.readFileSync(path.join(__dirname, 'rappel-declaration.component.html'), 'utf8');
    const lien = /routerLink="([^"]+)"/.exec(gabarit)![1];
    expect(fs.readFileSync(path.join(racine, 'features/admin/admin-layout.component.ts'), 'utf8'))
      .toContain(`route: '${lien}'`);
    // L'ancre est celle de la section du bloc dans la page.
    expect(fs.readFileSync(path.join(racine, 'features/admin/admin-update/admin-update.component.html'), 'utf8'))
      .toContain(`id="${/fragment="([^"]+)"/.exec(gabarit)![1]}"`);
  });
});
