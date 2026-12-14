/**
 * Tests unitaires pour InventaireFormComponent — protocoles multiples (#252).
 *
 * On teste la logique métier (FormArray, validators conditionnels par bloc,
 * sérialisation du payload) sans monter le composant complet : comme pour
 * OperationFormComponent, les dépendances de template sont trop nombreuses.
 */
import { TestBed } from '@angular/core/testing';
import { signal } from '@angular/core';
import { FormBuilder, FormControl } from '@angular/forms';
import { of } from 'rxjs';

import { InventaireFormComponent } from './inventaire-form.component';

/** Instancie le composant "à la main", avec le strict nécessaire au FormArray. */
function createComponentInstance(): InventaireFormComponent {
  const comp = Object.create(InventaireFormComponent.prototype) as InventaireFormComponent;

  (comp as any).fb = TestBed.inject(FormBuilder);
  (comp as any).translate = {
    instant: (key: string, params?: Record<string, unknown>) =>
      params ? `${key}:${JSON.stringify(params)}` : key,
  };
  // L'autocomplete CAMPanule est branché à chaque addProtocole().
  (comp as any).campanuleService = { autocomplete: () => of([]), getProtocole: () => of({}) };

  // `Object.create` n'exécute pas les initialiseurs de champs : on reproduit
  // les signaux et constantes utilisés par la logique testée.
  comp.campanuleSearchCtrls = [];
  (comp as any).campanuleSubs = [];
  (comp as any).campanuleResults = signal<any[]>([]);
  (comp as any).selectedCampanules = signal<any[]>([]);
  (comp as any).protocolesSoftLimit = 3;

  (comp as any).initForm();
  return comp;
}

