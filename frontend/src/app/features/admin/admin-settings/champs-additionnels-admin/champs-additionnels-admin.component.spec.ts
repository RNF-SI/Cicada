import { ComponentFixture, TestBed } from '@angular/core/testing';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { HttpErrorResponse } from '@angular/common/http';
import { MatDialog } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';
import { TranslateModule } from '@ngx-translate/core';
import { of, throwError } from 'rxjs';

import { ChampsAdditionnelsAdminComponent } from './champs-additionnels-admin.component';
import { ChampDialogComponent } from './champ-dialog/champ-dialog.component';
import { ChampAdditionnel } from '../../../../core/models/champ-additionnel.model';
import { ChampsAdditionnelsService } from '../../../../core/services/champs-additionnels.service';

function champ(code: string, plus: Partial<ChampAdditionnel> = {}): ChampAdditionnel {
  return {
    id: code.length, code, emplacement: 'plan', libelle: `Libellé ${code}`, aide: '', type_champ: 'texte',
    choix: [], obligatoire: false, ordre: 1, actif: true, repris_nouvelle_version: true,
    api_publique: false, modifiable_plan_valide: false, nb_valeurs: 0, ...plus,
  };
}

describe('ChampsAdditionnelsAdminComponent', () => {
  let fixture: ComponentFixture<ChampsAdditionnelsAdminComponent>;
  let component: ChampsAdditionnelsAdminComponent;
  let service: { tous: jest.Mock; modifier: jest.Mock; supprimer: jest.Mock };
  let dialog: { open: jest.Mock };
  let snackBar: { open: jest.Mock };

  async function creer(champs: ChampAdditionnel[]): Promise<void> {
    service = { tous: jest.fn().mockReturnValue(of(champs)), modifier: jest.fn(), supprimer: jest.fn() };
    dialog = { open: jest.fn() };
    snackBar = { open: jest.fn() };
    await TestBed.configureTestingModule({
      imports: [ChampsAdditionnelsAdminComponent, NoopAnimationsModule, TranslateModule.forRoot()],
      providers: [{ provide: ChampsAdditionnelsService, useValue: service }],
    })
      .overrideProvider(MatDialog, { useValue: dialog })
      .overrideProvider(MatSnackBar, { useValue: snackBar })
      .compileComponents();
    fixture = TestBed.createComponent(ChampsAdditionnelsAdminComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  }

  const el = (): HTMLElement => fixture.nativeElement;

  it('sans champ : le dit, et propose d’en ajouter un', async () => {
    await creer([]);
    expect(el().querySelector('[data-testid="champs-vide"]')).not.toBeNull();
    expect(el().querySelector('[data-testid="ajouter-champ"]')).not.toBeNull();
  });

  it('liste les champs, désactivés compris', async () => {
    await creer([champ('id_ged', { nb_valeurs: 3 }), champ('ancien', { actif: false })]);
    expect(el().querySelector('[data-testid="ligne-champ-id_ged"]')!.textContent).toContain('Libellé id_ged');
    expect(el().querySelector('[data-testid="ligne-champ-ancien"]')!.classList).toContain('inactif');
  });

  it('un champ qui porte des valeurs ne propose pas la suppression', async () => {
    await creer([champ('id_ged', { nb_valeurs: 3 }), champ('vide')]);
    expect(el().querySelector('[data-testid="supprimer-champ-id_ged"]')).toBeNull();
    expect(el().querySelector('[data-testid="supprimer-champ-vide"]')).not.toBeNull();
    expect(el().querySelector('[data-testid="basculer-champ-id_ged"]')).not.toBeNull();
  });

  it('ouvre la création à la suite des champs existants', async () => {
    await creer([champ('a', { ordre: 3 }), champ('bb', { ordre: 7 })]);
    dialog.open.mockReturnValue({ afterClosed: () => of(undefined) });
    component.ouvrir();
    expect(dialog.open).toHaveBeenCalledWith(ChampDialogComponent, expect.objectContaining({
      data: { champ: null, ordreSuivant: 8 },
    }));
    // Fenêtre annulée : rien n'est relu.
    expect(service.tous).toHaveBeenCalledTimes(1);
  });

  it('relit la liste après un enregistrement', async () => {
    await creer([champ('a')]);
    dialog.open.mockReturnValue({ afterClosed: () => of(champ('a')) });
    component.ouvrir(champ('a'));
    expect(service.tous).toHaveBeenCalledTimes(2);
    expect(snackBar.open).toHaveBeenCalled();
  });

  it('désactive puis réactive un champ', async () => {
    await creer([champ('a')]);
    service.modifier.mockReturnValue(of(champ('a', { actif: false })));
    component.basculer(champ('a'));
    expect(service.modifier).toHaveBeenCalledWith(1, { actif: false });
    component.basculer(champ('a', { actif: false }));
    expect(service.modifier).toHaveBeenLastCalledWith(1, { actif: true });
  });

  it('supprime après confirmation seulement', async () => {
    await creer([champ('a')]);
    dialog.open.mockReturnValue({ afterClosed: () => of(false) });
    component.supprimer(champ('a'));
    expect(service.supprimer).not.toHaveBeenCalled();

    dialog.open.mockReturnValue({ afterClosed: () => of(true) });
    service.supprimer.mockReturnValue(of(undefined));
    component.supprimer(champ('a'));
    expect(service.supprimer).toHaveBeenCalledWith(1);
  });

  it('suppression refusée par le serveur (valeurs saisies entre-temps) : le dit et relit', async () => {
    await creer([champ('a')]);
    dialog.open.mockReturnValue({ afterClosed: () => of(true) });
    service.supprimer.mockReturnValue(throwError(() => new HttpErrorResponse({
      status: 409, error: { erreur: 'porte_des_valeurs' },
    })));
    component.supprimer(champ('a'));
    expect(snackBar.open).toHaveBeenCalledWith(
      'admin.settings.champsAdditionnels.messages.porteDesValeurs', expect.anything(), expect.anything());
    expect(service.tous).toHaveBeenCalledTimes(2);
  });

  it('échec du chargement : message et bouton pour recharger', async () => {
    await creer([]);
    service.tous.mockReturnValue(throwError(() => new Error('réseau')));
    component.charger();
    fixture.detectChanges();
    expect(component.erreurChargement()).toBe(true);
    expect(el().querySelector('.info-block-error')).not.toBeNull();
  });
});
