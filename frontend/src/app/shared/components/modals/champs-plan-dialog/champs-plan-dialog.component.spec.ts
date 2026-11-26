import { ComponentFixture, TestBed } from '@angular/core/testing';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { HttpErrorResponse } from '@angular/common/http';
import { MAT_DIALOG_DATA, MatDialogRef } from '@angular/material/dialog';
import { TranslateModule } from '@ngx-translate/core';
import { of, throwError } from 'rxjs';

import { ChampsPlanDialogComponent, ChampsPlanDialogData } from './champs-plan-dialog.component';
import { ChampAdditionnel } from '../../../../core/models/champ-additionnel.model';
import { ChampsAdditionnelsService } from '../../../../core/services/champs-additionnels.service';

const CHAMP: ChampAdditionnel = {
  id: 1, code: 'id_ged', emplacement: 'plan', libelle: 'Identifiant GED', aide: '', type_champ: 'texte',
  choix: [], obligatoire: false, ordre: 1, actif: true, repris_nouvelle_version: false,
  api_publique: true, modifiable_plan_valide: true, nb_valeurs: 0,
};

describe('ChampsPlanDialogComponent', () => {
  let fixture: ComponentFixture<ChampsPlanDialogComponent>;
  let component: ChampsPlanDialogComponent;
  let service: { enregistrerSurPlan: jest.Mock };
  let dialogRef: { close: jest.Mock };

  beforeEach(async () => {
    service = { enregistrerSurPlan: jest.fn() };
    dialogRef = { close: jest.fn() };
    const data: ChampsPlanDialogData = { planId: 12, definitions: [CHAMP], valeurs: { id_ged: 'DG-1' } };
    await TestBed.configureTestingModule({
      imports: [ChampsPlanDialogComponent, NoopAnimationsModule, TranslateModule.forRoot()],
      providers: [
        { provide: ChampsAdditionnelsService, useValue: service },
        { provide: MatDialogRef, useValue: dialogRef },
        { provide: MAT_DIALOG_DATA, useValue: data },
      ],
    }).compileComponents();
    fixture = TestBed.createComponent(ChampsPlanDialogComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  const champ = () => fixture.nativeElement.querySelector('[data-testid="champ-id_ged"]') as HTMLInputElement;

  it('montre la valeur enregistrée et l’envoie modifiée', () => {
    expect(champ().value).toBe('DG-1');
    service.enregistrerSurPlan.mockReturnValue(of({}));
    champ().value = 'DG-42';
    champ().dispatchEvent(new Event('input'));
    component.enregistrer();
    expect(service.enregistrerSurPlan).toHaveBeenCalledWith(12, { id_ged: 'DG-42' });
    expect(dialogRef.close).toHaveBeenCalledWith(true);
  });

  it('refus du serveur sur un champ : reste ouverte et l’affiche sous le champ', () => {
    service.enregistrerSurPlan.mockReturnValue(throwError(() => new HttpErrorResponse({
      status: 400, error: { champs_additionnels: { id_ged: '500 caractères au plus.' } },
    })));
    component.enregistrer();
    fixture.detectChanges();
    expect(dialogRef.close).not.toHaveBeenCalled();
    expect(fixture.nativeElement.textContent).toContain('500 caractères au plus.');
  });

  it('autre échec : message général', () => {
    service.enregistrerSurPlan.mockReturnValue(throwError(() => new HttpErrorResponse({ status: 500 })));
    component.enregistrer();
    fixture.detectChanges();
    expect(fixture.nativeElement.querySelector('[data-testid="champs-plan-erreur"]')).not.toBeNull();
    expect(component.envoiEnCours()).toBe(false);
  });
});
