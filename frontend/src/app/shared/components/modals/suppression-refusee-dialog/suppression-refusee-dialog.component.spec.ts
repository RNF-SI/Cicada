import { TestBed } from '@angular/core/testing';
import { MAT_DIALOG_DATA, MatDialog, MatDialogRef } from '@angular/material/dialog';
import { TranslateLoader, TranslateModule, TranslateService } from '@ngx-translate/core';
import { readFileSync } from 'fs';
import { join } from 'path';
import { Observable, firstValueFrom, of } from 'rxjs';

import {
  SuppressionRefuseeDialogComponent, SuppressionRefuseeData, ouvrirSiSuppressionRefusee,
} from './suppression-refusee-dialog.component';

class FrLoader implements TranslateLoader {
  getTranslation(): Observable<any> {
    return of(JSON.parse(readFileSync(join(__dirname, '../../../../../assets/i18n/fr.json'), 'utf8')));
  }
}

const REFUS = {
  status: 409,
  error: {
    code: 'porte_du_suivi',
    detail: '« Fauche tardive » ne peut pas être supprimé : du suivi est saisi…',
    elements: [
      { type: 'action', libelle: 'Action CS1 — Fauche tardive', suivi: 'suivi saisi en 2024, 2025',
        ou: 'Suivis › Suivi des actions : …' },
      { type: 'metrique', libelle: 'Métrique « Surface »', suivi: '2 mesures (2025)',
        ou: 'Suivis › Tableau de bord : …' },
    ],
  },
};

