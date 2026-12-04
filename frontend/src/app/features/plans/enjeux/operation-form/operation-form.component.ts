/**
 * Page dédiée formulaire opération (action) - création + édition.
 * Conforme au Figma node-id=154-10720.
 *
 * Refactorisé pour utiliser OperationAnnee[] (table relationnelle)
 * au lieu de JSONField programmation_annuelle/programmation_mensuelle.
 */
import { AvecSaisieNonEnregistree, InstantaneSaisie, avertirAvantFermeture } from '../../../../shared/utils/saisie-non-enregistree';
import { Component, OnInit, inject, signal, computed, effect, ElementRef, DestroyRef, ChangeDetectionStrategy } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { CommonModule, Location } from '@angular/common';
import { HttpErrorResponse } from '@angular/common/http';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { FormArray, FormBuilder, FormControl, FormGroup, Validators, ReactiveFormsModule, FormsModule } from '@angular/forms';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatButtonModule } from '@angular/material/button';
import { MatButtonToggleModule } from '@angular/material/button-toggle';
import { MatSelectModule } from '@angular/material/select';
import { MatRadioModule } from '@angular/material/radio';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatDatepickerModule } from '@angular/material/datepicker';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { MatAutocompleteModule } from '@angular/material/autocomplete';
import { ReferentielActionsService } from '../../../../core/services/referentiel-actions.service';
import { MatDialogModule, MatDialog } from '@angular/material/dialog';
import { MatTooltipModule } from '@angular/material/tooltip';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { EMPTY, forkJoin, of, Observable, Subject } from 'rxjs';
import { debounceTime, distinctUntilChanged, filter, switchMap, groupBy, mergeMap, catchError } from 'rxjs/operators';

import { HeaderComponent } from '../../../../shared/components/header/header.component';
import { ReferenceItemListComponent } from '../../../../shared/components/reference-item-list/reference-item-list.component';
import { CheckboxComponent } from '../../../../shared/components/checkbox/checkbox.component';
import { TagComponent } from '../../../../shared/components/tag/tag.component';
import { EmpriseEditorComponent } from '../../../../shared/components/emprise-editor/emprise-editor.component';
import { AccordionComponent } from '../../../../shared/components/accordion/accordion.component';
import { FormFieldComponent } from '../../../../shared/components/form-field/form-field.component';
import { MetriqueFormComponent } from '../../../../shared/components/metrique-form/metrique-form.component';
import { EnjeuService } from '../../../../core/services/enjeu.service';
import { AdminService } from '../../../../core/services/admin.service';
import { RhService } from '../../../../core/services/rh.service';
import { Financeur, Poste, CategorieDepense } from '../../../../core/models/rh.model';
import { InventaireService } from '../../../../core/services/inventaire.service';
import { ReorderService, OperationCodePreviewParams } from '../../../../core/services/reorder.service';
import { SuiviInventaireDetail } from '../../../../core/models/inventaire.model';
import { Operation, OperationCreatePayload, OperationStatut, OperationAnnee, OperationAnneeOrganisme, FinanceOperation, FinanceursBilan, SuiviInventaire, TaxonRef, HabitatRef, GeologieRef, MetriqueFormData, MetriqueRef, Enjeu, Protocole } from '../../../../core/models/enjeu.model';
import { PlanSite, PlanSiteOrganisme } from '../../../../core/models/admin.model';
import { ProtocoleCampanuleDialogComponent } from '../../../../shared/components/modals/protocole-campanule-dialog/protocole-campanule-dialog.component';
import { FrequencyApplyDialogComponent, FrequencyApplyDialogResult } from '../../../../shared/components/modals/frequency-apply-dialog/frequency-apply-dialog.component';

import {
  NomenclatureOption,
  NomenclatureGroup,
  buildNomenclatureGroups,
  precisionsTrouvees,
  getNomenclatureDepth,
  displayNomenclatureFn,
} from '../../../../shared/utils/nomenclature-autocomplete.utils';
import { serializeTaxonRefs, parseTaxonRefs } from '../../../../shared/utils/taxon-ref.utils';
import { parseSuiviHabitats, serializeSuiviHabitats } from '../../../../shared/utils/suivi-habitats.utils';
import { protocolesDepuisAction, ProtocoleSaisiParAction } from '../../../../shared/utils/suivi-protocoles.utils';
import { ProtocoleActionComponent } from './protocole-action/protocole-action.component';
import { rhModeFor, salaryIsComputed, salaryOptionAvailable } from '../../../../shared/utils/operation-budget';
import { ConfirmDialogComponent } from '../../../../shared/components/confirm-dialog/confirm-dialog.component';
import {
  blankMetriqueFormData,
  metriqueRefToFormData,
  buildMetriqueGridFields,
} from '../../../../shared/utils/metrique-form.util';
import { posteDisplayLabel, posteDisplayLabelById } from '../../../../shared/utils/poste-label';
import { planEndYear } from '../../../../shared/utils/plan-periode';
import { dateLocaleISO, dateDepuisISO } from '../../../../shared/utils/dates.utils';
import { ouvrirSiSuppressionRefusee } from '../../../../shared/components/modals/suppression-refusee-dialog/suppression-refusee-dialog.component';
import { messageErreur } from '../../../../shared/utils/erreur-api';
import { toutesLesPages } from '../../../../shared/utils/toutes-les-pages';

/** Option de type de métrique brute (nomenclature TYPE_METRIQUE). */
type TypeMetriqueNomenclature = { id_nomenclature: number; mnemonique?: string; label: string };

/** Modes de ventilation (#600), incluant les modes « + type de poste ». */
type VentilationMode =
  | 'none' | 'by_org' | 'by_type' | 'by_org_type'
  | 'by_type_poste' | 'by_org_type_poste';

/** Cellule budget d'un organisme/année : budgets + coûts additionnels (#600). */
interface OrgBudgetCell {
  fonct: number | null;
  invest: number | null;
  etp: number | null;
  // Coût salarial SAISI (mode « saisie manuelle du coût salarial », #600).
  coutSalarial: number | null;
  coutSalarialInvest: number | null;
  coutStage: number | null;
  // Coûts de FONCTIONNEMENT (variante historique).
  coutPresta: number | null;
  autreCout: number | null;
  autreComment: string;
  // #602 — coûts d'INVESTISSEMENT (mode « par organisme + type budget + type poste »).
  coutPrestaInvest: number | null;
  autreCoutInvest: number | null;
  autreCommentInvest: string;
}

/**
 * #452 — Types de métrique proposés pour un indicateur de réponse en saisie SIMPLE
 * (case « grille de scoring » décochée) : uniquement « Chiffrée » (CHIFFRE) et
 * « Textuelle » (TEXTE). « Pas de réponse » est l'option vide du select ; le type
 * « Intervalle numérique » (NUMERIQUE) est réservé au mode grille.
 */
export function buildResponseTypeOptions(
  opts: TypeMetriqueNomenclature[],
  translate: (key: string) => string,
): { id: number; label: string }[] {
  const out: { id: number; label: string }[] = [];
  const chiffre = opts.find(o => o.mnemonique === 'CHIFFRE');
  if (chiffre) out.push({ id: chiffre.id_nomenclature, label: translate('enjeux.operations.metriqueTypeChiffree') });
  const texte = opts.find(o => o.mnemonique === 'TEXTE');
  if (texte) out.push({ id: texte.id_nomenclature, label: translate('enjeux.operations.metriqueTypeTextuelle') });
  return out;
}

/**
 * #452 — Types proposés à l'éditeur de grille embarqué (case cochée) : tous les
 * types sauf INDETERMINE (Intervalle numérique, Chiffre, Texte).
 */
export function buildGridTypeMetriqueOptions(
  opts: TypeMetriqueNomenclature[],
): { id_nomenclature: number; mnemonique: string; label: string }[] {
  return opts
    .filter(o => o.mnemonique !== 'INDETERMINE')
    .map(o => ({ id_nomenclature: o.id_nomenclature, mnemonique: o.mnemonique || '', label: o.label }));
}

@Component({
  selector: 'app-operation-form',
  standalone: true,
  imports: [
    TagComponent,
    CommonModule,
    ProtocoleActionComponent,
    RouterLink,
    ReactiveFormsModule,
    FormsModule,
    MatFormFieldModule,
    MatInputModule,
    MatButtonModule,
    MatButtonToggleModule,
    MatSelectModule,
    CheckboxComponent,
    MatRadioModule,
    MatProgressSpinnerModule,
    MatDatepickerModule,
    MatSnackBarModule,
    MatAutocompleteModule,
    MatDialogModule,
    MatTooltipModule,
    TranslateModule,
    HeaderComponent,
    ReferenceItemListComponent,
    AccordionComponent,
    FormFieldComponent,
    EmpriseEditorComponent,
    MetriqueFormComponent,
  ],
  templateUrl: './operation-form.component.html',
  changeDetection: ChangeDetectionStrategy.Eager,
  styleUrl: './operation-form.component.scss'
})
export class OperationFormComponent implements OnInit, AvecSaisieNonEnregistree {
  private readonly elRef = inject(ElementRef);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly destroyRef = inject(DestroyRef);
  private readonly location = inject(Location);
  private readonly fb = inject(FormBuilder);
  private readonly enjeuService = inject(EnjeuService);
  private readonly adminService = inject(AdminService);
  private readonly rhService = inject(RhService);
  private readonly inventaireService = inject(InventaireService);
  private readonly reorderService = inject(ReorderService);
  private readonly translate = inject(TranslateService);
  /** #855 — contenu de la fiche tel qu'enregistré (chargement ou dernier enregistrement). */
  private saisieDeReference = new InstantaneSaisie();
  // #855 — fermeture de l'onglet ou F5 avec une saisie en cours.
  private readonly _avertir = avertirAvantFermeture(() => this.aDesModificationsNonEnregistrees());
  private readonly snackBar = inject(MatSnackBar);
  private readonly dialog = inject(MatDialog);
  private readonly referentielActions = inject(ReferentielActionsService);

  form!: FormGroup;
  isLoading = signal(false);
  isLoadingData = signal(true);
  /** #858 — l'action à modifier n'a pas pu être lue : aucun formulaire, rien
   *  d'enregistrable (un formulaire vide écrasait l'action). */
  chargementEchoue = signal(false);
  errorMessage = signal<string | null>(null);

  planId = signal<number | null>(null);
  planSlug = signal<string | null>(null);
  planNom = signal<string>('');
  operationId = signal<number | null>(null);
  isEditMode = signal(false);
  /** Mode lecture seule : la route `operations/:id` (sans /modifier) définit data.readOnly = true */
  isReadOnly = signal(false);
  existingOperation = signal<Operation | null>(null);

  /** Indicateurs de réponse rattachés à l'action : seulement les métriques dont
   * l'indicateur est de type REPONSE (les métriques associées état/pression
   * s'affichent dans la section « Métriques associées », pas ici). */
  responseIndicators = computed(() =>
    (this.existingOperation()?.metriques || []).filter(m => m.indicateur_type === 'REPONSE')
  );

  /** Indicateurs de réponse saisis avant l'enregistrement (création d'action) :
   * conservés en mémoire puis créés côté serveur à la sauvegarde de l'action. */
  pendingResponseIndicators: {
    nom_indicateur: string;
    nom_metrique: string;
    type_metrique_id: number | null;
    valeur_cible: string;
    // #452 — format (id nomenclature) + grille en mémoire (éditée avant l'enregistrement
    // de l'action) ; envoyés au backend à la création.
    format_metrique_id: number | null;
    formData?: MetriqueFormData;
  }[] = [];

  /** #452 — Passe à `true` quand on tente de valider l'action avec un indicateur
   *  de réponse sans intitulé : déclenche l'affichage de l'erreur sous les champs
   *  « Intitulé de l'indicateur de réponse » concernés. */
  showResponseTitleErrors = signal(false);

  /** #452 — Un intitulé d'indicateur de réponse est « manquant » s'il est vide
   *  OU s'il est resté le nom par défaut (« Nouvel indicateur de réponse ») : on
   *  force l'utilisateur à saisir un vrai intitulé avant de valider l'action. */
  private isBlankResponseTitle(nom: string | null | undefined): boolean {
    const v = (nom || '').trim();
    return !v || v === this.translate.instant('enjeux.operations.newIndicatorDefault');
  }

  /** #452 — Vrai si un indicateur de réponse (enregistré ou en attente) n'a pas
   *  d'intitulé valide. L'intitulé est obligatoire pour valider l'action. */
  hasMissingResponseTitle(): boolean {
    return this.responseIndicators().some(m => this.isBlankResponseTitle(m.indicateur_nom))
      || this.pendingResponseIndicators.some(pi => this.isBlankResponseTitle(pi.nom_indicateur));
  }

  /** #452 — Message d'erreur à afficher sous un champ « Intitulé de l'indicateur
   *  de réponse » (null si pas d'erreur ou validation pas encore tentée). */
  responseTitleError(nom: string | null | undefined): string | null {
    return this.showResponseTitleErrors() && this.isBlankResponseTitle(nom)
      ? this.translate.instant('enjeux.operations.indicateurReponseTitleError')
      : null;
  }

  /** Emprise spatiale en cours d'édition (#342). undefined = inchangée. */
  pendingEmprise = signal<any | undefined>(undefined);
  /** Emprise à afficher : modif locale en priorité, sinon valeur serveur. */
  empriseGeom = computed<any>(() => {
    const pending = this.pendingEmprise();
    if (pending !== undefined) return pending;
    return this.existingOperation()?.geom_geojson ?? null;
  });

  /** #410 — « l'emprise de l'action correspond à l'emprise du/des site(s) ».
   *  Quand coché, l'emprise est calculée depuis les sites sélectionnés et le
   *  dessin manuel est désactivé. */
  useSiteEmprise = signal(false);
  /** #733 — emprise en cours au moment de cocher la case, rétablie au décochage
   *  (`geom` undefined = valeur serveur). null = aucune emprise antérieure connue
   *  (case relue cochée) : décocher vide alors la carte. */
  private empriseAvantSites: { geom: any } | null = null;
  isComputingSiteEmprise = signal(false);

  /** #410 — nombre de sites cochés (réactif via selectedSiteIdsVersion). */
  selectedSitesCount = computed<number>(() => {
    this.selectedSiteIdsVersion();
    return Object.values(this.selectedSiteIds).filter(Boolean).length;
  });
  /** Types de métrique disponibles (TYPE_METRIQUE nomenclature). */
  typeMetriqueOptions = signal<{ id_nomenclature: number; mnemonique?: string; label: string }[]>([]);

  /** #347/réponse — Pour les indicateurs de réponse en saisie SIMPLE (sans grille),
   * le type de métrique se limite à « Pas de réponse » (option vide), « Chiffrée »
   * (CHIFFRE) ou « Textuelle » (TEXTE). Le type « Intervalle numérique » (NUMERIQUE)
   * n'est proposé qu'en mode grille (#452 — cf. retour de test) via
   * {@link gridTypeMetriqueOptions}. Logique pure extraite dans
   * {@link buildResponseTypeOptions} pour la testabilité. */
  responseTypeOptions = computed<{ id: number; label: string }[]>(() =>
    buildResponseTypeOptions(this.typeMetriqueOptions(), (k) => this.translate.instant(k)),
  );

  /** #452 — Formats de métrique (SIMPLE / GRILLE) chargés depuis la nomenclature. */
  formatMetriqueOptions = signal<{ id_nomenclature: number; mnemonique?: string; label: string }[]>([]);

  /** Liste de types proposée à l'éditeur de grille embarqué : on exclut INDETERMINE.
   *  Logique pure extraite dans {@link buildGridTypeMetriqueOptions}. */
  gridTypeMetriqueOptions = computed<{ id_nomenclature: number; mnemonique: string; label: string }[]>(() =>
    buildGridTypeMetriqueOptions(this.typeMetriqueOptions()),
  );

  private formatId(mnemonique: 'SIMPLE' | 'GRILLE'): number | null {
    return this.formatMetriqueOptions().find(o => o.mnemonique === mnemonique)?.id_nomenclature ?? null;
  }
  /** Vrai si le format (id nomenclature) correspond à GRILLE. */
  isGrilleFormat(formatId: number | null | undefined): boolean {
    if (formatId == null) return false;
    return this.formatMetriqueOptions().find(o => o.id_nomenclature === formatId)?.mnemonique === 'GRILLE';
  }
  /** Vrai si une métrique de réponse (sauvegardée) est en format GRILLE. */
  isResponseGrille(ref: MetriqueRef): boolean {
    return (ref.format_metrique_mnemonique || '') === 'GRILLE';
  }

  /** #452 — MetriqueFormData (éditeur de grille) par métrique de réponse sauvegardée,
   *  construit à la demande et mémoïsé (clé = id_metrique). */
  private responseFormDataMap = new Map<number, MetriqueFormData>();
  /** Émetteur d'auto-sauvegarde débouncée de la grille (action déjà enregistrée). */
  private gridSave$ = new Subject<{ metriqueId: number; data: MetriqueFormData }>();

  /** Aide « comment remplir un indicateur de réponse » : 3 exemples affichés
   *  au survol (tooltip multi-ligne) pour ne pas alourdir le formulaire. */
  get reponseExamplesTooltip(): string {
    return [
      this.translate.instant('enjeux.operations.reponseExample1'),
      this.translate.instant('enjeux.operations.reponseExample2'),
      this.translate.instant('enjeux.operations.reponseExample3'),
    ].join('\n\n');
  }

  // Query params
  prelinkedMetriqueId = signal<number | null>(null);
  // #1 — Liste de métriques à pré-lier quand l'action est créée au niveau
  // indicateur. Supersede `prelinkedMetriqueId` (qui reste utilisé pour
  // l'auto-scroll et la rétrocompatibilité avec les liens single-metric).
  prelinkedMetriqueIds = signal<number[]>([]);
  // #367 — indicateur de rattachement direct (action créée sans métrique).
  prelinkedIndicateurId = signal<number | null>(null);
  returnEnjeuSlug = signal<string | null>(null);
  // #398 — onglet d'origine (« olt » ou « operations ») pour y revenir après
  // création. Sans ça, une action créée depuis l'onglet OLT renvoyait vers
  // l'onglet Opérations (où une action sans métrique n'apparaît pas).
  returnTab = signal<string | null>(null);

  // Nomenclatures
  typeActionOptions = signal<NomenclatureOption[]>([]);
  prioriteOptions = signal<{ id_nomenclature: number; mnemonique: string; label: string }[]>([]);

  // Type d'action autocomplete
  typeActionSearchCtrl = new FormControl('');
  typeActionGroups = computed<NomenclatureGroup[]>(() => {
    return this.buildActionGroups(this.typeActionOptions(), this.typeActionSearchText());
  });
  typeActionSearchText = signal('');
  selectedTypeAction = signal<NomenclatureOption | null>(null);

  /** #792 — types d'action complémentaires (le principal reste `selectedTypeAction`). */
  typesComplementaires = signal<NomenclatureOption[]>([]);
  typeComplementaireSearchCtrl = new FormControl<string | NomenclatureOption>('');
  typeComplementaireSearchText = signal('');
  /** Types proposés en complément : ni le principal, ni ceux déjà choisis. */
  typeComplementaireGroups = computed<NomenclatureGroup[]>(() => {
    const exclus = new Set<number | undefined>([
      this.selectedTypeAction()?.id_nomenclature,
      ...this.typesComplementaires().map(t => t.id_nomenclature),
    ]);
    return this.buildActionGroups(
      this.typeActionOptions().filter(o => !exclus.has(o.id_nomenclature)),
      this.typeComplementaireSearchText(),
    );
  });

  /**
   * #792 (Q3 → a) — type CS qui fait porter un suivi à l'action : le principal
   * s'il est CS, sinon le premier type complémentaire CS.
   */
  typeDeSuivi = computed<NomenclatureOption | null>(() =>
    [this.selectedTypeAction(), ...this.typesComplementaires()]
      .find(t => !!t && (t.cd_nomenclature || t.mnemonique || '').startsWith('CS')) ?? null,
  );

  /** Vrai si un des types d'action est un code CS (Connaissance et Suivi, #792). */
  isCSAction = computed(() => this.typeDeSuivi() !== null);

  /** #792 — un type complémentaire d'une version antérieure du référentiel. */
  estTypeAncien(t: NomenclatureOption): boolean {
    const actifs = this.typeActionOptions();
    return actifs.length > 0 && !actifs.some(o => o.id_nomenclature === t.id_nomenclature);
  }

  // #228 — Catégorie d'action réserve (CT88, 9 entrées avec code 2 lettres).
  categorieActionReserveOptions = signal<NomenclatureOption[]>([]);
  categorieActionReserveCtrl = new FormControl<number | null>(null);
  /** #788 — catégorie posée par `preremplirCategorieReserve()` (null sinon). */
  private categorieReserveAuto: number | null = null;

  /**
   * #486 — Valeur du contrôle reflétée en signal. Sans cela, les `computed`
   * qui dérivent le code (`previewCode`, `codePreviewParams`) ne se
   * recalculent pas quand l'utilisateur change la catégorie : Angular ne
   * pistant que les signaux, `categorieActionReserveCtrl.value` lu dans un
   * computed n'est jamais une dépendance.
   */
  private categorieActionReserveSig = signal<number | null>(null);

  /**
   * Préfixe 2 lettres calculé côté UI pour aperçu immédiat — priorité
   * à la catégorie d'action réserve, sinon lettres de tête du type d'action.
   * Le code complet (avec rang) vient du backend, cf. `resolvedCode` (#486).
   */
  previewCode = computed<string | null>(() => {
    const catId = this.categorieActionReserveSig();
    if (catId != null) {
      const cat = this.categorieActionReserveOptions().find(c => c.id_nomenclature === catId);
      if (cat?.cd_nomenclature) {
        return cat.cd_nomenclature.substring(0, 2).toUpperCase();
      }
    }
    const ta = this.selectedTypeAction();
    if (ta) {
      const code = ta.cd_nomenclature || ta.mnemonique || '';
      let letters = '';
      for (const ch of code) {
        if (/[A-Za-z]/.test(ch)) letters += ch; else break;
      }
      if (letters) return letters.substring(0, 2).toUpperCase();
    }
    return null;
  });

  // ===========================================================================
  // #486 — Code complet affiché AVANT enregistrement
  // ===========================================================================
  // `previewCode` ne donne que le préfixe (calculable localement). Le rang, lui,
  // dépend du parcours de tout l'arbre du plan et des numéros réservés
  // manuellement (#485) : il est demandé au backend, qui rejoue le calcul sur
  // les valeurs du formulaire sans rien persister.

  /** Numéro fixé saisi, reflété en signal pour alimenter l'aperçu. */
  private numeroManuelSig = signal<number | null>(null);

  /** Code complet renvoyé par le backend (`CS3`), null tant qu'inconnu. */
  resolvedCode = signal<string | null>(null);
  codePreviewLoading = signal(false);

  /** Déclencheur debouncé des appels d'aperçu. */
  private codePreview$ = new Subject<OperationCodePreviewParams>();

  /**
   * Code à afficher : le code complet dès qu'il est connu, sinon le préfixe
   * suivi de « … » (état transitoire, ~300 ms) pour ne jamais vider le bloc.
   */
  displayCode = computed<string | null>(() => {
    const full = this.resolvedCode();
    if (full) return full;
    const prefix = this.previewCode();
    return prefix ? `${prefix}…` : null;
  });

  /** Paramètres d'aperçu dérivés de l'état courant du formulaire. */
  private codePreviewParams = computed<OperationCodePreviewParams | null>(() => {
    const planId = this.planId();
    if (planId == null) return null;

    const opId = this.operationId();
    const metriqueId = this.selectedMetriqueIdsSig()[0]
      ?? this.prelinkedMetriqueIds()[0]
      ?? this.prelinkedMetriqueId();

    return {
      operation_id: opId,
      type_action_id: this.selectedTypeAction()?.id_nomenclature ?? null,
      categorie_action_reserve_id: this.categorieActionReserveSig(),
      numero_manuel: this.numeroManuelSig(),
      // En édition, l'action est déjà positionnée dans l'arbre : inutile (et
      // faux) de lui donner un parent « futur ».
      metrique_id: opId != null ? null : metriqueId ?? null,
      indicateur_id: opId != null ? null : this.prelinkedIndicateurId(),
    };
  });

  /** Relance l'aperçu à chaque changement des entrées du code. */
  private readonly codePreviewSync = effect(() => {
    const params = this.codePreviewParams();
    if (!params) return;
    this.codePreviewLoading.set(true);
    this.codePreview$.next(params);
  });

