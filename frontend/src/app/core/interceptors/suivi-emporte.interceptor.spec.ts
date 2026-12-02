import { TestBed } from '@angular/core/testing';
import { HttpClient, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { MatDialog } from '@angular/material/dialog';
import { Subject } from 'rxjs';
import { suiviEmporteInterceptor } from './suivi-emporte.interceptor';
import { SuppressionRefuseeDialogComponent } from '../../shared/components/modals/suppression-refusee-dialog/suppression-refusee-dialog.component';

/**
 * #919 — Supprimer un élément qui porte du suivi n'est plus interdit : le
 * serveur refuse (409 `porte_du_suivi`) en disant comment confirmer, la
 * fenêtre montre le suivi qui sera effacé, et la suppression confirmée est
 * rejouée telle quelle avec le paramètre de confirmation.
 */
describe('suiviEmporteInterceptor (#919)', () => {
  let http: HttpClient;
  let backend: HttpTestingController;
  let fermeture: Subject<boolean | undefined>;
  let dialog: { open: jest.Mock };

  const REFUS = {
    code: 'porte_du_suivi',
    confirmation: 'effacer_suivi',
    statut_plan: 'draft',
    detail: '« Fauche tardive » porte du suivi saisi. Le supprimer effacera définitivement…',
    elements: [{ type: 'action', libelle: 'Action CS1 — Fauche tardive', suivi: 'suivi saisi en 2025', ou: '' }],
  };

  beforeEach(() => {
    fermeture = new Subject();
    dialog = { open: jest.fn(() => ({ afterClosed: () => fermeture.asObservable() })) };
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(withInterceptors([suiviEmporteInterceptor])),
        provideHttpClientTesting(),
        { provide: MatDialog, useValue: dialog },
      ],
    });
    http = TestBed.inject(HttpClient);
    backend = TestBed.inject(HttpTestingController);
  });

  afterEach(() => backend.verify());

  /** La fenêtre est chargée à la demande : attendre qu'elle soit ouverte. */
  async function fenetreOuverte(): Promise<void> {
    for (let i = 0; i < 50 && !dialog.open.mock.calls.length; i++) await new Promise(r => setTimeout(r, 10));
  }

  /** Comme `MatDialogRef.afterClosed()` : le résultat, puis la fin. */
  function fermer(resultat: boolean | undefined): void {
    fermeture.next(resultat);
    fermeture.complete();
  }

  function suivre<T>(appel: ReturnType<HttpClient['delete']>) {
    const recu = { valeurs: [] as unknown[], erreur: undefined as any, termine: false };
    appel.subscribe({
      next: v => recu.valeurs.push(v),
      error: e => (recu.erreur = e),
      complete: () => (recu.termine = true),
    });
    return recu;
  }

  it('confirmée, la suppression est rejouée avec le paramètre de confirmation', async () => {
    const recu = suivre(http.delete('/api/plans/operations/7/'));
    backend.expectOne('/api/plans/operations/7/').flush(REFUS, { status: 409, statusText: 'Conflict' });
    await fenetreOuverte();

    // La fenêtre s'ouvre en mode confirmation, avec le suivi qui sera effacé.
    const [composant, config] = dialog.open.mock.calls[0];
    expect(composant).toBe(SuppressionRefuseeDialogComponent);
    expect(config.data.confirmation).toBe(true);
    expect(config.data.elements[0].libelle).toBe('Action CS1 — Fauche tardive');
    expect(recu.erreur).toBeUndefined();

    fermer(true);
    const rejeu = backend.expectOne(r => r.url === '/api/plans/operations/7/' && r.method === 'DELETE');
    expect(rejeu.request.params.get('effacer_suivi')).toBe('1');
    rejeu.flush(null, { status: 204, statusText: 'No Content' });

    // L'appelant reçoit la réponse comme si la suppression avait réussi d'emblée.
    expect(recu.erreur).toBeUndefined();
    expect(recu.valeurs.length).toBe(1);
    expect(recu.termine).toBe(true);
  });

  it('« Retirer d\'ici » (POST) se confirme de la même façon, corps conservé', async () => {
    suivre(http.post('/api/plans/objectifs-operationnels/3/unlink/', { pression_id: 9 }));
    backend.expectOne('/api/plans/objectifs-operationnels/3/unlink/')
      .flush(REFUS, { status: 409, statusText: 'Conflict' });
    await fenetreOuverte();
    fermer(true);
    const rejeu = backend.expectOne(r => r.url === '/api/plans/objectifs-operationnels/3/unlink/');
    expect(rejeu.request.params.get('effacer_suivi')).toBe('1');
    expect(rejeu.request.body).toEqual({ pression_id: 9 });
    rejeu.flush(null, { status: 204, statusText: 'No Content' });
  });

  it.each([false, undefined])('annulée (%s), rien n\'est supprimé et l\'appelant ne reçoit ni réponse ni erreur', async (choix) => {
    const recu = suivre(http.delete('/api/plans/operations/7/'));
    backend.expectOne('/api/plans/operations/7/').flush(REFUS, { status: 409, statusText: 'Conflict' });
    await fenetreOuverte();
    fermer(choix);

    expect(recu.valeurs).toEqual([]);
    expect(recu.erreur).toBeUndefined();
    expect(recu.termine).toBe(true);
  });

  it('un refus qui ne se confirme pas (remplacement par import) reste une erreur pour l\'appelant', () => {
    const { confirmation, ...sansConfirmation } = REFUS;
    const recu = suivre(http.post('/api/plans/plans/1/import-arborescence/import-data/', {}));
    backend.expectOne('/api/plans/plans/1/import-arborescence/import-data/')
      .flush(sansConfirmation, { status: 409, statusText: 'Conflict' });

    expect(dialog.open).not.toHaveBeenCalled();
    expect(recu.erreur?.status).toBe(409);
  });

  it('ne redemande pas une confirmation déjà donnée', () => {
    const recu = suivre(http.delete('/api/plans/operations/7/', { params: { effacer_suivi: '1' } }));
    backend.expectOne(r => r.url === '/api/plans/operations/7/').flush(REFUS, { status: 409, statusText: 'Conflict' });

    expect(dialog.open).not.toHaveBeenCalled();
    expect(recu.erreur?.status).toBe(409);
  });

  it('laisse passer les autres erreurs', () => {
    const recu = suivre(http.delete('/api/plans/operations/7/'));
    backend.expectOne('/api/plans/operations/7/').flush({ detail: 'Interdit' }, { status: 403, statusText: 'Forbidden' });

    expect(dialog.open).not.toHaveBeenCalled();
    expect(recu.erreur?.status).toBe(403);
  });
});
