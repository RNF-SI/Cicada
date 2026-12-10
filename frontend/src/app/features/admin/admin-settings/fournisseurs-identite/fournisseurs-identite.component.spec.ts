import { ComponentFixture, TestBed } from '@angular/core/testing';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { HttpErrorResponse } from '@angular/common/http';
import { MatDialog } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';
import { TranslateModule } from '@ngx-translate/core';
import { of, throwError, timer } from 'rxjs';
import { switchMap } from 'rxjs/operators';

import { FournisseursIdentiteComponent } from './fournisseurs-identite.component';
import { AuthService } from '../../../../core/services/auth.service';
import {
  FournisseurIdentite,
  FournisseursIdentiteService,
} from '../../../../core/services/fournisseurs-identite.service';

const RNF: FournisseurIdentite = {
  id: 1, code: 'rnf', libelle: 'Compte RNF', issuer: 'https://kc.example/realms/rnf', client_id: 'cicada',
  secret_defini: true, scopes: 'openid email profile', role_requis: 'cicada', nouveaux_comptes: 'creer',
  reprendre_organisme: false, creer_organismes: false,
  reprendre_sites: false, revendication_sites: 'groups', modele_site: '/reserves/{code}',
  modele_site_referent: '/reserves/{code}/referent', champ_site: 'id_local',
  deconnexion_fournisseur: true, actif: true, ordre: 0, comptes_lies: 3,
  adresse_retour: 'https://cicada.example/api/auth/oidc/rnf/retour/',
  adresse_apres_deconnexion: 'https://cicada.example/auth/login',
};

describe('FournisseursIdentiteComponent (#690)', () => {
  let fixture: ComponentFixture<FournisseursIdentiteComponent>;
  let component: FournisseursIdentiteComponent;
  let service: Record<string, jest.Mock>;
  let snackBar: { open: jest.Mock };

  async function creer(liste: FournisseurIdentite[], motDePasse = true): Promise<void> {
    service = {
      liste: jest.fn().mockReturnValue(of(liste)),
      modifier: jest.fn(), supprimer: jest.fn(), tester: jest.fn(), formulaireMotDePasse: jest.fn(),
    };
    snackBar = { open: jest.fn() };
    await TestBed.configureTestingModule({
      imports: [FournisseursIdentiteComponent, NoopAnimationsModule, TranslateModule.forRoot()],
      providers: [
        { provide: FournisseursIdentiteService, useValue: service },
        { provide: AuthService, useValue: { getLoginModeFrais: () => of({ mode: 'local', mot_de_passe: motDePasse }) } },
      ],
    })
      .overrideProvider(MatDialog, { useValue: { open: jest.fn() } })
      .overrideProvider(MatSnackBar, { useValue: snackBar })
      .compileComponents();
    fixture = TestBed.createComponent(FournisseursIdentiteComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  }

  const el = (): HTMLElement => fixture.nativeElement;

  it('sans fournisseur : le dit, et propose d’en ajouter', async () => {
    await creer([]);
    expect(el().querySelector('[data-testid="fournisseurs-vide"]')).not.toBeNull();
    expect(el().querySelector('[data-testid="ajouter-fournisseur"]')).not.toBeNull();
  });

  it('montre les adresses à déclarer chez le fournisseur, jamais le secret', async () => {
    await creer([RNF]);
    const bloc = el().querySelector('[data-testid="fournisseur-rnf"]')!.textContent!;
    expect(bloc).toContain(RNF.adresse_retour);
    expect(bloc).toContain(RNF.adresse_apres_deconnexion);
    expect(bloc).toContain('cicada');
  });

  it('dit d’où vient l’organisme d’un compte sans organisme', async () => {
    await creer([RNF]);
    expect(el().querySelector('[data-testid="fournisseur-rnf"]')!.textContent)
      .toContain('admin.settings.fournisseurs.organisme.jamais');
    TestBed.resetTestingModule();
    await creer([{ ...RNF, reprendre_organisme: true, creer_organismes: true }]);
    expect(el().querySelector('[data-testid="fournisseur-rnf"]')!.textContent)
      .toContain('admin.settings.fournisseurs.organisme.reprisEtCree');
  });

  it('dit si les sites d’un compte sont repris du fournisseur', async () => {
    await creer([RNF]);
    expect(el().querySelector('[data-testid="sites-rnf"]')!.textContent)
      .toContain('admin.settings.fournisseurs.sites.jamais');
    TestBed.resetTestingModule();
    await creer([{ ...RNF, reprendre_sites: true }]);
    expect(el().querySelector('[data-testid="sites-rnf"]')!.textContent)
      .toContain('admin.settings.fournisseurs.sites.repris');
  });

  it('tester affiche le résultat', async () => {
    await creer([RNF]);
    service['tester'].mockReturnValue(of({ ok: false, detail: 'Adresse mal recopiée' }));
    component.tester(RNF);
    fixture.detectChanges();
    expect(el().querySelector('[data-testid="test-rnf"]')!.textContent).toContain('Adresse mal recopiée');
  });

  it('masquer le mot de passe refusé : la case revient et le motif s’affiche', async () => {
    await creer([RNF]);
    // Une réponse HTTP n'est jamais immédiate : l'écran se rafraîchit entre le clic et le refus.
    service['formulaireMotDePasse'].mockReturnValue(timer(10).pipe(switchMap(() => throwError(() => new HttpErrorResponse({
      status: 409, error: { code: 'enfermement', detail: "Connectez-vous d'abord une fois avec un fournisseur" },
    })))));
    const case_ = el().querySelector('.mot-de-passe input[type="checkbox"]') as HTMLInputElement;
    case_.click();
    fixture.detectChanges();
    await new Promise(r => setTimeout(r, 30));
    fixture.detectChanges();
    expect(service['formulaireMotDePasse']).toHaveBeenCalledWith(false);
    expect(component.motDePasse()).toBe(true);
    // La case affichée revient elle aussi : le formulaire est toujours proposé.
    expect(case_.checked).toBe(true);
    expect(el().querySelector('[data-testid="mot-de-passe-erreur"]')!.textContent).toContain("Connectez-vous d'abord");
  });

  it('masquer le mot de passe accepté', async () => {
    await creer([RNF]);
    service['formulaireMotDePasse'].mockReturnValue(of({ affiche: false }));
    component.changerMotDePasse(false);
    expect(service['formulaireMotDePasse']).toHaveBeenCalledWith(false);
    expect(component.motDePasse()).toBe(false);
  });

  it('désactiver un fournisseur', async () => {
    await creer([RNF]);
    service['modifier'].mockReturnValue(of({ ...RNF, actif: false }));
    component.basculer(RNF);
    expect(service['modifier']).toHaveBeenCalledWith(1, { actif: false });
  });

  it('prévient le résumé de l’onglet quand la connexion change (#951)', async () => {
    await creer([RNF]);
    const prevenu = jest.fn();
    component.connexionChangee.subscribe(prevenu);
    service['modifier'].mockReturnValue(of({ ...RNF, actif: false }));
    component.basculer(RNF);
    service['formulaireMotDePasse'].mockReturnValue(of({ affiche: false }));
    component.changerMotDePasse(false);
    expect(prevenu).toHaveBeenCalledTimes(2);
  });
});