  /** Branche le pipeline debouncé (appelé depuis le constructeur). */
  private initCodePreview(): void {
    this.codePreview$
      .pipe(
        debounceTime(300),
        distinctUntilChanged((a, b) => JSON.stringify(a) === JSON.stringify(b)),
        switchMap(params => {
          const planId = this.planId();
          if (planId == null) return of(null);
          return this.reorderService.getOperationCodePreview(planId, params).pipe(
            catchError(() => of(null)),
          );
        }),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe(preview => {
        this.codePreviewLoading.set(false);
        this.resolvedCode.set(preview?.code ?? null);
      });
  }

  /** Reflète la catégorie d'action réserve (contrôle hors form) dans son signal. */
  private initCategorieActionReserveSync(): void {
    this.categorieActionReserveSig.set(this.categorieActionReserveCtrl.value);
    this.categorieActionReserveCtrl.valueChanges
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe(value => this.categorieActionReserveSig.set(value));
  }

  /** Reflète `numero_manuel` (contrôle formulaire) dans son signal. */
  private initNumeroManuelSync(): void {
    const ctrl = this.form.get('numero_manuel');
    if (!ctrl) return;
    const normalize = (v: unknown): number | null => {
      const n = Number(v);
      return v != null && v !== '' && Number.isFinite(n) && n > 0 ? Math.floor(n) : null;
    };
    this.numeroManuelSig.set(normalize(ctrl.value));
    ctrl.valueChanges
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe(value => this.numeroManuelSig.set(normalize(value)));
  }

  /**
   * Libellé de la catégorie d'action réserve sélectionnée, pour l'affichage du
   * `mat-select-trigger` (valeur fermée). Sans cela, le sélecteur affiche le
   * texte brut de l'option où le code et l'intitulé sont collés (« CSConnaissance
   * et suivi… »), Angular supprimant l'espace entre les deux <span>.
   */
  selectedCategorieActionReserveLabel(): string | null {
    const id = this.categorieActionReserveCtrl.value;
    if (id == null) return null;
    const cat = this.categorieActionReserveOptions().find(c => c.id_nomenclature === id);
    if (!cat) return null;
    return cat.cd_nomenclature ? `${cat.cd_nomenclature} — ${cat.label}` : cat.label;
  }

  /** Capture les modifications de l'éditeur d'emprise spatiale (#342). */
  onEmpriseChange(geom: any): void {
    this.pendingEmprise.set(geom);
  }

  /** Inventaires existants chargés (filtrés par type d'action) */
  availableInventaires = signal<{ id_suivi_inventaire: number; intitule: string; type_action_code?: string }[]>([]);
  categorieFinanceOptions = signal<{ id_nomenclature: number; mnemonique: string; label: string }[]>([]);

  // Objectif/Cible nomenclatures
  objectifSuiviOptions = signal<NomenclatureOption[]>([]);
  cibleSuiviOptions = signal<NomenclatureOption[]>([]);
  bancarisationOptions = signal<NomenclatureOption[]>([]);
  outilSaisieOptions = signal<NomenclatureOption[]>([]);

  // Grouped objectifs for mat-optgroup display
  objectifGroups = computed<NomenclatureGroup[]>(() => {
    return this.buildGroups(this.objectifSuiviOptions());
  });

  // Reference item lists (taxons / habitats for operation suivi)
  taxonItems: TaxonRef[] = [];
  habitatItems: HabitatRef[] = [];

  // Plan sites (for "L'action est liée au/aux")
  planSites = signal<PlanSite[]>([]);

  // Indicateurs et métriques du plan (pour les selects M2M)
  planIndicateurs = signal<{ id_indicateur: number; nom_indicateur: string }[]>([]);
  planMetriques = signal<{ id_metrique: number; nom_metrique: string; indicateur_nom: string; indicateur_id: number }[]>([]);

  // #476 — résolution de l'enjeu associé à l'action pour suggérer ses
  // habitats/espèces en accès rapide dans le formulaire de suivi.
  private indicateurEnjeuMap = signal<Map<number, Enjeu>>(new Map());
  private metriqueIndicateurMap = signal<Map<number, number>>(new Map());
  /** Reflet réactif du contrôle `metrique_ids` (pour les computeds de suggestions). */
  selectedMetriqueIdsSig = signal<number[]>([]);

  /** Enjeu(x) rattaché(s) à l'action via ses indicateurs/métriques liés. */
  private linkedEnjeux = computed<Enjeu[]>(() => {
    const indMap = this.indicateurEnjeuMap();
    const metMap = this.metriqueIndicateurMap();
    const indIds = new Set<number>();
    for (const mid of this.selectedMetriqueIdsSig()) {
      const indId = metMap.get(mid);
      if (indId) indIds.add(indId);
    }
    for (const m of this.existingOperation()?.metriques || []) {
      if (m.indicateur_id) indIds.add(m.indicateur_id);
    }
    const pre = this.prelinkedIndicateurId();
    if (pre) indIds.add(pre);
    const enjeuById = new Map<number, Enjeu>();
    for (const indId of indIds) {
      const e = indMap.get(indId);
      if (e) enjeuById.set(e.id_enjeu, e);
    }
    return [...enjeuById.values()];
  });

  /** #476 — habitats de l'enjeu associé, proposés en suggestion (dédupliqués). */
  enjeuHabitatSuggestions = computed<HabitatRef[]>(() => {
    const out: HabitatRef[] = [];
    const seen = new Set<string>();
    for (const e of this.linkedEnjeux()) {
      for (const h of e.habitats || []) {
        const k = String(h.cd_hab);
        if (h.cd_hab && !seen.has(k)) { seen.add(k); out.push(h); }
      }
    }
    return out;
  });

  /** #476 — espèces (taxons) de l'enjeu associé, proposées en suggestion. */
  enjeuTaxonSuggestions = computed<TaxonRef[]>(() => {
    const out: TaxonRef[] = [];
    const seen = new Set<number>();
    for (const e of this.linkedEnjeux()) {
      for (const t of e.taxons || []) {
        if (t.cd_nom && !seen.has(t.cd_nom)) { seen.add(t.cd_nom); out.push(t); }
      }
    }
    return out;
  });

  /** #227 — Sélecteur « Métriques associées » : terme de recherche + portée. */
  metriqueSearch = signal('');
  /** Portée du filtre : 'indicateur' = métriques de l'indicateur de l'action ; 'plan' = tout le plan. */
  metriqueScope = signal<'indicateur' | 'plan'>('indicateur');

  /** Indicateur de l'action courante : rattachement direct, sinon indicateur de la 1re métrique pré-liée. */
  currentIndicateurId = computed<number | null>(() => {
    const direct = this.prelinkedIndicateurId();
    if (direct) return direct;
    const firstMet = this.prelinkedMetriqueIds()[0] ?? this.prelinkedMetriqueId();
    if (firstMet) {
      const m = this.planMetriques().find(x => x.id_metrique === firstMet);
      return m?.indicateur_id ?? null;
    }
    return null;
  });

  /** Réinitialise la recherche à la fermeture du panneau de sélection. */
  onMetriquePanelToggle(opened: boolean): void {
    if (!opened) this.metriqueSearch.set('');
  }

  /**
   * #227 — Liste plate des métriques pour le sélecteur, filtrée par la portée
   * (cet indicateur / tout le plan) et par le terme de recherche. Chaque option
   * affiche, sur une seule ligne, le nom de la métrique + son indicateur.
   */
  metriquesFiltrees = computed(() => {
    const term = this.metriqueSearch().trim().toLowerCase();
    const scope = this.metriqueScope();
    const curInd = this.currentIndicateurId();
    return this.planMetriques().filter(m => {
      if (scope === 'indicateur' && curInd != null && m.indicateur_id !== curInd) return false;
      if (term && !(`${m.nom_metrique} ${m.indicateur_nom}`.toLowerCase().includes(term))) return false;
      return true;
    });
  });

  // Programmation annuelle via OperationAnnee[]
  years: number[] = [];
  months = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12];
  monthLabels = ['Janvier', 'Février', 'Mars', 'Avril', 'Mai', 'Juin', 'Juillet', 'Août', 'Septembre', 'Octobre', 'Novembre', 'Décembre'];
  operationAnnees: OperationAnnee[] = [];

  // Template mensuel unique (même mois chaque année)
  programmationMensuelleDefaut: Record<string, boolean> = {};

  // Finances
  finances: FinanceOperation[] = [];
  /** #790 — financeurs du plan (page « Postes / RH / Financeurs »). */
  financeursPlan = signal<Financeur[]>([]);
  /** #790 — sélecteur de catégorie : « autre catégorie, propre au plan ». */
  readonly AUTRE_CATEGORIE_FINANCE = -1;
  /** #790 — bilan du dernier enregistrement (alerte d'écart, Q3). */
  financeursBilan = signal<FinanceursBilan | null>(null);

  // Per-organisme budget data: key = `${yearIndex}-${organismeId}`
  // #600 — s'ajoutent aux coûts (stage / prestataire / autre + commentaire).
  orgBudgets: Record<string, OrgBudgetCell> = {};

  /** Mode de ventilation (#600) : + « type de poste » qui décline le temps de travail. */
  ventilationMode = signal<VentilationMode>('none');
  /** #930 — action dont le paramétrage de programmation a été repris (création). */
  parametrageRepris = signal<{ libelle: string; planParent: boolean } | null>(null);

  /**
   * #600 (retour 08/2026) — « Déclinaison par type de coût », cochée par
   * défaut : affiche le détail des coûts (salarial, stage, prestataire, autres
   * coûts) dès que le mode ventile par type de budget. Décochée, seules les
   * enveloppes fonctionnement / investissement sont saisies à la main.
   */
  declinaisonParTypeCout = signal(true);

  /**
   * #600 (retour 08/2026) — « Coût salarial calculé automatiquement », cochée
   * par défaut : jours × coût jour des postes. Décochée, le coût salarial est
   * saisi ligne à ligne (et stocké).
   */
  coutSalarialAuto = signal(true);

  /**
   * #735 — budget et temps de travail saisis GLOBALEMENT sur la période de
   * l'action (une seule colonne), au lieu d'année par année. Les années restent
   * programmées une à une (périodicité, mois).
   */
  programmationGlobale = signal(false);

  /** Colonne unique de la saisie globale (même objet tant que l'année 0 l'est). */
  private globalColumn: OperationAnnee[] = [];

  /**
   * Colonnes des tableaux temps de travail et budget : les années, ou — en
   * programmation globale — une seule colonne « période », portée par l'index
   * 0 des structures de saisie (et enregistrée sur la ligne globale).
   */
  budgetAnnees(): OperationAnnee[] {
    if (!this.programmationGlobale()) return this.operationAnnees;
    const first = this.operationAnnees[0];
    if (this.globalColumn[0] !== first) this.globalColumn = first ? [first] : [];
    return this.globalColumn;
  }

  /** En-tête d'une colonne budget : l'année, ou la période en saisie globale. */
  budgetColLabel(annee: OperationAnnee): string {
    if (!this.programmationGlobale()) return String(annee.annee);
    return this.translate.instant('enjeux.operations.programmationGlobale.colLabel', {
      periode: this.periodeLabel(),
    });
  }

  /** Période couverte : années programmées, à défaut toutes les années. */
  periodeLabel(): string {
    const programmed = this.operationAnnees.filter(a => a.periodicite).map(a => a.annee);
    const years = programmed.length ? programmed : this.operationAnnees.map(a => a.annee);
    if (!years.length) return '';
    const min = Math.min(...years);
    const max = Math.max(...years);
    return min === max ? String(min) : `${min}–${max}`;
  }

  /** Vrai si le mode de ventilation intègre le type de budget (les 4 derniers). */
  hasTypeVentilation = computed<boolean>(() => {
    const m = this.ventilationMode();
    return m === 'by_type' || m === 'by_org_type'
      || m === 'by_type_poste' || m === 'by_org_type_poste';
  });

  /** Le tableau budgétaire détaille les types de coût (#600 ; tous modes depuis #735). */
  showCostDetail = computed<boolean>(() => this.declinaisonParTypeCout());

  /**
   * #600 (retour 08/2026) — la case « coût salarial calculé automatiquement »
   * n'est proposée que si le temps est décliné par poste : lui seul dispose
   * d'un coût jour à multiplier.
   */
  showCoutSalarialOption = computed<boolean>(
    () => salaryOptionAvailable(this.declinaisonParTypeCout(), this.rhMode() === 'postes'),
  );

  /**
   * Coût salarial CALCULÉ (cellule en lecture seule) ou SAISI (champ de saisie).
   * Dans les modes par type de budget sans « type de poste », il est toujours
   * saisi : rien ne permettrait de le calculer.
   */
  coutSalarialCalcule = computed<boolean>(
    () => salaryIsComputed(
      this.declinaisonParTypeCout(), this.rhMode() === 'postes', this.coutSalarialAuto(),
    ),
  );

  /**
   * Layout du tableau budget (#600, #602, #624).
   * - `by_type` : Fonct / Invest saisis + total.
   * - `by_org_type` (sans détail) : Fonct / Invest / Total seulement (#602c).
   * - `by_type_poste` : détail des coûts (salarial, stage, prestataire,
   *   autres), séparé fonctionnement / investissement, SANS organisme (#624).
   * - `by_org_type_poste` : le même détail, décliné par organisme (#602).
   *
   * Le détail des coûts n'est plus lié au « type de poste » : il suit la case
   * « déclinaison par type de coût », et vaut donc pour les 4 modes ventilant
   * par type de budget.
   */
  budgetMode = computed<'none' | 'by_org' | 'by_type' | 'by_org_type' | 'by_type_poste' | 'by_org_type_poste'>(() => {
    const mode = this.ventilationMode();
    const parOrganisme = mode === 'by_org' || mode === 'by_org_type' || mode === 'by_org_type_poste';
    // #735 — « aucune » et « par organisme » détaillent aussi leurs coûts :
    // même tableau que leur pendant « par type de budget », sans le bloc
    // investissement (cf. `showInvest()`).
    if (this.declinaisonParTypeCout()) {
      return parOrganisme ? 'by_org_type_poste' : 'by_type_poste';
    }
    if (!this.hasTypeVentilation()) return mode;
    return parOrganisme ? 'by_org_type' : 'by_type';
  });

  /** #735 — le bloc investissement n'existe que si le mode ventile par type de budget. */
  showInvest = computed<boolean>(() => this.hasTypeVentilation());

  /** Vrai si le mode décline le temps de travail par poste (#600). */
  isPosteVentilation = computed<boolean>(() =>
    this.ventilationMode() === 'by_type_poste' || this.ventilationMode() === 'by_org_type_poste',
  );

  /**
   * #602a/b — la colonne « Catégorie de dépense » du temps de travail n'a de
   * sens que lorsque le mode ventile par « type de budget » (fonctionnement /
   * investissement). Sinon la catégorie est dérivée automatiquement.
   */
  showRhCategorie = computed<boolean>(() => {
    const m = this.ventilationMode();
    return m === 'by_type' || m === 'by_org_type'
      || m === 'by_type_poste' || m === 'by_org_type_poste';
  });

  /** Raccourci pour rétrocompatibilité avec le code existant */
  directTotalMode = computed(() => this.ventilationMode() === 'none');

  /** Direct-entered totals per year when in mode 'none': key = yearIndex */
  directTotals: Record<number, { budget: number | null; etp: number | null }> = {};

  /** Budget par type (mode 'by_type') : key = yearIndex */
  typeBudgets: Record<number, { fonct: number | null; invest: number | null; etp: number | null }> = {};

  /**
   * #624 — détail des coûts par année en mode « par type de budget + type de
   * poste » : mêmes composants que la ventilation maximale (`OrgBudgetCell`),
   * mais globaux, sans déclinaison par organisme. key = yearIndex.
   */
  typeCosts: Record<number, {
    coutSalarial: number | null;
    coutSalarialInvest: number | null;
    coutStage: number | null;
    coutPresta: number | null;
    autreCout: number | null;
    autreComment: string;
    coutPrestaInvest: number | null;
    autreCoutInvest: number | null;
    autreCommentInvest: string;
  }> = {};

  /** Budget par organisme (mode 'by_org', totaux) : key = `${yearIndex}-${organismeId}` */
  orgByOrgData: Record<string, { budget: number | null; etp: number | null }> = {};

  // ---- Ressources humaines (#560) ----------------------------------------
  // Le « travail prévisionnel » n'est plus un simple champ de jours : c'est une
  // liste de lignes RH (jours par année × financé/non financé), dont les lignes
  // sont DÉRIVÉES du mode de saisie de l'action :
  //   - « Déclinaison par poste » cochée  → une ligne par poste du PG ;
  //   - décochée + budget ventilé par organisme → une ligne par organisme ;
  //   - décochée sans ventilation par organisme → tableau masqué (saisie
  //     facultative, non requise).
  // Chaque ligne porte un nombre de jours par année (clé = yearIndex), à
  // l'image de la table budget.
  postes = signal<Poste[]>([]);

  /**
   * Case « Déclinaison par type de poste », décochée par défaut ; cochée
   * d'office (et non décochable) dans les modes « + type de poste ».
   */
  declinaisonParPoste = signal(false);

  /**
   * Ce que le tableau RH affiche, selon la déclinaison et la ventilation :
   *  - `postes`     → une ligne par poste du PG (déclinaison cochée) ;
   *  - `organismes` → une ligne par organisme (budget ventilé par organisme) ;
   *  - `global`     → une seule ligne de temps total, sans cible (#580 — le
   *                   gestionnaire doit pouvoir saisir le temps total même sans
   *                   déclinaison ni ventilation par organisme).
   */
  rhMode = computed<'postes' | 'organismes' | 'global'>(() =>
    // #600 — les modes « + type de poste » déclinent le temps par poste ;
    // ailleurs, la case « Déclinaison par type de poste » (retour 28/10 : la
    // déclinaison par type de coût ne l'impose plus).
    rhModeFor(this.ventilationMode(), this.declinaisonParPoste()),
  );

  /**
   * #759 — « aucune ventilation » (temps global, sans catégorie de dépense) :
   * un seul « Temps de travail total » par année, sans ajout de ligne ni
   * distinction agent / partenaire.
   */
  rhTotalUnique = computed<boolean>(() => this.rhMode() === 'global' && !this.showRhCategorie());

  rhLines: Array<{
    id_poste: number | null;
    id_organisme: number | null;
    /** Financé — dérivé de `categorie_depense` (#597), conservé pour les totaux. */
    finance: boolean;
    /** Catégorie de dépense (#597), source de vérité côté saisie. */
    categorie_depense: CategorieDepense;
    jours: Record<number, number | null>;
    /** Ligne de référence (un poste / un organisme) vs lot ajouté à la main. */
    derived: boolean;
  }> = [];

  /** Options de la colonne « Catégorie de dépense » (#597). */
  readonly categorieDepenseOptions: CategorieDepense[] = [
    'fonctionnement', 'investissement', 'benevolat_partenariat',
  ];

  /** Financé = tout sauf « bénévolat partenariat » (#597). */
  private financeFromCategorie(cat: CategorieDepense): boolean {
    return cat !== 'benevolat_partenariat';
  }

  /** Catégorie par défaut dérivée du booléen financé (compat / valeur initiale). */
  private categorieFromFinance(finance: boolean): CategorieDepense {
    return finance ? 'fonctionnement' : 'benevolat_partenariat';
  }

  // Available organismes derived from selected sites
  availableOrganismes = computed(() => {
    this.selectedSiteIdsVersion(); // dependency trigger
    const sites = this.planSites();
    const selectedIds = this.selectedSiteIds;
    const orgMap = new Map<number, { id_organisme: number; nom_organisme: string }>();
    for (const site of sites) {
      if (!selectedIds[site.id_site]) continue;
      for (const org of site.organismes || []) {
        if (!orgMap.has(org.id_organisme)) {
          orgMap.set(org.id_organisme, { id_organisme: org.id_organisme, nom_organisme: org.nom_organisme });
        }
      }
    }
    return Array.from(orgMap.values()).sort((a, b) => a.nom_organisme.localeCompare(b.nom_organisme));
  });

  // #560 — Les cibles du tableau RH (postes du PG, ou organismes des sites
  // sélectionnés) arrivent de requêtes indépendantes de celle de l'action :
  // on resynchronise dès qu'elles changent, sinon les lignes restaurées du
  // serveur restent orphelines (affichées comme des lots ajoutés à la main).
  // `syncRhLines()` est idempotent : il réconcilie sans perdre les jours saisis.
  private readonly rhTargetsSync = effect(() => {
    this.rhMode();
    this.postes();
    this.availableOrganismes();
    this.syncRhLines();
  });

  // Sites M2M checkboxes — use signal so computed can react
  selectedSiteIds: Record<number, boolean> = {};
  selectedSiteIdsVersion = signal(0); // bump to trigger recompute

  // Suivi existant toggle
  estSuiviExistant = signal(false);
  /** Mirror of the libelle form control value, for the read-only display in CS mode */
  libelleDisplay = signal('');


  /**
   * Protocoles du suivi lié, tels que relus de l'API (#252). Une action CS
   * rattachée à un suivi existant les affiche en lecture seule ; sinon ils
   * servent de base à la fusion des protocoles saisis (#732), pour garder les
   * champs propres au module Inventaires.
   */
  suiviProtocoles = signal<Protocole[]>([]);

  // Collapsible sections state
  sectionsOpen: Record<string, boolean> = {
    details_suivi: true,
    protocole: true,
    bancarisation: true,
    programmation: true,
    details: true,
    emprise: true,
    indicateurs_reponse: true
  };

  // Frequency units (loaded from nomenclature FREQUENCE_EMBOITEMENT)
  frequenceUnites: { value: string; label: string }[] = [];

  ngOnInit(): void {
    window.scrollTo({ top: 0, behavior: 'instant' });
    this.loadFrequenceNomenclature();
    this.initForm();
    this.initMetriqueIdsSync();
    // #486 — aperçu du code d'action en direct (avant enregistrement).
    this.initCategorieActionReserveSync();
    this.initNumeroManuelSync();
    this.initCodePreview();
    this.initSuiviLibelleSync();
    this.initTypeActionAutocomplete();
    this.initResponseGridAutosave();
    this.loadRouteParams();
  }

  /** #452 — Auto-sauvegarde débouncée de la grille d'un indicateur de réponse
   *  déjà enregistré : 1 flux par métrique (groupBy) pour éviter d'écraser une
   *  grille par une autre, débounce 600 ms, dernier état gagne (switchMap). */
  private initResponseGridAutosave(): void {
    this.gridSave$.pipe(
      groupBy(e => e.metriqueId),
      mergeMap(group => group.pipe(
        debounceTime(600),
        // #860 — l'erreur est traitée DANS le switchMap : un refus (grille
        // incomplète) ne coupe plus le flux, la grille suivante s'enregistre.
        switchMap(({ metriqueId, data }) =>
          this.enjeuService.updateMetrique(metriqueId, this.buildResponseGridPayload(data)).pipe(
            catchError((err) => {
              this.signalerEchecEnregistrement(err, 'enjeux.operations.indicateursAddError');
              return EMPTY;
            }),
          ),
        ),
      )),
      takeUntilDestroyed(this.destroyRef),
    ).subscribe();
  }

  /** Champs de l'API → libellé à l'écran, pour nommer le champ refusé. */
  private static readonly LIBELLES_API: Record<string, string> = {
    libelle: 'enjeux.operations.libelleLabel',
    id_type_action: 'enjeux.operations.typeActionLabel',
    types_action_complementaires_ids: 'enjeux.operations.typesComplementaires.label',
    id_categorie_action_reserve: 'enjeux.operations.categorieActionReserveLabel',
    numero_manuel: 'enjeux.operations.numeroManuelLabel',
    action_restauration: 'enjeux.operations.actionRestaurationLabel',
    metrique_ids: 'enjeux.operations.metriquesAssocieesLabel',
    suivi_inventaire: 'enjeux.operations.detailsSuiviTitle',
    intitule: 'enjeux.operations.intituleSuiviLabel',
    objectif_principal: 'enjeux.operations.objectifPrincipal',
    objectif_secondaire: 'enjeux.operations.objectifSecondaire',
    cibles_principales: 'enjeux.operations.ciblesPrincipales',
    cible_secondaire: 'enjeux.operations.cibleSecondaire',
    taxon_taxref: 'enjeux.operations.taxonTaxref',
    habitat_ref: 'enjeux.operations.habitatRef',
    habitats: 'enjeux.operations.habitatRef',
    date_lancement_suivi: 'enjeux.operations.dateLancement',
    outil_bancarisation: 'enjeux.operations.outilBancarisation',
    outil_saisie: 'enjeux.operations.outilSaisie',
    transmission_donnee: 'enjeux.operations.transmissionDonnee',
    protocoles: 'enjeux.operations.protocoleTitle',
    protocole_dans_campanule: 'enjeux.operations.protocoleCampanule',
    cd_protocole_campanule: 'enjeux.operations.protocoleNom',
    nom_protocole: 'enjeux.operations.nomProtocole',
    nb_etp_cycle: 'enjeux.operations.nbEtpCycle',
    respect_protocole: 'enjeux.operations.respectProtocole',
    differences_protocole: 'enjeux.operations.differencesProtocole',
    description_protocole: 'enjeux.operations.descriptionProtocole',
    objectif_protocole: 'enjeux.operations.objectifProtocole',
    periode_echantillonnage: 'enjeux.operations.periodeEchantillonnage',
    frequence_nombre: 'enjeux.operations.frequenceAction',
    frequence_unite: 'enjeux.operations.frequenceAction',
    operation_annees: 'enjeux.operations.programmationTitle',
    operation_annee_globale: 'enjeux.operations.programmationTitle',
    rh_lignes: 'enjeux.operations.rh.title',
    operateurs: 'enjeux.operations.operateursLabel',
    partenaires: 'enjeux.operations.partenairesLabel',
    finances: 'enjeux.operations.financeursLabel',
    description: 'enjeux.operations.detailsLabel',
    geom_geojson: 'enjeux.operations.empriseSpatiale',
  };

