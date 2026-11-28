import { TestBed } from '@angular/core/testing';
import { MAT_DIALOG_DATA, MatDialog } from '@angular/material/dialog';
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
});