describe('InventaireFormComponent — protocoles multiples (#252)', () => {
  let comp: InventaireFormComponent;

  beforeEach(() => {
    TestBed.configureTestingModule({});
    comp = createComponentInstance();
  });

  it('démarre avec un seul protocole (cas majoritaire)', () => {
    expect(comp.protocolesArray.length).toBe(1);
    expect(comp.campanuleSearchCtrls.length).toBe(1);
  });

  it('ajoute un protocole avec son propre état d\'autocomplete CAMPanule', () => {
    comp.addProtocole();

    expect(comp.protocolesArray.length).toBe(2);
    expect(comp.campanuleSearchCtrls.length).toBe(2);
    expect(comp.campanuleResults().length).toBe(2);
    expect(comp.selectedCampanules().length).toBe(2);
    // Les contrôles de recherche sont bien distincts.
    expect(comp.campanuleSearchCtrls[0]).not.toBe(comp.campanuleSearchCtrls[1]);
  });

  it('retire un protocole et son état associé', () => {
    comp.addProtocole();
    comp.protocolesArray.at(0).patchValue({ nom_protocole: 'Premier' });
    comp.protocolesArray.at(1).patchValue({ nom_protocole: 'Second' });

    comp.removeProtocole(0);

    expect(comp.protocolesArray.length).toBe(1);
    expect(comp.campanuleSearchCtrls.length).toBe(1);
    expect(comp.protocolesArray.at(0).get('nom_protocole')?.value).toBe('Second');
  });

  it('ne supprime jamais le dernier protocole', () => {
    comp.removeProtocole(0);
    expect(comp.protocolesArray.length).toBe(1);
  });

  it('applique les validators conditionnels bloc par bloc', () => {
    comp.addProtocole();
    // Bloc 0 : CAMPanule → cd_protocole_campanule requis.
    comp.protocolesArray.at(0).patchValue({ protocole_dans_campanule: true });
    // Bloc 1 : hors CAMPanule → cd_protocole_campanule non requis.
    comp.protocolesArray.at(1).patchValue({ protocole_dans_campanule: false });
    (comp as any).syncConditionalValidators();

    const bloc0 = comp.protocolesArray.at(0);
    const bloc1 = comp.protocolesArray.at(1);

    expect(bloc0.get('cd_protocole_campanule')?.hasError('required')).toBe(true);
    expect(bloc1.get('cd_protocole_campanule')?.hasError('required')).toBe(false);
    // #715 — nb ETP par cycle facultatif, comme dans la fiche action.
    expect(bloc0.get('nb_etp_cycle')?.hasError('required')).toBe(false);
    expect(bloc1.get('nb_etp_cycle')?.hasError('required')).toBe(false);
  });

  it('#715 — la fréquence reste facultative, comme dans la fiche action', () => {
    comp.protocolesArray.at(0).patchValue({ protocole_dans_campanule: false });
    (comp as any).syncConditionalValidators();

    expect(comp.form.get('frequence_nombre')?.hasError('required')).toBe(false);
    expect(comp.form.get('frequence_unite')?.hasError('required')).toBe(false);
  });

  it('sérialise chaque protocole, en joignant periode_suivi', () => {
    comp.addProtocole();
    comp.protocolesArray.at(0).patchValue({
      protocole_dans_campanule: true,
      protocole_campanule_nom: 'STOC-EPS',
      cd_protocole_campanule: 42,
      respect_protocole: true,
    });
    comp.protocolesArray.at(1).patchValue({
      protocole_dans_campanule: false,
      nom_protocole: 'IPA',
      nb_etp_cycle: 1.5,
      periode_suivi: ['AVRIL', 'MAI'],
    });

    const payloads = comp.protocolesArray.value.map((pv: any) =>
      (comp as any).buildProtocolePayload(pv),
    );

    expect(payloads).toHaveLength(2);
    expect(payloads[0]).toMatchObject({
      protocole_dans_campanule: true,
      protocole_campanule_nom: 'STOC-EPS',
      cd_protocole_campanule: 42,
      respect_protocole: true,
    });
    expect(payloads[1]).toMatchObject({
      protocole_dans_campanule: false,
      nom_protocole: 'IPA',
      nb_etp_cycle: 1.5,
      periode_suivi: 'AVRIL,MAI',
    });
  });

  it('n\'envoie pas url_documentation quand la documentation est absente', () => {
    comp.protocolesArray.at(0).patchValue({
      protocole_dans_campanule: false,
      documentation_disponible: false,
      url_documentation: 'https://exemple.fr/doc.pdf',
    });

    const payload = (comp as any).buildProtocolePayload(comp.protocolesArray.at(0).value);

    expect(payload['documentation_disponible']).toBe(false);
    expect(payload['url_documentation']).toBeUndefined();
  });

  it('affiche le nom du protocole en titre, sinon un libellé indexé', () => {
    comp.addProtocole();
    comp.protocolesArray.at(0).patchValue({ nom_protocole: 'Points d\'écoute' });

    expect(comp.protocoleTitle(0)).toBe('Points d\'écoute');
    expect(comp.protocoleTitle(1)).toContain('inventaires.form.protocoleIndex');
  });

  it('signale le dépassement du seuil de lisibilité au-delà de 3 protocoles', () => {
    expect(comp.showProtocolesSoftLimitHint).toBe(false);
    comp.addProtocole();
    comp.addProtocole();
    expect(comp.showProtocolesSoftLimitHint).toBe(false);
    comp.addProtocole();
    expect(comp.showProtocolesSoftLimitHint).toBe(true);
  });
});

// ---------------------------------------------------------------------------
// #715 — aligné sur la fiche d'une action de suivi (CS), qui saisit le même suivi
// ---------------------------------------------------------------------------