  /** Motif d'un enregistrement refusé, champ nommé (« Détails de l'inventaire
   *  ou du suivi › Taxon(s) référé(s) : … »). Sans motif, un texte qui dit quoi
   *  faire, avec la référence de l'erreur à transmettre. */
  private messageEchecEnregistrement(err: unknown): string {
    const libelles = Object.fromEntries(Object.entries(OperationFormComponent.LIBELLES_API)
      .map(([champ, cle]) => [champ, this.translate.instant(cle)]));
    const reference = err instanceof HttpErrorResponse
      ? (err.headers?.get('X-Correlation-ID')
        || (err.error as { correlation_id?: string } | null)?.correlation_id || '')
      : '';
    const repli = this.translate.instant(
      reference ? 'enjeux.operations.enregistrementRefuseReference' : 'enjeux.operations.enregistrementRefuse',
      { reference: reference.slice(0, 8) },
    );
    return messageErreur(err, repli, libelles);
  }

  /** #860 — Échec d'un enregistrement automatique : le motif de l'API, en
   *  message court (le formulaire reste tel quel). */
  private signalerEchecEnregistrement(err: unknown, repli = 'enjeux.messages.updateError'): void {
    this.snackBar.open(
      messageErreur(err, this.translate.instant(repli)),
      this.translate.instant('common.actions.close'),
      { duration: 6000 },
    );
  }

  /** #452 — Construit le payload PATCH d'une grille d'indicateur de réponse
   *  (partagé entre l'auto-save débouncé et le flush au moment de « Valider »). */
  private buildResponseGridPayload(data: MetriqueFormData): Record<string, unknown> {
    const mnemo = this.getMetriqueTypeMnemonique(data.type_metrique);
    return {
      nom_metrique: (data.nom_metrique || '').trim(),
      type_metrique: data.type_metrique ?? undefined,
      format_metrique: this.formatId('GRILLE'),
      etat_reference: (data.etat_reference || '').trim(),
      // #452 — unité et pondération éditées dans la grille (étaient perdues).
      unite: (data.unite || '').trim() || null,
      ponderation: data.ponderation ?? null,
      ...buildMetriqueGridFields(data, mnemo),
    };
  }

  /** #452 — Dernier état de grille saisi par métrique (pour flush au submit :
   *  l'auto-save est débouncé et serait perdu si l'utilisateur valide aussitôt). */
  private latestGridData = new Map<number, MetriqueFormData>();

  /**
   * #452 — Flush des grilles d'indicateurs de réponse en attente : enregistre
   * immédiatement (sans debounce) le dernier état saisi, pour qu'un clic
   * « Valider » juste après une saisie ne perde pas le type / les valeurs / les
   * libellés (symptôme « la grille ne réapparaît pas au rechargement »).
   *
   * `strict = false` (brouillon) : tolérant — une grille incomplète ne bloque pas.
   * `strict = true` (« Valider ») : l'observable **échoue** si une grille est
   * incomplète ou sans intitulé (le backend renvoie 400) → la validation est
   * bloquée et l'erreur affichée, au lieu d'un échec silencieux.
   */
  private flushResponseGrids(strict = false): Observable<unknown> {
    if (this.latestGridData.size === 0) return of(null);
    const calls = [...this.latestGridData.entries()].map(([metriqueId, data]) => {
      const call = this.enjeuService.updateMetrique(metriqueId, this.buildResponseGridPayload(data));
      // En mode strict on laisse l'erreur remonter (forkJoin échouera) ; sinon on
      // l'absorbe pour ne pas bloquer un simple enregistrement brouillon.
      return strict ? call : call.pipe(catchError(() => of(null)));
    });
    return forkJoin(calls);
  }

  private loadFrequenceNomenclature(): void {
    this.adminService.getNomenclaturesByType('FREQUENCE_EMBOITEMENT').subscribe({
      next: (nomenclatures) => {
        this.frequenceUnites = nomenclatures
          .sort((a, b) => (a.hierarchy || '').localeCompare(b.hierarchy || ''))
          .map(n => ({
            value: (n.mnemonique || '').toLowerCase(),
            label: n.label
          }));
      },
      error: () => {
        // Fallback si la nomenclature n'est pas chargée
        this.frequenceUnites = [
          { value: 'jour', label: 'Jour' },
          { value: 'semaine', label: 'Semaine' },
          { value: 'mois', label: 'Mois' },
          { value: 'an', label: 'Ans' }
        ];
      }
    });
  }

  private initForm(): void {
    this.form = this.fb.group({
      // Main card
      libelle: ['', [Validators.maxLength(500)]],
      // #588 — le type d'action conditionne tout le formulaire : obligatoire
      // (marqué par une * dans le template).
      id_type_action: [null, [Validators.required]],
      id_suivi: [null],
      intitule_suivi: [''],
      metrique_ids: [[] as number[]],
      id_priorite: [null],
      // #663 — Action de restauration : obligatoire, jamais précochée (null).
      action_restauration: [null as boolean | null, [Validators.required]],
      // Suivi/inventaire fields (nested in suivi_inventaire on save)
      objectif_principal: [''],
      objectif_secondaire: [''],
      cibles_principales: [null],
      cible_secondaire: [''],
      date_lancement_suivi: [null],
      // #732 — un suivi peut porter plusieurs protocoles, saisis depuis l'action.
      protocoles: this.fb.array<FormGroup>([]),
      outil_bancarisation: [null],
      outil_saisie: [null],
      transmission_donnee: [null],
      // Programmation
      frequence_nombre: [null],
      frequence_unite: [null],
      operateurs: [''],
      partenaires: [''],
      // #343 — financeur textuel supprimé au profit des financeurs structurés (libellé + catégorie)
      // Détails
      description: [''],
      // Hidden but kept for backwards compat
      code_operation: [''],
      // #485 — Numéro fixé manuellement dans le code (vide = numérotation auto).
      numero_manuel: [null],
      id_referentiel_operations: [''],
      annee_min: [null],
      annee_max: [null],
    });
    // Un formulaire vierge démarre avec un protocole (cas très majoritaire).
    this.protocolesArray.push(this.createProtocoleGroup());
  }

  /** #476 — reflète le contrôle `metrique_ids` dans un signal pour alimenter les
   *  computeds de suggestions (habitats/espèces de l'enjeu associé). */
  private initMetriqueIdsSync(): void {
    const ctrl = this.form.get('metrique_ids');
    if (!ctrl) return;
    this.selectedMetriqueIdsSig.set((ctrl.value as number[]) || []);
    ctrl.valueChanges
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe((value: number[] | null) => this.selectedMetriqueIdsSig.set(value || []));
  }

  private loadRouteParams(): void {
    // #415 — s'abonner aux paramètres (au lieu de lire le snapshot une seule
    // fois) : si Angular réutilise ce composant pour une autre action (ex.
    // « Modifier l'action » depuis le suivi), on recharge bien les données au
    // lieu de conserver un formulaire vide/obsolète.
    this.route.paramMap
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe(() => this.applyRouteParams());
  }

  private applyRouteParams(): void {
    // Walk up the route tree to find the 'slug' param (plan slug)
    const slug = this.findRouteParam('slug');
    if (slug) {
      this.planSlug.set(slug);
    }

    // La route `operations/:operationId` (sans /modifier) définit data.readOnly = true
    if (this.route.snapshot.data['readOnly'] === true) {
      this.isReadOnly.set(true);
    }

    const opIdStr = this.route.snapshot.paramMap.get('operationId');
    const newOpId = opIdStr ? parseInt(opIdStr, 10) : null;
    // #415 — changement d'action sur un composant réutilisé : on repart d'un
    // état propre avant de recharger (sinon les anciennes données persistent).
    if (newOpId !== this.operationId()) {
      this.resetOperationState();
    }
    if (newOpId != null) {
      this.operationId.set(newOpId);
      // En mode lecture seule la page reste "vue" — pas d'édition — mais on
      // doit quand même charger les données de l'action existante
      if (!this.isReadOnly()) {
        this.isEditMode.set(true);
      }
    }

    const metriqueIdStr = this.route.snapshot.queryParamMap.get('metriqueId');
    if (metriqueIdStr) {
      this.prelinkedMetriqueId.set(parseInt(metriqueIdStr, 10));
    }

    // #1 — Liste de métriques (CSV) quand l'action est créée au niveau indicateur.
    const metriqueIdsStr = this.route.snapshot.queryParamMap.get('metriqueIds');
    if (metriqueIdsStr) {
      const ids = metriqueIdsStr
        .split(',')
        .map(s => parseInt(s.trim(), 10))
        .filter(n => !isNaN(n));
      this.prelinkedMetriqueIds.set(ids);
      // Le premier id sert aussi de `prelinkedMetriqueId` pour les comportements
      // existants (auto-scroll, etc.).
      if (ids.length > 0 && !this.prelinkedMetriqueId()) {
        this.prelinkedMetriqueId.set(ids[0]);
      }
    }

    // #367 — rattachement direct à un indicateur (action créée sans métrique).
    const indicateurIdStr = this.route.snapshot.queryParamMap.get('indicateurId');
    if (indicateurIdStr) {
      const id = parseInt(indicateurIdStr, 10);
      if (!isNaN(id)) this.prelinkedIndicateurId.set(id);
    }

    const returnEnjeu = this.route.snapshot.queryParamMap.get('returnEnjeu');
    if (returnEnjeu) {
      this.returnEnjeuSlug.set(returnEnjeu);
    }

    const returnTab = this.route.snapshot.queryParamMap.get('returnTab');
    if (returnTab) {
      this.returnTab.set(returnTab);
    }

    this.loadData();
  }

  /**
   * #415 — Réinitialise l'état spécifique à une action (utilisé quand le
   * composant est réutilisé pour une autre action). Les souscriptions du
   * formulaire restent intactes (on ne recrée pas le FormGroup) ; loadData()
   * repeuplera ensuite les valeurs.
   */
  private resetOperationState(): void {
    this.existingOperation.set(null);
    this.isEditMode.set(false);
    this.operationAnnees = [];
    this.years = [];
    this.orgBudgets = {};
    this.typeBudgets = {};
    this.directTotals = {};
    this.orgByOrgData = {};
    this.rhLines = [];
    this.selectedSiteIds = {};
    this.selectedSiteIdsVersion.update(v => v + 1);
    this.pendingEmprise.set(undefined);
    this.useSiteEmprise.set(false);
    this.empriseAvantSites = null;
    this.ventilationMode.set('none');
    this.parametrageRepris.set(null);
    this.declinaisonParPoste.set(false);
    // #600 — réglages du tableau budgétaire : cochés par défaut.
    this.declinaisonParTypeCout.set(true);
    this.coutSalarialAuto.set(true);
  }

  /**
   * Walk up the activated route tree to find a param by name.
   */
  private findRouteParam(name: string): string | null {
    let current = this.route.snapshot;
    while (current) {
      const value = current.paramMap.get(name);
      if (value) return value;
      current = current.parent!;
    }
    return null;
  }

  /**
   * #452/#248 — Verrou lecture seule si le plan n'est pas en brouillon : le
   * serveur refuse toute modification (CanModifyOnlyDraftPlan → 403). Sans ce
   * verrou, la case « Utiliser une grille de scoring » restait cliquable sur un
   * plan validé ; la mise à jour optimiste la cochait puis, au retour 403 du
   * PATCH, la décochait aussitôt (symptôme « cochée puis décochée »).
   * N'abaisse jamais un verrou déjà posé par la route (lecture seule de la fiche).
   */
  private applyPlanReadOnly(statut: string | null | undefined): void {
    if (statut && statut !== 'draft') {
      this.isReadOnly.set(true);
    }
  }

  /**
   * #452 — Une mutation refusée car le plan n'est plus en brouillon renvoie 403
   * (CanModifyOnlyDraftPlan). Cas typique : le plan a été validé pendant que le
   * formulaire d'action restait ouvert. On verrouille alors le formulaire en
   * lecture seule (les boutons d'édition — corbeille, case grille… — disparaissent)
   * et on l'explique clairement, au lieu de laisser l'utilisateur cliquer sur des
   * actions qui échouent « en silence ». Renvoie `true` si l'erreur a été traitée.
   */
  private handlePlanLocked(err: unknown): boolean {
    if ((err as { status?: number })?.status === 403) {
      this.isReadOnly.set(true);
      this.snackBar.open(
        this.translate.instant('enjeux.operations.planLockedError'),
        this.translate.instant('common.actions.close'),
        { duration: 6000 },
      );
      return true;
    }
    return false;
  }

  private loadData(): void {
    this.isLoadingData.set(true);

    const slug = this.planSlug();
    if (slug) {
      this.adminService.getPlanBySlug(slug).subscribe({
        next: (plan) => {
          this.planId.set(plan.id_pg);
          this.planNom.set(plan.nom);
          // #560 — postes du PG : ils constituent les lignes du tableau RH
          // quand l'action est déclinée par poste.
          this.rhService.getPostesByPlan(plan.id_pg).subscribe((list) => {
            this.postes.set(list);
            this.syncRhLines();
          });
          // #790 — financeurs du plan, proposés dans la section « Financeurs ».
          this.rhService.getFinanceursByPlan(plan.id_pg).subscribe({
            next: (list) => this.financeursPlan.set(list),
            error: () => this.financeursPlan.set([]),
          });
          this.applyPlanReadOnly(plan.statut);
          this.computeYears(plan.annee_debut, planEndYear(plan));  // #672
          // Extract plan sites
          if (plan.sites) {
            this.planSites.set(plan.sites);
            const isSingleSite = plan.sites.length === 1;
            for (const site of plan.sites) {
              this.selectedSiteIds[site.id_site] = isSingleSite;
            }
          }
          // Load operation data AFTER sites are initialized to avoid race condition
          this.loadOperationIfEdit();
          // Load enjeux after plan is loaded. Force-refresh : une métrique créée
          // juste avant (dans l'indicateur) doit apparaître dans le sélecteur
          // « Métriques associées » sans dépendre du cache.
          this.enjeuService.getPlanEnjeux(plan.id_pg, true).subscribe({
            next: (response) => {
              const indicateurs: { id_indicateur: number; nom_indicateur: string }[] = [];
              const metriques: { id_metrique: number; nom_metrique: string; indicateur_nom: string; indicateur_id: number }[] = [];

              const allEnjeux = [...(response.enjeux || []), ...(response.fcr || [])];
              const seenIndicateurs = new Set<number>();
              const seenMetriques = new Set<number>();
              // #476 — maps indicateur→enjeu et métrique→indicateur pour résoudre
              // l'enjeu associé à l'action et en proposer les habitats/espèces.
              const indEnjeuMap = new Map<number, Enjeu>();
              const metIndMap = new Map<number, number>();

              const collectIndicateursMetriques = (ind: any, enjeu: Enjeu) => {
                if (!ind || seenIndicateurs.has(ind.id_indicateur)) return;
                // #398 — les indicateurs de réponse (et leurs métriques) ne font pas
                // partie des « métriques associées » sélectionnables : ils sont propres
                // à une action et gérés dans la section « Indicateur(s) de réponse ».
                if (ind.type_indicateur_mnemonique === 'REPONSE') return;
                seenIndicateurs.add(ind.id_indicateur);
                indEnjeuMap.set(ind.id_indicateur, enjeu);
                indicateurs.push({ id_indicateur: ind.id_indicateur, nom_indicateur: ind.nom_indicateur });
                for (const met of ind.metriques || []) {
                  metIndMap.set(met.id_metrique, ind.id_indicateur);
                  if (seenMetriques.has(met.id_metrique)) continue;
                  seenMetriques.add(met.id_metrique);
                  metriques.push({
                    id_metrique: met.id_metrique,
                    nom_metrique: met.nom_metrique,
                    indicateur_nom: ind.nom_indicateur,
                    indicateur_id: ind.id_indicateur
                  });
                }
              };

              for (const enjeu of allEnjeux) {
                // Chemin OLT : Enjeu → OLT → NE → Indicateur → Métrique
                for (const olt of enjeu.objectifs_long_terme || []) {
                  for (const ne of olt.niveaux_exigence || []) {
                    for (const ind of ne.indicateurs || []) {
                      collectIndicateursMetriques(ind, enjeu);
                    }
                  }
                }
                // Chemin OO : Enjeu → FI → Pression → OO → RA → Indicateur → Métrique
                for (const fi of enjeu.facteurs_influence || []) {
                  for (const pression of fi.pressions || []) {
                    for (const oo of pression.objectifs_operationnels || []) {
                      for (const ra of oo.resultats_attendus || []) {
                        for (const ind of ra.indicateurs || []) {
                          collectIndicateursMetriques(ind, enjeu);
                        }
                      }
                    }
                  }
                }
                // #337 — Chemin OO direct (OO rattaché directement à l'enjeu/FCR,
                // sans pression) : Enjeu → OO → RA → Indicateur → Métrique. Sans ce
                // parcours, les métriques des indicateurs d'un FCR n'apparaissaient
                // pas dans le sélecteur « Métriques associées ».
                for (const oo of enjeu.objectifs_operationnels || []) {
                  for (const ra of oo.resultats_attendus || []) {
                    for (const ind of ra.indicateurs || []) {
                      collectIndicateursMetriques(ind, enjeu);
                    }
                  }
                }
              }

              this.planIndicateurs.set(indicateurs);
              this.planMetriques.set(metriques);
              this.indicateurEnjeuMap.set(indEnjeuMap);
              this.metriqueIndicateurMap.set(metIndMap);
            },
            error: () => {}
          });
        },
        error: () => {
          this.computeYears(null, null);
          this.loadOperationIfEdit();
        }
      });
    } else {
      // No plan slug found: generate default years so tables render
      this.computeYears(null, null);
      this.loadOperationIfEdit();
    }

    this.adminService.getNomenclaturesByType('TYPE_ACTION').subscribe({
      next: (options) => {
        this.typeActionOptions.set(options);
        // Si on est en mode édition et que l'opération est déjà chargée, restaurer l'autocomplete
        const op = this.existingOperation();
        if (op?.id_type_action) {
          this.restoreTypeActionAutocomplete(op.id_type_action, options);
        }
      },
      error: () => this.typeActionOptions.set([])
    });

    this.adminService.getNomenclaturesByType('PRIORITE_OPERATION').subscribe({
      next: (options) => this.prioriteOptions.set(options),
      error: () => this.prioriteOptions.set([])
    });

    // #228 — Charger les 9 catégories d'action réserve (CT88).
    this.adminService.getNomenclaturesByType('CATEGORIE_ACTION_RESERVE').subscribe({
      next: (options) => this.categorieActionReserveOptions.set(options),
      error: () => this.categorieActionReserveOptions.set([])
    });

    // Types de métriques pour la section Indicateurs de réponse.
    this.adminService.getNomenclaturesByType('TYPE_METRIQUE').subscribe({
      next: (options) => this.typeMetriqueOptions.set(options),
      error: () => this.typeMetriqueOptions.set([]),
    });

    // #452 — formats de métrique (SIMPLE / GRILLE) pour les indicateurs de réponse.
    this.adminService.getNomenclaturesByType('FORMAT_METRIQUE').subscribe({
      next: (options) => this.formatMetriqueOptions.set(options),
      error: () => this.formatMetriqueOptions.set([]),
    });



    this.adminService.getNomenclaturesByType('CATEGORIE_FINANCE').subscribe({
      next: (options) => this.categorieFinanceOptions.set(options),
      error: () => this.categorieFinanceOptions.set([])
    });

    this.adminService.getNomenclaturesByType('OBJECTIF_SUIVI').subscribe({
      next: (options) => this.objectifSuiviOptions.set(options),
      error: () => this.objectifSuiviOptions.set([])
    });

    this.adminService.getNomenclaturesByType('CIBLE_SUIVI').subscribe({
      next: (options) => this.cibleSuiviOptions.set(options),
      error: () => this.cibleSuiviOptions.set([])
    });

    this.adminService.getNomenclaturesByType('BANCARISATION_STOCKAGE').subscribe({
      next: (options) => this.bancarisationOptions.set(options),
      error: () => this.bancarisationOptions.set([])
    });

    this.adminService.getNomenclaturesByType('OUTIL_SAISIE').subscribe({
      next: (options) => this.outilSaisieOptions.set(options),
      error: () => this.outilSaisieOptions.set([])
    });
  }

  private computeYears(anneeDebut: number | null | undefined, anneeFin: number | null | undefined): void {
    const start = anneeDebut || new Date().getFullYear();
    const end = anneeFin || start + 5;
    this.years = [];
    this.operationAnnees = [];
    for (let y = start; y <= end; y++) {
      this.years.push(y);
      this.operationAnnees.push({
        annee: y,
        periodicite: false,
        budget: null,
        etp: null,
        periodicite_mensuelle: this.emptyMensuelle()
      });
    }
    // Init default monthly template
    this.programmationMensuelleDefaut = this.emptyMensuelle();
  }

  private emptyMensuelle(): Record<string, boolean> {
    const m: Record<string, boolean> = {};
    for (const month of this.months) {
      m[month.toString()] = false;
    }
    return m;
  }

  /**
   * #855 — La fiche diffère-t-elle de ce qui est enregistré ? On compare le
   * contenu qui partirait au serveur (`buildPayload()`), ce qui couvre aussi
   * les tableaux tenus hors du formulaire (budgets, RH, financeurs).
   */
  aDesModificationsNonEnregistrees(): boolean {
    if (this.isReadOnly() || this.chargementEchoue() || this.isLoadingData()) return false;
    try {
      return this.saisieDeReference.differe(this.buildPayload());
    } catch {
      return false;
    }
  }

  /** Après chargement ou enregistrement : la fiche affichée devient la référence. */
  private poserSaisieDeReference(): void {
    try {
      this.saisieDeReference.poser(this.buildPayload());
    } catch {
      // Fiche incomplète (aucune donnée encore) : rien à protéger.
    }
  }

  /** Référence posée une fois les derniers réglages appliqués (au tour suivant). */
  private poserSaisieDeReferenceApresRendu(): void {
    setTimeout(() => this.poserSaisieDeReference());
  }

  private loadOperationIfEdit(): void {
    const opId = this.operationId();
    if (!opId) {
      // #1 — Pré-sélectionne toutes les métriques passées en query
      // (`metriqueIds` au niveau indicateur, fallback `metriqueId` single).
      const prelinkedIds = this.prelinkedMetriqueIds();
      const prelinkedId = this.prelinkedMetriqueId();
      const ids = prelinkedIds.length > 0
        ? prelinkedIds
        : (prelinkedId ? [prelinkedId] : []);
      if (ids.length > 0) {
        this.form.patchValue({ metrique_ids: ids });
      }
      this.isLoadingData.set(false);
      // #641 — reprend le paramétrage de ventilation de la dernière action saisie.
      this.applyVentilationDefaults();
      this.poserSaisieDeReferenceApresRendu();
      return;
    }

    this.chargerAction(opId);
  }

  private chargerAction(opId: number): void {
    this.isLoadingData.set(true);
    this.chargementEchoue.set(false);
    this.enjeuService.getOperation(opId).subscribe({
      next: (operation) => {
        this.existingOperation.set(operation);
        this.populateForm(operation);
        // Verrouille tout le formulaire en mode lecture seule une fois les valeurs chargées
        if (this.isReadOnly()) {
          this.form.disable();
          this.typeActionSearchCtrl.disable();
        }
        this.isLoadingData.set(false);
        this.poserSaisieDeReferenceApresRendu();
      },
      error: () => {
        // #858 — pas de formulaire vide : « Enregistrer » y écrasait l'action
        // (financeurs, types, réglages remis à zéro).
        this.chargementEchoue.set(true);
        this.isLoadingData.set(false);
      }
    });
  }

  /** #858 — relance la lecture de l'action après un échec. */
  reessayerChargement(): void {
    const opId = this.operationId();
    if (opId) this.chargerAction(opId);
  }

  /**
   * #641 — À la création d'une action, pré-remplit le paramétrage du tableau de
   * programmation — mode de ventilation + les deux cases « déclinaison par type
   * de coût » et « coût salarial automatique » (#600) — avec celui de la
   * dernière action du plan dont la programmation a été enregistrée (#930 :
   * lier une action ne compte pas ; sans action, la version précédente) : ce
   * paramétrage est en pratique commun à
   * toutes les actions d'un même plan, le re-saisir action par action est une
   * perte de temps (et une source d'incohérence dans les totaux).
   *
   * Sans plan résolu ou sans action existante, on garde les valeurs par défaut.
   */
  private applyVentilationDefaults(): void {
    const planId = this.planId();
    if (!planId || this.isEditMode() || this.isReadOnly()) return;
    this.enjeuService.getVentilationDefaults(planId).subscribe({
      next: (defaults) => {
        // Aucune action dans le plan : rien à hériter.
        if (!defaults || defaults.source_operation_id == null) return;
        this.parametrageRepris.set({
          libelle: defaults.source_operation_libelle ?? '',
          planParent: !!defaults.source_plan_parent,
        });
        this.declinaisonParTypeCout.set(defaults.declinaison_par_type_cout !== false);
        this.coutSalarialAuto.set(defaults.cout_salarial_auto !== false);
        // #855 — réglages hérités appliqués : ils font partie de la référence.
        this.poserSaisieDeReferenceApresRendu();
        // Passe par onModeToggle pour réaligner la déclinaison par poste et le
        // tableau RH sur le mode hérité.
        this.declinaisonParPoste.set(!!defaults.declinaison_par_poste);
        this.onModeToggle(defaults.ventilation_mode || 'none');
        // #930 (retour du 04/12) — « Par année » / « Globale sur la période »
        // aussi. Seulement sur un tableau encore vide : la bascule cumule ou
        // vide des montants, jamais sans confirmation (`onProgrammationGlobaleToggle`).
        const globale = !!defaults.programmation_globale;
        const saisie = this.operationAnnees.some((_, i) => this.budgetIndexHasData(i));
        if (globale !== this.programmationGlobale() && !saisie) {
          this.applyProgrammationGlobale(globale);
        }
      },
      error: () => {},
    });
  }

