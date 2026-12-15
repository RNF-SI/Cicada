import { ComponentFixture, TestBed } from '@angular/core/testing';
import { MatDialogRef, MAT_DIALOG_DATA } from '@angular/material/dialog';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { TranslateModule } from '@ngx-translate/core';

import { ApercuEnjeu } from '../../arbo-apercu/arbo-apercu.component';
import { PressionEnjeuxDialogComponent, PressionEnjeuxDialogData } from './pression-enjeux-dialog.component';

describe('PressionEnjeuxDialogComponent (#953)', () => {
  let fixture: ComponentFixture<PressionEnjeuxDialogComponent>;
  let component: PressionEnjeuxDialogComponent;
  let dialogRef: jest.Mocked<MatDialogRef<PressionEnjeuxDialogComponent>>;

  const apercu = (ids: number[]): ApercuEnjeu[] => [
    { enjeu: 'A', facteur: 'Pastoralisme', pressions: ids.includes(1) ? [{ libelle: 'P1' }] : [{ libelle: 'P1', etat: 'retiree' }] },
    { enjeu: 'B', facteur: 'Pastoralisme', pressions: ids.includes(2) ? [{ libelle: 'P1' }] : [{ libelle: 'P1', etat: 'retiree' }] },
  ];

  async function monter(extra: Partial<PressionEnjeuxDialogData> = {}): Promise<void> {
    dialogRef = { close: jest.fn() } as unknown as jest.Mocked<MatDialogRef<PressionEnjeuxDialogComponent>>;
    const data: PressionEnjeuxDialogData = {
      pressionLibelle: 'P1', facteurLibelle: 'Pastoralisme',
      enjeux: [{ id_enjeu: 1, libelle: 'A' }, { id_enjeu: 2, libelle: 'B' }],
      presents: [1, 2], actuel: apercu([1, 2]), apercu, ...extra,
    };
    await TestBed.configureTestingModule({
      imports: [PressionEnjeuxDialogComponent, NoopAnimationsModule, TranslateModule.forRoot()],
      providers: [
        { provide: MatDialogRef, useValue: dialogRef },
        { provide: MAT_DIALOG_DATA, useValue: data },
      ],
    }).compileComponents();
    fixture = TestBed.createComponent(PressionEnjeuxDialogComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  }

  function el(): HTMLElement {
    return fixture.nativeElement as HTMLElement;
  }

  function confirmer(): HTMLButtonElement {
    return el().querySelector<HTMLButtonElement>('[data-testid="pression-enjeux-confirm"]')!;
  }

  it('coche les enjeux où la pression apparaît, et n’enregistre rien tant que rien ne change', async () => {
    await monter();
    expect(el().querySelectorAll('[data-testid="pression-enjeu-case"] input:checked').length).toBe(2);
    expect(confirmer().disabled).toBe(true);
    component.confirm();
    expect(dialogRef.close).not.toHaveBeenCalled();
  });

  it('renvoie les enjeux cochés et montre la pression retirée dans l’arborescence proposée', async () => {
    await monter();
    component.basculer(2, false);
    fixture.detectChanges();

    const propose = el().querySelector('[data-testid="apercu-propose"]')!;
    expect(propose.querySelectorAll('.arbo-apercu__pression--retiree').length).toBe(1);
    confirmer().click();
    expect(dialogRef.close).toHaveBeenCalledWith({ enjeuIds: [1] });
  });

  it('refuse de tout décocher : la pression se supprime, elle ne se retire pas de partout', async () => {
    await monter();
    component.basculer(1, false);
    component.basculer(2, false);
    fixture.detectChanges();
    expect(el().querySelector('[data-testid="pression-enjeux-aucun"]')).not.toBeNull();
    expect(confirmer().disabled).toBe(true);
  });

  it('laisse tout décocher quand la pression reste liée à un autre facteur d’influence', async () => {
    await monter({ peutToutDecocher: true });
    component.basculer(1, false);
    component.basculer(2, false);
    fixture.detectChanges();
    confirmer().click();
    expect(dialogRef.close).toHaveBeenCalledWith({ enjeuIds: [] });
  });

  it('rend les enjeux dans l’ordre du facteur, pas dans celui des clics', async () => {
    await monter({ presents: [] });
    component.basculer(2, true);
    component.basculer(1, true);
    component.confirm();
    expect(dialogRef.close).toHaveBeenCalledWith({ enjeuIds: [1, 2] });
  });
});