describe('#829 — suppression refusée parce qu\'elle effacerait du suivi', () => {
  it('ouvre la fenêtre sur un refus « porte du suivi », avec le détail et les éléments', () => {
    const dialog = { open: jest.fn() } as unknown as MatDialog;
    expect(ouvrirSiSuppressionRefusee(dialog, REFUS)).toBe(true);
    const [composant, config] = (dialog.open as jest.Mock).mock.calls[0];
    expect(composant).toBe(SuppressionRefuseeDialogComponent);
    expect(config.data.detail).toContain('ne peut pas être supprimé');
    expect(config.data.elements.map((e: { libelle: string }) => e.libelle))
      .toEqual(['Action CS1 — Fauche tardive', 'Métrique « Surface »']);
    expect(config.width).toBe('1300px');
  });

  it('laisse les autres erreurs à l\'appelant', () => {
    const dialog = { open: jest.fn() } as unknown as MatDialog;
    expect(ouvrirSiSuppressionRefusee(dialog, { status: 409, error: { detail: 'Autre conflit' } })).toBe(false);
    expect(ouvrirSiSuppressionRefusee(dialog, { status: 500, error: REFUS.error })).toBe(false);
    expect(ouvrirSiSuppressionRefusee(dialog, null)).toBe(false);
    expect(dialog.open).not.toHaveBeenCalled();
  });

  it('liste chaque élément avec son suivi et l\'écran où l\'effacer', async () => {
    await TestBed.configureTestingModule({
      imports: [
        SuppressionRefuseeDialogComponent,
        TranslateModule.forRoot({ loader: { provide: TranslateLoader, useClass: FrLoader } }),
      ],
      providers: [{ provide: MAT_DIALOG_DATA, useValue: REFUS.error as unknown as SuppressionRefuseeData }],
    }).compileComponents();
    await firstValueFrom(TestBed.inject(TranslateService).use('fr'));
    const fixture = TestBed.createComponent(SuppressionRefuseeDialogComponent);
    fixture.detectChanges();
    const el: HTMLElement = fixture.nativeElement;
    expect(el.textContent).toContain('Suppression impossible : du suivi est saisi');
    const items = el.querySelectorAll('[data-testid="suppression-refusee-elements"] li');
    expect(items.length).toBe(2);
    expect(items[0].textContent).toContain('suivi saisi en 2024, 2025');
    expect(items[0].textContent).toContain('Où : Suivis › Suivi des actions');
  });

  it('#901 — sur un brouillon : ni « à effacer d\'abord » ni écran où effacer', async () => {
    const brouillon = {
      ...REFUS.error, brouillon: true,
      elements: REFUS.error.elements.map(e => ({ ...e, ou: '' })),
    };
    TestBed.resetTestingModule();
    await TestBed.configureTestingModule({
      imports: [
        SuppressionRefuseeDialogComponent,
        TranslateModule.forRoot({ loader: { provide: TranslateLoader, useClass: FrLoader } }),
      ],
      providers: [{ provide: MAT_DIALOG_DATA, useValue: brouillon as unknown as SuppressionRefuseeData }],
    }).compileComponents();
    await firstValueFrom(TestBed.inject(TranslateService).use('fr'));
    const fixture = TestBed.createComponent(SuppressionRefuseeDialogComponent);
    fixture.detectChanges();
    const el: HTMLElement = fixture.nativeElement;
    expect(el.textContent).toContain('Éléments qui portent du suivi :');
    expect(el.textContent).not.toContain('À effacer d\'abord');
    expect(el.textContent).not.toContain('Où :');
  });

  it('#901 — un plan en brouillon (`statut_plan`) est signalé à la fenêtre', () => {
    const dialog = { open: jest.fn() } as unknown as MatDialog;
    ouvrirSiSuppressionRefusee(dialog, { ...REFUS, error: { ...REFUS.error, statut_plan: 'draft' } });
    expect((dialog.open as jest.Mock).mock.calls[0][1].data.brouillon).toBe(true);
  });

  describe('#919 — la suppression se confirme', () => {
    const CONFIRMABLE = {
      ...REFUS.error, statut_plan: 'draft', confirmation: 'effacer_suivi',
      detail: '« Fauche tardive » porte du suivi saisi. Le supprimer effacera définitivement le suivi…',
      elements: REFUS.error.elements.map(e => ({ ...e, ou: '' })),
    };

    async function ouvrir() {
      const ref = { close: jest.fn() };
      TestBed.resetTestingModule();
      await TestBed.configureTestingModule({
        imports: [
          SuppressionRefuseeDialogComponent,
          TranslateModule.forRoot({ loader: { provide: TranslateLoader, useClass: FrLoader } }),
        ],
        providers: [
          { provide: MAT_DIALOG_DATA, useValue: { ...CONFIRMABLE, brouillon: true, confirmation: true } as unknown as SuppressionRefuseeData },
          { provide: MatDialogRef, useValue: ref },
        ],
      }).compileComponents();
      await firstValueFrom(TestBed.inject(TranslateService).use('fr'));
      const fixture = TestBed.createComponent(SuppressionRefuseeDialogComponent);
      fixture.detectChanges();
      return { fixture, ref, el: fixture.nativeElement as HTMLElement };
    }

    it('montre le suivi qui sera effacé et demande de le confirmer', async () => {
      const { el } = await ouvrir();
      expect(el.textContent).toContain('Supprimer aussi le suivi saisi ?');
      expect(el.textContent).not.toContain('Suppression impossible');
      expect(el.textContent).toContain('Suivi qui sera effacé :');
      expect(el.querySelectorAll('[data-testid="suppression-refusee-elements"] li').length).toBe(2);
      expect(el.textContent).toContain('Je comprends que ce suivi sera définitivement effacé');
    });

    it('le bouton de suppression ne s\'active qu\'une fois la case cochée', async () => {
      const { fixture, ref, el } = await ouvrir();
      const bouton = () => el.querySelector<HTMLButtonElement>('[data-testid="suppression-confirmer"]')!;
      expect(bouton().disabled).toBe(true);

      el.querySelector<HTMLInputElement>('[data-testid="suppression-compris"] input[type="checkbox"]')!.click();
      fixture.detectChanges();
      expect(bouton().disabled).toBe(false);

      bouton().click();
      expect(ref.close).toHaveBeenCalledWith(true);
    });

    it('« Annuler » ferme sans confirmer', async () => {
      const { ref, el } = await ouvrir();
      el.querySelector<HTMLButtonElement>('[data-testid="suppression-annuler"]')!.click();
      expect(ref.close).toHaveBeenCalledWith(false);
    });

    it('sans intercepteur, le refus confirmable s\'affiche encore comme un refus', () => {
      // Filet : un appel qui ne passerait pas par la confirmation garde la fenêtre d'avant.
      const dialog = { open: jest.fn() } as unknown as MatDialog;
      expect(ouvrirSiSuppressionRefusee(dialog, { status: 409, error: CONFIRMABLE })).toBe(true);
      expect((dialog.open as jest.Mock).mock.calls[0][1].data.confirmation).toBeFalsy();
    });
  });
});