  private populateForm(op: Operation): void {
    // Set est_suivi_existant state
    if (op.est_suivi_existant) {
      this.estSuiviExistant.set(true);
    }

    this.form.patchValue({
      libelle: op.libelle,
      id_type_action: op.id_type_action || null,
      id_suivi: op.id_suivi || null,
      id_priorite: op.id_priorite || null,
      action_restauration: op.action_restauration ?? null,
      code_operation: op.code_operation || '',
      numero_manuel: op.numero_manuel ?? null,
      id_referentiel_operations: op.id_referentiel_operations || '',
      description: op.description || '',
      annee_min: op.annee_min || null,
      annee_max: op.annee_max || null,
      // Fréquence & acteurs
      frequence_nombre: op.frequence_nombre || null,
      frequence_unite: op.frequence_unite || null,
      operateurs: op.operateurs || '',
      partenaires: op.partenaires || '',
      metrique_ids: op.metrique_ids || []
    });

    // #367 — conserver le rattachement direct à un indicateur (action sans métrique).
    if ((op as any).id_indicateur) {
      this.prelinkedIndicateurId.set((op as any).id_indicateur);
    }

    // Restore type action autocomplete
    if (op.id_type_action) {
      this.restoreTypeActionAutocomplete(op.id_type_action);
    }

    // #228 — Restaurer la catégorie d'action réserve
    if (op.id_categorie_action_reserve != null) {
      this.categorieActionReserveCtrl.setValue(op.id_categorie_action_reserve);
    } else {
      this.categorieActionReserveCtrl.setValue(null);
    }

    // Populate suivi fields from nested suivi_inventaire
    const suivi = op.suivi_inventaire;
    if (suivi) {
      // Parse taxon references from stored string (JSON avec cd_nom, cf. #563)
      if (suivi.taxon_taxref) {
        this.taxonItems = parseTaxonRefs(suivi.taxon_taxref);
      }
      // Habitats : liste structurée (avec cd_hab, nécessaire aux
      // correspondances) en priorité, sinon le texte `habitat_ref` (#715).
      this.habitatItems = parseSuiviHabitats(suivi);

      this.form.patchValue({
        intitule_suivi: suivi.intitule || '',
        objectif_principal: suivi.objectif_principal || '',
        objectif_secondaire: suivi.objectif_secondaire || '',
        cibles_principales: suivi.cibles_principales || null,
        cible_secondaire: suivi.cible_secondaire || '',
        date_lancement_suivi: dateDepuisISO(suivi.date_lancement_suivi),
        outil_bancarisation: suivi.outil_bancarisation || null,
        outil_saisie: suivi.outil_saisie || null,
        transmission_donnee: suivi.transmission_donnee ?? null,
      });

      // #252 / #732 — liste complète des protocoles du suivi : un bloc chacun.
      this.setProtocoles(
        suivi.protocoles?.length
          ? suivi.protocoles
          : (suivi.protocole ? [suivi.protocole] : []),
      );
    }

    // Disable fields if est_suivi_existant
    if (op.est_suivi_existant) {
      this.setSuiviFieldsEnabled(false);
    }

    // #792 — types d'action complémentaires.
    this.typesComplementaires.set((op.types_action_complementaires || []).map(t => ({
      id_nomenclature: t.id_nomenclature, mnemonique: t.code, cd_nomenclature: t.code, label: t.label,
    })));

    // For CS actions, libelle is synced with inventaire title
    // (#792 : un type complémentaire CS suffit).
    if (op.id_type_action || this.typesComplementaires().length) {
      const opts = this.typeActionOptions();
      const match = opts.find(o => o.id_nomenclature === op.id_type_action);
      let code = match?.cd_nomenclature || match?.mnemonique || '';
      if (!code.startsWith('CS')) {
        code = this.typesComplementaires().find(t => (t.cd_nomenclature || '').startsWith('CS'))
          ?.cd_nomenclature || code;
      }
      if (code.startsWith('CS')) {
        this.form.get('libelle')?.disable();
        this.libelleDisplay.set(op.libelle || '');
        // Charger la liste des inventaires existants (sinon, en mode "suivi existant",
        // le mat-select n'a aucune option et l'intitulé sélectionné n'apparaît pas).
        this.loadInventairesByTypeAction(code);
        // En mode "nouveau suivi", l'intitulé de l'inventaire = libellé de l'action.
        // Si suivi.intitule est vide/manquant, on retombe sur op.libelle pour que le
        // champ ne soit pas vide à l'ouverture de l'édition.
        const currentIntitule = this.form.get('intitule_suivi')?.value;
        if (!currentIntitule && op.libelle) {
          this.form.patchValue({ intitule_suivi: op.libelle });
        }
      }
    }

    // Synchronise les validators conditionnels (notamment intitule_suivi requis
    // pour CS + nouveau suivi) — sinon en édition l'utilisateur peut vider le
    // champ et sauvegarder sans erreur.
    this.syncConditionalValidators();

    // Restore site selections
    if (op.site_ids) {
      for (const siteId of op.site_ids) {
        this.selectedSiteIds[siteId] = true;
      }
      this.selectedSiteIdsVersion.update(v => v + 1);
    }
    // #733 — la case « emprise = sites » est mémorisée avec l'action.
    this.useSiteEmprise.set(!!op.emprise_suit_sites);

    // #735 — programmation globale : le budget et le temps de travail viennent
    // de la ligne globale, rangée dans la colonne « période » (index 0).
    this.programmationGlobale.set(!!op.programmation_globale);

    // Restore operation_annees from relational data
    if (op.operation_annees && op.operation_annees.length > 0) {
      // Merge server data with existing year slots
      for (const serverAnnee of op.operation_annees) {
        const idx = this.operationAnnees.findIndex(a => a.annee === serverAnnee.annee);
        if (idx >= 0) {
          this.operationAnnees[idx] = { ...serverAnnee };
          // Parse decimal strings from DRF (DecimalField serializes as string)
          if (this.operationAnnees[idx].budget != null) {
            this.operationAnnees[idx].budget = parseFloat(String(this.operationAnnees[idx].budget));
          }
          if (this.operationAnnees[idx].etp != null) {
            this.operationAnnees[idx].etp = parseFloat(String(this.operationAnnees[idx].etp));
          }
        } else {
          // Year from server not in plan range: add it
          const parsed = { ...serverAnnee };
          if (parsed.budget != null) parsed.budget = parseFloat(String(parsed.budget));
          if (parsed.etp != null) parsed.etp = parseFloat(String(parsed.etp));
          this.operationAnnees.push(parsed);
          this.years.push(serverAnnee.annee);
        }
      }
      // Re-sort
      this.years.sort((a, b) => a - b);
      this.operationAnnees.sort((a, b) => a.annee - b.annee);
    }

    const budgetSources = this.budgetSourcesOf(op);
    if (budgetSources.length > 0) {
      // Restore per-organisme data
      for (const serverAnnee of budgetSources) {
        const yearIdx = this.operationAnnees.findIndex(a => a.annee === serverAnnee.annee);
        if (yearIdx >= 0 && serverAnnee.organismes) {
          for (const org of serverAnnee.organismes) {
            this.orgBudgets[this.orgKey(yearIdx, org.id_organisme)] = {
              fonct: org.budget_fonctionnement != null ? parseFloat(String(org.budget_fonctionnement)) : null,
              invest: org.budget_investissement != null ? parseFloat(String(org.budget_investissement)) : null,
              etp: org.etp != null ? parseFloat(String(org.etp)) : null,
              // #600 — coût salarial saisi (saisie manuelle) + coûts additionnels.
              coutSalarial: org.cout_salarial != null ? parseFloat(String(org.cout_salarial)) : null,
              coutSalarialInvest: org.cout_salarial_invest != null ? parseFloat(String(org.cout_salarial_invest)) : null,
              coutStage: org.cout_stage != null ? parseFloat(String(org.cout_stage)) : null,
              coutPresta: org.cout_prestataire != null ? parseFloat(String(org.cout_prestataire)) : null,
              autreCout: org.autre_cout != null ? parseFloat(String(org.autre_cout)) : null,
              autreComment: org.autre_cout_commentaire ?? '',
              // #602 — coûts d'investissement (mode « + type de poste »).
              coutPrestaInvest: org.cout_prestataire_invest != null ? parseFloat(String(org.cout_prestataire_invest)) : null,
              autreCoutInvest: org.autre_cout_invest != null ? parseFloat(String(org.autre_cout_invest)) : null,
              autreCommentInvest: org.autre_cout_invest_commentaire ?? '',
            };
          }
        }
      }
    }

    // #560 — Restore RH lines: les lignes serveur sont par année ; on les
    // regroupe par (cible, financé) en lignes portant un nombre de jours par
    // année. `syncRhLines()` remettra ensuite ces lignes dans l'ordre des
    // postes / organismes de référence.
    this.declinaisonParPoste.set(!!op.declinaison_par_poste);
    // #735 — le tableau RH dépend du mode ET de la déclinaison par type de
    // coût : les restaurer avant de réaligner les lignes (`syncRhLines`).
    this.ventilationMode.set((op.ventilation_mode || 'none') as VentilationMode);
    this.declinaisonParTypeCout.set(op.declinaison_par_type_cout !== false);
    if (budgetSources.length > 0) {
      this.rhLines = [];
      const rhMap = new Map<string, (typeof this.rhLines)[number]>();
      for (const serverAnnee of budgetSources) {
        const yearIdx = this.operationAnnees.findIndex(a => a.annee === serverAnnee.annee);
        if (yearIdx < 0 || !serverAnnee.rh_lignes) continue;
        for (const l of serverAnnee.rh_lignes) {
          const categorie: CategorieDepense =
            l.categorie_depense ?? this.categorieFromFinance(!!l.finance);
          const key = `${l.id_poste ?? ''}|${l.id_organisme ?? ''}|${categorie}`;
          let line = rhMap.get(key);
          if (!line) {
            line = {
              id_poste: l.id_poste ?? null,
              id_organisme: l.id_organisme ?? null,
              finance: this.financeFromCategorie(categorie),
              categorie_depense: categorie,
              jours: {},
              derived: false,
            };
            rhMap.set(key, line);
            this.rhLines.push(line);
          }
          line.jours[yearIdx] = l.jours != null ? parseFloat(String(l.jours)) : null;
        }
      }
      this.syncRhLines();
    }

    // Restore ventilation mode from backend (or infer for legacy data)
    const savedMode = (op.ventilation_mode || 'none') as VentilationMode;
    this.ventilationMode.set(savedMode);
    // #600 (retour 08/2026) — réglages du tableau budgétaire (cochés par défaut).
    this.declinaisonParTypeCout.set(op.declinaison_par_type_cout !== false);
    this.coutSalarialAuto.set(op.cout_salarial_auto !== false);
    // #600/#624 — le layout de saisie découle du mode ET de la déclinaison par
    // type de coût : `by_org_type_poste` réutilise le stockage par organisme ;
    // `by_type_poste` a son propre détail de coûts au niveau de l'année.
    const layout = this.budgetMode();
    const savedBudgetMode = layout === 'by_org_type_poste' ? 'by_org_type' : layout;

    if (budgetSources.length > 0) {
      if (savedBudgetMode === 'by_org') {
        for (const serverAnnee of budgetSources) {
          const yearIdx = this.operationAnnees.findIndex(a => a.annee === serverAnnee.annee);
          if (yearIdx >= 0 && serverAnnee.organismes) {
            for (const org of serverAnnee.organismes) {
              this.orgByOrgData[`${yearIdx}-${org.id_organisme}`] = {
                budget: org.budget_fonctionnement != null ? parseFloat(String(org.budget_fonctionnement)) : null,
                etp: org.etp != null ? parseFloat(String(org.etp)) : null,
              };
            }
          }
        }
      } else if (savedBudgetMode === 'by_type') {
        for (const serverAnnee of budgetSources) {
          const yearIdx = this.operationAnnees.findIndex(a => a.annee === serverAnnee.annee);
          if (yearIdx >= 0) {
            this.typeBudgets[yearIdx] = {
              fonct: serverAnnee.budget_fonctionnement != null ? parseFloat(String(serverAnnee.budget_fonctionnement)) : null,
              invest: serverAnnee.budget_investissement != null ? parseFloat(String(serverAnnee.budget_investissement)) : null,
              etp: serverAnnee.etp != null ? parseFloat(String(serverAnnee.etp)) : null,
            };
          }
        }
      } else if (savedBudgetMode === 'by_type_poste') {
        // #624 — détail des coûts porté par l'année. Les enveloppes
        // fonctionnement / investissement saisies AVANT #624 (quand ce mode
        // réutilisait le layout « par type de budget ») sont réinjectées dans
        // « Autres coûts » : rien n'est perdu, et le montant reste corrigeable.
        for (const serverAnnee of budgetSources) {
          const yearIdx = this.operationAnnees.findIndex(a => a.annee === serverAnnee.annee);
          if (yearIdx < 0) continue;
          const num = (v: unknown): number | null =>
            v != null ? parseFloat(String(v)) : null;
          const legacyFonct = num(serverAnnee.budget_fonctionnement);
          const legacyInvest = num(serverAnnee.budget_investissement);
          const autreCout = num(serverAnnee.autre_cout);
          const autreCoutInvest = num(serverAnnee.autre_cout_invest);
          this.typeCosts[yearIdx] = {
            coutSalarial: num(serverAnnee.cout_salarial),
            coutSalarialInvest: num(serverAnnee.cout_salarial_invest),
            coutStage: num(serverAnnee.cout_stage),
            coutPresta: num(serverAnnee.cout_prestataire),
            autreCout: autreCout ?? legacyFonct,
            autreComment: serverAnnee.autre_cout_commentaire ?? '',
            coutPrestaInvest: num(serverAnnee.cout_prestataire_invest),
            autreCoutInvest: autreCoutInvest ?? legacyInvest,
            autreCommentInvest: serverAnnee.autre_cout_invest_commentaire ?? '',
          };
          this.typeBudgets[yearIdx] = {
            fonct: legacyFonct, invest: legacyInvest,
            etp: num(serverAnnee.etp),
          };
        }
      } else if (savedBudgetMode === 'none') {
        for (const serverAnnee of budgetSources) {
          const yearIdx = this.operationAnnees.findIndex(a => a.annee === serverAnnee.annee);
          if (yearIdx >= 0) {
            this.directTotals[yearIdx] = {
              budget: serverAnnee.budget != null ? parseFloat(String(serverAnnee.budget)) : null,
              etp: serverAnnee.etp != null ? parseFloat(String(serverAnnee.etp)) : null,
            };
          }
        }
      }
      // Mode by_org_type: orgBudgets already populated above (lines 634-638)
    }

    // Restore default monthly template
    if (op.programmation_mensuelle_defaut && Object.keys(op.programmation_mensuelle_defaut).length > 0) {
      this.programmationMensuelleDefaut = { ...op.programmation_mensuelle_defaut };
    }

    // Restore finances (#790 : montant, catégorie libre propre au plan)
    if (op.finances && op.finances.length > 0) {
      this.finances = op.finances.map(f => ({
        ...f,
        categorie_libre: f.financeur_categorie_libre || '',
        id_categorie: f.id_categorie ?? (f.financeur_categorie_libre ? this.AUTRE_CATEGORIE_FINANCE : null),
        montant: f.montant ?? null,
      }));
    }
    this.financeursBilan.set(op.financeurs_bilan ?? null);
  }

  save(): void {
    // #452 — un indicateur de réponse doit avoir un intitulé pour valider l'action.
    const titleMissing = this.hasMissingResponseTitle();
    if (this.form.invalid || titleMissing) {
      this.form.markAllAsTouched();
      if (titleMissing) {
        this.showResponseTitleErrors.set(true);
        this.snackBar.open(
          this.translate.instant('enjeux.operations.indicateurReponseTitleRequired'),
          this.translate.instant('common.actions.close'),
          { duration: 5000 },
        );
      } else {
        this.showValidationErrorMessage();
      }
      this.scrollToError();
      return;
    }
    this.submitToApi(this.buildPayload(), { stayOnForm: false, statut: 'valide' });
  }

  /**
   * Enregistrement sans validation des champs requis.
   * L'utilisateur reste sur le formulaire :
   *  - en édition : aucune navigation, snackbar de confirmation
   *  - en création : redirection silencieuse vers l'URL d'édition de l'opération créée,
   *    pour que les enregistrements suivants soient des PATCH plutôt que des POST.
   *
   * #251 — Force le statut à 'draft' : tant que l'utilisateur n'a pas explicitement
   * cliqué sur « Valider », l'action est considérée comme brouillon (chip dans les listes).
   */
  saveDraft(): void {
    // #792 (Q2 → c) — même en brouillon, une action à plusieurs types a un libellé.
    if (this.libelleManquant()) {
      const ctrl = this.form.get('libelle');
      ctrl?.markAsTouched();
      ctrl?.updateValueAndValidity();
      this.snackBar.open(
        this.translate.instant('enjeux.operations.typesComplementaires.libelleObligatoire'),
        this.translate.instant('common.actions.close'),
        { duration: 5000 },
      );
      return;
    }
    this.submitToApi(this.buildPayload(), { stayOnForm: true, statut: 'draft' });
  }

  /** #792 — plusieurs types d'action et aucun libellé (ni intitulé de suivi). */
  libelleManquant(): boolean {
    return this.typesComplementaires().length > 0
      && !(this.form.getRawValue().libelle || '').trim();
  }

  // ===========================================================================
  // Section Indicateurs de réponse — CRUD inline
  // ===========================================================================

  /**
   * Met à jour le signal `existingOperation` en patchant la métrique passée.
   * Utilisé pour appliquer immédiatement les changements locaux après un PATCH
   * API réussi, sans avoir à refetch l'opération complète.
   */
  private patchLocalMetrique(metriqueId: number, patch: Partial<{
    nom_metrique: string; indicateur_nom: string; etat_reference: string;
    type_metrique_id: number | null; type_metrique_label: string | null;
    // #452 — format (id + mnémonique) pour le toggle simple/grille.
    format_metrique_id: number | null; format_metrique_mnemonique: string | null;
  }>): void {
    const op = this.existingOperation();
    if (!op?.metriques) return;
    const updated = op.metriques.map(m =>
      m.id_metrique === metriqueId ? { ...m, ...patch } : m,
    );
    this.existingOperation.set({ ...op, metriques: updated });
  }

  /** Bouton "+ Ajouter un indicateur de réponse" : crée Indicateur + Métrique côté backend. */
  addResponseIndicator(): void {
    const opId = this.operationId();
    if (!opId) {
      // En création : l'action n'existe pas encore côté serveur. On collecte
      // l'indicateur de réponse en mémoire ; il sera créé à l'enregistrement.
      // #398 — la métrique reste vide tant que l'utilisateur ne l'a pas nommée :
      // un indicateur de réponse sans métrique nommée ne doit pas afficher de chip.
      this.pendingResponseIndicators.push({
        nom_indicateur: this.translate.instant('enjeux.operations.newIndicatorDefault'),
        nom_metrique: '',
        type_metrique_id: null,
        valeur_cible: '',
        format_metrique_id: this.formatId('SIMPLE'),
      });
      return;
    }
    const defaultNom = this.translate.instant('enjeux.operations.newIndicatorDefault');
    this.enjeuService.createOperationResponseIndicator(opId, {
      nom_indicateur: defaultNom,
    }).subscribe({
      next: (created) => {
        const op = this.existingOperation();
        if (!op) return;
        const newRef = {
          id_metrique: created.id_metrique,
          nom_metrique: created.nom_metrique,
          indicateur_id: created.id_indicateur,
          indicateur_nom: created.nom_indicateur,
          // create-indicator crée toujours un indicateur de type REPONSE.
          indicateur_type: 'REPONSE',
          etat_reference: created.etat_reference,
          type_metrique_id: created.type_metrique,
          type_metrique_label: null,
        };
        this.existingOperation.set({
          ...op,
          metriques: [...(op.metriques || []), newRef],
        });
        // NB : pas de synchro avec `metrique_ids` — les métriques d'indicateurs de
        // réponse n'appartiennent pas à cette liste (gérées à part côté backend).
      },
      error: (err) => {
        const msg = err?.error?.detail
          || this.translate.instant('enjeux.operations.indicateursAddError');
        this.snackBar.open(msg, this.translate.instant('common.actions.close'), { duration: 4000 });
      },
    });
  }

  /** Bouton corbeille : supprime l'indicateur de réponse (et sa métrique). Un
   *  indicateur de réponse est propre à l'action ; une fois retiré il ne doit
   *  plus exister. La suppression de l'indicateur cascade sur sa métrique et sur
   *  le lien op ↔ métrique. Comme les métriques de réponse ne transitent pas par
   *  `metrique_ids` (gérées à part côté backend), aucun risque de re-création au save. */
  removeResponseIndicator(metriqueId: number): void {
    const opId = this.operationId();
    if (!opId) return;
    const met = this.existingOperation()?.metriques?.find(m => m.id_metrique === metriqueId);
    const indicateurId = met?.indicateur_id ?? null;

    const onRemoved = () => {
      // #452 — purger l'état de grille en attente (sinon un flush au submit
      // tenterait de PATCHer une métrique supprimée → 404).
      this.latestGridData.delete(metriqueId);
      const op = this.existingOperation();
      if (op?.metriques) {
        this.existingOperation.set({
          ...op,
          metriques: op.metriques.filter(m => m.id_metrique !== metriqueId),
        });
      }
    };
    const onError = (err: unknown) => {
      if (this.handlePlanLocked(err)) return;
      // #829 — indicateur de réponse dont la métrique porte des mesures.
      if (ouvrirSiSuppressionRefusee(this.dialog, err)) return;
      this.snackBar.open(
        this.translate.instant('enjeux.operations.indicateursRemoveError'),
        this.translate.instant('common.actions.close'),
        { duration: 4000 },
      );
    };

    // Cas nominal : on supprime l'indicateur de réponse (cascade métrique + lien).
    if (indicateurId) {
      this.enjeuService.deleteIndicateur(indicateurId).subscribe({ next: onRemoved, error: onError });
      return;
    }
    // Filet : indicateur inconnu → on se contente de retirer le lien.
    this.enjeuService.unlinkOperationMetrique(opId, metriqueId).subscribe({ next: onRemoved, error: onError });
  }

  /** Retire un indicateur de réponse en attente (création, non encore enregistré). */
  removePendingResponseIndicator(index: number): void {
    this.pendingResponseIndicators.splice(index, 1);
  }

  /** Sauvegarde le titre de l'indicateur (on blur de l'input). */
  saveIndicatorName(indicateurId: number, metriqueId: number, value: string): void {
    if (!indicateurId) return;
    const trimmed = (value || '').trim();
    this.enjeuService.updateIndicateur(indicateurId, { nom_indicateur: trimmed }).subscribe({
      next: () => this.patchLocalMetrique(metriqueId, { indicateur_nom: trimmed }),
      error: (err) => this.signalerEchecEnregistrement(err),
    });
  }

  /** Sauvegarde le nom de la métrique. */
  saveMetricName(metriqueId: number, value: string): void {
    const trimmed = (value || '').trim();
    this.enjeuService.updateMetrique(metriqueId, { nom_metrique: trimmed }).subscribe({
      next: () => this.patchLocalMetrique(metriqueId, { nom_metrique: trimmed }),
      error: (err) => this.signalerEchecEnregistrement(err),
    });
  }

  /** Sauvegarde le type de métrique (dropdown). */
  saveMetricType(metriqueId: number, typeId: number | null): void {
    const payload = { type_metrique: typeId ?? undefined } as any;
    this.enjeuService.updateMetrique(metriqueId, payload).subscribe({
      next: () => {
        const label = this.typeMetriqueOptions().find(o => o.id_nomenclature === typeId)?.label || null;
        this.patchLocalMetrique(metriqueId, { type_metrique_id: typeId, type_metrique_label: label });
      },
      error: (err) => this.signalerEchecEnregistrement(err),
    });
  }

  /** Sauvegarde la valeur cible (mappée sur Metrique.etat_reference). */
  saveMetricTarget(metriqueId: number, value: string): void {
    const trimmed = (value || '').trim();
    this.enjeuService.updateMetrique(metriqueId, { etat_reference: trimmed }).subscribe({
      next: () => this.patchLocalMetrique(metriqueId, { etat_reference: trimmed }),
      error: (err) => this.signalerEchecEnregistrement(err),
    });
  }

  // ===========================================================================
  // #452 — Format grille des indicateurs de réponse
  // ===========================================================================

  /** Mnémonique du type de métrique (NUMERIQUE par défaut), depuis la nomenclature. */
  getMetriqueTypeMnemonique(typeMetriqueId: number | null | undefined): string {
    if (!typeMetriqueId) return 'NUMERIQUE';
    return this.typeMetriqueOptions().find(o => o.id_nomenclature === typeMetriqueId)?.mnemonique || 'NUMERIQUE';
  }

  /** MetriqueFormData (éditeur de grille) d'une métrique de réponse sauvegardée,
   *  construite à la demande et mémoïsée pour conserver l'état d'édition. */
  responseGridData(ref: MetriqueRef): MetriqueFormData {
    let data = this.responseFormDataMap.get(ref.id_metrique);
    if (!data) {
      data = metriqueRefToFormData(ref);
      this.responseFormDataMap.set(ref.id_metrique, data);
    }
    return data;
  }