describe('InventaireFormComponent — aligné sur la fiche action (#715)', () => {
  let comp: InventaireFormComponent;
  let sent: any;

  const CS8 = { id_nomenclature: 8, cd_nomenclature: 'CS8', label: 'Inventaire de la faune' } as any;

  /** Suivi tel que créé depuis une action : ni date, ni fréquence, ni « intégré au plan ». */
  const suiviVenuDUneAction = {
    id_suivi_inventaire: 5,
    intitule: 'Suivi des chiroptères',
    id_type_action: 8,
    objectif_principal: 'OBJ_ETAT_CONSERVATION',
    objectif_secondaire: 'OBJ_INVENTAIRE_INITIAL',
    cibles_principales: 'HABITATS_VEGETATIONS',
    habitat_ref: 'Prairies humides',
    habitats: [{ cd_hab: '1234', lb_hab_fr: 'Prairies humides', lb_code: 'E3.4', lb_typo: 'EUNIS' }],
    actif: true,
    protocoles: [
      { protocole_dans_campanule: true, cd_protocole_campanule: 42, protocole_campanule_nom: 'STOC' },
    ],
  } as any;

  beforeEach(() => {
    TestBed.configureTestingModule({});
    comp = createComponentInstance();
    sent = null;
    (comp as any).typeActionSearchCtrl = new FormControl('');
    (comp as any).typeActionCSOptions = signal([CS8]);
    (comp as any).selectedTypeAction = signal(null);
    (comp as any).displayTypeActionFn = (o: any) => o?.label ?? '';
    (comp as any).isLoading = signal(false);
    (comp as any).errorMessage = signal(null);
    (comp as any).isEditMode = signal(true);
    (comp as any).suiviId = signal(5);
    // #858 — en modification, l'enregistrement exige le suivi lu.
    (comp as any).existingSuivi = signal(suiviVenuDUneAction);
    (comp as any).chargementEchoue = signal(false);
    (comp as any).elRef = { nativeElement: { querySelectorAll: () => [], querySelector: () => null } };
    (comp as any).snackBar = { open: jest.fn() };
    (comp as any).router = { navigate: jest.fn() };
    (comp as any).inventaireService = {
      updateInventaire: (_id: number, payload: any) => { sent = payload; return of({ id_suivi_inventaire: 5 }); },
      createInventaire: (payload: any) => { sent = payload; return of({ id_suivi_inventaire: 6 }); },
    };
    comp.taxonItems = [];
    comp.habitatItems = [];
    (comp as any).syncConditionalValidators();
    (comp as any).populateForm(suiviVenuDUneAction);
  });

  it('se réenregistre sans exiger ce que la fiche action ne demande pas', () => {
    comp.save();
    expect(comp.form.valid).toBe(true);
    expect(sent).not.toBeNull();
  });

  it('conserve le type d\'action à l\'enregistrement', () => {
    comp.save();
    expect(sent.id_type_action).toBe(8);
  });

  it('rend le type d\'action obligatoire (#588)', () => {
    comp.form.get('id_type_action')?.setValue(null);
    expect(comp.form.get('id_type_action')?.hasError('required')).toBe(true);
  });

  it('ne rend pas « Respectez-vous strictement le protocole ? » obligatoire (#561)', () => {
    expect(comp.protocolesArray.at(0).get('respect_protocole')?.hasError('required')).toBe(false);
  });

  it('lit les habitats structurés et les renvoie dans les deux champs', () => {
    expect(comp.habitatItems[0]).toMatchObject({ cd_hab: '1234', lb_code: 'E3.4' });
    comp.save();
    expect(sent.habitats).toEqual([expect.objectContaining({ cd_hab: '1234', lb_hab_fr: 'Prairies humides' })]);
    expect(sent.habitat_ref).toBe('Prairies humides');
  });

  it('efface un champ vidé', () => {
    comp.form.patchValue({ objectif_secondaire: '' });
    comp.habitatItems = [];
    comp.save();
    expect(sent.objectif_secondaire).toBe('');
    expect(sent.habitats).toEqual([]);
    expect(sent.habitat_ref).toBe('');
    expect(sent.commentaires).toBe('');
  });
});

