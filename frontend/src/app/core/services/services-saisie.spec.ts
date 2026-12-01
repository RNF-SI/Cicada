import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { Observable } from 'rxjs';

import { RealisationService } from './realisation.service';
import { RhService } from './rh.service';
import { InventaireService } from './inventaire.service';
import { PlanificationAnnuelleService } from './planification-annuelle.service';
import { ReferentielActionsService } from './referentiel-actions.service';

/**
 * #870 — Services de saisie : adresse, méthode et charge utile de chaque
 * écriture. Une adresse qui dérive (renommage côté serveur) ferait échouer la
 * saisie sans que les tests des composants, qui simulent ces services, le
 * voient.
 */
type Cas = [string, (s: any) => Observable<unknown>, string, string, unknown];

const CAS: Array<[any, Cas[]]> = [
  [RealisationService, [
    ['upsert', (s) => s.upsert({ id_operation_annee: 3, niveau: 2 }), 'POST', '/api/plans/realisations/upsert/', { id_operation_annee: 3, niveau: 2 }],
    ['patch', (s) => s.patch(9, { commentaire: 'x' }), 'PATCH', '/api/plans/realisations/9/', { commentaire: 'x' }],
    ['effacer', (s) => s.effacer(3), 'POST', '/api/plans/realisations/effacer/', { id_operation_annee: 3 }],
    ['delete', (s) => s.delete(9), 'DELETE', '/api/plans/realisations/9/', null],
    ['upsertOrganisme', (s) => s.upsertOrganisme({ id_operation_annee_organisme: 4, budget_realise: '10' }), 'POST',
      '/api/plans/realisations-organismes/upsert/', { id_operation_annee_organisme: 4, budget_realise: '10' }],
    ['patchOrganisme', (s) => s.patchOrganisme(5, { budget_realise: '20' }), 'PATCH',
      '/api/plans/realisations-organismes/5/', { budget_realise: '20' }],
  ]],
  [RhService, [
    ['createFonction', (s) => s.createFonction('Garde', false, 'benevole', 7), 'POST', '/api/plans/fonctions/',
      { libelle: 'Garde', finance_par_defaut: false, type_poste: 'benevole', id_pg: 7 }],
    ['updateFonction', (s) => s.updateFonction(2, { libelle: 'Agent' }), 'PATCH', '/api/plans/fonctions/2/', { libelle: 'Agent' }],
    ['deleteFonction', (s) => s.deleteFonction(2), 'DELETE', '/api/plans/fonctions/2/', null],
    ['createPoste', (s) => s.createPoste({ id_pg: 7, nombre: 2 }), 'POST', '/api/plans/postes/', { id_pg: 7, nombre: 2 }],
    ['updatePoste', (s) => s.updatePoste(3, { nombre: 1 }), 'PATCH', '/api/plans/postes/3/', { nombre: 1 }],
    ['deletePoste', (s) => s.deletePoste(3), 'DELETE', '/api/plans/postes/3/', null],
    ['createFinanceur', (s) => s.createFinanceur({ id_pg: 7, nom: 'Région' }), 'POST', '/api/plans/financeurs/', { id_pg: 7, nom: 'Région' }],
    ['updateFinanceur', (s) => s.updateFinanceur(4, { nom: 'Département' }), 'PATCH', '/api/plans/financeurs/4/', { nom: 'Département' }],
    ['deleteFinanceur', (s) => s.deleteFinanceur(4), 'DELETE', '/api/plans/financeurs/4/', null],
  ]],
  [InventaireService, [
    ['createInventaire', (s) => s.createInventaire({ intitule: 'Suivi' }), 'POST', '/api/inventaires/suivis/', { intitule: 'Suivi' }],
    ['updateInventaire', (s) => s.updateInventaire(6, { intitule: 'Suivi 2' }), 'PATCH', '/api/inventaires/suivis/6/', { intitule: 'Suivi 2' }],
    ['deleteInventaire', (s) => s.deleteInventaire(6), 'DELETE', '/api/inventaires/suivis/6/', null],
  ]],
  [PlanificationAnnuelleService, [
    ['enregistrer', (s) => s.enregistrer(11, 2026, { statut: 'planifiee' }), 'PUT',
      '/api/plans/planification-annuelle/operation/11/2026/', { statut: 'planifiee' }],
    ['revenirAuPlan', (s) => s.revenirAuPlan(11, 2026), 'DELETE', '/api/plans/planification-annuelle/operation/11/2026/', null],
    ['convertir', (s) => s.convertir(11, 2026, { statut: 'planifiee' }, { declinaison_par_poste: true }), 'POST',
      '/api/plans/planification-annuelle/operation/11/2026/reglages/',
      { contenu: { statut: 'planifiee' }, reglages: { declinaison_par_poste: true } }],
    ['reporter', (s) => s.reporter(11, 2026, { annee_report: 2027, partiel: true, apercu: false }), 'POST',
      '/api/plans/planification-annuelle/operation/11/2026/report/', { annee_report: 2027, partiel: true, apercu: false }],
  ]],
  [ReferentielActionsService, [
    ['actualiserType', (s) => s.actualiserType(12, 40, 39), 'POST', '/api/plans/operations/12/actualiser-type/',
      { id_type_action: 40, type_attendu: 39 }],
    ['actualiserElement', (s) => s.actualiserElement(8, '201', '101'), 'POST', '/api/plans/referentiels/objets/8/actualiser/',
      { code: '201', attendu: '101' }],
    ['accepterPropositionsReferentiel', (s) => s.accepterPropositionsReferentiel('TAXREF', 7), 'POST',
      '/api/plans/referentiels/accepter-propositions/', { referentiel: 'TAXREF', plan: 7 }],
    ['simulerAdmin', (s) => s.simulerAdmin('TAXREF', 'v19'), 'POST', '/api/plans/referentiels/admin/TAXREF/simuler/', { version: 'v19' }],
    ['passageAdmin', (s) => s.passageAdmin('TAXREF', 'appliquer', 'v19', true), 'POST',
      '/api/plans/referentiels/admin/TAXREF/appliquer/', { version: 'v19', sans_email: true }],
    ['accepterPropositions', (s) => s.accepterPropositions(7), 'POST', '/api/plans/referentiel-actions/accepter-propositions/', { plan: 7 }],
  ]],
];

describe('Services de saisie : écritures (#870)', () => {
  let backend: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
    backend = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    // Les écritures des référentiels relisent le compteur du bandeau.
    backend.match('/api/plans/referentiel-actions/a-actualiser/compte/').forEach((r) => r.flush({ total: 0 }));
    backend.verify();
  });

  for (const [classe, cas] of CAS) {
    for (const [nom, appel, methode, adresse, corps] of cas) {
      it(`${classe.name}.${nom} → ${methode} ${adresse}`, () => {
        const service = TestBed.inject(classe);
        appel(service).subscribe({ error: () => undefined });
        const req = backend.expectOne((r) => r.url === adresse && r.method === methode);
        if (corps !== null) expect(req.request.body).toEqual(corps);
        req.flush(methode === 'DELETE' ? null : {});
      });
    }
  }
});