  /** Bascule le format (SIMPLE / GRILLE) d'une métrique de réponse sauvegardée.
   *  Mise à jour **optimiste** : l'éditeur de grille (et son champ « Type de grille
   *  de métrique ») s'affiche immédiatement, sans attendre l'aller-retour serveur
   *  qui bloquait le rendu (#452 — retour de test). En cas d'échec réseau, on
   *  restaure l'état précédent. */
  setResponseFormat(ref: MetriqueRef, grille: boolean): void {
    const formatId = this.formatId(grille ? 'GRILLE' : 'SIMPLE');
    const previous = {
      format_metrique_id: ref.format_metrique_id ?? null,
      format_metrique_mnemonique: ref.format_metrique_mnemonique ?? null,
    };
    this.patchLocalMetrique(ref.id_metrique, {
      format_metrique_id: formatId,
      format_metrique_mnemonique: grille ? 'GRILLE' : 'SIMPLE',
    });
    this.enjeuService.updateMetrique(ref.id_metrique, { format_metrique: formatId }).subscribe({
      // #452 — en cas d'échec (ex. plan devenu non modifiable → 403), on restaure
      // l'état précédent ET on l'explique : sans message, l'utilisateur voyait la
      // case « se cocher puis se décocher » sans comprendre pourquoi.
      error: (err: unknown) => {
        this.patchLocalMetrique(ref.id_metrique, previous);
        if (this.handlePlanLocked(err)) return;
        this.snackBar.open(
          this.translate.instant('enjeux.operations.formatGrilleSaveError'),
          this.translate.instant('common.actions.close'),
          { duration: 5000 },
        );
      },
    });
  }

  /** L'éditeur de grille a émis une modification → auto-sauvegarde débouncée.
   *  On mémorise aussi le dernier état pour pouvoir le flusher au submit (#452). */
  onResponseGridChange(metriqueId: number, data: MetriqueFormData): void {
    this.latestGridData.set(metriqueId, data);
    this.gridSave$.next({ metriqueId, data });
  }

  /** Bascule le format d'un indicateur de réponse en attente (création). */
  setPendingResponseFormat(pi: OperationFormComponent['pendingResponseIndicators'][number], grille: boolean): void {
    pi.format_metrique_id = this.formatId(grille ? 'GRILLE' : 'SIMPLE');
    if (grille && !pi.formData) {
      const fd = blankMetriqueFormData();
      fd.nom_metrique = pi.nom_metrique;
      fd.type_metrique = pi.type_metrique_id;
      fd.etat_reference = pi.valeur_cible;
      pi.formData = fd;
    }
  }
  isPendingGrille(pi: OperationFormComponent['pendingResponseIndicators'][number]): boolean {
    return this.isGrilleFormat(pi.format_metrique_id);
  }

  private buildPayload(): OperationCreatePayload {
    const fv = this.form.value;

    // getRawValue() includes disabled fields (for readonly suivi mode)
    const rawFv = this.form.getRawValue();

    // Use rawFv for libelle since it may be disabled (auto-filled from inventaire)
    let libelle = rawFv.libelle?.trim() || '';
    // #792 (Q2 → c) — avec plusieurs types, le libellé est obligatoire : il
    // ne reprend pas celui du type principal (refus du serveur sinon).
    const plusieursTypes = this.typesComplementaires().length > 0;
    if (!libelle && !plusieursTypes) {
      // #784 — l'intitulé reprend le libellé du type, sans son code (déjà
      // affiché à côté de l'action).
      libelle = this.selectedTypeAction()?.label?.trim() || '';
    }
    if (!libelle && !plusieursTypes) {
      libelle = this.translate.instant('enjeux.operations.draftPlaceholderLibelle');
    }

    const payload: OperationCreatePayload = {
      libelle,
      types_action_complementaires_ids: this.typesComplementaires().map(t => t.id_nomenclature),
    };

    if (fv.id_type_action) payload.id_type_action = fv.id_type_action;
    // #751 — action à actualiser : si un autre référent choisit le type
    // pendant que la fiche est ouverte, le serveur refuse d'écraser son choix.
    if (this.existingOperation()?.type_action_a_actualiser) {
      // #776 — l'ancien type reste en place pendant la cohabitation.
      payload.id_type_action_attendu = this.existingOperation()?.id_type_action ?? null;
    }
    if (fv.id_priorite) payload.id_priorite = fv.id_priorite;
    // #663 — null tant que non renseigné (« Enregistrer » sans validation).
    payload.action_restauration = fv.action_restauration ?? null;
    // #228 — Catégorie d'action réserve (optionnel).
    const catReserve = this.categorieActionReserveCtrl.value;
    if (catReserve != null) {
      payload.id_categorie_action_reserve = catReserve;
    } else {
      payload.id_categorie_action_reserve = null;
    }
    if (fv.code_operation?.trim()) payload.code_operation = fv.code_operation.trim();
    // #485 — Numéro fixé manuellement dans le code : vide/0/invalide = retour à
    // la numérotation automatique (null envoyé explicitement pour l'effacer).
    const rawNumero = fv.numero_manuel;
    payload.numero_manuel = rawNumero != null && rawNumero > 0 ? Math.floor(rawNumero) : null;
    if (fv.id_referentiel_operations?.trim()) payload.id_referentiel_operations = fv.id_referentiel_operations.trim();
    if (fv.description?.trim()) payload.description = fv.description.trim();
    if (fv.annee_min != null) payload.annee_min = fv.annee_min;
    if (fv.annee_max != null) payload.annee_max = fv.annee_max;

    // est_suivi_existant
    payload.est_suivi_existant = this.estSuiviExistant();

    // If existing suivi selected, pass id_suivi
    if (this.estSuiviExistant() && fv.id_suivi) {
      payload.id_suivi = fv.id_suivi;
    }

    // Build nested suivi_inventaire from form fields (only if CS action and not "existing suivi" mode)
    if (this.isCSAction() && !this.estSuiviExistant()) {
      const suiviData: Record<string, unknown> = {};
      // Intitulé de l'inventaire (requis pour les nouveaux)
      if (fv.intitule_suivi?.trim()) suiviData['intitule'] = fv.intitule_suivi.trim();
      // Propager le type d'action CS sélectionné
      // #792 — le suivi prend le type CS de l'action (principal ou complémentaire).
      const typeSuivi = this.typeDeSuivi()?.id_nomenclature ?? fv.id_type_action;
      if (typeSuivi) suiviData['id_type_action'] = typeSuivi;
      // #715 — chaque champ est envoyé, vide compris : un champ omis gardait sa
      // valeur précédente, ce qui empêchait d'effacer une saisie.
      suiviData['objectif_principal'] = (rawFv.objectif_principal || '').trim();
      suiviData['objectif_secondaire'] = (rawFv.objectif_secondaire || '').trim();
      suiviData['cibles_principales'] = rawFv.cibles_principales || '';
      suiviData['cible_secondaire'] = rawFv.cible_secondaire || '';
      // Taxons : JSON (préserve cd_nom, gère les virgules dans les noms) — #563
      suiviData['taxon_taxref'] = serializeTaxonRefs(this.taxonItems);
      // Habitats : `habitats` (avec cd_hab, pour les correspondances) et
      // `habitat_ref` (noms) toujours ensemble, comme le module Inventaires (#715).
      Object.assign(suiviData, serializeSuiviHabitats(this.habitatItems));
      suiviData['date_lancement_suivi'] = this.formatDate(rawFv.date_lancement_suivi) ?? null;
      suiviData['outil_bancarisation'] = rawFv.outil_bancarisation || '';
      suiviData['outil_saisie'] = rawFv.outil_saisie || '';
      suiviData['transmission_donnee'] = rawFv.transmission_donnee ?? null;

      // #252 / #715 / #732 — chaque protocole saisi est fusionné avec le
      // protocole existant de même id : les champs que la fiche action ne
      // connaît pas (période de suivi, documentation…) sont conservés.
      const protocoles = protocolesDepuisAction(
        this.suiviProtocoles(),
        this.protocolesArray.getRawValue().map((p) => this.protocoleSaisi(p)),
      );
      if (protocoles) suiviData['protocoles'] = protocoles;

      if (Object.keys(suiviData).length > 0) {
        payload.suivi_inventaire = suiviData;
      }
    }

    // Fréquence
    if (fv.frequence_nombre != null) payload.frequence_nombre = fv.frequence_nombre;
    if (fv.frequence_unite) payload.frequence_unite = fv.frequence_unite;
    if (fv.operateurs?.trim()) payload.operateurs = fv.operateurs.trim();
    if (fv.partenaires?.trim()) payload.partenaires = fv.partenaires.trim();
    // #343 — financeur textuel supprimé : on n'envoie plus le champ libre (financeurs structurés via `finances`).
    if (fv.metrique_ids?.length) payload.metrique_ids = fv.metrique_ids;
    // #367/#398 — toujours rattacher l'action à son indicateur parent
    // (rattachement direct OU indicateur de la métrique pré-liée). Sans ça,
    // une action sans métrique restait orpheline et n'apparaissait nulle part.
    const indId = this.currentIndicateurId();
    if (indId) payload.id_indicateur = indId;

    // Sites
    const siteIds = Object.entries(this.selectedSiteIds)
      .filter(([_, selected]) => selected)
      .map(([id, _]) => parseInt(id, 10));
    if (siteIds.length) payload.site_ids = siteIds;

    // Template mensuel (mêmes mois chaque année)
    payload.programmation_mensuelle_defaut = { ...this.programmationMensuelleDefaut };

    // Mode de ventilation du budget (#600 : le layout budget suit budgetMode()).
    const mode = this.budgetMode();
    payload.ventilation_mode = this.ventilationMode();
    // Persistée telle qu'affichée (modes « + type de poste » ou case cochée).
    payload.declinaison_par_poste = this.rhMode() === 'postes';
    // #600 (retour 08/2026) — réglages du tableau budgétaire.
    payload.declinaison_par_type_cout = this.declinaisonParTypeCout();
    payload.cout_salarial_auto = this.coutSalarialCalcule();

    // Operation annees: apply the monthly template to all years + per-organisme data
    const orgs = this.availableOrganismes();
    type OrgEntry = {
      id_organisme: number;
      budget_fonctionnement: number | null; budget_investissement: number | null;
      cout_salarial?: number | null; cout_salarial_invest?: number | null;
      cout_stage: number | null; cout_prestataire: number | null;
      autre_cout: number | null; autre_cout_commentaire: string;
      cout_prestataire_invest?: number | null;
      autre_cout_invest?: number | null; autre_cout_invest_commentaire?: string;
      etp: number | null;
    };
    const anneesToSave = this.operationAnnees.map((a, idx) => {
      const base = {
        annee: a.annee,
        periodicite: a.periodicite,
        periodicite_mensuelle: { ...this.programmationMensuelleDefaut },
        // #560 — lignes RH de l'année (les lignes sans jours pour cette année
        // sont ignorées). Indépendant du mode de ventilation budgétaire.
        rh_lignes: this.rhLines
          .map(l => ({
            id_poste: l.id_poste,
            id_organisme: l.id_organisme,
            jours: l.jours[idx] ?? null,
            finance: l.finance,
            categorie_depense: l.categorie_depense,
          }))
          // Une ligne sans cible reste valide (« temps non affecté »). Seul le
          // nombre de jours est discriminant : les lignes dérivées laissées
          // vides ne sont pas enregistrées.
          .filter(l => l.jours != null),
      };

      if (mode === 'none') {
        // Mode 1: Pas de ventilation — totaux directs
        const directData = this.getDirectTotal(idx);
        return { ...base, budget: directData.budget, etp: directData.etp, budget_fonctionnement: null, budget_investissement: null, organismes: [] as OrgEntry[] };
      }

      if (mode === 'by_type') {
        // Mode 3: Par type de budget (global, sans organismes)
        const typeData = this.getTypeBudget(idx);
        const totalBudget = (typeData.fonct || 0) + (typeData.invest || 0);
        return { ...base, budget: totalBudget || null, etp: typeData.etp, budget_fonctionnement: typeData.fonct, budget_investissement: typeData.invest, organismes: [] as OrgEntry[] };
      }

      if (mode === 'by_type_poste') {
        // Mode 5 (#624): Par type de budget + type de poste — même détail des
        // coûts que la ventilation maximale, sans organisme. Les budgets
        // fonct/invest sont DÉRIVÉS des composants : on ne les stocke pas,
        // sinon l'export les recompterait par-dessus le détail.
        const c = this.getTypeCost(idx);
        const total = this.getTypePosteTotal(idx);
        return {
          ...base,
          budget: total || null,
          etp: this.getTypeBudget(idx).etp,
          budget_fonctionnement: null,
          budget_investissement: null,
          // Coût salarial : stocké seulement quand il est saisi (#600).
          cout_salarial: this.coutSalarialCalcule() ? null : c.coutSalarial,
          cout_salarial_invest: this.coutSalarialCalcule() ? null : c.coutSalarialInvest,
          cout_stage: c.coutStage,
          cout_prestataire: c.coutPresta,
          autre_cout: c.autreCout,
          autre_cout_commentaire: c.autreComment ?? '',
          cout_prestataire_invest: c.coutPrestaInvest,
          autre_cout_invest: c.autreCoutInvest,
          autre_cout_invest_commentaire: c.autreCommentInvest ?? '',
          organismes: [] as OrgEntry[],
        };
      }

      if (mode === 'by_org') {
        // Mode 2: Par organisme (totaux, sans fonct/invest)
        const orgEntries: OrgEntry[] = [];
        for (const org of orgs) {
          const data = this.getOrgByOrgData(idx, org.id_organisme);
          if (data.budget != null || data.etp != null) {
            orgEntries.push({
              id_organisme: org.id_organisme,
              budget_fonctionnement: data.budget,
              budget_investissement: null,
              cout_stage: null, cout_prestataire: null,
              autre_cout: null, autre_cout_commentaire: '',
              etp: data.etp,
            });
          }
        }
        const totalBudget = orgEntries.reduce((sum, o) => sum + (o.budget_fonctionnement || 0), 0);
        const totalEtp = orgEntries.reduce((sum, o) => sum + (o.etp || 0), 0);
        return { ...base, budget: orgEntries.length > 0 ? totalBudget : null, etp: orgEntries.length > 0 ? totalEtp : null, budget_fonctionnement: null, budget_investissement: null, organismes: orgEntries };
      }

      if (mode === 'by_org_type') {
        // Mode 4: by_org_type — Par organisme + type de budget (#602c :
        // fonctionnement / investissement saisis, sans détail des coûts).
        const orgEntries: OrgEntry[] = [];
        for (const org of orgs) {
          const data = this.getOrgBudget(idx, org.id_organisme);
          if (data.fonct != null || data.invest != null || data.etp != null) {
            orgEntries.push({
              id_organisme: org.id_organisme,
              budget_fonctionnement: data.fonct,
              budget_investissement: data.invest,
              cout_stage: null, cout_prestataire: null,
              autre_cout: null, autre_cout_commentaire: '',
              etp: data.etp,
            });
          }
        }
        const totalBudget = orgEntries.reduce((sum, o) => sum + (o.budget_fonctionnement || 0) + (o.budget_investissement || 0), 0);
        const totalEtp = orgEntries.reduce((sum, o) => sum + (o.etp || 0), 0);
        return { ...base, budget: orgEntries.length > 0 ? totalBudget : a.budget, etp: orgEntries.length > 0 ? totalEtp : a.etp, budget_fonctionnement: null, budget_investissement: null, organismes: orgEntries };
      }

      // Mode 6: by_org_type_poste — Par organisme + type de budget + type de
      // poste (#602). Budgets fonct/invest CALCULÉS depuis leurs composants
      // (coût salarial auto + prestataire + autres, séparés fonct/invest).
      const orgEntries: OrgEntry[] = [];
      for (const org of orgs) {
        const data = this.getOrgBudget(idx, org.id_organisme);
        const fonctTotal = this.getOrgFonctTotal(idx, org.id_organisme);
        const investTotal = this.getOrgInvestTotal(idx, org.id_organisme);
        const hasData = data.coutStage != null || data.coutPresta != null || data.autreCout != null
          || data.coutSalarial != null || data.coutSalarialInvest != null
          || (data.autreComment ?? '') !== ''
          || data.coutPrestaInvest != null || data.autreCoutInvest != null
          || (data.autreCommentInvest ?? '') !== ''
          || fonctTotal !== 0 || investTotal !== 0 || data.etp != null;
        if (hasData) {
          orgEntries.push({
            id_organisme: org.id_organisme,
            // Les budgets fonct/invest sont DÉRIVÉS des composants (coût salarial
            // auto + stage + prestataire + autres) : on ne les stocke pas, sinon
            // l'export les recompterait par-dessus le détail des coûts.
            budget_fonctionnement: null,
            budget_investissement: null,
            // Coût salarial : stocké seulement quand il est saisi (#600).
            cout_salarial: this.coutSalarialCalcule() ? null : data.coutSalarial,
            cout_salarial_invest: this.coutSalarialCalcule() ? null : data.coutSalarialInvest,
            // #600 Q2b — coût stage (fonctionnement) réintégré.
            cout_stage: data.coutStage,
            cout_prestataire: data.coutPresta,
            autre_cout: data.autreCout,
            autre_cout_commentaire: data.autreComment ?? '',
            cout_prestataire_invest: data.coutPrestaInvest,
            autre_cout_invest: data.autreCoutInvest,
            autre_cout_invest_commentaire: data.autreCommentInvest ?? '',
            etp: data.etp,
          });
        }
      }
      // Total grand budget = somme des totaux organisme (fonct + invest calculés).
      const totalBudget = orgs.reduce((sum, org) => sum + this.getOrgPosteTotal(idx, org.id_organisme), 0);
      const totalEtp = orgEntries.reduce((sum, o) => sum + (o.etp || 0), 0);
      return { ...base, budget: orgEntries.length > 0 ? totalBudget : a.budget, etp: orgEntries.length > 0 ? totalEtp : a.etp, budget_fonctionnement: null, budget_investissement: null, organismes: orgEntries };
    });

    // #735 — sans type de budget (« aucune », « par organisme »), le détail des
    // coûts ne porte rien côté investissement.
    if (!this.showInvest()) {
      const noInvest = { cout_salarial_invest: null, cout_prestataire_invest: null,
        autre_cout_invest: null, autre_cout_invest_commentaire: '' };
      for (const a of anneesToSave as Array<Record<string, any>>) {
        if ('cout_prestataire_invest' in a) Object.assign(a, noInvest);
        for (const o of a['organismes'] as OrgEntry[]) Object.assign(o, noInvest);
      }
    }

    // #735 — programmation globale : le budget et le temps de travail saisis
    // dans la colonne « période » (index 0) vont sur la ligne globale ; les
    // années ne gardent que leur programmation (périodicité, mois).
    payload.programmation_globale = this.programmationGlobale();
    if (this.programmationGlobale() && anneesToSave.length) {
      const { annee: _a, periodicite: _p, periodicite_mensuelle: _m, ...globale } = anneesToSave[0];
      payload.operation_annee_globale = globale;
      const sansBudget = {
        budget: null, etp: null, budget_fonctionnement: null, budget_investissement: null,
        cout_salarial: null, cout_salarial_invest: null, cout_stage: null,
        cout_prestataire: null, autre_cout: null, autre_cout_commentaire: '',
        cout_prestataire_invest: null, autre_cout_invest: null, autre_cout_invest_commentaire: '',
        rh_lignes: [] as typeof anneesToSave[number]['rh_lignes'],
      };
      // Les organismes restent rattachés à chaque année, sans montant : le
      // réalisé par organisme, saisi année par année, s'y accroche.
      const organismesVides: OrgEntry[] = globale.organismes.map(o => ({
        id_organisme: o.id_organisme,
        budget_fonctionnement: null, budget_investissement: null,
        cout_salarial: null, cout_salarial_invest: null,
        cout_stage: null, cout_prestataire: null, autre_cout: null, autre_cout_commentaire: '',
        cout_prestataire_invest: null, autre_cout_invest: null, autre_cout_invest_commentaire: '',
        etp: null,
      }));
      anneesToSave.forEach((a, i) => {
        anneesToSave[i] = { ...a, ...sansBudget, organismes: organismesVides.map(o => ({ ...o })) };
      });
    } else {
      payload.operation_annee_globale = null;
    }

    const hasAnneeData = anneesToSave.some(
      a => a.periodicite || a.budget != null || a.etp != null ||
        a.organismes.length > 0 ||
        a.rh_lignes.length > 0 ||
        Object.values(a.periodicite_mensuelle).some(v => v)
    ) || this.programmationGlobale();
    if (hasAnneeData) {
      payload.operation_annees = anneesToSave;
    }

    // Finances (relational) — toujours envoyées : retirer le dernier
    // financeur doit vider la liste côté serveur. #790 : le serveur rattache
    // chaque ligne au financeur du plan (même nom + même catégorie).
    payload.finances = this.finances
      .filter(f => f.libelle?.trim())
      .map(f => {
        const autre = f.id_categorie === this.AUTRE_CATEGORIE_FINANCE;
        const montant = f.montant === '' || f.montant == null ? null : Number(f.montant);
        return {
          libelle: f.libelle.trim(),
          id_categorie: autre ? null : (f.id_categorie || null),
          categorie_libre: autre ? (f.categorie_libre || '').trim() : '',
          montant: montant != null && isFinite(montant) ? montant.toFixed(2) : null,
        };
      });

    // Emprise spatiale (#342) : incluse uniquement si modifiée localement
    // (undefined = on ne touche pas au serveur ; null = effacement explicite).
    const pendingEmprise = this.pendingEmprise();
    if (pendingEmprise !== undefined) {
      payload.geom_geojson = pendingEmprise;
    }
    payload.emprise_suit_sites = this.useSiteEmprise();

    return payload;
  }

  /**
   * Soumet le payload à l'API (create ou update).
   * `stayOnForm = true` (saveDraft) : reste sur le formulaire ; en création, redirige
   * silencieusement vers l'URL d'édition pour que les saves suivants soient des PATCH.
   * `stayOnForm = false` (save validé) : navigue vers la liste après succès.
   */
  private submitToApi(
    payload: OperationCreatePayload,
    opts: { stayOnForm: boolean; statut: OperationStatut },
  ): void {
    // #858 — jamais de modification sans l'action lue : le formulaire serait
    // celui d'une action vide.
    if (this.isEditMode() && !this.existingOperation()) {
      this.chargementEchoue.set(true);
      return;
    }
    this.isLoading.set(true);
    this.errorMessage.set(null);
    // #452 — flush des grilles d'indicateurs de réponse en attente (auto-save
    // débouncé non encore parti) AVANT de soumettre/naviguer : sinon les
    // dernières saisies de grille (type, valeurs, libellés) sont perdues quand
    // l'utilisateur clique « Valider » juste après les avoir remplies.
    // En validation stricte (« Valider »), une grille incomplète / sans intitulé
    // de métrique fait échouer le flush (400) → on BLOQUE et on affiche l'erreur,
    // au lieu de valider l'action alors que la grille n'a pas pu s'enregistrer.
    const strict = !opts.stayOnForm;
    this.flushResponseGrids(strict).subscribe({
      next: () => this.doSubmitToApi(payload, opts),
      error: () => {
        if (strict) {
          this.isLoading.set(false);
          this.snackBar.open(
            this.translate.instant('enjeux.operations.responseGridIncomplete'),
            this.translate.instant('common.actions.close'),
            { duration: 7000 },
          );
          this.scrollToError();
          return;
        }
        // brouillon : on ne bloque pas la sauvegarde pour une grille incomplète.
        this.doSubmitToApi(payload, opts);
      },
    });
  }

