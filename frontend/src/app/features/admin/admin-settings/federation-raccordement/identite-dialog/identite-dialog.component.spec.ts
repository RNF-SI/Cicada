import { ComponentFixture, TestBed } from '@angular/core/testing';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { HttpErrorResponse } from '@angular/common/http';
import { MAT_DIALOG_DATA, MatDialogRef } from '@angular/material/dialog';
import { TranslateLoader, TranslateModule, TranslateService } from '@ngx-translate/core';
import { of, throwError } from 'rxjs';

import { IdentiteDialogComponent, IdentiteDialogData } from './identite-dialog.component';
import {
  ConfigurationRaccordement,
  FederationRaccordementService,
} from '../../../../../core/services/federation-raccordement.service';

class FakeLoader implements TranslateLoader {
  getTranslation() {
    return of({
      admin: { settings: { federation: { etat: {
        erreurs: { identite_verrouillee: 'Identifiant verrouillé', valeur_environnement: 'Fixé par le serveur' },
        formulaire: { requis: 'Obligatoire' },
        identite: { erreurs: { instance_id: 'Identifiant invalide', url_publique: 'Adresse invalide' } },
      } } } },
    });
  }
}

function configuration(surcharge: Partial<ConfigurationRaccordement> = {}): ConfigurationRaccordement {
  return {
    instance_id: 'local',
    instance_libelle: '',
    url_publique: '',
    identite_valide: false,
    identifiant_verrouille: false,
    hub_url: '',
    source_jetons: null,
    jeton_depot_defini: false,
    jeton_lecture_defini: false,
    exploration_source: 'local',
    exploration_source_serveur: 'local',
    hub_url_defaut: 'https://hub.rnf.example',
    origines: {
      hub_url: null, jeton_depot: null, jeton_lecture: null, exploration_source: 'environnement',
      instance_id: null, instance_libelle: null, url_publique: null,
    },
    relais_actif: false,
    publication_auto: true,
    partage: false,
    suivi_disponible: true,
    ...surcharge,
  };
}

describe('IdentiteDialogComponent', () => {
  let fixture: ComponentFixture<IdentiteDialogComponent>;
  let component: IdentiteDialogComponent;
  let service: { definirIdentite: jest.Mock };
  let dialogRef: { close: jest.Mock };

  async function creer(c: ConfigurationRaccordement = configuration()): Promise<void> {
    service = { definirIdentite: jest.fn() };
    dialogRef = { close: jest.fn() };
    const data: IdentiteDialogData = { configuration: c, url_proposee: 'https://cicada.fcen.example' };
    await TestBed.configureTestingModule({
      imports: [
        IdentiteDialogComponent,
        NoopAnimationsModule,
        TranslateModule.forRoot({ loader: { provide: TranslateLoader, useClass: FakeLoader } }),
      ],
      providers: [
        { provide: FederationRaccordementService, useValue: service },
        { provide: MatDialogRef, useValue: dialogRef },
        { provide: MAT_DIALOG_DATA, useValue: data },
      ],
    }).compileComponents();
    TestBed.inject(TranslateService).use('fr');
    fixture = TestBed.createComponent(IdentiteDialogComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  }

  const el = (): HTMLElement => fixture.nativeElement;

  it('instance sans identité : identifiant vide (jamais « local »), adresse du navigateur proposée', async () => {
    await creer();
    expect(component.form.getRawValue()).toEqual({
      instance_id: '', instance_libelle: '', url_publique: 'https://cicada.fcen.example',
    });
    expect(el().querySelector('[data-testid="identite-avertissement"]')).not.toBeNull();
  });

  it('n’envoie rien tant que l’identifiant ou le nom manque', async () => {
    await creer();
    component.enregistrer();
    fixture.detectChanges();
    expect(service.definirIdentite).not.toHaveBeenCalled();
    expect(el().textContent).toContain('Obligatoire');
  });

  it.each(['CEN Occitanie', 'cén', 'local', '-cen', 'a'.repeat(51)])('refuse l’identifiant « %s »', async identifiant => {
    await creer();
    component.form.patchValue({ instance_id: identifiant, instance_libelle: 'CEN' });
    component.enregistrer();
    fixture.detectChanges();
    expect(service.definirIdentite).not.toHaveBeenCalled();
    expect(el().textContent).toContain('Identifiant invalide');
  });

  it('refuse une adresse qui n’est pas http(s)', async () => {
    await creer();
    component.form.patchValue({ instance_id: 'fcen', instance_libelle: 'FCEN', url_publique: 'cicada.fcen.example' });
    component.enregistrer();
    fixture.detectChanges();
    expect(service.definirIdentite).not.toHaveBeenCalled();
    expect(el().textContent).toContain('Adresse invalide');
  });

  it('enregistre et se ferme sur l’état renvoyé', async () => {
    await creer();
    const etat = { configuration: configuration({ instance_id: 'fcen' }) };
    service.definirIdentite.mockReturnValue(of(etat));
    component.form.patchValue({ instance_id: ' fcen ', instance_libelle: ' FCEN ' });
    // L'espace autour de l'identifiant ne passe pas la validation : on saisit proprement.
    component.form.patchValue({ instance_id: 'fcen' });

    component.enregistrer();

    expect(service.definirIdentite).toHaveBeenCalledWith({
      instance_id: 'fcen', instance_libelle: 'FCEN', url_publique: 'https://cicada.fcen.example',
    });
    expect(dialogRef.close).toHaveBeenCalledWith(etat);
  });

  it('un champ fixé par le serveur est affiché, non modifiable et non envoyé', async () => {
    await creer(configuration({
      instance_id: 'cen-aura',
      origines: { ...configuration().origines, instance_id: 'environnement' },
    }));
    expect(component.form.controls.instance_id.disabled).toBe(true);
    expect(component.form.getRawValue().instance_id).toBe('cen-aura');
    expect(el().querySelector('[data-testid="identite-avertissement"]')).toBeNull();

    service.definirIdentite.mockReturnValue(of({}));
    component.form.patchValue({ instance_libelle: 'CEN AURA' });
    component.enregistrer();

    expect(service.definirIdentite).toHaveBeenCalledWith({
      instance_libelle: 'CEN AURA', url_publique: 'https://cicada.fcen.example',
    });
  });

  it('identifiant engagé dans une adhésion : seuls le nom et l’adresse se modifient', async () => {
    await creer(configuration({
      instance_id: 'fcen', instance_libelle: 'FCEN', identite_valide: true, identifiant_verrouille: true,
      origines: { ...configuration().origines, instance_id: 'base', instance_libelle: 'base' },
    }));
    expect(component.form.controls.instance_id.disabled).toBe(true);
    expect(component.form.controls.instance_libelle.enabled).toBe(true);

    service.definirIdentite.mockReturnValue(of({}));
    component.enregistrer();
    expect(service.definirIdentite).toHaveBeenCalledWith({
      instance_libelle: 'FCEN', url_publique: 'https://cicada.fcen.example',
    });
  });

  it('reste ouvert et affiche l’erreur du serveur', async () => {
    await creer();
    service.definirIdentite.mockReturnValue(throwError(() => new HttpErrorResponse({
      status: 409, error: { erreur: 'identite_verrouillee' },
    })));
    component.form.patchValue({ instance_id: 'fcen', instance_libelle: 'FCEN' });

    component.enregistrer();
    fixture.detectChanges();

    expect(dialogRef.close).not.toHaveBeenCalled();
    expect(el().querySelector('[data-testid="identite-erreur"]')!.textContent).toContain('Identifiant verrouillé');
    expect(component.envoiEnCours()).toBe(false);
  });
});
