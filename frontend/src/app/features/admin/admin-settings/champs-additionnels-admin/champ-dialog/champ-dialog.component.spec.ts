import { ComponentFixture, TestBed } from '@angular/core/testing';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { HttpErrorResponse } from '@angular/common/http';
import { MAT_DIALOG_DATA, MatDialogRef } from '@angular/material/dialog';
import { TranslateModule } from '@ngx-translate/core';
import { of, throwError } from 'rxjs';

import { ChampDialogComponent, ChampDialogData, codeDepuisLibelle } from './champ-dialog.component';
import { ChampAdditionnel } from '../../../../../core/models/champ-additionnel.model';
import { ChampsAdditionnelsService } from '../../../../../core/services/champs-additionnels.service';

const EXISTANT: ChampAdditionnel = {
  id: 7, code: 'etat', emplacement: 'plan', libelle: 'État', aide: '', type_champ: 'liste',
  choix: [{ code: 'a', libelle: 'Archivé' }], obligatoire: false, ordre: 2, actif: true,
  repris_nouvelle_version: true, api_publique: false, modifiable_plan_valide: false, nb_valeurs: 3,
};

describe('codeDepuisLibelle', () => {
  it.each([
    ['Identifiant GED', 'identifiant_ged'],
    ["ID_Doc'Gestion FCEN", 'id_doc_gestion_fcen'],
    ['  État d’avancement ! ', 'etat_d_avancement'],
    ['2026 — programme', 'programme'],
    ['', ''],
  ])('« %s » → %s', (libelle, code) => {
    expect(codeDepuisLibelle(libelle)).toBe(code);
  });
});

describe('ChampDialogComponent', () => {
  let fixture: ComponentFixture<ChampDialogComponent>;
  let component: ChampDialogComponent;
  let service: { creer: jest.Mock; modifier: jest.Mock };
  let dialogRef: { close: jest.Mock };

  async function creer(champ: ChampAdditionnel | null = null): Promise<void> {
    service = { creer: jest.fn(), modifier: jest.fn() };
    dialogRef = { close: jest.fn() };
    const data: ChampDialogData = { champ, ordreSuivant: 4 };
    await TestBed.configureTestingModule({
      imports: [ChampDialogComponent, NoopAnimationsModule, TranslateModule.forRoot()],
      providers: [
        { provide: ChampsAdditionnelsService, useValue: service },
        { provide: MatDialogRef, useValue: dialogRef },
        { provide: MAT_DIALOG_DATA, useValue: data },
      ],
    }).compileComponents();
    fixture = TestBed.createComponent(ChampDialogComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  }

  it('propose le nom technique à partir du libellé, tant qu’on ne l’a pas retouché', async () => {
    await creer();
    component.form.controls.libelle.setValue('Identifiant GED');
    component.libelleSaisi();
    expect(component.form.controls.code.value).toBe('identifiant_ged');

    component.form.controls.code.setValue('id_ged');
    component.codeSaisi();
    component.form.controls.libelle.setValue('Identifiant dans la GED');
    component.libelleSaisi();
    expect(component.form.controls.code.value).toBe('id_ged');
  });

  it('crée un champ avec ses réglages, à la suite des autres', async () => {
    await creer();
    service.creer.mockReturnValue(of(EXISTANT));
    component.form.patchValue({ libelle: ' Identifiant GED ', code: 'id_ged', repris_nouvelle_version: false, api_publique: true });
    component.enregistrer();
    expect(service.creer).toHaveBeenCalledWith({
      libelle: 'Identifiant GED', aide: '', ordre: 4, obligatoire: false,
      repris_nouvelle_version: false, modifiable_plan_valide: false, api_publique: true,
      code: 'id_ged', type_champ: 'texte', emplacement: 'plan',
    });
    expect(dialogRef.close).toHaveBeenCalledWith(EXISTANT);
  });

  it.each(['ID GED', 'été', '1champ', ''])('refuse le nom technique « %s »', async code => {
    await creer();
    component.form.patchValue({ libelle: 'Champ', code });
    component.enregistrer();
    expect(service.creer).not.toHaveBeenCalled();
  });

  it('une liste sans choix, ou avec deux codes identiques, n’est pas envoyée', async () => {
    await creer();
    component.form.patchValue({ libelle: 'État', code: 'etat', type_champ: 'liste' });
    component.enregistrer();
    expect(service.creer).not.toHaveBeenCalled();
    expect(component.erreurChoix()).toContain('choixVide');

    component.ajouterChoix();
    component.ajouterChoix();
    component.choix.at(0).setValue({ code: 'a', libelle: 'Archivé' });
    component.choix.at(1).setValue({ code: 'a', libelle: 'Autre' });
    component.enregistrer();
    expect(service.creer).not.toHaveBeenCalled();
    expect(component.erreurChoix()).toContain('choixDoublon');

    service.creer.mockReturnValue(of(EXISTANT));
    component.choix.at(1).setValue({ code: 'c', libelle: ' En cours ' });
    component.enregistrer();
    expect(service.creer.mock.calls[0][0].choix).toEqual([
      { code: 'a', libelle: 'Archivé' }, { code: 'c', libelle: 'En cours' },
    ]);
  });

  it('en modification, le nom technique et le type sont figés et ne sont pas renvoyés', async () => {
    await creer(EXISTANT);
    expect(component.form.controls.code.disabled).toBe(true);
    expect(component.form.controls.type_champ.disabled).toBe(true);
    service.modifier.mockReturnValue(of(EXISTANT));
    component.form.patchValue({ libelle: 'État du document', obligatoire: true });
    component.enregistrer();
    const [id, saisie] = service.modifier.mock.calls[0];
    expect(id).toBe(7);
    expect(saisie).toEqual({
      libelle: 'État du document', aide: '', ordre: 2, obligatoire: true,
      repris_nouvelle_version: true, modifiable_plan_valide: false, api_publique: false,
      choix: [{ code: 'a', libelle: 'Archivé' }],
    });
  });

  it('reste ouverte et affiche le refus du serveur sous le champ concerné', async () => {
    await creer();
    service.creer.mockReturnValue(throwError(() => new HttpErrorResponse({
      status: 400, error: { code: ['Un champ porte déjà ce nom technique.'] },
    })));
    component.form.patchValue({ libelle: 'Identifiant GED', code: 'id_ged' });
    component.enregistrer();
    fixture.detectChanges();
    expect(dialogRef.close).not.toHaveBeenCalled();
    expect(component.erreur('code')).toBe('Un champ porte déjà ce nom technique.');
    expect(component.envoiEnCours()).toBe(false);
  });
});
