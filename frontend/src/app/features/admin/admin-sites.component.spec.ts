import { TestBed } from '@angular/core/testing';
import { ActivatedRoute, convertToParamMap } from '@angular/router';
import { MatDialog } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';
import { TranslateService } from '@ngx-translate/core';
import { signal } from '@angular/core';
import { of } from 'rxjs';

import { AdminSitesComponent } from './admin-sites.component';
import { AdminService } from '../../core/services/admin.service';
import { AuthService } from '../../core/services/auth.service';

/** #895 — « Gérer » depuis les sites orphelins ouvre la liste filtrée sur ce site. */
describe('AdminSitesComponent — recherche passée par l\'adresse (#895)', () => {
  function creer(query: Record<string, string>) {
    const admin = {
      getOrganismes: jest.fn().mockReturnValue(of({ results: [] })),
      getSites: jest.fn().mockReturnValue(of({ results: [], count: 0 })),
    };
    TestBed.configureTestingModule({
      providers: [
        { provide: AdminService, useValue: admin },
        {
          provide: AuthService,
          useValue: { currentUser: signal(null), isSuperAdmin: signal(true), isAdminOrganisme: signal(false) },
        },
        { provide: ActivatedRoute, useValue: { snapshot: { queryParamMap: convertToParamMap(query) } } },
        { provide: MatDialog, useValue: {} },
        { provide: MatSnackBar, useValue: { open: jest.fn() } },
        { provide: TranslateService, useValue: { instant: (k: string) => k } },
      ],
    });
    const c = TestBed.runInInjectionContext(() => new AdminSitesComponent());
    c.ngOnInit();
    return { c, admin };
  }

  afterEach(() => TestBed.resetTestingModule());

  it('reprend ?q= dans la recherche et filtre la première liste chargée', () => {
    const { c, admin } = creer({ q: 'Marais de Brouage' });

    expect(c.searchQuery).toBe('Marais de Brouage');
    expect(admin.getSites).toHaveBeenCalledTimes(1);
    expect(admin.getSites.mock.calls[0][0]).toEqual(expect.objectContaining({ search: 'Marais de Brouage' }));
  });

  it('sans paramètre, la liste s\'ouvre sans filtre', () => {
    const { c, admin } = creer({});

    expect(c.searchQuery).toBe('');
    expect(admin.getSites.mock.calls[0][0].search).toBeUndefined();
  });
});
