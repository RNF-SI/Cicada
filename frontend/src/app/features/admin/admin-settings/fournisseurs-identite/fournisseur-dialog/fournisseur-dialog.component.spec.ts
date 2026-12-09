import { ComponentFixture, TestBed } from '@angular/core/testing';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { HttpErrorResponse } from '@angular/common/http';
import { MAT_DIALOG_DATA, MatDialogRef } from '@angular/material/dialog';
import { TranslateModule } from '@ngx-translate/core';
import { of, throwError } from 'rxjs';

import { FournisseurDialogComponent } from './fournisseur-dialog.component';
import {
  FournisseurIdentite,
  FournisseursIdentiteService,
} from '../../../../../core/services/fournisseurs-identite.service';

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

describe('FournisseurDialogComponent — sites transmis par le fournisseur', () => {
  let fixture: ComponentFixture<FournisseurDialogComponent>;
  let component: FournisseurDialogComponent;
  let service: { creer: jest.Mock; modifier: jest.Mock };

  async function creer(fournisseur: FournisseurIdentite | null) {
    service = { creer: jest.fn(() => of(RNF)), modifier: jest.fn(() => of(RNF)) };
    await TestBed.configureTestingModule({
      imports: [FournisseurDialogComponent, NoopAnimationsModule, TranslateModule.forRoot()],
      providers: [
        { provide: FournisseursIdentiteService, useValue: service },
        { provide: MatDialogRef, useValue: { close: jest.fn() } },
        { provide: MAT_DIALOG_DATA, useValue: { fournisseur, racine: 'https://cicada.example' } },
      ],
    }).compileComponents();
    fixture = TestBed.createComponent(FournisseurDialogComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  }

  const el = (): HTMLElement => fixture.nativeElement;
  const bloc = () => el().querySelector('[data-testid="fournisseur-sites"]');

  it('ne montre la façon de lire les sites que si la case est cochée', async () => {
    await creer(RNF);
    expect(bloc()).toBeNull();
    component.form.controls.reprendre_sites.setValue(true);
    fixture.detectChanges();
    expect(bloc()).not.toBeNull();
    expect((el().querySelector('[data-testid="fournisseur-modele-site"]') as HTMLInputElement).value)
      .toBe('/reserves/{code}');
  });

  it('case décochée : la façon de lire les sites n’est pas envoyée', async () => {
    await creer(RNF);
    component.enregistrer();
    const saisie = service.modifier.mock.calls[0][1];
    expect(saisie.reprendre_sites).toBe(false);
    expect('modele_site' in saisie).toBe(false);
    expect('champ_site' in saisie).toBe(false);
  });

  it('case cochée : envoie la revendication, les deux modèles et le champ du site', async () => {
    await creer(RNF);
    component.form.patchValue({
      reprendre_sites: true, revendication_sites: ' sites ', modele_site: 'site:{code} ',
      modele_site_referent: '', champ_site: 'id_inpn',
    });
    component.enregistrer();
    expect(service.modifier.mock.calls[0][1]).toEqual(expect.objectContaining({
      reprendre_sites: true, revendication_sites: 'sites', modele_site: 'site:{code}',
      modele_site_referent: '', champ_site: 'id_inpn',
    }));
  });

  it('affiche sous le champ le refus du serveur', async () => {
    await creer(RNF);
    component.form.controls.reprendre_sites.setValue(true);
    service.modifier.mockReturnValue(throwError(() => new HttpErrorResponse({
      status: 400, error: { modele_site: ['Le modèle doit contenir {code} une fois, à la place du code du site.'] },
    })));
    component.enregistrer();
    fixture.detectChanges();
    expect(bloc()!.textContent).toContain('Le modèle doit contenir {code} une fois');
  });

  it('nouveau fournisseur : conventions par défaut, reprise décochée', async () => {
    await creer(null);
    const v = component.form.getRawValue();
    expect([v.reprendre_sites, v.revendication_sites, v.modele_site, v.modele_site_referent, v.champ_site])
      .toEqual([false, 'groups', '/reserves/{code}', '/reserves/{code}/referent', 'id_local']);
  });
});
