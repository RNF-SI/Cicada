import { ComponentFixture, TestBed } from '@angular/core/testing';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { MatSnackBar } from '@angular/material/snack-bar';
import { TranslateModule } from '@ngx-translate/core';
import { of, throwError } from 'rxjs';
import { HttpErrorResponse } from '@angular/common/http';

import { AdminAnnonceComponent, heureParDefaut } from './admin-annonce.component';
import { SystemUpdateService } from '../../../../core/services/system-update.service';
import { AnnonceMiseAJourService } from '../../../../core/services/annonce-mise-a-jour.service';

const ETAT = { annonce: null, version: '0.1.80', mise_a_jour_lancee: false, notifiee: false,
  utilisateurs_actifs: 2 };

/** #938 — annoncer la mise à jour depuis Administration › Mise à jour. */
describe('AdminAnnonceComponent (#938)', () => {
  let fixture: ComponentFixture<AdminAnnonceComponent>;
  let comp: AdminAnnonceComponent;
  const service = { getAnnonce: jest.fn(), publierAnnonce: jest.fn(), retirerAnnonce: jest.fn() };
  const bandeau = { rafraichir: jest.fn() };
  const snack = { open: jest.fn() };

  beforeEach(() => {
    Object.values(service).forEach(f => f.mockReset());
    bandeau.rafraichir.mockReset();
    service.getAnnonce.mockReturnValue(of(ETAT));
    TestBed.configureTestingModule({
      imports: [AdminAnnonceComponent, NoopAnimationsModule, TranslateModule.forRoot()],
      providers: [
        { provide: SystemUpdateService, useValue: service },
        { provide: AnnonceMiseAJourService, useValue: bandeau },
        { provide: MatSnackBar, useValue: snack },
      ],
    });
    fixture = TestBed.createComponent(AdminAnnonceComponent);
    comp = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('heure par défaut : heure pleine, au moins une heure plus tard', () => {
    const d = heureParDefaut(new Date(2026, 11, 4, 10, 20));
    expect([d.getHours(), d.getMinutes()]).toEqual([12, 0]);
  });

  it('publie date, heure, durée et message ; la notification par défaut, sans e-mail', () => {
    service.publierAnnonce.mockReturnValue(of({ ...ETAT, notifies: 5 }));
    comp.date.set('2026-12-10');
    comp.heure.set('12:30');
    comp.duree.set(20);
    comp.message.set('Version 1.0');
    comp.publier();
    const demande = service.publierAnnonce.mock.calls[0][0];
    expect(new Date(demande.debut).getTime()).toBe(new Date('2026-12-10T12:30').getTime());
    expect(demande).toMatchObject({ duree_minutes: 20, message: 'Version 1.0', notifier: true, email: false });
    expect(bandeau.rafraichir).toHaveBeenCalled();
    expect(snack.open).toHaveBeenCalledWith('admin.update.annonce.publieeNotifiee', expect.anything(), expect.anything());
  });

  it('e-mail sans notification : jamais envoyé', () => {
    service.publierAnnonce.mockReturnValue(of(ETAT));
    comp.notifier.set(false);
    comp.email.set(true);
    comp.publier();
    expect(service.publierAnnonce.mock.calls[0][0]).toMatchObject({ notifier: false, email: false });
  });

  it('date manquante : message, aucun appel', () => {
    comp.date.set('');
    comp.publier();
    expect(service.publierAnnonce).not.toHaveBeenCalled();
    expect(comp.erreur()).toBe('admin.update.annonce.dateRequise');
  });

  it('refus du serveur : motif affiché, pas le message technique', () => {
    service.publierAnnonce.mockReturnValue(throwError(() => new HttpErrorResponse({
      status: 400, error: { debut: ['La date annoncée est déjà passée.'] } })));
    comp.publier();
    fixture.detectChanges();
    expect(comp.erreur()).toContain('La date annoncée est déjà passée.');
    expect(comp.enCours()).toBe(false);
  });

  it('retirer demande confirmation', () => {
    jest.spyOn(window, 'confirm').mockReturnValue(false);
    comp.retirer();
    expect(service.retirerAnnonce).not.toHaveBeenCalled();
  });
});
