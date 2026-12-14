import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { Component, signal } from '@angular/core';
import { provideRouter } from '@angular/router';
import { of } from 'rxjs';
import { TranslateLoader, TranslateModule } from '@ngx-translate/core';

import { AdminLayoutComponent } from './admin-layout.component';
import { AuthService } from '../../core/services/auth.service';
import { ErrorLogService } from '../../core/services/error-log.service';
import { OrphansService } from '../../core/services/orphans.service';
import { SystemUpdateService } from '../../core/services/system-update.service';
import { ReferentielActionsService } from '../../core/services/referentiel-actions.service';
import { HeaderComponent } from '../../shared/components/header/header.component';

/** Le header est testé ailleurs : on le neutralise ici. */
@Component({ selector: 'app-header', standalone: true, template: '' })
class MockHeaderComponent {}

// #899 — libellés réels de fr.json (menu, badge de rôle, version).
// eslint-disable-next-line @typescript-eslint/no-require-imports
const fr = require('../../../assets/i18n/fr.json');
class FrLoader implements TranslateLoader {
  getTranslation() { return of(fr); }
}

describe('AdminLayoutComponent — version de l\'application (#646)', () => {
  let fixture: ComponentFixture<AdminLayoutComponent>;
  let component: AdminLayoutComponent;
  let getAppVersion: jest.Mock;
  let rafraichirVersionsADecider: jest.Mock;
  let rafraichirMiseAJourDisponible: jest.Mock;

  /**
   * @param niveau rôle de l'utilisateur connecté
   * @param version réponse de l'API version (null = échec ou non chargée)
   */
  async function setup(niveau: string, version: string | null = '0.1.48', isReferent = false,
                       versionsADecider = 0, miseAJour: string | null = null) {
    getAppVersion = jest.fn().mockReturnValue(of(version));
    rafraichirVersionsADecider = jest.fn();
    rafraichirMiseAJourDisponible = jest.fn();

    await TestBed.resetTestingModule()
      .configureTestingModule({
        imports: [AdminLayoutComponent,
          TranslateModule.forRoot({ loader: { provide: TranslateLoader, useClass: FrLoader }, fallbackLang: 'fr' })],
        providers: [
          provideRouter([]),
          provideHttpClient(),
          provideHttpClientTesting(),
          {
            provide: AuthService,
            useValue: {
              currentUser: signal({ id_role: 1, niveau_role: niveau, is_referent: isReferent }),
              isSuperAdmin: () => niveau === 'super_admin',
              isAdminOrganisme: () => niveau === 'admin_og' || niveau === 'super_admin',
              isImpersonating: signal(false),
              impersonationInfo: signal(null),
              hasRole: (r: string) =>
                niveau === 'super_admin' || (niveau === 'admin_og' && r !== 'super_admin'),
              getUserDisplayName: () => 'Test',
              getOriginalUserDisplayName: () => 'Test',
            },
          },
          {
            provide: ErrorLogService,
            useValue: {
              unacknowledgedCount: signal(0),
              startAutoRefresh: jest.fn(),
              stopAutoRefresh: jest.fn(),
            },
          },
          {
            provide: OrphansService,
            useValue: {
              count: signal(0),
              startAutoRefresh: jest.fn(),
              stopAutoRefresh: jest.fn(),
            },
          },
          {
            provide: SystemUpdateService,
            useValue: { getAppVersion, miseAJourDisponible: signal(miseAJour), rafraichirMiseAJourDisponible },
          },
          {
            provide: ReferentielActionsService,
            useValue: { versionsADecider: signal(versionsADecider), rafraichirVersionsADecider },
          },
        ],
      })
      .overrideComponent(AdminLayoutComponent, {
        remove: { imports: [HeaderComponent] },
        add: { imports: [MockHeaderComponent] },
      })
      .compileComponents();

    fixture = TestBed.createComponent(AdminLayoutComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  }

  it('affiche la version en pied de sidebar pour un super admin', async () => {
    await setup('super_admin');

    expect(getAppVersion).toHaveBeenCalled();
    expect(component.appVersion()).toBe('0.1.48');
    const footer = fixture.nativeElement.querySelector('.sidebar-version');
    expect(footer.textContent.trim()).toBe('CICADA v0.1.48');
  });

  it('affiche aussi la version pour un admin organisme', async () => {
    await setup('admin_og');

    const footer = fixture.nativeElement.querySelector('.sidebar-version');
    expect(footer.textContent.trim()).toBe('CICADA v0.1.48');
  });

  it('n\'affiche rien plutôt qu\'un numéro faux quand l\'API échoue', async () => {
    await setup('super_admin', null);

    expect(component.appVersion()).toBeNull();
    expect(fixture.nativeElement.querySelector('.sidebar-version')).toBeNull();
  });

  it('expose l\'entrée « Mise à jour » au super admin', async () => {
    await setup('super_admin');

    const item = component.visibleNavItems().find(i => i.route === '/administration/mise-a-jour');
    expect(item).toBeDefined();
    expect(item!.labelKey).toBe('admin.nav.update');
  });

  it('masque l\'entrée « Mise à jour » à un admin organisme', async () => {
    await setup('admin_og');

    expect(
      component.visibleNavItems().some(i => i.route === '/administration/mise-a-jour')
    ).toBe(false);
  });

  it('#899 — badge de rôle et menu traduits, accents compris', async () => {
    await setup('utilisateur', '0.1.48', true);
    fixture.detectChanges();
    expect(component.roleLabelKey()).toBe('admin.layout.roles.referent');
    const texte = fixture.nativeElement.textContent as string;
    expect(fixture.nativeElement.querySelector('.role-badge').textContent.trim()).toBe('Référent');
    expect(texte).toContain('Retour à l\'accueil');
    expect(texte).not.toMatch(/Referent|Revenir a mon compte|Acces modules/);
  });

  describe('#956 — pastille « Référentiels » : version livrée qui attend la décision', () => {
    const lien = () => fixture.nativeElement.querySelector('a[href="/administration/referentiels"]');

    it('affiche le nombre de versions à décider au super admin', async () => {
      await setup('super_admin', '0.1.48', false, 2);
      expect(rafraichirVersionsADecider).toHaveBeenCalled();
      expect(lien().querySelector('.badge')?.textContent.trim()).toBe('2');
    });

    it('pas de pastille quand toutes les versions livrées sont en service', async () => {
      await setup('super_admin', '0.1.48', false, 0);
      expect(lien().querySelector('.badge')).toBeNull();
    });

    it('n\'interroge pas le serveur pour un admin organisme (page réservée)', async () => {
      await setup('admin_og');
      expect(rafraichirVersionsADecider).not.toHaveBeenCalled();
    });
  });

  describe('#957 — pastille « Mise à jour » : version plus récente publiée', () => {
    const lien = () => fixture.nativeElement.querySelector('a[href="/administration/mise-a-jour"]');

    it('affiche une pastille au super admin, avec la version en infobulle', async () => {
      await setup('super_admin', '1.0.5', false, 0, '1.1.0');
      expect(rafraichirMiseAJourDisponible).toHaveBeenCalled();
      const badge = lien().querySelector('.badge');
      expect(badge?.textContent.trim()).toBe('1');
      expect(badge?.getAttribute('title')).toContain('1.1.0');
    });

    it('pas de pastille quand l\'application est à jour', async () => {
      await setup('super_admin');
      expect(lien().querySelector('.badge')).toBeNull();
    });

    it('n\'interroge pas le serveur pour un admin organisme (page réservée)', async () => {
      await setup('admin_og');
      expect(rafraichirMiseAJourDisponible).not.toHaveBeenCalled();
    });
  });
});
