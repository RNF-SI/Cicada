import { ComponentFixture, TestBed } from '@angular/core/testing';
import { MAT_DIALOG_DATA, MatDialogRef } from '@angular/material/dialog';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { TranslateModule } from '@ngx-translate/core';

import {
  SiteArchiveDialogComponent, SiteArchiveDialogData, aujourdhuiIso,
} from './site-archive-dialog.component';

describe('SiteArchiveDialogComponent (#961)', () => {
  let fixture: ComponentFixture<SiteArchiveDialogComponent>;
  let component: SiteArchiveDialogComponent;
  let close: jest.Mock;

  const creer = async (data: SiteArchiveDialogData) => {
    close = jest.fn();
    await TestBed.configureTestingModule({
      imports: [SiteArchiveDialogComponent, NoopAnimationsModule, TranslateModule.forRoot()],
      providers: [
        { provide: MAT_DIALOG_DATA, useValue: data },
        { provide: MatDialogRef, useValue: { close } },
      ],
    }).compileComponents();
    fixture = TestBed.createComponent(SiteArchiveDialogComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  };

  const q = (testid: string): HTMLElement =>
    fixture.nativeElement.querySelector(`[data-testid="${testid}"]`);

  it('met la date du jour au format des champs de date', () => {
    expect(aujourdhuiIso(new Date(2026, 0, 5))).toBe('2026-01-05');
  });

  it('propose la date du jour et rend la saisie', async () => {
    await creer({ siteName: 'Réserve du Bois', plansCount: 2 });
    expect(component.dateFin()).toBe(aujourdhuiIso());

    component.dateFin.set('2024-03-09');
    component.motif.set('  Classement échu  ');
    component.valider();

    expect(close).toHaveBeenCalledWith({ date_fin: '2024-03-09', motif: 'Classement échu' });
  });

  it('refuse une date vide ou dans le futur', async () => {
    await creer({ siteName: 'Réserve du Bois', plansCount: 0 });

    component.dateFin.set('');
    expect(component.erreurDate()).toBe('sites.archive.dialog.dateRequired');
    component.dateFin.set('2999-01-01');
    expect(component.erreurDate()).toBe('sites.archive.dialog.dateFuture');
    fixture.detectChanges();

    expect((q('site-archive-confirm') as HTMLButtonElement).disabled).toBe(true);
    component.valider();
    expect(close).not.toHaveBeenCalled();
  });

  it('dit ce que deviennent les plans du site', async () => {
    await creer({ siteName: 'Réserve du Bois', plansCount: 2 });
    expect(q('site-archive-plans').textContent).toContain('sites.archive.dialog.effectPlans');
  });

  it('annule sans rien rendre', async () => {
    await creer({ siteName: 'Réserve du Bois', plansCount: 0 });
    component.annuler();
    expect(close).toHaveBeenCalledWith(undefined);
  });
});
