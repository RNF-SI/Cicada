import { ComponentFixture, TestBed } from '@angular/core/testing';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { MAT_DIALOG_DATA, MatDialogRef } from '@angular/material/dialog';
import { TranslateModule } from '@ngx-translate/core';
import { PlanDatesDialogComponent, PlanDatesDialogData } from './plan-dates-dialog.component';
import { EffetDatesPlan } from '../../../../core/models/dates-plan.model';

const effet = (e: Partial<EffetDatesPlan> = {}): EffetDatesPlan => ({
  decalage: 0, programmation_perdue: [], suivi: [], suivi_masque: false, porte_du_suivi: false, ...e,
});
const SUIVI = [{ type: 'action' as const, libelle: 'Action AC1 — Fauche', suivi: 'suivi saisi en 2025' }];

describe('PlanDatesDialogComponent (#954)', () => {
  let fixture: ComponentFixture<PlanDatesDialogComponent>;
  let component: PlanDatesDialogComponent;
  let close: jest.Mock;

  const monter = (apercu: PlanDatesDialogData['apercu']) => {
    close = jest.fn();
    TestBed.configureTestingModule({
      imports: [PlanDatesDialogComponent, NoopAnimationsModule, TranslateModule.forRoot()],
      providers: [
        { provide: MatDialogRef, useValue: { close } },
        { provide: MAT_DIALOG_DATA, useValue: {
          avant: { debut: 2025, fin: 2034 }, apres: { debut: 2026, fin: 2035 }, apercu } },
      ],
    });
    fixture = TestBed.createComponent(PlanDatesDialogComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  };
  const el = (id: string) => fixture.nativeElement.querySelector(`[data-testid="${id}"]`) as HTMLElement | null;
  const valider = () => el('dates-valider') as HTMLButtonElement;

  it('choix à faire : rien de coché d\'avance, enregistrement impossible', () => {
    monter({ choix_requis: true, modes: { decaler: effet({ decalage: 1 }), conserver: effet() } });
    expect(el('dates-mode')).not.toBeNull();
    expect(component.mode()).toBeNull();
    expect(valider().disabled).toBe(true);
  });

  it('sans suivi : le choix fait, la fenêtre se ferme en une fois', () => {
    monter({ choix_requis: true, modes: {
      decaler: effet({ decalage: 1 }),
      conserver: effet({ programmation_perdue: [{ libelle: 'Action AC1 — Fauche', annees: '2025' }] }),
    } });
    component.choisir('conserver');
    fixture.detectChanges();
    expect(el('dates-programmation-perdue')?.textContent).toContain('Action AC1 — Fauche');
    valider().click();
    expect(close).toHaveBeenCalledWith({ mode: 'conserver', effacerSuivi: false });
  });

  it('suivi effacé : case à cocher puis « Êtes-vous sûr ? » avant de fermer', () => {
    monter({ choix_requis: true, modes: {
      decaler: effet({ decalage: 1, suivi: SUIVI, porte_du_suivi: true }), conserver: effet() } });
    component.choisir('decaler');
    fixture.detectChanges();
    expect(el('dates-suivi')?.textContent).toContain('suivi saisi en 2025');
    expect(valider().disabled).toBe(true);

    component.compris.set(true);
    fixture.detectChanges();
    valider().click();
    fixture.detectChanges();
    // Première validation : seconde étape, rien n'est encore rendu.
    expect(close).not.toHaveBeenCalled();
    expect(el('dates-confirmation')).not.toBeNull();

    (el('dates-confirmer') as HTMLButtonElement).click();
    expect(close).toHaveBeenCalledWith({ mode: 'decaler', effacerSuivi: true });
  });

  it('changer de choix décoche la case : la nouvelle liste se relit', () => {
    monter({ choix_requis: true, modes: {
      decaler: effet({ decalage: 1, suivi: SUIVI, porte_du_suivi: true }),
      conserver: effet({ suivi: SUIVI, porte_du_suivi: true }) } });
    component.choisir('decaler');
    component.compris.set(true);
    component.choisir('conserver');
    expect(component.compris()).toBe(false);
  });

  it('suivi illisible pour l\'utilisateur : impossible de valider', () => {
    monter({ choix_requis: false, modes: { conserver: effet({ suivi_masque: true, porte_du_suivi: true }) } });
    expect(component.mode()).toBe('conserver');
    expect(el('dates-suivi-masque')).not.toBeNull();
    expect(valider().disabled).toBe(true);
  });
});
