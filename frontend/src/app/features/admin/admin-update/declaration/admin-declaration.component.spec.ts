import { ComponentFixture, TestBed } from '@angular/core/testing';
import { HttpErrorResponse } from '@angular/common/http';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { MatSnackBar } from '@angular/material/snack-bar';
import { TranslateModule } from '@ngx-translate/core';
import { of, throwError } from 'rxjs';

import { AdminDeclarationComponent } from './admin-declaration.component';
import { RappelDeclarationService } from '../../../../core/services/rappel-declaration.service';
import { DeclarationStructure, SystemUpdateService } from '../../../../core/services/system-update.service';

const PROPOSITION = { structure: 'CEN Essai', contact_nom: 'Ada Martin', contact_email: 'ada@cen-essai.org' };
const NON_DECLAREE: DeclarationStructure = {
  disponible: true, raison: null, declaree: false, structure: '', contact_autorise: false,
  contact_nom: '', contact_email: '', proposition: PROPOSITION,
};
/** Instance installée avec le nom de l'organisme, sans accord pour un contact. */
const ORGANISME_SEUL: DeclarationStructure = { ...NON_DECLAREE, declaree: true, structure: 'Conservatoire Essai' };
const AVEC_CONTACT: DeclarationStructure = {
  ...ORGANISME_SEUL, contact_autorise: true, contact_nom: 'Léa Roux', contact_email: 'lea@cen-essai.org',
};

