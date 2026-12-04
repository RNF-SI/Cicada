import { TestBed } from '@angular/core/testing';
import { FormBuilder } from '@angular/forms';
import { MAT_DIALOG_DATA, MatDialog, MatDialogRef } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';
import { TranslateService } from '@ngx-translate/core';
import { Observable, of } from 'rxjs';

import { AdminService } from '../../core/services/admin.service';
import { AdminRgpdComponent } from '../../features/admin/admin-rgpd/admin-rgpd.component';
import { LinkSiteOrganismeModalComponent } from '../components/modals/link-site-organisme-modal/link-site-organisme-modal.component';
import { LinkUserOrganismeModalComponent } from '../components/modals/link-user-organisme-modal/link-user-organisme-modal.component';
import { OrganismeFormModalComponent } from '../components/modals/organisme-form-modal/organisme-form-modal.component';

/**
 * #945 — Les listes de choix des fenêtres d'administration et la page RGPD
 * chargent TOUTES les pages : le serveur pagine par 20, et le filtre se fait à
 * l'écran. Sans cela, le 21e organisme (ou compte, ou demande) était introuvable.
 */
const TOTAL = 45;

/** Imite la pagination du serveur : 20 par défaut, `page_size` honoré. */
function pagine<T>(fabrique: (i: number) => T) {
  const tous = Array.from({ length: TOTAL }, (_, i) => fabrique(i + 1));
  return jest.fn((params?: { page?: number; page_size?: number }): Observable<unknown> => {
    const taille = params?.page_size ?? 20;
    const page = params?.page ?? 1;
    return of({
      results: tous.slice((page - 1) * taille, page * taille),
      count: TOTAL,
      pagination: { count: TOTAL, page, page_size: taille, total_pages: Math.ceil(TOTAL / taille) },
    });
  });
}

describe('Listes d\'administration complètes (#945)', () => {
  let service: Record<string, jest.Mock>;

  function creer<C extends { ngOnInit(): void }>(type: new () => C, data: unknown = {}): C {
    service = {
      getOrganismes: pagine((i) => ({ id_organisme: i, uuid_organisme: `u${i}`, nom_organisme: `Organisme ${i}` })),
      getUsers: pagine((i) => ({ id_role: i, email: `c${i}@x.fr`, nom_role: `Nom ${i}` })),
      getRgpdRequests: pagine((i) => ({ id_role: i, email: `r${i}@x.fr` })),
      getOrganismeUsers: jest.fn(() => of([])),
      getAuthProvider: jest.fn(() => of({ provider: 'local' })),
    };
    TestBed.configureTestingModule({
      providers: [
        FormBuilder,
        { provide: AdminService, useValue: service },
        { provide: MatDialogRef, useValue: { close: jest.fn() } },
        { provide: MAT_DIALOG_DATA, useValue: data },
        { provide: MatDialog, useValue: {} },
        { provide: MatSnackBar, useValue: { open: jest.fn() } },
        { provide: TranslateService, useValue: { instant: (k: string) => k } },
      ],
    });
    const c = TestBed.runInInjectionContext(() => new type());
    c.ngOnInit();
    return c;
  }

  afterEach(() => TestBed.resetTestingModule());

  it('« Assigner un organisme » à un compte propose tous les organismes', () => {
    const c = creer(LinkUserOrganismeModalComponent, { user: { id_role: 1 } });
    expect(c.organismes()).toHaveLength(TOTAL);
  });

  it('ajouter un compte à un organisme propose tous les comptes', () => {
    const c = creer(LinkUserOrganismeModalComponent, { organisme: { id_organisme: 1 } });
    expect(c.allUsers()).toHaveLength(TOTAL);
  });

  it('assigner un organisme à un site propose tous les organismes', () => {
    const c = creer(LinkSiteOrganismeModalComponent, { site: { id_site: 1 }, existingOrganismes: [] });
    expect(c.allOrganismes()).toHaveLength(TOTAL);
  });

  it('l\'organisme parent se choisit parmi tous les organismes', () => {
    const c = creer(OrganismeFormModalComponent, {});
    expect(c.parentOrganismes()).toHaveLength(TOTAL);
  });

  it('la page RGPD affiche toutes les demandes, les plus anciennes comprises', () => {
    const c = creer(AdminRgpdComponent);
    expect(c.requests()).toHaveLength(TOTAL);
  });
});
