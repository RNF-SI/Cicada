import { readFileSync } from 'fs';
import { join } from 'path';
import { TestBed } from '@angular/core/testing';
import { MatDialog } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';
import { TranslateService } from '@ngx-translate/core';
import { of, throwError } from 'rxjs';

import { AdminRgpdComponent } from './admin-rgpd.component';
import { AdminService } from '../../../core/services/admin.service';

/**
 * #890 — La page RGPD suit le mode de connexion en service.
 *
 * Elle testait un mode « keycloak » qui n'existe pas (bandeau et actions
 * masquées jamais déclenchés). En connexion GeoNature / UsersHub, elle rappelle
 * que CICADA n'agit que sur sa copie du compte ; les actions restent offertes.
 */
describe('AdminRgpdComponent — mode de connexion (#890)', () => {
  function creer(provider: unknown): AdminRgpdComponent {
    TestBed.configureTestingModule({
      providers: [
        {
          provide: AdminService,
          useValue: { getAuthProvider: jest.fn().mockReturnValue(provider), getRgpdRequests: jest.fn().mockReturnValue(of([])) },
        },
        { provide: MatDialog, useValue: {} },
        { provide: MatSnackBar, useValue: { open: jest.fn() } },
        { provide: TranslateService, useValue: { instant: (k: string) => k } },
      ],
    });
    const c = TestBed.runInInjectionContext(() => new AdminRgpdComponent());
    c.ngOnInit();
    return c;
  }

  it('signale les comptes UsersHub en connexion GeoNature', () => {
    expect(creer(of({ provider: 'geonature' })).comptesUsersHub()).toBe(true);
  });

  it('ne signale rien en connexion locale, ni quand le mode ne se lit pas', () => {
    expect(creer(of({ provider: 'local' })).comptesUsersHub()).toBe(false);
    TestBed.resetTestingModule();
    expect(creer(throwError(() => new Error('502'))).comptesUsersHub()).toBe(false);
  });

  it('n\'a plus de branche « keycloak » : les actions ne sont jamais masquées', () => {
    const gabarit = readFileSync(join(__dirname, 'admin-rgpd.component.html'), 'utf8');
    expect(gabarit).not.toMatch(/keycloak/i);
    expect(gabarit).toContain('admin.rgpd.usershubMode.message');
    expect((AdminRgpdComponent.prototype as unknown as Record<string, unknown>)['isKeycloak']).toBeUndefined();
  });
});
