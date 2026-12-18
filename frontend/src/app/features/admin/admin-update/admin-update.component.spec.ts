import { ComponentFixture, TestBed, fakeAsync, tick, discardPeriodicTasks } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { TranslateLoader, TranslateModule } from '@ngx-translate/core';
import { of } from 'rxjs';

import { AdminUpdateComponent } from './admin-update.component';
import { AdminAnnonceComponent } from './annonce/admin-annonce.component';
import { SystemUpdateService, SystemVersionInfo } from '../../../core/services/system-update.service';

const fr = require('../../../../assets/i18n/fr.json');

class FrLoader implements TranslateLoader {
  getTranslation() {
    return of(fr);
  }
}

const ECHEC_RETOUR_FAIT = {
  success: false,
  version: '0.1.70',
  timestamp: '2026-11-06T10:05:00+01:00',
  error: "L'application ne démarre pas : ProgrammingError — retour à la version 0.1.69 effectué",
  statut: 'echec_retour_fait' as const,
  depart: '0.1.69',
  cible: '0.1.70',
  retour_arriere: true,
  commande: null,
};

const SANS_ANNONCE = {
  annonce: null, version: '0.1.69', mise_a_jour_lancee: false, notifiee: false, utilisateurs_actifs: 0,
};

function info(partiel: Partial<SystemVersionInfo>): SystemVersionInfo {
  return {
    current_version: '0.1.69',
    update_available: true,
    latest_version: '0.1.70',
    last_check: null,
    last_update: null,
    last_backup: null,
    ...partiel,
  };
}

/**
 * #796 — la page dit ce qu'est devenue la dernière mise à jour (annulée,
 * retour arrière fait, application arrêtée) et quand date la dernière sauvegarde.
 */
