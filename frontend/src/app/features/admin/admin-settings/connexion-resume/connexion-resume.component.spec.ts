import { TestBed } from '@angular/core/testing';
import { TranslateLoader, TranslateModule, TranslateService } from '@ngx-translate/core';
import { of } from 'rxjs';

import { ConnexionResumeComponent, resumeConnexion } from './connexion-resume.component';
import { AuthService } from '../../../../core/services/auth.service';
import { LoginMode } from '../../../../core/models/user.model';

/** Traductions réelles des clés du résumé, pour lire les phrases telles qu'affichées. */
const FR = {
  admin: { settings: { connexion: { resume: {
    comptesCicada: 'les comptes CICADA',
    comptesGeonature: 'les comptes GeoNature ({{libelle}})',
    bouton: '« Se connecter avec {{libelle}} »',
    ou: ' ou ',
    formulaireSeul: 'Par le formulaire identifiant / mot de passe, avec {{comptes}}.',
    formulaireEtBoutons: 'Par le formulaire identifiant / mot de passe, avec {{comptes}}, ou par le bouton {{boutons}}.',
    boutonsSeuls: 'Par le bouton {{boutons}} seulement. Formulaire de mot de passe masqué.',
    personne: 'Formulaire de mot de passe masqué et aucun fournisseur d\'identité actif : personne ne peut se connecter.',
    reverification: 'R',
  } } } },
};

class FakeLoader implements TranslateLoader {
  getTranslation() {
    return of(FR);
  }
}

describe('resumeConnexion (#951)', () => {
  let translate: TranslateService;

  beforeEach(async () => {
    TestBed.configureTestingModule({
      imports: [TranslateModule.forRoot({ loader: { provide: TranslateLoader, useClass: FakeLoader } })],
    });
    translate = TestBed.inject(TranslateService);
    translate.setDefaultLang('fr');
    await translate.use('fr').toPromise();
  });

  const rnf = [{ code: 'rnf', libelle: 'Compte RNF' }];

  it('comptes CICADA seuls', () => {
    const r = resumeConnexion({ mode: 'local', mot_de_passe: true, fournisseurs: [] }, translate);
    expect(r.phrase).toBe('Par le formulaire identifiant / mot de passe, avec les comptes CICADA.');
    expect(r.alerte).toBe(false);
    expect(r.geonature).toBe(false);
  });

  it('GeoNature', () => {
    const r = resumeConnexion({ mode: 'geonature', libelle: 'RNF', mot_de_passe: true, fournisseurs: [] }, translate);
    expect(r.phrase).toBe('Par le formulaire identifiant / mot de passe, avec les comptes GeoNature (RNF).');
    expect(r.geonature).toBe(true);
  });

  it('fournisseur et formulaire', () => {
    const r = resumeConnexion({ mode: 'local', mot_de_passe: true, fournisseurs: rnf }, translate);
    expect(r.phrase).toBe('Par le formulaire identifiant / mot de passe, avec les comptes CICADA, '
      + 'ou par le bouton « Se connecter avec Compte RNF ».');
  });

  it('fournisseur seul : jamais « mot de passe » comme connexion en service', () => {
    const r = resumeConnexion({ mode: 'local', mot_de_passe: false, fournisseurs: rnf }, translate);
    expect(r.phrase).toBe('Par le bouton « Se connecter avec Compte RNF » seulement. Formulaire de mot de passe masqué.');
    expect(r.phrase).not.toContain('comptes CICADA');
  });

  it('plusieurs fournisseurs', () => {
    const r = resumeConnexion({ mode: 'local', mot_de_passe: false,
      fournisseurs: [...rnf, { code: 'cen', libelle: 'Compte CEN' }] }, translate);
    expect(r.phrase).toContain('« Se connecter avec Compte RNF » ou « Se connecter avec Compte CEN »');
  });

  it('formulaire masqué sans fournisseur actif : alerte', () => {
    const r = resumeConnexion({ mode: 'local', mot_de_passe: false, fournisseurs: [] }, translate);
    expect(r.alerte).toBe(true);
  });
});

describe('ConnexionResumeComponent (#951)', () => {
  it('relit le mode de connexion à chaque rechargement', async () => {
    const getLoginModeFrais = jest.fn().mockReturnValue(of<LoginMode>({ mode: 'local', mot_de_passe: true, fournisseurs: [] }));
    await TestBed.configureTestingModule({
      imports: [ConnexionResumeComponent,
        TranslateModule.forRoot({ loader: { provide: TranslateLoader, useClass: FakeLoader } })],
      providers: [{ provide: AuthService, useValue: { getLoginModeFrais } }],
    }).compileComponents();
    const fixture = TestBed.createComponent(ConnexionResumeComponent);
    fixture.detectChanges();
    expect(getLoginModeFrais).toHaveBeenCalledTimes(1);
    expect(fixture.nativeElement.querySelector('[data-testid="connexion-resume"]')).not.toBeNull();

    fixture.componentInstance.recharger();
    expect(getLoginModeFrais).toHaveBeenCalledTimes(2);
  });
});
