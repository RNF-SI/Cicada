import { ComponentFixture, TestBed } from '@angular/core/testing';
import { signal } from '@angular/core';
import { TranslateModule } from '@ngx-translate/core';

import {
  AnnonceMiseAJour, AnnonceMiseAJourService, EtapeMiseAJour,
} from '../../../core/services/annonce-mise-a-jour.service';
import { AnnonceMiseAJourComponent } from './annonce-mise-a-jour.component';

/** #938 — bandeau de la mise à jour annoncée, sur toutes les pages. */
describe('AnnonceMiseAJourComponent (#938)', () => {
  let fixture: ComponentFixture<AnnonceMiseAJourComponent>;
  const etape = signal<EtapeMiseAJour | null>(null);
  const annonce = signal<AnnonceMiseAJour | null>(null);
  const imminente = signal(false);
  const minutesAvantDebut = signal<number | null>(null);
  const nouvelleVersion = signal<string | null>(null);
  const service = {
    etape, annonce, imminente, minutesAvantDebut, nouvelleVersion,
    demarrer: jest.fn(), recharger: jest.fn(),
  };

  beforeEach(() => {
    etape.set(null); annonce.set(null); imminente.set(false); nouvelleVersion.set(null);
    service.demarrer.mockClear(); service.recharger.mockClear();
    TestBed.configureTestingModule({
      imports: [AnnonceMiseAJourComponent, TranslateModule.forRoot()],
      providers: [{ provide: AnnonceMiseAJourService, useValue: service }],
    });
    fixture = TestBed.createComponent(AnnonceMiseAJourComponent);
    fixture.detectChanges();
  });

  const bandeau = () => fixture.nativeElement.querySelector('[data-testid="annonce-mise-a-jour"]') as HTMLElement | null;

  it('démarre le suivi ; sans annonce, rien n\'est affiché', () => {
    expect(service.demarrer).toHaveBeenCalled();
    expect(bandeau()).toBeNull();
  });

  it('prévue : rappelle d\'enregistrer avant, avec le message du super admin', () => {
    annonce.set({ debut: '2026-12-10T11:30:00Z', fin: '2026-12-10T11:50:00Z', duree_minutes: 20,
      message: 'Nouvelle version 1.0', commencee: false });
    etape.set('prevue');
    fixture.detectChanges();
    expect(bandeau()?.classList).toContain('annonce--prevue');
    expect(bandeau()?.textContent).toContain('annonceMiseAJour.enregistrerAvant');
    expect(bandeau()?.textContent).toContain('Nouvelle version 1.0');
  });

  it('en cours : alerte, saisie conservée', () => {
    etape.set('en_cours');
    fixture.detectChanges();
    expect(bandeau()?.getAttribute('role')).toBe('alert');
    expect(bandeau()?.textContent).toContain('annonceMiseAJour.saisieConservee');
  });

  it('faite : bouton « Recharger la page », jamais de rechargement d\'office', () => {
    nouvelleVersion.set('1.0.0');
    etape.set('faite');
    fixture.detectChanges();
    expect(service.recharger).not.toHaveBeenCalled();
    (fixture.nativeElement.querySelector('[data-testid="annonce-recharger"]') as HTMLButtonElement).click();
    expect(service.recharger).toHaveBeenCalled();
  });

  it('date en clair', () => {
    annonce.set({ debut: new Date(2026, 11, 10, 9, 5).toISOString(), fin: '', duree_minutes: 20,
      message: '', commencee: false });
    expect(fixture.componentInstance.quand()).toMatch(/10 décembre à 09 h 05$/);
  });
});