describe('AdminUpdateComponent', () => {
  let fixture: ComponentFixture<AdminUpdateComponent>;
  let service: {
    getVersion: jest.Mock; pollVersion: jest.Mock; triggerUpdate: jest.Mock;
    checkForUpdate: jest.Mock; markUpdateInProgress: jest.Mock; markUpdateFinished: jest.Mock;
    getAnnonce: jest.Mock; publierAnnonce: jest.Mock; retirerAnnonce: jest.Mock;
    getDeclaration: jest.Mock;
  };

  function creer(version: SystemVersionInfo): HTMLElement {
    service.getVersion.mockReturnValue(of(version));
    fixture = TestBed.createComponent(AdminUpdateComponent);
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  beforeEach(async () => {
    service = {
      getVersion: jest.fn(), pollVersion: jest.fn(), triggerUpdate: jest.fn(),
      checkForUpdate: jest.fn(), markUpdateInProgress: jest.fn(), markUpdateFinished: jest.fn(),
      // #938 — bloc « Annoncer la mise à jour »
      getAnnonce: jest.fn().mockReturnValue(of(SANS_ANNONCE)),
      publierAnnonce: jest.fn(), retirerAnnonce: jest.fn(),
      // Bloc « Faire connaître votre structure à RNF » : instance de développement, sans jeton.
      getDeclaration: jest.fn().mockReturnValue(of({
        disponible: false, raison: 'jeton_absent', declaree: false, structure: '', contact_autorise: false,
        contact_nom: '', contact_email: '',
        proposition: { structure: '', contact_nom: '', contact_email: '' },
      })),
    };
    await TestBed.configureTestingModule({
      imports: [
        AdminUpdateComponent,
        NoopAnimationsModule,
        TranslateModule.forRoot({ loader: { provide: TranslateLoader, useClass: FrLoader }, fallbackLang: 'fr' }),
      ],
      providers: [{ provide: SystemUpdateService, useValue: service }],
    }).compileComponents();
  });

  it("rappelle à l'ouverture un échec avec retour arrière", () => {
    const page = creer(info({ last_update: ECHEC_RETOUR_FAIT }));

    const bloc = page.querySelector('[data-testid="update-last-failure"]');
    expect(bloc?.textContent).toContain(
      "La mise à jour vers la version 0.1.70 a échoué : la version 0.1.69 a été rétablie automatiquement"
    );
    expect(bloc?.textContent).toContain('ProgrammingError');
    // La mise à jour reste proposée : relancer une fois la cause corrigée
    expect(page.textContent).toContain('Mettre à jour');
  });

  it("donne la commande de reprise quand l'application est restée arrêtée", () => {
    const page = creer(info({
      last_update: { ...ECHEC_RETOUR_FAIT, statut: 'echec_sans_retour', retour_arriere: false,
                     commande: 'sudo cicada-update rollback' },
    }));

    const bloc = page.querySelector('[data-testid="update-last-failure"]');
    expect(bloc?.textContent).toContain("l'application est arrêtée");
    expect(bloc?.querySelector('code')?.textContent).toBe('sudo cicada-update rollback');
  });

  it("renvoie au guide d'administration après un échec", () => {
    const page = creer(info({ last_update: ECHEC_RETOUR_FAIT }));

    const lien = page.querySelector<HTMLAnchorElement>(
      '[data-testid="update-last-failure"] [data-testid="update-help-link"]'
    );
    expect(lien?.getAttribute('href')).toBe('/aide/administration/installation/#maj-mal-passee');
    expect(lien?.textContent).toContain('Une mise à jour s\'est mal passée');
  });

  it("n'affiche plus l'échec une fois la version en service", () => {
    const page = creer(info({ current_version: '0.1.70', update_available: false, last_update: ECHEC_RETOUR_FAIT }));
    expect(page.querySelector('[data-testid="update-last-failure"]')).toBeNull();
  });

  it("n'affiche rien pour un résultat d'un paquet antérieur (sans statut)", () => {
    const page = creer(info({ last_update: { success: false, timestamp: 'x', error: 'code 100' } }));
    expect(page.querySelector('[data-testid="update-last-failure"]')).toBeNull();
  });

  it("n'affiche pas d'échec après un retour demandé par l'administrateur (#800)", () => {
    const page = creer(info({
      current_version: '0.1.69',
      last_update: { ...ECHEC_RETOUR_FAIT, success: true, statut: 'retour_demande', cible: '0.1.70',
                     error: 'Retour demandé à la version 0.1.69' },
    }));
    expect(page.querySelector('[data-testid="update-last-failure"]')).toBeNull();
    expect(page.textContent).toContain('Mettre à jour');
  });

  it("signale un service resté en échec après une mise à jour réussie", () => {
    const page = creer(info({
      current_version: '0.1.70', update_available: false,
      last_update: { success: true, timestamp: 'x', statut: 'reussie', cible: '0.1.70',
                     avertissement: 'Service(s) celery-worker déjà en échec avant la mise à jour' },
    }));
    const bloc = page.querySelector('[data-testid="update-last-warning"]');
    expect(bloc?.textContent).toContain('celery-worker');
    expect(page.querySelector('[data-testid="update-last-failure"]')).toBeNull();
  });

  it('affiche la dernière sauvegarde', () => {
    const page = creer(info({
      last_backup: { nombre: 3, dossier: '/var/backups/cicada', derniere: {
        nom: 'x', date: '2026-11-06T00:52:00+01:00', raison: 'quotidienne', version: '0.1.69', taille: 46 * 1024 ** 2 } },
    }));
    const ligne = page.querySelector('[data-testid="update-last-backup"]')?.textContent ?? '';
    expect(ligne).toContain('46 Mo');
    expect(ligne).toContain('3 conservée(s)');
    expect(ligne).not.toContain('sur le disque');
  });

  it('#922 — affiche la place réellement occupée par les sauvegardes', () => {
    const page = creer(info({
      last_backup: { nombre: 17, dossier: '/var/backups/cicada', place_totale: 90 * 1024 ** 3, derniere: {
        nom: 'x', date: '2026-12-03T00:52:00+01:00', raison: 'quotidienne', version: '0.1.78',
        taille: 80 * 1024 ** 3, place: 30 * 1024 ** 2 } },
    }));
    const ligne = page.querySelector('[data-testid="update-last-backup"]')?.textContent ?? '';
    expect(ligne).toContain('17 conservée(s)');
    expect(ligne).toContain('90 Go sur le disque');
  });

  it("alerte : la dernière sauvegarde a échoué, avec sa cause (#845)", () => {
    const page = creer(info({
      backup_alert: { code: 'echec', date: '2026-11-25T02:30:00+01:00',
                      erreur: 'Espace disque insuffisant pour la sauvegarde',
                      derniere_reussie: '2026-11-23T02:30:00+01:00' },
    }));
    const bloc = page.querySelector('[data-testid="update-backup-alert"]')?.textContent ?? '';
    expect(bloc).toContain('a échoué');
    expect(bloc).toContain('Espace disque insuffisant');
    expect(bloc).toContain('23/11/2026');
  });

  it("alerte : plus de 48 h sans sauvegarde réussie (#845)", () => {
    const page = creer(info({
      backup_alert: { code: 'ancienne', heures: 60, derniere_reussie: '2026-11-23T02:30:00+01:00' },
    }));
    expect(page.querySelector('[data-testid="update-backup-alert"]')?.textContent).toContain('60 h');
  });

  it("pas d'alerte quand les sauvegardes sont à jour (#845)", () => {
    const page = creer(info({ backup_alert: null }));
    expect(page.querySelector('[data-testid="update-backup-alert"]')).toBeNull();
  });

  it("alerte : worker Celery arrêté, depuis quand (#844)", () => {
    const page = creer(info({
      taches_alerte: { code: 'worker', depuis: '2026-11-26T22:10:00+00:00', minutes: 95 },
    }));
    const bloc = page.querySelector('[data-testid="update-taches-alert"]')?.textContent ?? '';
    expect(bloc).toContain('ne fonctionnent plus');
    expect(bloc).toContain('95 min');
    expect(bloc).toContain('e-mails');
  });

  it("alerte : tâches planifiées arrêtées (#844)", () => {
    const page = creer(info({ taches_alerte: { code: 'beat', depuis: '2026-11-26T22:10:00+00:00', minutes: 40 } }));
    expect(page.querySelector('[data-testid="update-taches-alert"]')?.textContent).toContain('planifiées');
  });

  it("pas d'alerte quand les tâches de fond tournent (#844)", () => {
    const page = creer(info({ taches_alerte: null }));
    expect(page.querySelector('[data-testid="update-taches-alert"]')).toBeNull();
  });

  it("sans sauvegarde connue, le dit", () => {
    const page = creer(info({}));
    expect(page.querySelector('[data-testid="update-last-backup"]')?.textContent).toContain("aucune pour l'instant");
  });

  it("après le clic, titre l'échec selon son issue", fakeAsync(() => {
    jest.spyOn(window, 'confirm').mockReturnValue(true);
    const page = creer(info({}));
    service.triggerUpdate.mockReturnValue(of({ success: true }));
    service.pollVersion.mockReturnValue(of(info({
      last_update: { ...ECHEC_RETOUR_FAIT, statut: 'annulee', error: "Téléchargement impossible — rien n'a changé" },
    })));

    fixture.componentInstance.triggerUpdate();
    tick(5000);
    fixture.detectChanges();

    expect(fixture.componentInstance.phase()).toBe('failed');
    expect(page.textContent).toContain("La mise à jour vers la version 0.1.70 a été annulée : rien n'a changé.");
    expect(page.textContent).toContain('sudo cicada-update status');
    discardPeriodicTasks();
  }));

  it('#938 — personne prévenu alors que des gens travaillent : la confirmation le dit', () => {
    service.getAnnonce.mockReturnValue(of({ ...SANS_ANNONCE, utilisateurs_actifs: 3 }));
    const confirmer = jest.spyOn(window, 'confirm').mockReturnValue(false);
    confirmer.mockClear();
    creer(info({}));
    fixture.componentInstance.triggerUpdate();
    expect(confirmer.mock.calls[0][0]).toContain("aucune mise à jour n'a été annoncée, et 3 personne(s)");
    expect(service.triggerUpdate).not.toHaveBeenCalled();
  });

  it('#938 — annonce faite : confirmation habituelle', () => {
    service.getAnnonce.mockReturnValue(of({
      ...SANS_ANNONCE, utilisateurs_actifs: 3,
      annonce: { debut: '2026-12-10T11:30:00Z', fin: '2026-12-10T11:50:00Z', duree_minutes: 20,
        message: '', commencee: false },
    }));
    const confirmer = jest.spyOn(window, 'confirm').mockReturnValue(false);
    confirmer.mockClear();
    const page = creer(info({}));
    fixture.componentInstance.triggerUpdate();
    expect(confirmer.mock.calls[0][0]).not.toContain("aucune mise à jour n'a été annoncée");
    expect(page.querySelector('[data-testid="admin-annonce-en-vigueur"]')).not.toBeNull();
    expect(page.querySelector('[data-testid="admin-annonce-actifs"]')?.textContent).toContain('3 autre(s) personne(s)');
  });

  it('#974 — résumé de la version disponible, lien vers ses notes, annonce pré-remplie', () => {
    const page = creer(info({
      latest_summary: '- Nouveau tableau de bord\n- Exports plus rapides',
      latest_release_url: 'https://github.com/RNF-SI/Cicada/releases/tag/v0.1.70',
    }));
    const resume = page.querySelector('[data-testid="update-resume"]')!;
    expect(resume.textContent).toContain('Ce que cette version apporte aux utilisateurs');
    expect(Array.from(resume.querySelectorAll('li')).map(li => li.textContent))
      .toEqual(['Nouveau tableau de bord', 'Exports plus rapides']);
    expect(page.querySelector('[data-testid="update-release-link"]')?.getAttribute('href'))
      .toBe('https://github.com/RNF-SI/Cicada/releases/tag/v0.1.70');
    const message = page.querySelector('[data-testid="admin-annonce-message"]') as HTMLTextAreaElement;
    fixture.detectChanges();
    expect(fixture.debugElement.query(By.directive(AdminAnnonceComponent)).componentInstance.message())
      .toBe('Nouveautés de la version 0.1.70 :\n- Nouveau tableau de bord\n- Exports plus rapides');
    expect(message).not.toBeNull();
  });

  it('#974 — version sans résumé : phrase type, dans la page et l\'annonce', () => {
    const page = creer(info({ latest_summary: null }));
    expect(page.querySelector('[data-testid="update-resume"]')?.textContent)
      .toContain('Corrections et améliorations de stabilité.');
    fixture.detectChanges();
    expect(fixture.debugElement.query(By.directive(AdminAnnonceComponent)).componentInstance.message())
      .toBe('Nouveautés de la version 0.1.70 :\nCorrections et améliorations de stabilité.');
  });

  it('#974 — une annonce en vigueur garde son message ; à jour : rien de pré-rempli', () => {
    service.getAnnonce.mockReturnValue(of({
      ...SANS_ANNONCE,
      annonce: { debut: '2026-12-10T11:30:00Z', fin: '2026-12-10T11:50:00Z', duree_minutes: 20,
        message: 'Coupure courte', commencee: false },
    }));
    creer(info({ latest_summary: '- Nouveau tableau de bord' }));
    fixture.detectChanges();
    expect(fixture.debugElement.query(By.directive(AdminAnnonceComponent)).componentInstance.message()).toBe('');

    service.getAnnonce.mockReturnValue(of(SANS_ANNONCE));
    const page = creer(info({ update_available: false, latest_version: '0.1.69', latest_summary: null }));
    fixture.detectChanges();
    expect(page.querySelector('[data-testid="update-resume"]')).toBeNull();
    expect(fixture.debugElement.query(By.directive(AdminAnnonceComponent)).componentInstance.message()).toBe('');
  });
});
