import { ComponentFixture, TestBed } from '@angular/core/testing';
import { MatDialogRef, MAT_DIALOG_DATA } from '@angular/material/dialog';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { TranslateModule } from '@ngx-translate/core';

import { FacteurPorteeDialogComponent, FacteurPorteeDialogData } from './facteur-portee-dialog.component';

describe('FacteurPorteeDialogComponent (#953)', () => {
  let fixture: ComponentFixture<FacteurPorteeDialogComponent>;
  let component: FacteurPorteeDialogComponent;
  let dialogRef: jest.Mocked<MatDialogRef<FacteurPorteeDialogComponent>>;
  const data: FacteurPorteeDialogData = {
    libelle: 'Pastoralisme', enjeuLibelle: 'B', nbEnjeux: 2,
    actuel: [
      { enjeu: 'A', facteur: 'Pastoralisme', pressions: [{ libelle: 'P1' }] },
      { enjeu: 'B', facteur: 'Pastoralisme', pressions: [{ libelle: 'P1' }] },
    ],
    meme: [
      { enjeu: 'A', facteur: 'Pâturage', modifie: true, pressions: [{ libelle: 'P1' }] },
      { enjeu: 'B', facteur: 'Pâturage', modifie: true, pressions: [{ libelle: 'P1' }] },
    ],
    duplique: [
      { enjeu: 'A', facteur: 'Pastoralisme', pressions: [{ libelle: 'P1' }] },
      { enjeu: 'B', facteur: 'Pâturage', modifie: true, duplique: true, pressions: [{ libelle: 'P1' }] },
    ],
  };

  beforeEach(async () => {
    dialogRef = { close: jest.fn() } as unknown as jest.Mocked<MatDialogRef<FacteurPorteeDialogComponent>>;
    await TestBed.configureTestingModule({
      imports: [FacteurPorteeDialogComponent, NoopAnimationsModule, TranslateModule.forRoot()],
      providers: [
        { provide: MatDialogRef, useValue: dialogRef },
        { provide: MAT_DIALOG_DATA, useValue: data },
      ],
    }).compileComponents();
    fixture = TestBed.createComponent(FacteurPorteeDialogComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  function facteursProposes(): string[] {
    const propose = (fixture.nativeElement as HTMLElement).querySelector('[data-testid="apercu-propose"]')!;
    return Array.from(propose.querySelectorAll('.arbo-apercu__facteur > span:first-child'))
      .map((n) => n.textContent!.trim());
  }

  it('propose par défaut le même facteur, modifié sous tous ses enjeux', () => {
    expect(facteursProposes()).toEqual(['Pâturage', 'Pâturage']);
    component.confirm();
    expect(dialogRef.close).toHaveBeenCalledWith({ action: 'meme' });
  });

  it('montre le facteur dupliqué sous le seul enjeu affiché quand on le choisit', () => {
    (fixture.nativeElement as HTMLElement)
      .querySelector<HTMLButtonElement>('[data-testid="facteur-portee-dupliquer"]')!.click();
    fixture.detectChanges();
    expect(facteursProposes()).toEqual(['Pastoralisme', 'Pâturage']);
    component.confirm();
    expect(dialogRef.close).toHaveBeenCalledWith({ action: 'dupliquer' });
  });

  it('annuler ne modifie rien', () => {
    component.cancel();
    expect(dialogRef.close).toHaveBeenCalledWith();
  });
});