  private doSubmitToApi(
    payload: OperationCreatePayload,
    opts: { stayOnForm: boolean; statut: OperationStatut },
  ): void {
    payload.statut = opts.statut;

    const successKey = opts.stayOnForm
      ? 'enjeux.operations.saveSuccess'
      : (this.isEditMode() ? 'enjeux.operations.updateSuccess' : 'enjeux.operations.createSuccess');

    if (this.isEditMode()) {
      const opId = this.operationId()!;
      this.enjeuService.updateOperation(opId, payload).subscribe({
        next: () => {
          this.isLoading.set(false);
          this.poserSaisieDeReference();  // #855 — enregistré
          this.snackBar.open(
            this.translate.instant(successKey),
            this.translate.instant('common.actions.close'),
            { duration: 3000 }
          );
          this.enjeuService.refreshCurrentPlanEnjeux();
          // #751 — le type choisi solde l'attente : bandeau et encadré à jour.
          if (payload.id_type_action_attendu !== undefined && payload.id_type_action) {
            this.existingOperation.update(op => op ? { ...op, type_action_a_actualiser: null } : op);
            this.referentielActions.rafraichirCompte();
          }
          if (!opts.stayOnForm) {
            // #482 — Revenir sur l'enjeu/onglet d'origine (et déployer l'action
            // modifiée) plutôt que d'utiliser location.back(), qui pouvait
            // ramener l'utilisateur « sur l'OO » de façon inattendue.
            this.navigateAfterCreate(opId);
          }
        },
        error: (error) => {
          this.isLoading.set(false);
          this.errorMessage.set(this.messageEchecEnregistrement(error));
          this.scrollToError();
        }
      });
    } else {
      this.enjeuService.createOperation(payload).subscribe({
        next: (created) => {
          const newOpId = created?.id_operation ?? null;
          // Créer les indicateurs de réponse saisis avant l'enregistrement.
          const pending = this.pendingResponseIndicators;
          const createPending$: Observable<unknown> = (newOpId && pending.length > 0)
            ? forkJoin(pending.map(pi => {
                const grille = this.isGrilleFormat(pi.format_metrique_id);
                // En grille, la métrique (nom/type/cible) est portée par la
                // grille en mémoire (pi.formData) ; sinon par les champs simples.
                const fd = pi.formData;
                const body: Record<string, unknown> = {
                  nom_indicateur: (pi.nom_indicateur || '').trim() || this.translate.instant('enjeux.operations.newIndicatorDefault'),
                  format_metrique: pi.format_metrique_id ?? undefined,
                };
                if (grille && fd) {
                  const mnemo = this.getMetriqueTypeMnemonique(fd.type_metrique);
                  body['nom_metrique'] = (fd.nom_metrique || '').trim() || undefined;
                  body['type_metrique_id'] = fd.type_metrique ?? undefined;
                  body['valeur_cible'] = (fd.etat_reference || '').trim() || undefined;
                  Object.assign(body, buildMetriqueGridFields(fd, mnemo));
                } else {
                  body['nom_metrique'] = (pi.nom_metrique || '').trim() || undefined;
                  body['type_metrique_id'] = pi.type_metrique_id ?? undefined;
                  body['valeur_cible'] = (pi.valeur_cible || '').trim() || undefined;
                }
                return this.enjeuService.createOperationResponseIndicator(newOpId, body as any);
              }))
            : of(null);

          createPending$.subscribe({
            next: () => {
              this.pendingResponseIndicators = [];
              this.isLoading.set(false);
              this.poserSaisieDeReference();  // #855 — enregistré
              this.snackBar.open(
                this.translate.instant(successKey),
                this.translate.instant('common.actions.close'),
                { duration: 3000 }
              );
              this.enjeuService.refreshCurrentPlanEnjeux();
              if (opts.stayOnForm && newOpId) {
                this.navigateToEdit(newOpId);
              } else {
                this.navigateAfterCreate(newOpId);
              }
            },
            error: () => {
              // L'action est créée ; seul l'ajout d'un indicateur a échoué.
              this.isLoading.set(false);
              this.poserSaisieDeReference();  // #855 — l'action, elle, est enregistrée
              this.snackBar.open(
                this.translate.instant('enjeux.operations.indicateursAddError'),
                this.translate.instant('common.actions.close'),
                { duration: 4000 }
              );
              this.enjeuService.refreshCurrentPlanEnjeux();
              if (newOpId) this.navigateToEdit(newOpId);
            },
          });
        },
        error: (error) => {
          this.isLoading.set(false);
          this.errorMessage.set(this.messageEchecEnregistrement(error));
          this.scrollToError();
        }
      });
    }
  }

  /**
   * Après un saveDraft en mode création : redirige vers l'URL d'édition de l'opération
   * créée, en remplaçant l'historique pour que l'utilisateur ne revienne pas sur le
   * formulaire de création vide via "back".
   */
  private navigateToEdit(opId: number): void {
    const slug = this.planSlug();
    if (!slug) {
      return;
    }
    this.router.navigate(
      ['/plans', slug, 'enjeux', 'operations', opId, 'modifier'],
      { replaceUrl: true, queryParamsHandling: 'preserve' }
    );
  }

  /**
   * Met à jour les validators conditionnels en fonction de l'état du formulaire.
   * Couvre tous les champs marqués d'un `*` dans le template :
   *  - intitule_suivi : requis si action CS et nouveau suivi
   *  - protocole_dans_campanule, respect_protocole : requis si action CS et nouveau suivi
   *  - cd_protocole_campanule : requis si ci-dessus + mode CAMPanule (Oui)
   *  - nom_protocole : requis si ci-dessus + mode hors CAMPanule (Non)
   *
   * Doit être appelé après populateForm, au changement de type d'action, au
   * toggle "suivi existant", et au changement de "protocole dans CAMPanule".
   */
  private syncConditionalValidators(): void {
    const requireForCS = this.isCSAction() && !this.estSuiviExistant();

    // #792 (Q2 → c) — libellé obligatoire dès que l'action a plusieurs types.
    const libelle = this.form.get('libelle');
    if (libelle) {
      libelle.setValidators([
        Validators.maxLength(500),
        ...(this.typesComplementaires().length > 0 ? [Validators.required] : []),
      ]);
      libelle.updateValueAndValidity({ emitEvent: false });
    }

    this.applyRequiredValidator('intitule_suivi', requireForCS);
    // #461 — objectif principal + cible principale obligatoires pour une
    // action de type suivi (CS, nouveau suivi).
    this.applyRequiredValidator('objectif_principal', requireForCS);
    this.applyRequiredValidator('cibles_principales', requireForCS);
    // #732 — chaque protocole porte ses propres validators conditionnels.
    for (const group of this.protocolesArray?.controls ?? []) {
      const protocoleCampanule = group.get('protocole_dans_campanule')?.value;
      this.applyRequiredValidator('protocole_dans_campanule', requireForCS, group);
      // #561 — « Respectez-vous strictement le protocole ? » n'est plus obligatoire
      // (le champ reste affiché pour les protocoles CAMPanule mais sa saisie est facultative).
      this.applyRequiredValidator('respect_protocole', false, group);
      this.applyRequiredValidator(
        'cd_protocole_campanule',
        requireForCS && protocoleCampanule === true,
        group,
      );
      // #413 — le nom d'un protocole non-CAMPanule (nom local) est facultatif.
      this.applyRequiredValidator('nom_protocole', false, group);
    }
  }

  /** Helper : ajoute ou retire Validators.required sur un contrôle, sans émettre. */
  private applyRequiredValidator(controlName: string, required: boolean, parent: FormGroup = this.form): void {
    const ctrl = parent.get(controlName);
    if (!ctrl) return;
    if (required) {
      ctrl.setValidators([Validators.required]);
    } else {
      ctrl.clearValidators();
    }
    ctrl.updateValueAndValidity({ emitEvent: false });
  }

  /**
   * Tableau (formControlName, clé i18n du label) pour traduire les contrôles
   * invalides en libellés humains dans le message d'erreur.
   */
  private readonly fieldLabelKeys: Record<string, string> = {
    libelle: 'enjeux.operations.libelleLabel',
    intitule_suivi: 'enjeux.operations.intituleSuiviLabel',
    id_type_action: 'enjeux.operations.typeActionLabel',
    action_restauration: 'enjeux.operations.actionRestaurationLabel',
    objectif_principal: 'enjeux.operations.objectifPrincipal',
    cibles_principales: 'enjeux.operations.ciblesPrincipales',
    protocole_dans_campanule: 'enjeux.operations.protocoleCampanule',
    cd_protocole_campanule: 'enjeux.operations.protocoleNom',
    nom_protocole: 'enjeux.operations.nomProtocole',
    respect_protocole: 'enjeux.operations.respectProtocole',
  };

  /**
   * Construit un message d'erreur listant les champs invalides (libellés
   * traduits) et l'affiche dans la bannière en haut du formulaire.
   */
  private showValidationErrorMessage(): void {
    const invalidLabels = this.collectInvalidFieldLabels();
    if (invalidLabels.length > 0) {
      this.errorMessage.set(
        this.translate.instant('enjeux.messages.validationFailedWithFields', {
          fields: invalidLabels.join(', '),
        }),
      );
    } else {
      this.errorMessage.set(this.translate.instant('enjeux.messages.validationFailed'));
    }
  }

  /** Liste les libellés (traduits) des contrôles invalides du formulaire. */
  private collectInvalidFieldLabels(): string[] {
    const labels: string[] = [];
    for (const [name, control] of Object.entries(this.form.controls)) {
      if (control.invalid && this.fieldLabelKeys[name]) {
        labels.push(this.translate.instant(this.fieldLabelKeys[name]));
      }
    }
    // #732 — champs invalides des blocs protocole, chaque libellé une fois.
    for (const group of this.protocolesArray.controls) {
      for (const [name, control] of Object.entries(group.controls)) {
        const label = this.fieldLabelKeys[name] && this.translate.instant(this.fieldLabelKeys[name]);
        if (control.invalid && label && !labels.includes(label)) labels.push(label);
      }
    }
    return labels;
  }

  /**
   * Scrolle le premier contrôle invalide du formulaire au centre du viewport
   * et y donne le focus. Couvre mat-form-field, mat-radio-group, mat-select
   * (et fallback sur n'importe quel élément `.ng-invalid` non-form).
   */
  private scrollToError(): void {
    setTimeout(() => {
      // 1) Premier contrôle invalide en ordre du DOM (radio group, select, form-field) :
      //    c'est l'endroit où l'utilisateur doit corriger, donc priorité 1.
      const candidates = this.elRef.nativeElement.querySelectorAll(
        'mat-form-field.ng-invalid, mat-radio-group.ng-invalid, mat-select.ng-invalid, .ng-invalid:not(form):not(mat-form-field):not(mat-radio-group):not(mat-select)',
      ) as NodeListOf<HTMLElement>;

      for (const el of Array.from(candidates)) {
        // Ignore le formulaire racine et les éléments cachés (display:none).
        if (el.tagName === 'FORM') continue;
        const rect = el.getBoundingClientRect();
        if (rect.width === 0 && rect.height === 0) continue;

        el.scrollIntoView({ behavior: 'smooth', block: 'center' });
        // Focus si possible (input, textarea ou bouton interne).
        const focusable = el.querySelector('input, textarea, [tabindex]:not([tabindex="-1"])') as HTMLElement | null;
        focusable?.focus({ preventScroll: true });
        return;
      }

      // 2) Aucun contrôle invalide → on retombe sur la bannière (cas erreur backend).
      const banner = this.elRef.nativeElement.querySelector('.error-banner');
      banner?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    });
  }

  /**
   * Retour à la page précédente via l'historique du navigateur.
   * Préserve l'URL exacte (filtres, onglet, query params) et la position de scroll.
   */
  goBack(): void {
    this.location.back();
  }

  /**
   * #531 — Lien vers la page de suivi (vue globale) de cette action.
   * Disponible uniquement lorsqu'une action existe (édition / détail), pas en
   * création (aucune action à suivre tant qu'elle n'est pas enregistrée).
   */
  goToSuivi(): void {
    const slug = this.planSlug();
    const opId = this.operationId();
    if (slug && opId) {
      this.router.navigate(['/plans', slug, 'suivi-actions', 'action', opId]);
    }
  }

  /**
   * #531 — Lien vers la fiche synthétique de cette action, comme depuis le suivi.
   * Disponible uniquement lorsqu'une action existe (édition / détail).
   */
  goToFiche(): void {
    const slug = this.planSlug();
    const opId = this.operationId();
    if (slug && opId) {
      this.router.navigate(['/plans', slug, 'enjeux', 'operations', opId, 'fiche']);
    }
  }

  /**
   * Navigation après création d'une nouvelle action : on cible l'enjeu d'origine
   * en demandant à la liste de déployer et scroller jusqu'à la nouvelle action.
   */
  private navigateAfterCreate(newOpId: number | null): void {
    const slug = this.planSlug();
    if (!slug) {
      this.router.navigate(['/plans']);
      return;
    }

    const returnEnjeu = this.returnEnjeuSlug();
    const metriqueId = this.prelinkedMetriqueId();
    if (returnEnjeu) {
      // #398 — revenir sur l'onglet d'origine (OLT ou Opérations) plutôt que
      // de forcer « operations » : une action sans métrique n'apparaît pas
      // dans l'onglet Opérations et l'utilisateur se retrouvait « sur les OO ».
      const queryParams: Record<string, number | string> = { tab: this.returnTab() || 'operations' };
      if (newOpId) {
        queryParams['expandOperation'] = newOpId;
      } else if (metriqueId) {
        queryParams['expandMetrique'] = metriqueId;
      }
      this.router.navigate(
        ['/plans', slug, 'enjeux', returnEnjeu],
        { queryParams }
      );
    } else {
      this.router.navigate(['/plans', slug, 'enjeux']);
    }
  }

  toggleSection(section: string): void {
    this.sectionsOpen[section] = !this.sectionsOpen[section];
  }

  setEstSuiviExistant(value: boolean): void {
    this.estSuiviExistant.set(value);
    if (value) {
      // "Existing suivi" mode: disable suivi fields
      this.setSuiviFieldsEnabled(false);
      // Sync libelle from selected inventaire
      this.updateLibelle(this.getSelectedSuiviIntitule());
    } else {
      // "New suivi" mode: enable suivi fields, reset values
      this.resetSuiviFields();
      this.setSuiviFieldsEnabled(true);
      this.form.get('id_suivi')?.setValue(null);
      // Sync libelle from intitule_suivi text
      this.updateLibelle(this.form.get('intitule_suivi')?.value || '');
    }
    this.syncConditionalValidators();
  }

  /**
   * For CS actions, libelle = intitulé de l'inventaire (existing or new).
   * Subscribe to id_suivi changes and intitule_suivi keystrokes.
   */
  private initSuiviLibelleSync(): void {
    // Existing suivi selected → sync libelle + fetch full details
    this.form.get('id_suivi')?.valueChanges.subscribe((idSuivi) => {
      if (this.isCSAction() && this.estSuiviExistant()) {
        this.updateLibelle(this.getSelectedSuiviIntitule());
        if (idSuivi) {
          this.fetchAndPopulateSuiviDetails(idSuivi);
        }
      }
    });

    // New suivi typed → sync libelle as user types
    this.form.get('intitule_suivi')?.valueChanges.subscribe((val) => {
      if (this.isCSAction() && !this.estSuiviExistant()) {
        this.updateLibelle(val || '');
      }
    });

    // Switch CAMPanule (Oui/Non) d'un protocole, ajout ou retrait d'un bloc :
    // le protocole choisi devient (ou n'est plus) requis → re-synchroniser.
    this.protocolesArray.valueChanges.subscribe(() => {
      this.syncConditionalValidators();
    });
  }

  /** Get the intitule of the currently selected existing inventaire. */
  private getSelectedSuiviIntitule(): string {
    const idSuivi = this.form.get('id_suivi')?.value;
    if (!idSuivi) return '';
    const inv = this.availableInventaires().find(i => i.id_suivi_inventaire === idSuivi);
    return inv?.intitule || '';
  }

  /** Update the libelle form control and its display signal. */
  private updateLibelle(value: string): void {
    this.form.get('libelle')?.setValue(value, { emitEvent: false });
    this.libelleDisplay.set(value);
  }

  /** Fetch full inventaire details and populate the suivi/protocole form fields. */
  private fetchAndPopulateSuiviDetails(idSuivi: number): void {
    this.inventaireService.getInventaire(idSuivi).subscribe({
      next: (detail: SuiviInventaireDetail) => {
        // Populate taxon/habitat reference lists
        if (detail.taxon_taxref) {
          this.taxonItems = parseTaxonRefs(detail.taxon_taxref);
        } else {
          this.taxonItems = [];
        }
        this.habitatItems = parseSuiviHabitats(detail);

        // Populate suivi fields
        this.form.patchValue({
          objectif_principal: detail.objectif_principal || '',
          objectif_secondaire: detail.objectif_secondaire || '',
          cibles_principales: detail.cibles_principales || null,
          cible_secondaire: detail.cible_secondaire || '',
          date_lancement_suivi: dateDepuisISO(detail.date_lancement_suivi),
          outil_bancarisation: detail.outil_bancarisation || null,
          outil_saisie: detail.outil_saisie || null,
          transmission_donnee: detail.transmission_donnee ?? null,
        });

        // #252 — le suivi peut porter plusieurs protocoles : tous affichés.
        this.setProtocoles(
          detail.protocoles?.length
            ? detail.protocoles
            : (detail.protocole ? [detail.protocole] : []),
        );
      },
    });
  }

  // ════════════════════════════════════════════════
  // Type d'action autocomplete (référentiel en service : Eden 62, Gestref…)
  // ════════════════════════════════════════════════

  private initTypeActionAutocomplete(): void {
    this.typeActionSearchCtrl.valueChanges.subscribe((val) => {
      if (typeof val === 'string') {
        this.typeActionSearchText.set(val);
      }
    });
    this.typeComplementaireSearchCtrl.valueChanges.subscribe((val) => {
      if (typeof val === 'string') {
        this.typeComplementaireSearchText.set(val);
      }
    });
  }

  displayTypeActionFn = displayNomenclatureFn;

  /** #751 — ancien type et proposition, tant que le type est à choisir. */
  typeAActualiser = computed(() => {
    const info = this.existingOperation()?.type_action_a_actualiser ?? null;
    return this.selectedTypeAction() ? null : info;
  });

  utiliserSuggestionType(id: number | null | undefined = this.typeAActualiser()?.suggestion_id): void {
    const option = this.typeActionOptions().find(o => o.id_nomenclature === id);
    if (!option) return;
    this.onTypeActionSelected(option);
    this.typeActionSearchCtrl.setValue(this.displayTypeActionFn(option), { emitEvent: false });
  }

  onTypeActionSelected(option: NomenclatureOption): void {
    // #483 — changer le type d'action ne doit effacer aucune saisie. On mémorise
    // l'état CS précédent pour savoir si l'on franchit la frontière CS / non-CS.
    const wasCS = this.isCSAction();
    this.selectedTypeAction.set(option);
    // #792 — le principal n'est pas aussi un type complémentaire.
    this.typesComplementaires.update(l => l.filter(t => t.id_nomenclature !== option.id_nomenclature));
    this.form.get('id_type_action')?.setValue(option.id_nomenclature);
    this.preremplirCategorieReserve(option);
    this.appliquerModeSuivi(wasCS);
  }

  /** #792 — ajoute un type d'action complémentaire. */
  ajouterTypeComplementaire(option: NomenclatureOption): void {
    const wasCS = this.isCSAction();
    const dejaLa = option.id_nomenclature === this.selectedTypeAction()?.id_nomenclature
      || this.typesComplementaires().some(t => t.id_nomenclature === option.id_nomenclature);
    if (!dejaLa) this.typesComplementaires.update(l => [...l, option]);
    this.typeComplementaireSearchCtrl.setValue('', { emitEvent: false });
    this.typeComplementaireSearchText.set('');
    this.appliquerModeSuivi(wasCS);
  }

  /** #792 — retire un type d'action complémentaire. */
  retirerTypeComplementaire(id: number): void {
    const wasCS = this.isCSAction();
    this.typesComplementaires.update(l => l.filter(t => t.id_nomenclature !== id));
    this.appliquerModeSuivi(wasCS);
  }

  /**
   * Mode « action CS » (suivi, libellé piloté par l'intitulé du suivi) ou non,
   * selon les types de l'action — un seul type CS suffit (#792).
   */
  private appliquerModeSuivi(wasCS: boolean): void {
    const typeCs = this.typeDeSuivi();
    if (typeCs) {
      const code = typeCs.cd_nomenclature || typeCs.mnemonique || '';
      this.loadInventairesByTypeAction(code);
      this.form.get('libelle')?.disable();
      // #483 — non-CS → CS : le libellé déjà saisi devient l'intitulé du suivi
      // (en mode CS, le libellé est piloté par l'intitulé et affiché en lecture
      // seule). Sans ça, la saisie disparaissait de l'écran et devait être
      // retapée dans « Intitulé de l'inventaire ou suivi ».
      const libelle = (this.form.getRawValue().libelle || '').trim();
      const intitule = (this.form.get('intitule_suivi')?.value || '').trim();
      if (!wasCS && libelle && !intitule && !this.estSuiviExistant()) {
        this.form.get('intitule_suivi')?.setValue(libelle);
      }
      this.libelleDisplay.set(this.form.getRawValue().libelle || '');
    } else {
      this.availableInventaires.set([]);
      this.estSuiviExistant.set(false);
      this.form.get('libelle')?.enable();
      // #483 — CS → non-CS : on retombe sur l'intitulé du suivi comme libellé
      // de l'action plutôt que de laisser le champ vide.
      if (!(this.form.get('libelle')?.value || '').trim()) {
        const intitule = (this.form.get('intitule_suivi')?.value || '').trim();
        if (intitule) this.form.get('libelle')?.setValue(intitule);
      }
    }
    this.syncConditionalValidators();
  }

  /**
   * #788 (Q1 → b) — la catégorie d'action réserve (CT88) est pré-remplie quand
   * le type a un équivalent évident (type CS… → catégorie CS), et reste
   * modifiable. Une catégorie choisie à la main n'est jamais écrasée ; une
   * catégorie pré-remplie suit le type tant qu'on n'y a pas touché.
   */
  private preremplirCategorieReserve(option: NomenclatureOption): void {
    const actuelle = this.categorieActionReserveCtrl.value;
    if (actuelle != null && actuelle !== this.categorieReserveAuto) return;
    const prefixe = ((option.cd_nomenclature || option.mnemonique || '').match(/^[A-Za-z]+/)?.[0] || '')
      .toUpperCase();
    const cat = this.categorieActionReserveOptions().find(c => (c.cd_nomenclature || '') === prefixe);
    if (!cat) return;
    this.categorieActionReserveCtrl.setValue(cat.id_nomenclature);
    this.categorieReserveAuto = cat.id_nomenclature;
  }

  clearTypeAction(): void {
    const wasCS = this.isCSAction();
    this.typeActionSearchCtrl.setValue('');
    this.selectedTypeAction.set(null);
    this.form.get('id_type_action')?.setValue(null);
    this.appliquerModeSuivi(wasCS);
  }

  /** Charge les inventaires existants filtrés par préfixe du type d'action CS */
  private loadInventairesByTypeAction(codePrefix: string): void {
    toutesLesPages((p) => this.inventaireService.getInventaires(p), { type_action_prefix: codePrefix }).subscribe({
      next: (res) => {
        const items = (res.results || []).map((inv: any) => ({
          id_suivi_inventaire: inv.id_suivi_inventaire,
          intitule: inv.intitule,
          type_action_code: inv.type_action_code,
        }));
        this.availableInventaires.set(items);
        this.dropStaleSuiviSelection(items);
      },
      error: () => this.availableInventaires.set([]),
    });
  }

  /**
   * #483 — CS → autre CS : le suivi existant sélectionné peut ne plus faire
   * partie des inventaires du nouveau type d'action. On abandonne alors la
   * sélection (qui pointerait dans le vide) et on repasse en « nouveau suivi »
   * SANS effacer les champs déjà renseignés (contrairement à
   * `setEstSuiviExistant(false)` qui, lui, réinitialise tout).
   */
  private dropStaleSuiviSelection(items: { id_suivi_inventaire: number }[]): void {
    const idSuivi = this.form.get('id_suivi')?.value;
    if (!idSuivi) return;
    if (items.some(i => i.id_suivi_inventaire === idSuivi)) return;

    this.form.get('id_suivi')?.setValue(null, { emitEvent: false });
    if (this.estSuiviExistant()) {
      this.estSuiviExistant.set(false);
      this.setSuiviFieldsEnabled(true);
      this.syncConditionalValidators();
    }
  }

  private restoreTypeActionAutocomplete(typeActionId: number, options?: NomenclatureOption[]): void {
    const opts = options || this.typeActionOptions();
    const match = opts.find(o => o.id_nomenclature === typeActionId);
    if (match) {
      this.selectedTypeAction.set(match);
      this.typeActionSearchCtrl.setValue(this.displayTypeActionFn(match), { emitEvent: false });
    }
  }

  private buildActionGroups(options: NomenclatureOption[], searchText: string): NomenclatureGroup[] {
    // La définition d'un type porte ses précisions (niveau 4 de Gestref) :
    // « fauche » retrouve « Interventions mécaniques sur la végétation ».
    return buildNomenclatureGroups(options, searchText, { searchInDefinition: true });
  }

  /** Précisions qui expliquent pourquoi ce type répond à la recherche en cours. */
  precisionsDuType(action: NomenclatureOption): string {
    return precisionsTrouvees(action, this.typeActionSearchText()).join(' · ');
  }

  getActionDepth = getNomenclatureDepth;

  // ════════════════════════════════════════════════
  // Protocoles du suivi (FormArray) — #252 / #732
  // ════════════════════════════════════════════════

  get protocolesArray(): FormArray<FormGroup> {
    return this.form.get('protocoles') as FormArray<FormGroup>;
  }

  /** Nombre de protocoles au-delà duquel on affiche une mention d'ergonomie. */
  private static readonly PROTOCOLES_SOFT_LIMIT = 3;

  get showProtocolesSoftLimitHint(): boolean {
    return this.protocolesArray.length > OperationFormComponent.PROTOCOLES_SOFT_LIMIT;
  }

  /** Groupe d'un protocole, pré-rempli depuis un protocole relu de l'API. */
  private createProtocoleGroup(p?: Protocole): FormGroup {
    return this.fb.group({
      // Protocole existant édité (null pour un protocole ajouté) : sert à la
      // fusion des champs que la fiche action ne saisit pas, jamais envoyé.
      id_protocole: [p?.id_protocole ?? null],
      protocole_dans_campanule: [p?.protocole_dans_campanule ?? null],
      protocole_campanule_nom: [p?.protocole_campanule_nom || ''],
      cd_protocole_campanule: [p?.cd_protocole_campanule || null],
      nb_etp_cycle: [p?.nb_etp_cycle ?? null],
      nom_protocole: [p?.nom_protocole || ''],
      respect_protocole: [p?.respect_protocole ?? null],
      justification_non_respect: [p?.justification_non_respect || ''],
      differences_protocole: [p?.differences_protocole || ''],
      description_protocole: [p?.description_protocole || ''],
      objectif_protocole: [p?.objectif_protocole || ''],
      periode_echantillonnage: [p?.periode_echantillonnage || ''],
    });
  }