describe('InventaireFormComponent — chargement en échec (#858)', () => {
  function instance(reponse: any) {
    const comp = Object.create(InventaireFormComponent.prototype) as InventaireFormComponent;
    const inventaireService = {
      getInventaire: jest.fn(() => reponse),
      updateInventaire: jest.fn(() => of({})),
      createInventaire: jest.fn(() => of({})),
    };
    (comp as any).inventaireService = inventaireService;
    (comp as any).translate = { instant: (k: string) => k };
    (comp as any).isEditMode = signal(true);
    (comp as any).suiviId = signal(7);
    (comp as any).existingSuivi = signal(null);
    (comp as any).isLoading = signal(false);
    (comp as any).isLoadingData = signal(true);
    (comp as any).chargementEchoue = signal(false);
    (comp as any).errorMessage = signal<string | null>(null);
    (comp as any).populateForm = jest.fn();
    (comp as any).form = { invalid: false, value: {} };
    return { comp, inventaireService };
  }

  it("une lecture en échec ne montre pas de formulaire et « Enregistrer » n'envoie rien", () => {
    const { throwError } = require('rxjs');
    const { comp, inventaireService } = instance(throwError(() => ({ status: 500 })));

    (comp as any).loadSuivi(7);
    comp.save();

    expect((comp as any).chargementEchoue()).toBe(true);
    expect(inventaireService.updateInventaire).not.toHaveBeenCalled();
  });

  it('« Réessayer » relit le suivi', () => {
    const { throwError } = require('rxjs');
    const { comp, inventaireService } = instance(throwError(() => ({ status: 500 })));
    (comp as any).loadSuivi(7);
    inventaireService.getInventaire.mockReturnValue(of({ id_suivi: 7 }));

    (comp as any).reessayerChargement();

    expect((comp as any).chargementEchoue()).toBe(false);
    expect((comp as any).existingSuivi()).toEqual({ id_suivi: 7 });
  });
});

describe('InventaireFormComponent — « Tout sélectionner » de la période de suivi (#958)', () => {
  let comp: InventaireFormComponent;
  const MOIS = ['JANVIER', 'FEVRIER', 'MARS', 'AVRIL', 'MAI', 'JUIN', 'JUILLET',
    'AOUT', 'SEPTEMBRE', 'OCTOBRE', 'NOVEMBRE', 'DECEMBRE'];

  /** Ce que la liste renvoie après un clic : les mois cochés, plus l'option « tout » si on l'a cliquée. */
  function choisir(index: number, valeurs: string[]): void {
    comp.protocoleGroup(index).get('periode_suivi')!.setValue(valeurs);
    comp.onPeriodeSuiviChange(index, valeurs);
  }

  beforeEach(() => {
    TestBed.configureTestingModule({});
    comp = createComponentInstance();
    (comp as any).periodeSuiviOptions = signal(MOIS.map((m, i) => ({ id_nomenclature: i, mnemonique: m, label: m })));
  });

  it('coche les douze mois, sans enregistrer l\'option « tout »', () => {
    choisir(0, ['AVRIL', comp.TOUS_LES_MOIS]);

    expect(comp.protocoleGroup(0).get('periode_suivi')!.value).toEqual(MOIS);
    expect(comp.tousMoisCoches(0)).toBe(true);
  });

  it('décoche tout quand les douze mois étaient déjà cochés', () => {
    choisir(0, [...MOIS, comp.TOUS_LES_MOIS]);

    expect(comp.protocoleGroup(0).get('periode_suivi')!.value).toEqual([]);
    expect(comp.tousMoisCoches(0)).toBe(false);
  });

  it('laisse un choix de mois ordinaire tel quel, et ne touche pas aux autres protocoles', () => {
    comp.addProtocole();
    choisir(1, ['MAI']);
    choisir(0, [comp.TOUS_LES_MOIS]);

    expect(comp.protocoleGroup(1).get('periode_suivi')!.value).toEqual(['MAI']);
    expect(comp.tousMoisCoches(1)).toBe(false);
  });
});
