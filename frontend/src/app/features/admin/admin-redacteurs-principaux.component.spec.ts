import { TestBed } from '@angular/core/testing';
import { MatSnackBar } from '@angular/material/snack-bar';
import { TranslateService } from '@ngx-translate/core';
import { of, throwError } from 'rxjs';

import { AdminRedacteursPrincipauxComponent } from './admin-redacteurs-principaux.component';
import { AdminService } from '../../core/services/admin.service';
import { AuthService } from '../../core/services/auth.service';

/** #897 — Le rôle de rédacteur général ne s'attribue plus d'un simple clic. */
describe('AdminRedacteursPrincipauxComponent — attribution du rôle (#897)', () => {
  const candidat = {
    id_role: 12, email: 'agnes@example.org', nom_role: 'Martin', prenom_role: 'Agnès',
    nom_complet: 'Agnès Martin', role_level: 'admin_og',
  };
  let admin: { setRedacteurPrincipal: jest.Mock; getUsers: jest.Mock };
  let snackBar: { open: jest.Mock };

  function creer(): AdminRedacteursPrincipauxComponent {
    admin = {
      setRedacteurPrincipal: jest.fn().mockReturnValue(of({})),
      getUsers: jest.fn().mockReturnValue(of([])),
    };
    snackBar = { open: jest.fn() };
    TestBed.configureTestingModule({
      providers: [
        { provide: AdminService, useValue: admin },
        { provide: AuthService, useValue: {} },
        { provide: MatSnackBar, useValue: snackBar },
        { provide: TranslateService, useValue: { instant: (cle: string) => cle } },
      ],
    });
    return TestBed.runInInjectionContext(() => new AdminRedacteursPrincipauxComponent());
  }

  it('choisir un utilisateur demande confirmation, sans rien attribuer', () => {
    const c = creer();
    c.askPromote(candidat);

    expect(c.confirmPromoteUser()).toEqual(candidat);
    expect(admin.setRedacteurPrincipal).not.toHaveBeenCalled();
  });

  it('« Annuler » n\'attribue rien', () => {
    const c = creer();
    c.askPromote(candidat);
    c.cancelPromote();

    expect(c.confirmPromoteUser()).toBeNull();
    expect(admin.setRedacteurPrincipal).not.toHaveBeenCalled();
  });

  it('la confirmation attribue le rôle', () => {
    const c = creer();
    c.askPromote(candidat);
    c.confirmPromote();

    expect(admin.setRedacteurPrincipal).toHaveBeenCalledWith(12);
    expect(c.confirmPromoteUser()).toBeNull();
  });

  it('affiche le libellé du rôle, pas son code', () => {
    const c = creer();
    expect(c.roleLabel('admin_og')).toBe('admin.users.roles.admin_og');
  });

  it('un échec sans message du serveur affiche le message d\'erreur traduit', () => {
    const c = creer();
    admin.setRedacteurPrincipal.mockReturnValue(throwError(() => ({ error: {} })));
    c.askPromote(candidat);
    c.confirmPromote();

    expect(snackBar.open.mock.calls[0][0]).toBe('errors.generic');
  });
});