/** Bloc « Faire connaître votre structure à RNF » d'Administration › Mise à jour. */
describe('AdminDeclarationComponent', () => {
  let fixture: ComponentFixture<AdminDeclarationComponent>;
  let comp: AdminDeclarationComponent;
  const service = { getDeclaration: jest.fn(), declarerStructure: jest.fn() };
  const snack = { open: jest.fn() };
  const rappel = { organismeDeclare: jest.fn() };

  function creer(etat: DeclarationStructure | 'panne'): HTMLElement {
    service.getDeclaration.mockReturnValue(etat === 'panne' ? throwError(() => new Error('x')) : of(etat));
    fixture = TestBed.createComponent(AdminDeclarationComponent);
    comp = fixture.componentInstance;
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }
  const present = (el: HTMLElement, id: string) => !!el.querySelector(`[data-testid="${id}"]`);

  beforeEach(() => {
    Object.values(service).forEach(f => f.mockReset());
    snack.open.mockReset();
    rappel.organismeDeclare.mockReset();
    TestBed.configureTestingModule({
      imports: [AdminDeclarationComponent, NoopAnimationsModule, TranslateModule.forRoot()],
      providers: [
        { provide: SystemUpdateService, useValue: service },
        { provide: MatSnackBar, useValue: snack },
        { provide: RappelDeclarationService, useValue: rappel },
      ],
    });
  });

  it('organisme inconnu de RNF : le dit, propose le nom de l\'instance, case du contact décochée', () => {
    const el = creer(NON_DECLAREE);
    expect(present(el, 'admin-declaration-non-declaree')).toBe(true);
    expect(comp.structure()).toBe('CEN Essai');
    expect(comp.contactAutorise()).toBe(false);
    expect(present(el, 'admin-declaration-champs-contact')).toBe(false);
  });

  it('organisme connu sans contact : le dit, et rappelle à quoi sert le contact', () => {
    const el = creer(ORGANISME_SEUL);
    expect(present(el, 'admin-declaration-declaree')).toBe(true);
    expect(el.querySelector('[data-testid="admin-declaration-contact"]')?.textContent)
      .toContain('admin.update.declaration.sansContact');
    expect(comp.structure()).toBe('Conservatoire Essai');
    expect(present(el, 'admin-declaration-champs-contact')).toBe(false);
  });

  it('organisme et contact connus : affiche ce que RNF connaît, pas la proposition', () => {
    const el = creer(AVEC_CONTACT);
    expect(comp.contactAutorise()).toBe(true);
    expect(present(el, 'admin-declaration-champs-contact')).toBe(true);
    expect([comp.contactNom(), comp.contactEmail()]).toEqual(['Léa Roux', 'lea@cen-essai.org']);
  });

  it('cocher la case découvre les champs du contact, pré-remplis avec le compte connecté', () => {
    const el = creer(ORGANISME_SEUL);
    comp.contactAutorise.set(true);
    fixture.detectChanges();
    expect(present(el, 'admin-declaration-champs-contact')).toBe(true);
    expect([comp.contactNom(), comp.contactEmail()]).toEqual(['Ada Martin', 'ada@cen-essai.org']);
  });

  it('instance sans jeton de suivi : pas de formulaire, pas de bouton « Réessayer »', () => {
    const el = creer({ ...NON_DECLAREE, disponible: false, raison: 'jeton_absent' });
    expect(present(el, 'admin-declaration-indisponible')).toBe(true);
    expect(present(el, 'admin-declaration-enregistrer')).toBe(false);
    expect(present(el, 'admin-declaration-reessayer')).toBe(false);
  });

  it('suivi injoignable : pas de formulaire, « Réessayer » relit l\'état', () => {
    const el = creer({ ...NON_DECLAREE, disponible: false, raison: 'suivi_indisponible' });
    expect(present(el, 'admin-declaration-enregistrer')).toBe(false);
    service.getDeclaration.mockReturnValue(of(NON_DECLAREE));
    (el.querySelector('[data-testid="admin-declaration-reessayer"]') as HTMLButtonElement).click();
    fixture.detectChanges();
    expect(present(el, 'admin-declaration-enregistrer')).toBe(true);
  });

  it('état illisible : message d\'erreur, pas de formulaire', () => {
    const el = creer('panne');
    expect(present(el, 'admin-declaration-erreur-chargement')).toBe(true);
    expect(present(el, 'admin-declaration-enregistrer')).toBe(false);
  });

  it('sans la case, seul le nom de l\'organisme part — jamais le contact proposé', () => {
    creer(NON_DECLAREE);
    service.declarerStructure.mockReturnValue(of(ORGANISME_SEUL));
    comp.structure.set('  Conservatoire Essai ');
    comp.enregistrer();
    expect(service.declarerStructure).toHaveBeenCalledWith({
      structure: 'Conservatoire Essai', contact_nom: '', contact_email: '' });
    expect(comp.etat()?.declaree).toBe(true);
    expect(snack.open).toHaveBeenCalledWith('admin.update.declaration.enregistree', expect.anything(), expect.anything());
    // Le bandeau de rappel du super administrateur s'efface aussitôt.
    expect(rappel.organismeDeclare).toHaveBeenCalled();
  });

  it('avec la case, le contact part avec le nom de l\'organisme', () => {
    creer(ORGANISME_SEUL);
    service.declarerStructure.mockReturnValue(of(AVEC_CONTACT));
    comp.contactAutorise.set(true);
    comp.contactEmail.set(' lea@cen-essai.org ');
    comp.enregistrer();
    expect(service.declarerStructure).toHaveBeenCalledWith({
      structure: 'Conservatoire Essai', contact_nom: 'Ada Martin', contact_email: 'lea@cen-essai.org' });
    expect(comp.etat()?.contact_autorise).toBe(true);
  });

  it('nom de l\'organisme vide, ou case cochée sans adresse : rien n\'est envoyé', () => {
    creer(ORGANISME_SEUL);
    comp.structure.set('   ');
    comp.enregistrer();
    expect(comp.erreur()).toBe('admin.update.declaration.organismeRequis');
    comp.structure.set('Conservatoire Essai');
    comp.contactAutorise.set(true);
    comp.contactEmail.set(' ');
    comp.enregistrer();
    expect(comp.erreur()).toBe('admin.update.declaration.emailRequis');
    expect(service.declarerStructure).not.toHaveBeenCalled();
  });

  it('refus du serveur : son motif est affiché, la saisie est gardée', () => {
    creer(NON_DECLAREE);
    service.declarerStructure.mockReturnValue(throwError(() => new HttpErrorResponse({
      status: 502, error: { erreur: 'suivi_indisponible', detail: 'Le service de suivi RNF est injoignable.' } })));
    comp.structure.set('Ma structure');
    comp.enregistrer();
    expect(comp.erreur()).toBe('Le service de suivi RNF est injoignable.');
    expect(comp.structure()).toBe('Ma structure');
    expect(comp.enCours()).toBe(false);
  });

  it('décocher la case retire le contact après confirmation ; refusée, rien ne part', () => {
    creer(AVEC_CONTACT);
    const confirmer = jest.spyOn(window, 'confirm').mockReturnValue(false);
    comp.contactAutorise.set(false);
    comp.enregistrer();
    expect(service.declarerStructure).not.toHaveBeenCalled();
    confirmer.mockReturnValue(true);
    service.declarerStructure.mockReturnValue(of(ORGANISME_SEUL));
    comp.enregistrer();
    expect(service.declarerStructure).toHaveBeenCalledWith({
      structure: 'Conservatoire Essai', contact_nom: '', contact_email: '' });
    expect(comp.etat()?.contact_autorise).toBe(false);
    expect(comp.etat()?.structure).toBe('Conservatoire Essai');
    expect(snack.open).toHaveBeenCalledWith('admin.update.declaration.contactRetire', expect.anything(), expect.anything());
    confirmer.mockRestore();
  });

  it('sans contact connu de RNF, enregistrer sans la case ne demande aucune confirmation', () => {
    creer(ORGANISME_SEUL);
    const confirmer = jest.spyOn(window, 'confirm');
    service.declarerStructure.mockReturnValue(of(ORGANISME_SEUL));
    comp.enregistrer();
    expect(confirmer).not.toHaveBeenCalled();
    expect(service.declarerStructure).toHaveBeenCalled();
    confirmer.mockRestore();
  });
});