  /**
   * Remplace les blocs protocole par ceux du suivi (au moins un bloc vide :
   * le cas d'un suivi à un seul protocole reste le plus courant).
   */
  private setProtocoles(protocoles: Protocole[]): void {
    this.suiviProtocoles.set(protocoles);
    const array = this.protocolesArray;
    array.clear({ emitEvent: false });
    for (const p of protocoles.length ? protocoles : [undefined]) {
      array.push(this.createProtocoleGroup(p), { emitEvent: false });
    }
    // Suivi existant : ses protocoles se lisent, ils ne se saisissent pas ici.
    if (this.estSuiviExistant()) array.disable({ emitEvent: false });
    this.syncConditionalValidators();
  }

  addProtocole(): void {
    this.protocolesArray.push(this.createProtocoleGroup());
  }

  /** Retire un protocole (le dernier restant n'est pas supprimable). */
  removeProtocole(index: number): void {
    if (this.protocolesArray.length <= 1) return;
    this.protocolesArray.removeAt(index);
  }

  /** Titre d'un bloc protocole : son nom, sinon « Protocole n ». */
  protocoleTitre(index: number): string {
    return this.protocoleNom(this.protocolesArray.at(index).getRawValue() as Protocole, index);
  }

  /** Valeur d'un bloc, champs texte nettoyés : un champ vide efface (#715). */
  private protocoleSaisi(p: Record<string, any>): ProtocoleSaisiParAction {
    const texte = (v: unknown) => (typeof v === 'string' ? v.trim() : '');
    return {
      id_protocole: p['id_protocole'] ?? null,
      protocole_dans_campanule: p['protocole_dans_campanule'] ?? null,
      protocole_campanule_nom: p['protocole_campanule_nom'] || '',
      cd_protocole_campanule: p['cd_protocole_campanule'] ?? null,
      nb_etp_cycle: p['nb_etp_cycle'] ?? null,
      nom_protocole: texte(p['nom_protocole']),
      respect_protocole: p['respect_protocole'] ?? null,
      justification_non_respect: texte(p['justification_non_respect']),
      differences_protocole: texte(p['differences_protocole']),
      description_protocole: texte(p['description_protocole']),
      objectif_protocole: texte(p['objectif_protocole']),
      periode_echantillonnage: texte(p['periode_echantillonnage']),
    };
  }

  // ─── Protocoles du suivi lié (lecture seule) — #252 ──────────

  /** Ouvre la fiche CAMPanule d'un protocole de la liste. */
  consulterProtocoleDeLaListe(p: Protocole): void {
    if (!p.cd_protocole_campanule) return;
    this.dialog.open(ProtocoleCampanuleDialogComponent, {
      width: '900px',
      maxWidth: '95vw',
      maxHeight: '90vh',
      data: { cdProtocole: p.cd_protocole_campanule },
    });
  }

  /** Libellé compact d'un protocole de la liste. */
  protocoleNom(p: Protocole, index: number): string {
    return (
      p.protocole_campanule_nom?.trim() ||
      p.nom_protocole?.trim() ||
      this.translate.instant('inventaires.form.protocoleIndex', { index: index + 1 })
    );
  }

  /** Build grouped nomenclature structure from flat options using definition field */
  private buildGroups(options: NomenclatureOption[]): NomenclatureGroup[] {
    const groups: NomenclatureGroup[] = [];
    const groupMap = new Map<string, NomenclatureOption[]>();

    for (const opt of options) {
      const groupKey = opt.definition || '';
      if (!groupMap.has(groupKey)) {
        groupMap.set(groupKey, []);
      }
      groupMap.get(groupKey)!.push(opt);
    }

    for (const [groupLabel, opts] of groupMap) {
      groups.push({ groupLabel, options: opts });
    }
    return groups;
  }

  /** Check if selected cible requires taxref display */
  get showTaxref(): boolean {
    const cible = this.form.get('cibles_principales')?.value;
    return cible === 'ESPECES';
  }

  /** Check if selected cible requires habitat display */
  get showHabitat(): boolean {
    const cible = this.form.get('cibles_principales')?.value;
    return cible === 'HABITATS_VEGETATIONS';
  }

  /** Check if objectif principal is set (to show objectif secondaire) */
  get hasObjectifPrincipal(): boolean {
    return !!this.form.get('objectif_principal')?.value;
  }

  /** Check if cible principale is set (to show cible secondaire) */
  get hasCiblePrincipale(): boolean {
    return !!this.form.get('cibles_principales')?.value;
  }

  onTaxonsChange(items: (TaxonRef | HabitatRef | GeologieRef)[]): void {
    this.taxonItems = items as TaxonRef[];
  }

  onHabitatsChange(items: (TaxonRef | HabitatRef | GeologieRef)[]): void {
    this.habitatItems = items as HabitatRef[];
  }

  private formatDate(date: Date | string | null): string | undefined {
    return dateLocaleISO(date) ?? undefined;  // #862 — utilitaire partagé
  }

  private resetSuiviFields(): void {
    const fields = [
      'objectif_principal', 'objectif_secondaire',
      'cibles_principales', 'cible_secondaire',
      'date_lancement_suivi',
      'outil_bancarisation', 'outil_saisie', 'transmission_donnee',
      'intitule_suivi'
    ];
    for (const field of fields) {
      this.form.get(field)?.reset();
    }
    this.setProtocoles([]);
  }

  private setSuiviFieldsEnabled(enabled: boolean): void {
    const fields = [
      'objectif_principal', 'objectif_secondaire',
      'cibles_principales', 'cible_secondaire',
      'date_lancement_suivi', 'protocoles',
      'outil_bancarisation', 'outil_saisie', 'transmission_donnee'
    ];
    for (const field of fields) {
      const control = this.form.get(field);
      if (control) {
        if (enabled) {
          control.enable();
        } else {
          control.disable();
        }
      }
    }
  }

  toggleSite(siteId: number): void {
    this.selectedSiteIds[siteId] = !this.selectedSiteIds[siteId];
    this.selectedSiteIdsVersion.update(v => v + 1);
    // #410 — si l'emprise suit les sites, la recalculer quand la sélection change.
    if (this.useSiteEmprise()) {
      this.computeSiteEmprise();
    }
  }

  /** #410 — bascule « emprise de l'action = emprise du/des site(s) ». */
  toggleUseSiteEmprise(checked: boolean): void {
    this.useSiteEmprise.set(checked);
    if (checked) {
      this.empriseAvantSites = { geom: this.pendingEmprise() };
      this.computeSiteEmprise();
      return;
    }
    // #733 — décoché : les contours des sites disparaissent, l'emprise d'avant
    // (dessinée ou importée) est rétablie, à l'écran comme à l'enregistrement.
    this.pendingEmprise.set(this.empriseAvantSites ? this.empriseAvantSites.geom : null);
    this.empriseAvantSites = null;
  }

  /**
   * #410 — Calcule l'emprise de l'action à partir des géométries des sites
   * sélectionnés (union des MultiPolygons) et l'applique comme emprise courante.
   */
  private computeSiteEmprise(): void {
    const slugs = this.planSites()
      .filter(s => this.selectedSiteIds[s.id_site] && s.slug)
      .map(s => s.slug as string);
    if (slugs.length === 0) {
      this.pendingEmprise.set(null);
      return;
    }
    this.isComputingSiteEmprise.set(true);
    forkJoin(slugs.map(slug => this.adminService.getSiteGeoJSON(slug))).subscribe({
      next: (features) => {
        this.isComputingSiteEmprise.set(false);
        // #733 — décochée pendant le calcul : ne pas réimposer les contours.
        if (!this.useSiteEmprise()) return;
        const geoms = features.map(f => (f as any)?.geometry).filter(Boolean);
        this.pendingEmprise.set(this.combineSiteGeometries(geoms));
      },
      error: () => {
        this.isComputingSiteEmprise.set(false);
        this.useSiteEmprise.set(false);
        this.empriseAvantSites = null;
        this.snackBar.open(
          this.translate.instant('enjeux.operations.empriseSitesError'),
          this.translate.instant('common.actions.close'),
          { duration: 4000 },
        );
      },
    });
  }

  /**
   * #410 — Fusionne plusieurs géométries de sites (Polygon / MultiPolygon) en
   * un seul MultiPolygon GeoJSON (concaténation des polygones).
   */
  private combineSiteGeometries(geoms: any[]): any {
    const polygons: any[] = [];
    for (const g of geoms) {
      if (!g) continue;
      if (g.type === 'Polygon') polygons.push(g.coordinates);
      else if (g.type === 'MultiPolygon') polygons.push(...g.coordinates);
    }
    if (polygons.length === 0) return null;
    return { type: 'MultiPolygon', coordinates: polygons };
  }

  // ════════════════════════════════════════════════
  // Ressources humaines (#560) — lignes RH par année
  // ════════════════════════════════════════════════

  /**
   * Reconstruit les lignes du tableau RH à partir du mode courant.
   *
   * Les lignes sont dérivées des postes du PG (déclinaison) ou des organismes
   * de la ventilation budgétaire. On conserve les jours déjà saisis en
   * ré-appariant chaque ligne existante à sa cible ; les lignes surnuméraires
   * visant la même cible sont des lots ajoutés à la main (typiquement un
   * second lot non financé) et sont préservées à la suite.
   *
   * Les lignes qui ne correspondent pas au mode (ex. des lignes par poste
   * alors qu'on affiche les organismes) sont écartées : leur sens dépend du
   * mode, les garder n'aurait aucune signification.
   */
  private syncRhLines(): void {
    const mode = this.rhMode();
    // Mode global (#580) : une seule ligne de temps total, sans cible. On
    // préserve les lignes déjà saisies sans cible (dont un éventuel second lot
    // non financé) ; les lignes visant un poste / un organisme héritées d'un
    // autre mode n'ont plus de sens ici et sont écartées. La première ligne
    // globale est la ligne de référence (non supprimable), les suivantes sont
    // des lots ajoutés à la main.
    if (mode === 'global') {
      const globals = this.rhLines.filter(l => l.id_poste == null && l.id_organisme == null);
      // #759 — sans catégorie de dépense, les lots se fondent en un seul temps
      // total (financé : plus de distinction agent / partenaire).
      if (this.rhTotalUnique()) {
        const jours: Record<number, number | null> = {};
        for (const l of globals) {
          for (const [k, v] of Object.entries(l.jours)) {
            if (v == null) continue;
            const i = Number(k);
            jours[i] = (jours[i] ?? 0) + v;
          }
        }
        this.rhLines = [{
          id_poste: null, id_organisme: null, finance: true,
          categorie_depense: 'fonctionnement', jours, derived: true,
        }];
        return;
      }
      this.rhLines = globals.length
        ? globals.map((l, i) => ({ ...l, derived: i === 0 }))
        : [{ id_poste: null, id_organisme: null, finance: true, categorie_depense: 'fonctionnement', jours: {}, derived: true }];
      return;
    }

    // Mode « postes » (#606) : saisie MANUELLE. On ne dérive plus une ligne par
    // poste du plan (un tableau auto de 15 personnes + 10 prestataires était
    // ingérable). Le tableau démarre vide ; le gestionnaire ajoute chaque poste
    // via « Ajouter une ligne ». On conserve les lignes déjà présentes (chargées
    // du serveur ou ajoutées), toutes éditables / supprimables. Les lignes
    // héritées d'un autre mode (ciblant un organisme) sont écartées.
    // #735 — les temps saisis par organisme (action passée aux coûts
    // détaillés) sont conservés et affichés sous leur organisme : les écarter
    // effacerait du temps déjà programmé à l'enregistrement suivant.
    if (mode === 'postes') {
      const saisie = (l: (typeof this.rhLines)[number]) =>
        Object.values(l.jours).some(v => v != null && v !== 0);
      this.rhLines = this.rhLines
        .filter(l => l.id_organisme == null || saisie(l))
        .map(l => ({ ...l, derived: false }));
      return;
    }

    // Mode « organismes » : une ligne dérivée par organisme (inchangé).
    const targets = this.availableOrganismes().map(o => ({
      id_poste: null,
      id_organisme: o.id_organisme,
      finance: true,
      categorie_depense: 'fonctionnement' as CategorieDepense,
    }));

    const rest = this.rhLines.filter(l => l.id_organisme != null);
    const rows: typeof this.rhLines = [];
    for (const t of targets) {
      const idx = rest.findIndex(l => l.id_organisme === t.id_organisme);
      if (idx >= 0) {
        const [found] = rest.splice(idx, 1);
        rows.push({ ...found, derived: true });
      } else {
        rows.push({ ...t, jours: {}, derived: true });
      }
    }
    // Lots supplémentaires sur une cible déjà listée (ou cible disparue).
    for (const l of rest) rows.push({ ...l, derived: false });
    this.rhLines = rows;
  }

  onDeclinaisonTypeCoutToggle(value: boolean): void {
    this.declinaisonParTypeCout.set(value);
  }

  /** Bascule « Déclinaison par type de poste » : le tableau RH change de lignes. */
  toggleDeclinaisonParPoste(value: boolean): void {
    this.declinaisonParPoste.set(value);
    this.syncRhLines();
  }

  /**
   * Libellé d'un poste dans les listes de choix : suffixé de son indice quand
   * plusieurs postes du plan portent le même libellé (#611).
   */
  posteLabel(poste: Poste): string {
    return posteDisplayLabel(poste, this.postes())
      || this.translate.instant('plans.postes.untitled');
  }

  /** Libellé d'une ligne RH dérivée. */
  rhLineLabel(line: { id_poste: number | null; id_organisme: number | null }): string {
    if (line.id_poste != null) {
      return posteDisplayLabelById(line.id_poste, this.postes())
        || this.translate.instant('plans.postes.untitled');
    }
    if (line.id_organisme != null) {
      const org = this.availableOrganismes().find(o => o.id_organisme === line.id_organisme);
      return org?.nom_organisme || '';
    }
    return '';
  }

  /** Organisme d'un poste, affiché sous son libellé (déclinaison par poste). */
  rhLineSubLabel(line: { id_poste: number | null }): string {
    if (line.id_poste == null) return '';
    const poste = this.postes().find(p => p.id_poste === line.id_poste);
    return poste?.organisme_nom || '';
  }

  /** Ajoute un lot supplémentaire (ex. du temps non financé sur une cible). */
  addRhLine(): void {
    this.rhLines = [
      ...this.rhLines,
      { id_poste: null, id_organisme: null, finance: true, categorie_depense: 'fonctionnement', jours: {}, derived: false },
    ];
  }

  removeRhLine(index: number): void {
    this.rhLines = this.rhLines.filter((_, i) => i !== index);
  }

  /** Cible d'un lot ajouté : l'id du poste ou de l'organisme, null si aucune. */
  rhTargetValue(line: { id_poste: number | null; id_organisme: number | null }): number | null {
    return line.id_poste ?? line.id_organisme ?? null;
  }

  setRhTarget(index: number, id: number | null): void {
    const line = this.rhLines[index];
    if (!line) return;
    if (this.rhMode() === 'postes') {
      line.id_poste = id;
      line.id_organisme = null;
      // Défaut financé/non financé porté par les fonctions du poste.
      const poste = this.postes().find(p => p.id_poste === id);
      if (poste) {
        line.finance = poste.finance_par_defaut ?? true;
        line.categorie_depense = this.categorieFromFinance(line.finance);
      }
    } else {
      line.id_organisme = id;
      line.id_poste = null;
    }
  }

  /** Change la catégorie de dépense d'une ligne RH et resynchronise `finance` (#597). */
  setRhCategorie(index: number, cat: CategorieDepense): void {
    const line = this.rhLines[index];
    if (!line) return;
    line.categorie_depense = cat;
    line.finance = this.financeFromCategorie(cat);
  }

  getRhJours(index: number, yearIdx: number): number | null {
    return this.rhLines[index]?.jours[yearIdx] ?? null;
  }

  setRhJours(index: number, yearIdx: number, value: string): void {
    const line = this.rhLines[index];
    if (!line) return;
    line.jours[yearIdx] = this.parseDecimal(value);
    this.autoCheckPeriodicite(yearIdx);
  }

  /** Total des jours RH d'une année (toutes lignes confondues). */
  getRhYearTotal(yearIdx: number): number {
    return this.rhLines.reduce((sum, l) => sum + (l.jours[yearIdx] || 0), 0);
  }

  /** Total des jours RH d'une année, restreint au financé / non financé. */
  getRhYearTotalByFinance(yearIdx: number, finance: boolean): number {
    return this.rhLines
      .filter(l => l.finance === finance)
      .reduce((sum, l) => sum + (l.jours[yearIdx] || 0), 0);
  }

  /** Vrai si au moins une ligne RH non financée est saisie (affiche le détail). */
  hasRhNonFinance(): boolean {
    return this.rhLines.some(l => !l.finance && Object.values(l.jours).some(j => j));
  }


  // ════════════════════════════════════════════════
  // Per-organisme budget/travail
  // ════════════════════════════════════════════════

  private orgKey(yearIdx: number, orgId: number): string {
    return `${yearIdx}-${orgId}`;
  }

  getOrgBudget(yearIdx: number, orgId: number): OrgBudgetCell {
    const key = this.orgKey(yearIdx, orgId);
    if (!this.orgBudgets[key]) {
      this.orgBudgets[key] = {
        fonct: null, invest: null, etp: null,
        coutSalarial: null, coutSalarialInvest: null,
        coutStage: null, coutPresta: null, autreCout: null, autreComment: '',
        coutPrestaInvest: null, autreCoutInvest: null, autreCommentInvest: '',
      };
    }
    return this.orgBudgets[key];
  }

  updateOrgBudgetFonct(yearIdx: number, orgId: number, value: string): void {
    this.getOrgBudget(yearIdx, orgId).fonct = this.parseDecimal(value);
    this.autoCheckPeriodicite(yearIdx);
  }

  updateOrgBudgetInvest(yearIdx: number, orgId: number, value: string): void {
    this.getOrgBudget(yearIdx, orgId).invest = this.parseDecimal(value);
    this.autoCheckPeriodicite(yearIdx);
  }

  // #600 — coûts additionnels par organisme/année.
  updateOrgCoutStage(yearIdx: number, orgId: number, value: string): void {
    this.getOrgBudget(yearIdx, orgId).coutStage = this.parseDecimal(value);
    this.autoCheckPeriodicite(yearIdx);
  }

  updateOrgCoutPresta(yearIdx: number, orgId: number, value: string): void {
    this.getOrgBudget(yearIdx, orgId).coutPresta = this.parseDecimal(value);
    this.autoCheckPeriodicite(yearIdx);
  }

  updateOrgAutreCout(yearIdx: number, orgId: number, value: string): void {
    this.getOrgBudget(yearIdx, orgId).autreCout = this.parseDecimal(value);
    this.autoCheckPeriodicite(yearIdx);
  }

  updateOrgAutreComment(yearIdx: number, orgId: number, value: string): void {
    this.getOrgBudget(yearIdx, orgId).autreComment = value ?? '';
  }

  updateOrgEtp(yearIdx: number, orgId: number, value: string): void {
    this.getOrgBudget(yearIdx, orgId).etp = this.parseDecimal(value);
    this.autoCheckPeriodicite(yearIdx);
  }

  /**
   * #600/#602 — coût salarial d'un organisme/année : Σ (jours × coût jour) des
   * postes de cet organisme dans le tableau de temps de travail.
   * `categorie` filtre sur fonctionnement / investissement (#602).
   *
   * #600 (retour 08/2026) — en « saisie manuelle du coût salarial », la valeur
   * n'est plus calculée mais lue sur le montant saisi.
   */
  getOrgCoutSalarial(yearIdx: number, orgId: number, categorie?: CategorieDepense): number {
    if (!this.coutSalarialCalcule()) {
      const cell = this.getOrgBudget(yearIdx, orgId);
      const manuel = categorie === 'investissement' ? cell.coutSalarialInvest : cell.coutSalarial;
      return manuel || 0;
    }
    let total = 0;
    for (const line of this.rhLines) {
      if (line.id_poste == null) continue;
      if (categorie && line.categorie_depense !== categorie) continue;
      const poste = this.postes().find(p => p.id_poste === line.id_poste);
      if (!poste || poste.id_organisme !== orgId) continue;
      const jours = line.jours[yearIdx] || 0;
      const coutJour = Number(poste.cout_jour ?? 0) || 0;
      total += jours * coutJour;
    }
    return total;
  }

  /** #602c — total simplifié par organisme (Fonct + Invest saisis). */
  getOrgTotal(yearIdx: number, orgId: number): number {
    const data = this.getOrgBudget(yearIdx, orgId);
    return (data.fonct || 0) + (data.invest || 0);
  }

  getYearTotalBudget(yearIdx: number): number {
    let total = 0;
    for (const org of this.availableOrganismes()) {
      total += this.getOrgTotal(yearIdx, org.id_organisme);
    }
    return total;
  }

  // ---- Mode « par organisme + type de budget + type de poste » (#602) -------
  // Le budget fonctionnement / investissement est CALCULÉ à partir de ses
  // composants (coût salarial auto + coût prestataire + autres coûts saisis).

  /** Total fonctionnement d'un organisme/année = salarial + stage + prestataire + autres. */
  getOrgFonctTotal(yearIdx: number, orgId: number): number {
    const data = this.getOrgBudget(yearIdx, orgId);
    return this.getOrgCoutSalarial(yearIdx, orgId, 'fonctionnement')
      + (data.coutStage || 0) + (data.coutPresta || 0) + (data.autreCout || 0);
  }

  /** Total investissement d'un organisme/année = salarial + prestataire + autres. */
  getOrgInvestTotal(yearIdx: number, orgId: number): number {
    if (!this.showInvest()) return 0; // #735 — mode sans type de budget
    const data = this.getOrgBudget(yearIdx, orgId);
    return this.getOrgCoutSalarial(yearIdx, orgId, 'investissement')
      + (data.coutPrestaInvest || 0) + (data.autreCoutInvest || 0);
  }

  /** Budget total d'un organisme/année (mode type de poste). */
  getOrgPosteTotal(yearIdx: number, orgId: number): number {
    return this.getOrgFonctTotal(yearIdx, orgId) + this.getOrgInvestTotal(yearIdx, orgId);
  }

  /** Cumul fonctionnement inter-organismes (mode type de poste). */
  getYearFonctTotal(yearIdx: number): number {
    return this.availableOrganismes()
      .reduce((s, o) => s + this.getOrgFonctTotal(yearIdx, o.id_organisme), 0);
  }

  /** Cumul investissement inter-organismes (mode type de poste). */
  getYearInvestTotal(yearIdx: number): number {
    return this.availableOrganismes()
      .reduce((s, o) => s + this.getOrgInvestTotal(yearIdx, o.id_organisme), 0);
  }

  /** Budget total inter-organismes (mode type de poste). */
  getYearPosteTotal(yearIdx: number): number {
    return this.getYearFonctTotal(yearIdx) + this.getYearInvestTotal(yearIdx);
  }

  setOrgCoutPrestaInvest(yearIdx: number, orgId: number, value: string): void {
    this.getOrgBudget(yearIdx, orgId).coutPrestaInvest = this.parseDecimal(value);
  }

  setOrgAutreCoutInvest(yearIdx: number, orgId: number, value: string): void {
    this.getOrgBudget(yearIdx, orgId).autreCoutInvest = this.parseDecimal(value);
  }

  setOrgAutreCommentInvest(yearIdx: number, orgId: number, value: string): void {
    this.getOrgBudget(yearIdx, orgId).autreCommentInvest = value ?? '';
  }

  /** #600 — coût salarial SAISI d'un organisme/année (saisie manuelle). */
  updateOrgCoutSalarial(yearIdx: number, orgId: number, value: string): void {
    this.getOrgBudget(yearIdx, orgId).coutSalarial = this.parseDecimal(value);
    this.autoCheckPeriodicite(yearIdx);
  }

  updateOrgCoutSalarialInvest(yearIdx: number, orgId: number, value: string): void {
    this.getOrgBudget(yearIdx, orgId).coutSalarialInvest = this.parseDecimal(value);
    this.autoCheckPeriodicite(yearIdx);
  }

  getYearTotalEtp(yearIdx: number): number {
    let total = 0;
    for (const org of this.availableOrganismes()) {
      total += this.getOrgBudget(yearIdx, org.id_organisme).etp || 0;
    }
    return total;
  }

  // ════════════════════════════════════════════════
  // Programmation annuelle (OperationAnnee[])
  // ════════════════════════════════════════════════

  togglePeriodicite(index: number): void {
    const annee = this.operationAnnees[index];
    annee.periodicite = !annee.periodicite;
    // #735 — en saisie globale, l'index 0 porte le budget de toute la période :
    // décocher une année ne l'efface pas.
    if (!annee.periodicite && !this.programmationGlobale()) {
      // #425 — décocher la programmation d'une année doit remettre à zéro le
      // budget et la RH de cette colonne, quel que soit le mode de ventilation.
      this.clearYearBudget(index);
    }
  }

