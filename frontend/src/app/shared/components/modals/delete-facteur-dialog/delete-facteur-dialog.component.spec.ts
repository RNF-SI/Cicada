import { ComponentFixture, TestBed } from '@angular/core/testing';
import { MatDialogRef, MAT_DIALOG_DATA } from '@angular/material/dialog';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { TranslateModule } from '@ngx-translate/core';
import { DeleteFacteurDialogComponent, DeleteFacteurDialogData } from './delete-facteur-dialog.component';

describe('DeleteFacteurDialogComponent (#730)', () => {
  let fixture: ComponentFixture<DeleteFacteurDialogComponent>;
  let component: DeleteFacteurDialogComponent;
  let dialogRef: jest.Mocked<MatDialogRef<DeleteFacteurDialogComponent>>;
  const data: DeleteFacteurDialogData = { libelle: 'Urbanisation', enjeuLibelle: 'Zones humides', nbEnjeux: 2 };

  beforeEach(async () => {
    dialogRef = { close: jest.fn() } as unknown as jest.Mocked<MatDialogRef<DeleteFacteurDialogComponent>>;
    await TestBed.configureTestingModule({
      imports: [DeleteFacteurDialogComponent, NoopAnimationsModule, TranslateModule.forRoot()],
      providers: [
        { provide: MatDialogRef, useValue: dialogRef },
        { provide: MAT_DIALOG_DATA, useValue: data },
      ],
    }).compileComponents();
    fixture = TestBed.createComponent(DeleteFacteurDialogComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('propose par défaut le retrait du lien (option non destructive)', () => {
    component.confirm();
    expect(dialogRef.close).toHaveBeenCalledWith({ action: 'unlink' });
  });

  it('renvoie la suppression quand on la choisit', () => {
    (fixture.nativeElement as HTMLElement)
      .querySelector<HTMLButtonElement>('[data-testid="facteur-delete-choice"]')!.click();
    component.confirm();
    expect(dialogRef.close).toHaveBeenCalledWith({ action: 'delete' });
  });

  it('annuler ne supprime rien', () => {
    component.cancel();
    expect(dialogRef.close).toHaveBeenCalledWith({ action: 'cancel' });
  });
});

describe('DeleteFacteurDialogComponent — rappel de l’arborescence (#953)', () => {
  const data: DeleteFacteurDialogData = {
    libelle: 'Piétinement', enjeuLibelle: 'A', facteurLibelle: 'Pastoralisme', nbEnjeux: 2,
    cle: 'enjeux.pression.deleteDialog',
    apercu: {
      actuel: [
        { enjeu: 'A', facteur: 'Pastoralisme', pressions: [{ libelle: 'Piétinement' }] },
        { enjeu: 'B', facteur: 'Pastoralisme', pressions: [{ libelle: 'Piétinement' }] },
      ],
      unlink: [
        { enjeu: 'A', facteur: 'Pastoralisme', pressions: [{ libelle: 'Piétinement', etat: 'retiree' }] },
        { enjeu: 'B', facteur: 'Pastoralisme', pressions: [{ libelle: 'Piétinement' }] },
      ],
      delete: [
        { enjeu: 'A', facteur: 'Pastoralisme', pressions: [{ libelle: 'Piétinement', etat: 'retiree' }] },
        { enjeu: 'B', facteur: 'Pastoralisme', pressions: [{ libelle: 'Piétinement', etat: 'retiree' }] },
      ],
    },
  };

  function monter(donnees: DeleteFacteurDialogData) {
    TestBed.configureTestingModule({
      imports: [DeleteFacteurDialogComponent, NoopAnimationsModule, TranslateModule.forRoot()],
      providers: [
        { provide: MatDialogRef, useValue: { close: jest.fn() } },
        { provide: MAT_DIALOG_DATA, useValue: donnees },
      ],
    });
    const fixture = TestBed.createComponent(DeleteFacteurDialogComponent);
    fixture.detectChanges();
    return fixture;
  }

  function retirees(fixture: ComponentFixture<DeleteFacteurDialogComponent>): number {
    return (fixture.nativeElement as HTMLElement)
      .querySelectorAll('[data-testid="apercu-propose"] .arbo-apercu__pression--retiree').length;
  }

  afterEach(() => TestBed.resetTestingModule());

  it('montre l’arborescence proposée par le choix en cours', () => {
    const fixture = monter(data);
    expect(retirees(fixture)).toBe(1);
    (fixture.nativeElement as HTMLElement)
      .querySelector<HTMLButtonElement>('[data-testid="facteur-delete-choice"]')!.click();
    fixture.detectChanges();
    expect(retirees(fixture)).toBe(2);
  });

  it('sans aperçu fourni, le dialogue reste celui du choix seul', () => {
    const fixture = monter({ libelle: 'Urbanisation', enjeuLibelle: 'Zones humides', nbEnjeux: 2 });
    expect((fixture.nativeElement as HTMLElement).querySelector('[data-testid="suppression-apercus"]')).toBeNull();
  });
});