  /**
   * #425 — Réinitialise toutes les saisies budget/RH d'une année (tous modes de
   * ventilation confondus). Appelé quand on décoche la programmation de l'année.
   */
  private clearYearBudget(index: number): void {
    const annee = this.operationAnnees[index];
    if (annee) {
      annee.budget = null;
      annee.etp = null;
    }
    this.directTotals[index] = { budget: null, etp: null };
    this.typeBudgets[index] = { fonct: null, invest: null, etp: null };
    // #600 — le détail des coûts de l'année (modes sans organisme) aussi.
    this.typeCosts[index] = {
      coutSalarial: null, coutSalarialInvest: null,
      coutStage: null, coutPresta: null, autreCout: null, autreComment: '',
      coutPrestaInvest: null, autreCoutInvest: null, autreCommentInvest: '',
    };
    for (const org of this.availableOrganismes()) {
      const key = this.orgKey(index, org.id_organisme);
      this.orgBudgets[key] = {
        fonct: null, invest: null, etp: null,
        coutSalarial: null, coutSalarialInvest: null,
        coutStage: null, coutPresta: null, autreCout: null, autreComment: '',
        coutPrestaInvest: null, autreCoutInvest: null, autreCommentInvest: '',
      };
      this.orgByOrgData[key] = { budget: null, etp: null };
    }
  }

  /**
   * #374 — Une année dont la périodicité n'est pas cochée n'est pas programmée :
   * on grise et on verrouille la saisie de budget / ETP de cette colonne.
   */
  isYearLocked(index: number): boolean {
    // #735 — la colonne « période » s'ouvre dès qu'une année est programmée.
    if (this.programmationGlobale()) return !this.operationAnnees.some(a => a.periodicite);
    return !this.operationAnnees[index]?.periodicite;
  }

  updateBudget(index: number, value: string): void {
    this.operationAnnees[index].budget = this.parseDecimal(value);
  }

  /**
   * #374 — Ouvre la modale « Appliquer aux années » : l'utilisateur choisit
   * l'année et le mois de départ, prévisualise les occurrences calculées selon
   * la fréquence, les ajuste si besoin, puis valide. La périodicité annuelle et
   * la périodicité mensuelle récurrente sont alors **remplacées** par la sélection.
   * (Remplace l'ancien auto-calcul `i % step` ancré à la 1re année du plan, qui
   * décalait les ronds — on ne devine plus l'ancrage.)
   */
  applyFrequencyToAnnees(): void {
    if (this.operationAnnees.length === 0) return;

    // Départ proposé par défaut : 1re année saisie (budget/ETP) ou déjà cochée, sinon la 1re.
    let defaultStartYearIndex = this.operationAnnees.findIndex((_, i) => this.anneeIndexHasData(i));
    if (defaultStartYearIndex < 0) {
      defaultStartYearIndex = this.operationAnnees.findIndex(a => a.periodicite);
    }
    if (defaultStartYearIndex < 0) defaultStartYearIndex = 0;

    // Mois de départ par défaut : 1er mois récurrent déjà coché, sinon janvier.
    let defaultStartMonth = 1;
    for (const m of this.months) {
      if (this.programmationMensuelleDefaut[m.toString()]) { defaultStartMonth = m; break; }
    }

    const ref = this.dialog.open(FrequencyApplyDialogComponent, {
      width: '640px',
      maxWidth: '95vw',
      data: {
        years: this.operationAnnees.map(a => a.annee),
        monthLabels: this.monthLabels,
        frequenceNombre: this.form.get('frequence_nombre')?.value ?? null,
        frequenceUnite: this.form.get('frequence_unite')?.value ?? null,
        defaultStartYearIndex,
        defaultStartMonth,
      },
    });

    ref.afterClosed().subscribe((result: FrequencyApplyDialogResult | null) => {
      if (!result) return;
      // Remplace la périodicité annuelle.
      this.operationAnnees.forEach((annee, i) => {
        annee.periodicite = !!result.yearFlags[i];
      });
      // Remplace la périodicité mensuelle récurrente (mêmes mois chaque année).
      this.programmationMensuelleDefaut = { ...result.monthFlags };
    });
  }

  /**
   * #374 — Une année est considérée « saisie » si un budget ou un nombre de jours
   * (ETP) y a été renseigné, quel que soit le mode de ventilation (direct, par
   * organisme, par type, par organisme+type).
   */
  private anneeIndexHasData(i: number): boolean {
    const dt = this.directTotals[i];
    if (dt && (dt.budget != null || dt.etp != null)) return true;
    const tb = this.typeBudgets[i];
    if (tb && (tb.fonct != null || tb.invest != null || tb.etp != null)) return true;
    const oa = this.operationAnnees[i];
    if (oa && (oa.budget != null || oa.etp != null || oa.budget_fonctionnement != null || oa.budget_investissement != null)) return true;
    for (const org of this.availableOrganismes()) {
      const key = this.orgKey(i, org.id_organisme);
      const ob = this.orgBudgets[key];
      if (ob && (ob.fonct != null || ob.invest != null || ob.etp != null)) return true;
      const obo = this.orgByOrgData[key];
      if (obo && (obo.budget != null || obo.etp != null)) return true;
    }
    return false;
  }

  updateEtp(index: number, value: string): void {
    this.operationAnnees[index].etp = this.parseDecimal(value);
  }

  duplicateFirstColumn(): void {
    if (this.operationAnnees.length < 2) return;
    const first = this.operationAnnees[0];
    for (let i = 1; i < this.operationAnnees.length; i++) {
      this.operationAnnees[i] = {
        ...this.operationAnnees[i],
        periodicite: first.periodicite,
        budget: first.budget,
        etp: first.etp,
        periodicite_mensuelle: { ...first.periodicite_mensuelle }
      };
      // Duplicate per-organisme data
      for (const org of this.availableOrganismes()) {
        const srcData = this.getOrgBudget(0, org.id_organisme);
        this.orgBudgets[this.orgKey(i, org.id_organisme)] = { ...srcData };
      }
      // Duplicate direct totals / type budgets / org totals
      // (le layout suit le mode ET la déclinaison par type de coût, #600).
      const mode = this.budgetMode();
      if (mode === 'none') {
        this.directTotals[i] = { ...this.getDirectTotal(0) };
      } else if (mode === 'by_type') {
        this.typeBudgets[i] = { ...this.getTypeBudget(0) };
      } else if (mode === 'by_type_poste') {
        // #624 — le détail des coûts se duplique aussi (le coût salarial, lui,
        // reste calculé depuis les jours saisis année par année).
        this.typeCosts[i] = { ...this.getTypeCost(0) };
      } else if (mode === 'by_org') {
        for (const org of this.availableOrganismes()) {
          this.orgByOrgData[`${i}-${org.id_organisme}`] = { ...this.getOrgByOrgData(0, org.id_organisme) };
        }
      }
    }
  }

  // ════════════════════════════════════════════════
  // Mode totaux directs
  // ════════════════════════════════════════════════

  /** Parse une valeur décimale en acceptant la virgule comme séparateur. */
  private parseDecimal(value: string): number | null {
    if (!value) return null;
    // Supprimer les espaces (séparateurs de milliers) avant de parser
    const normalized = String(value).replace(/\s/g, '').replace(',', '.');
    const parsed = parseFloat(normalized);
    return isNaN(parsed) ? null : parsed;
  }

  formatBudget(value: number | null): string {
    if (value == null) return '';
    return value.toLocaleString('fr-FR');
  }

  /**
   * #735 — lignes serveur qui portent le budget / temps de travail à recharger :
   * les années, ou la ligne globale rangée sous l'année de la colonne 0.
   */
  private budgetSourcesOf(op: Operation): OperationAnnee[] {
    if (!op.programmation_globale) return op.operation_annees ?? [];
    const first = this.operationAnnees[0];
    if (!op.operation_annee_globale || !first) return [];
    return [{ ...op.operation_annee_globale, annee: first.annee }];
  }

  /**
   * #735 — bascule annuelle ↔ globale. Annuel → global : les montants et jours
   * des années sont CUMULÉS dans la colonne période (le détail par année est
   * perdu). Global → annuel : la colonne période est VIDÉE (à ressaisir par
   * année). Dans les deux cas, une confirmation l'annonce dès qu'il y a des
   * données.
   */
  onProgrammationGlobaleToggle(globale: boolean): void {
    if (globale === this.programmationGlobale()) return;
    const indices = globale
      ? this.operationAnnees.map((_, i) => i)
      : [0];
    if (!indices.some(i => this.budgetIndexHasData(i))) {
      this.applyProgrammationGlobale(globale);
      return;
    }
    const key = globale ? 'toGlobal' : 'toAnnual';
    const ref = this.dialog.open(ConfirmDialogComponent, {
      width: '500px',
      data: {
        title: this.translate.instant(`enjeux.operations.programmationGlobale.${key}Title`),
        message: this.translate.instant(`enjeux.operations.programmationGlobale.${key}Message`),
        confirmText: this.translate.instant(`enjeux.operations.programmationGlobale.${key}Confirm`),
        cancelText: this.translate.instant('common.actions.cancel'),
        confirmColor: 'warn',
      },
    });
    ref.afterClosed().subscribe(confirmed => {
      if (confirmed) this.applyProgrammationGlobale(globale);
    });
  }

  private applyProgrammationGlobale(globale: boolean): void {
    if (globale) {
      this.mergeBudgetIntoFirstColumn();
    } else {
      this.clearYearBudget(0);
      for (const line of this.rhLines) line.jours[0] = null;
    }
    this.programmationGlobale.set(globale);
  }

  /** Vrai si la colonne `idx` porte un montant ou des jours. */
  private budgetIndexHasData(idx: number): boolean {
    if (this.yearHasAnyAmount(idx)) return true;
    if (this.rhLines.some(l => l.jours[idx] != null)) return true;
    const costs = this.typeCosts[idx];
    if (costs && ((costs.coutSalarial ?? 0) > 0 || (costs.coutSalarialInvest ?? 0) > 0)) return true;
    return Object.keys(this.orgBudgets).some(k => {
      if (!k.startsWith(`${idx}-`)) return false;
      const b = this.orgBudgets[k];
      return (b.coutSalarial ?? 0) > 0 || (b.coutSalarialInvest ?? 0) > 0 || (b.coutStage ?? 0) > 0
        || (b.coutPresta ?? 0) > 0 || (b.autreCout ?? 0) > 0
        || (b.coutPrestaInvest ?? 0) > 0 || (b.autreCoutInvest ?? 0) > 0;
    });
  }

  /** #735 — cumule les saisies de toutes les années dans l'index 0, puis vide les autres. */
  private mergeBudgetIntoFirstColumn(): void {
    const n = this.operationAnnees.length;
    if (n < 2) return;
    const merge = <T extends object>(target: T | undefined, src: T | undefined): T | undefined => {
      if (!src) return target;
      const out: Record<string, unknown> = { ...(target ?? {}) };
      for (const [k, v] of Object.entries(src)) {
        const cur = out[k];
        if (typeof v === 'number') {
          out[k] = (typeof cur === 'number' ? cur : 0) + v;
        } else if (typeof v === 'string' && v.trim()) {
          out[k] = typeof cur === 'string' && cur.trim() && cur !== v ? `${cur} ; ${v}` : v;
        } else if (!(k in out)) {
          out[k] = v;
        }
      }
      return out as T;
    };
    const orgIds = this.availableOrganismes().map(o => o.id_organisme);
    for (let i = 1; i < n; i++) {
      this.directTotals[0] = merge(this.directTotals[0], this.directTotals[i])!;
      this.typeBudgets[0] = merge(this.typeBudgets[0], this.typeBudgets[i])!;
      this.typeCosts[0] = merge(this.typeCosts[0], this.typeCosts[i])!;
      for (const orgId of orgIds) {
        const k0 = this.orgKey(0, orgId);
        const ki = this.orgKey(i, orgId);
        this.orgBudgets[k0] = merge(this.orgBudgets[k0], this.orgBudgets[ki])!;
        this.orgByOrgData[k0] = merge(this.orgByOrgData[k0], this.orgByOrgData[ki])!;
      }
      for (const line of this.rhLines) {
        const v = line.jours[i];
        if (v != null) line.jours[0] = (line.jours[0] ?? 0) + v;
        line.jours[i] = null;
      }
      this.clearYearBudget(i);
    }
    // Ces structures sont lues sans garde en aval : on retire les `undefined`.
    for (const store of [this.directTotals, this.typeBudgets, this.typeCosts] as Record<number, unknown>[]) {
      if (store[0] === undefined) delete store[0];
    }
    for (const store of [this.orgBudgets, this.orgByOrgData] as Record<string, unknown>[]) {
      for (const k of Object.keys(store)) if (store[k] === undefined) delete store[k];
    }
  }

  onModeToggle(mode: string): void {
    const quitteModePoste = this.isPosteVentilation();
    this.ventilationMode.set(mode as VentilationMode);
    // #627 — la case est forcée dans les modes « + type de poste » : en
    // sortant d'un de ces modes, elle retombe décochée (sinon le tableau RH
    // resterait sur les postes) ; entre deux autres modes, le choix est gardé.
    if (this.isPosteVentilation()) this.declinaisonParPoste.set(true);
    else if (quitteModePoste) this.declinaisonParPoste.set(false);
    // Le tableau RH suit le mode : postes en « + type de poste », sinon
    // organismes de la ventilation, sinon global (#600).
    this.syncRhLines();
  }

  getDirectTotal(yearIdx: number): { budget: number | null; etp: number | null } {
    if (!this.directTotals[yearIdx]) {
      this.directTotals[yearIdx] = { budget: null, etp: null };
    }
    return this.directTotals[yearIdx];
  }

  updateDirectBudget(yearIdx: number, value: string): void {
    this.getDirectTotal(yearIdx).budget = this.parseDecimal(value);
    this.autoCheckPeriodicite(yearIdx);
  }

  updateDirectEtp(yearIdx: number, value: string): void {
    this.getDirectTotal(yearIdx).etp = this.parseDecimal(value);
    this.autoCheckPeriodicite(yearIdx);
  }

  // ════════════════════════════════════════════════
  // Mode 'by_type' helpers (ventilation par type budget global)
  // ════════════════════════════════════════════════

  getTypeBudget(yearIdx: number): { fonct: number | null; invest: number | null; etp: number | null } {
    if (!this.typeBudgets[yearIdx]) {
      this.typeBudgets[yearIdx] = { fonct: null, invest: null, etp: null };
    }
    return this.typeBudgets[yearIdx];
  }

  updateTypeFonct(yearIdx: number, value: string): void {
    this.getTypeBudget(yearIdx).fonct = this.parseDecimal(value);
    this.autoCheckPeriodicite(yearIdx);
  }

  updateTypeInvest(yearIdx: number, value: string): void {
    this.getTypeBudget(yearIdx).invest = this.parseDecimal(value);
    this.autoCheckPeriodicite(yearIdx);
  }

  updateTypeEtp(yearIdx: number, value: string): void {
    this.getTypeBudget(yearIdx).etp = this.parseDecimal(value);
    this.autoCheckPeriodicite(yearIdx);
  }

  // ════════════════════════════════════════════════
  // Mode 'by_type_poste' — détail des coûts sans organisme (#624)
  // ════════════════════════════════════════════════

  /** Détail des coûts de l'année (créé à la volée). */
  getTypeCost(yearIdx: number): {
    coutSalarial: number | null; coutSalarialInvest: number | null;
    coutStage: number | null; coutPresta: number | null; autreCout: number | null;
    autreComment: string; coutPrestaInvest: number | null;
    autreCoutInvest: number | null; autreCommentInvest: string;
  } {
    if (!this.typeCosts[yearIdx]) {
      this.typeCosts[yearIdx] = {
        coutSalarial: null, coutSalarialInvest: null,
        coutStage: null, coutPresta: null, autreCout: null, autreComment: '',
        coutPrestaInvest: null, autreCoutInvest: null, autreCommentInvest: '',
      };
    }
    return this.typeCosts[yearIdx];
  }

  updateTypeCoutStage(yearIdx: number, value: string): void {
    this.getTypeCost(yearIdx).coutStage = this.parseDecimal(value);
    this.autoCheckPeriodicite(yearIdx);
  }

  updateTypeCoutPresta(yearIdx: number, value: string): void {
    this.getTypeCost(yearIdx).coutPresta = this.parseDecimal(value);
    this.autoCheckPeriodicite(yearIdx);
  }

  updateTypeAutreCout(yearIdx: number, value: string): void {
    this.getTypeCost(yearIdx).autreCout = this.parseDecimal(value);
    this.autoCheckPeriodicite(yearIdx);
  }

  updateTypeAutreComment(yearIdx: number, value: string): void {
    this.getTypeCost(yearIdx).autreComment = value ?? '';
  }

  updateTypeCoutPrestaInvest(yearIdx: number, value: string): void {
    this.getTypeCost(yearIdx).coutPrestaInvest = this.parseDecimal(value);
    this.autoCheckPeriodicite(yearIdx);
  }

  updateTypeAutreCoutInvest(yearIdx: number, value: string): void {
    this.getTypeCost(yearIdx).autreCoutInvest = this.parseDecimal(value);
    this.autoCheckPeriodicite(yearIdx);
  }

  updateTypeAutreCommentInvest(yearIdx: number, value: string): void {
    this.getTypeCost(yearIdx).autreCommentInvest = value ?? '';
  }

  /** #600 — coût salarial SAISI de l'année (mode sans organisme). */
  updateTypeCoutSalarial(yearIdx: number, value: string): void {
    this.getTypeCost(yearIdx).coutSalarial = this.parseDecimal(value);
    this.autoCheckPeriodicite(yearIdx);
  }

  updateTypeCoutSalarialInvest(yearIdx: number, value: string): void {
    this.getTypeCost(yearIdx).coutSalarialInvest = this.parseDecimal(value);
    this.autoCheckPeriodicite(yearIdx);
  }

  /**
   * Coût salarial global d'une année, toutes cibles confondues : Σ jours ×
   * coût jour des postes, restreint à une catégorie de dépense. Pendant
   * « sans organisme » de `getOrgCoutSalarial`.
   */
  getTypeCoutSalarial(yearIdx: number, categorie?: CategorieDepense): number {
    if (!this.coutSalarialCalcule()) {
      const c = this.getTypeCost(yearIdx);
      const manuel = categorie === 'investissement' ? c.coutSalarialInvest : c.coutSalarial;
      return manuel || 0;
    }
    let total = 0;
    for (const line of this.rhLines) {
      if (line.id_poste == null) continue;
      if (categorie && line.categorie_depense !== categorie) continue;
      const poste = this.postes().find(p => p.id_poste === line.id_poste);
      if (!poste) continue;
      total += (line.jours[yearIdx] || 0) * (Number(poste.cout_jour ?? 0) || 0);
    }
    return total;
  }

  /** Total fonctionnement de l'année = salarial + stage + prestataire + autres. */
  getTypeFonctTotal(yearIdx: number): number {
    const c = this.getTypeCost(yearIdx);
    return this.getTypeCoutSalarial(yearIdx, 'fonctionnement')
      + (c.coutStage || 0) + (c.coutPresta || 0) + (c.autreCout || 0);
  }

  /** Total investissement de l'année = salarial + prestataire + autres. */
  getTypeInvestTotal(yearIdx: number): number {
    if (!this.showInvest()) return 0; // #735 — mode sans type de budget
    const c = this.getTypeCost(yearIdx);
    return this.getTypeCoutSalarial(yearIdx, 'investissement')
      + (c.coutPrestaInvest || 0) + (c.autreCoutInvest || 0);
  }

  /** Budget total de l'année (fonctionnement + investissement). */
  getTypePosteTotal(yearIdx: number): number {
    return this.getTypeFonctTotal(yearIdx) + this.getTypeInvestTotal(yearIdx);
  }

  // ════════════════════════════════════════════════
  // Mode 'by_org' helpers (ventilation par organisme, totaux)
  // ════════════════════════════════════════════════

  getOrgByOrgData(yearIdx: number, orgId: number): { budget: number | null; etp: number | null } {
    const key = `${yearIdx}-${orgId}`;
    if (!this.orgByOrgData[key]) {
      this.orgByOrgData[key] = { budget: null, etp: null };
    }
    return this.orgByOrgData[key];
  }

  /**
   * #245 — Autococher la périodicité dès qu'un budget ou un ETP est saisi
   * pour une année donnée. Sophie : « si la ligne porte du budget ou des
   * RH, c'est qu'elle est active — ne pas obliger l'utilisateur à cocher
   * la case en plus ». Ne décoche jamais : seule l'action explicite sur
   * la case (cf. `toggleAnneePeriodicite`) peut la repasser à false.
   */
  private autoCheckPeriodicite(yearIdx: number): void {
    // #735 — la colonne globale ne désigne aucune année.
    if (this.programmationGlobale()) return;
    const annee = this.operationAnnees[yearIdx];
    if (!annee) return;
    if (annee.periodicite) return; // déjà cochée — pas besoin
    if (this.yearHasAnyAmount(yearIdx)) {
      annee.periodicite = true;
    }
  }

  /** Vrai si l'année a au moins une valeur budget/ETP renseignée
   *  (toutes ventilations confondues : direct, by_type, by_org). */
  private yearHasAnyAmount(yearIdx: number): boolean {
    const direct = this.directTotals[yearIdx];
    if (direct && ((direct.budget ?? 0) > 0 || (direct.etp ?? 0) > 0)) return true;
    const type = this.typeBudgets[yearIdx];
    if (type && ((type.fonct ?? 0) > 0 || (type.invest ?? 0) > 0 || (type.etp ?? 0) > 0)) return true;
    // #624 — détail des coûts au niveau année (mode « type de budget + poste »).
    const costs = this.typeCosts[yearIdx];
    if (costs && ((costs.coutStage ?? 0) > 0 || (costs.coutPresta ?? 0) > 0
      || (costs.autreCout ?? 0) > 0 || (costs.coutPrestaInvest ?? 0) > 0
      || (costs.autreCoutInvest ?? 0) > 0)) return true;
    for (const key of Object.keys(this.orgBudgets)) {
      if (!key.startsWith(`${yearIdx}-`)) continue;
      const b = this.orgBudgets[key];
      if ((b.fonct ?? 0) > 0 || (b.invest ?? 0) > 0 || (b.etp ?? 0) > 0) return true;
    }
    for (const key of Object.keys(this.orgByOrgData)) {
      if (!key.startsWith(`${yearIdx}-`)) continue;
      const d = this.orgByOrgData[key];
      if ((d.budget ?? 0) > 0 || (d.etp ?? 0) > 0) return true;
    }
    return false;
  }

  updateOrgByOrgBudget(yearIdx: number, orgId: number, value: string): void {
    this.getOrgByOrgData(yearIdx, orgId).budget = this.parseDecimal(value);
    this.autoCheckPeriodicite(yearIdx);
  }

  updateOrgByOrgEtp(yearIdx: number, orgId: number, value: string): void {
    this.getOrgByOrgData(yearIdx, orgId).etp = this.parseDecimal(value);
    this.autoCheckPeriodicite(yearIdx);
  }

  getByOrgYearTotalBudget(yearIdx: number): number {
    let total = 0;
    for (const org of this.availableOrganismes()) {
      total += this.getOrgByOrgData(yearIdx, org.id_organisme).budget || 0;
    }
    return total;
  }

  getByOrgYearTotalEtp(yearIdx: number): number {
    let total = 0;
    for (const org of this.availableOrganismes()) {
      total += this.getOrgByOrgData(yearIdx, org.id_organisme).etp || 0;
    }
    return total;
  }

  // ════════════════════════════════════════════════
  // Programmation mensuelle (template unique pour toutes les années)
  // ════════════════════════════════════════════════

  toggleMensuelleDefaut(month: string): void {
    this.programmationMensuelleDefaut[month] = !this.programmationMensuelleDefaut[month];
  }

  // ════════════════════════════════════════════════
  // Finances
  // ════════════════════════════════════════════════

  addFinance(): void {
    this.finances.push({ libelle: '', id_categorie: null, categorie_libre: '', montant: null });
  }

  /** #790 — un nom connu du plan reprend la catégorie de ce financeur. */
  onFinanceurNom(finance: FinanceOperation): void {
    const nom = (finance.libelle || '').trim().toLowerCase();
    const connu = this.financeursPlan().find(f => f.nom.trim().toLowerCase() === nom);
    if (!connu) return;
    finance.id_categorie = connu.id_categorie ?? (connu.categorie_libre ? this.AUTRE_CATEGORIE_FINANCE : null);
    finance.categorie_libre = connu.categorie_libre || '';
  }

  /** #790 — somme des montants saisis (null si aucun). */
  totalMontantsFinanceurs(): number | null {
    const montants = this.finances
      .map(f => (f.montant === '' || f.montant == null ? null : Number(f.montant)))
      .filter((m): m is number => m != null && isFinite(m));
    return montants.length ? montants.reduce((a, b) => a + b, 0) : null;
  }

  removeFinance(index: number): void {
    this.finances.splice(index, 1);
  }

  // ════════════════════════════════════════════════
  // Fréquence
  // ════════════════════════════════════════════════

  incrementFrequence(): void {
    const current = this.form.get('frequence_nombre')?.value || 0;
    this.form.patchValue({ frequence_nombre: current + 1 });
  }

  decrementFrequence(): void {
    const current = this.form.get('frequence_nombre')?.value || 0;
    if (current > 1) {
      this.form.patchValue({ frequence_nombre: current - 1 });
    }
  }
}
