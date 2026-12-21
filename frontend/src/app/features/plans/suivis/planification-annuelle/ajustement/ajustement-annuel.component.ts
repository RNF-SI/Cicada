import { AvecSaisieNonEnregistree, avertirAvantFermeture } from '../../../../../shared/utils/saisie-non-enregistree';
import { SuiviPoursuiviBannerComponent } from '../../suivi-poursuivi-banner/suivi-poursuivi-banner.component';
import { chargerPlansDuSuivi } from '../../suivi-en-vigueur';
import { SuiviPoursuiviDans } from '../../../../../core/models/admin.model';
import {
  ChangeDetectionStrategy, Component, OnInit, computed, inject, signal,
} from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterModule } from '@angular/router';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatSnackBar } from '@angular/material/snack-bar';
import { MatTooltipModule } from '@angular/material/tooltip';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { Subscription } from 'rxjs';

import { CheckboxComponent } from '../../../../../shared/components/checkbox/checkbox.component';
import { HeaderComponent } from '../../../../../shared/components/header/header.component';
import { TagComponent } from '../../../../../shared/components/tag/tag.component';
import {
  ConfirmDialogComponent, ConfirmDialogData,
} from '../../../../../shared/components/confirm-dialog/confirm-dialog.component';
import { PlanSidebarComponent } from '../../../shared/plan-sidebar/plan-sidebar.component';
import { AdminService } from '../../../../../core/services/admin.service';
import { PlanificationAnnuelleService } from '../../../../../core/services/planification-annuelle.service';
import {
  ApercuReport, ContenuAnnuel, DetailAnnuel, OrganismeAjuste, ReglagesAction, ReglagesAnnee, RhAjuste,
} from '../../../../../core/models/planification-annuelle.model';
import { salaryOptionAvailable } from '../../../../../shared/utils/operation-budget';
import { PLANIFICATION_STATUT_TAG, TagAppearance } from '../../../../../shared/utils/tag-icons';
import {
  ChampCout, DispositionAjustement, LigneBudget, dispositionAjustement, organismeDeLaLigne,
  reglagesDeLAnnee, salaireCalcule, totauxBudget, totauxSaisis,
} from '../ajustement-layout';
import { statutAnnuelKey } from '../plan-planification-annuelle.component';
import {
  ReportAjustementDialogComponent, ReportAjustementData,
} from '../report-dialog/report-ajustement-dialog.component';

const MOIS = Array.from({ length: 12 }, (_, i) => String(i + 1));

/** Copie profonde d'un contenu (le formulaire ne touche jamais la réponse lue). */
function copie<T>(valeur: T): T {
  return JSON.parse(JSON.stringify(valeur));
}

/**
 * #794 — Ajustement d'une action pour une année : statut, mois, temps de
 * travail, budget (selon le mode de ventilation de l'action), financeurs et
 * commentaire, à côté de la programmation du plan de gestion qui reste la
 * référence. Enregistrer marque l'action revue ; le report passe par une
 * modale avec aperçu.
 *
 * Retour 13/11 : l'année a ses propres réglages de saisie (déclinaison par type
 * de coût, par type de poste, coût salarial calculé ou saisi) ; une action
 * revue s'ouvre en lecture, « Modifier » rouvre la saisie (comme le suivi,
 * #762) ; « Annuler les modifications » revient au plan de gestion.
 */
@Component({
  selector: 'app-ajustement-annuel',
  standalone: true,
  imports: [
    SuiviPoursuiviBannerComponent,
    CommonModule, FormsModule, RouterModule, MatButtonModule, MatProgressSpinnerModule,
    MatTooltipModule, TranslateModule, HeaderComponent, PlanSidebarComponent, TagComponent,
    CheckboxComponent,
  ],
  templateUrl: './ajustement-annuel.component.html',
  styleUrl: './ajustement-annuel.component.scss',
  changeDetection: ChangeDetectionStrategy.Eager,
})
export class AjustementAnnuelComponent implements OnInit, AvecSaisieNonEnregistree {
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly adminService = inject(AdminService);
  private readonly service = inject(PlanificationAnnuelleService);
  private readonly translate = inject(TranslateService);
  // #855 — fermeture de l'onglet ou F5 avec une saisie en cours.
  private readonly _avertir = avertirAvantFermeture(() => this.aDesModificationsNonEnregistrees());
  private readonly dialog = inject(MatDialog);
  private readonly snackBar = inject(MatSnackBar);

  readonly mois = MOIS;

  planId = signal<number | null>(null);
  planSlug = signal<string | null>(null);
  planNom = signal('');
  planStatut = signal<string | null>(null);
  operationId = signal<number | null>(null);
  annee = signal<number | null>(null);

  isLoading = signal(true);
  enregistrement = signal(false);
  /** Conversion de la saisie en cours après un changement de réglage. */
  conversion = signal(false);
  /** « Modifier » cliqué : l'action revue repasse en saisie. */
  editionDemandee = signal(false);
  /** Réglages de saisie effectifs de l'année en cours de saisie. */
  reglagesAnnee = signal<ReglagesAction | null>(null);
  errorMessage = signal<string | null>(null);

  detail = signal<DetailAnnuel | null>(null);
  /** Contenu en cours de saisie (copie de l'effectif). */
  contenu: ContenuAnnuel = { statut: 'planifiee' };
  private reference = '';

  /** Temps saisi sans poste, retiré quand l'année passe « par poste » (retour
   *  17/11) : rendu si la case est décochée sans qu'aucun poste ait été saisi. */
  private tempsSansPoste: RhAjuste[] = [];

  /** Actions du plan dans l'ordre du tableau, pour passer à la suivante. */
  ordre = signal<number[]>([]);
  /** #857 — lecture en cours : annulée quand l'adresse change avant sa réponse. */
  private chargement?: Subscription;

  disposition = computed<DispositionAjustement | null>(() => {
    const r = this.reglagesAnnee();
    return r ? dispositionAjustement(r) : null;
  });
  /** Disposition du plan de gestion (colonne « plan de gestion »). */
  dispositionPg = computed<DispositionAjustement | null>(() => {
    const d = this.detail();
    return d ? dispositionAjustement(reglagesDeLAnnee(d.reglages, d.pg)) : null;
  });

  planNonValide = computed(() => {
    const s = this.planStatut();
    return !!s && !['valide', 'modifie', 'mi_parcours', 'archive'].includes(s);
  });
  /** Brouillon d'une nouvelle version : la version en vigueur qui porte le suivi (lecture seule ici). */
  suiviEnVigueur = signal<SuiviPoursuiviDans | null>(null);
  lectureSeule = computed(() => !this.detail()?.peut_saisir || !!this.suiviEnVigueur());
  /** Action revue pour l'année : affichée en lecture tant que « Modifier »
   *  n'est pas cliqué. Une action pas encore revue s'ouvre en saisie. */
  enLecture = computed(() =>
    !this.lectureSeule() && !!this.detail()?.ajustement?.date_revue && !this.editionDemandee());
  /** Rien ne se saisit : consultation seule ou action revue en lecture. */
  verrouille = computed(() => this.lectureSeule() || this.enLecture());

  precedente = computed(() => this.voisine(-1));
  suivante = computed(() => this.voisine(1));

  ngOnInit(): void {
    const params = this.route.snapshot.paramMap;
    const slug = params.get('slug');
    this.planSlug.set(slug);
    this.route.paramMap.subscribe(p => {
      const op = Number(p.get('operation_id')), annee = Number(p.get('annee'));
      if (op !== this.operationId() || annee !== this.annee()) {
        // #857 — l'action affichée n'est plus celle de l'adresse : rien ne doit
        // pouvoir être saisi ni enregistré avant la réponse de la nouvelle.
        this.chargement?.unsubscribe();
        this.detail.set(null);
      }
      this.operationId.set(op);
      this.annee.set(annee);
      if (this.planId()) this.charger();
    });
    if (!slug) return;
    // Brouillon d'une nouvelle version : planification de la version en vigueur, en lecture.
    chargerPlansDuSuivi(this.adminService, slug).subscribe({
      next: ({ page, plan, enVigueur }) => {
        this.suiviEnVigueur.set(enVigueur);
        this.planId.set(plan.id_pg);
        this.planNom.set(page.nom);
        this.planStatut.set(plan.statut ?? null);
        this.charger();
        this.chargerOrdre();
      },
      error: () => this.echec(),
    });
  }

  charger(): void {
    const op = this.operationId(), annee = this.annee();
    if (!op || !annee) return;
    this.isLoading.set(true);
    this.errorMessage.set(null);
    // #857 — une seule lecture à la fois : la réponse d'une action quittée
    // ne s'affiche jamais sous l'adresse d'une autre.
    this.chargement?.unsubscribe();
    this.chargement = this.service.detail(op, annee).subscribe({
      next: (detail) => {
        if (this.estAffichable(detail)) this.afficher(detail);
      },
      error: (err) => this.echec(err?.status),
    });
  }

  /** #857 — la réponse concerne bien l'action et l'année de l'adresse. */
  private estAffichable(detail: DetailAnnuel): boolean {
    return detail.id_operation === this.operationId() && detail.annee === this.annee();
  }

  private chargerOrdre(): void {
    const planId = this.planId(), annee = this.annee();
    if (!planId || !annee) return;
    this.service.tableau(planId, annee).subscribe({
      next: (t) => this.ordre.set(t.actions.map(a => a.id_operation)),
      error: () => this.ordre.set([]),
    });
  }

  private afficher(detail: DetailAnnuel): void {
    this.detail.set(detail);
    const contenu = copie(detail.effectif);
    contenu.organismes ??= [];
    contenu.rh_lignes ??= [];
    contenu.financeurs ??= [];
    contenu.periodicite_mensuelle ??= {};
    this.contenu = contenu;
    this.majReglages();
    this.completerTemps();
    this.reference = JSON.stringify(this.contenu);
    this.tempsSansPoste = [];
    this.editionDemandee.set(false);
    this.isLoading.set(false);
  }

  private majReglages(): void {
    const d = this.detail();
    this.reglagesAnnee.set(d ? reglagesDeLAnnee(d.reglages, this.contenu) : null);
  }

  private echec(status?: number): void {
    this.isLoading.set(false);
    this.errorMessage.set(this.translate.instant(status === 403
      ? 'plans.suivis.planificationAnnuelle.accesRefuse'
      : 'plans.suivis.planificationAnnuelle.erreurChargement'));
  }

  private voisine(sens: number): number | null {
    const ordre = this.ordre(), op = this.operationId();
    const i = op ? ordre.indexOf(op) : -1;
    return i < 0 ? null : ordre[i + sens] ?? null;
  }

  // --- État de la saisie -------------------------------------------------------

  modifie(): boolean {
    return JSON.stringify(this.contenu) !== this.reference;
  }

  /** #855 — garde de sortie (précédente / suivante, retour au tableau, lien). */
  aDesModificationsNonEnregistrees(): boolean {
    return !this.verrouille() && this.modifie();
  }

  planifiee(): boolean {
    return this.contenu.statut === 'planifiee';
  }

  reportee(): boolean {
    return this.contenu.statut === 'reportee';
  }

  /** Années vers lesquelles l'action peut être reportée. */
  anneesReport(): number[] {
    const d = this.detail(), annee = this.annee();
    return d && annee ? d.annees.filter(a => a > annee) : [];
  }

  choisirStatut(statut: 'planifiee' | 'non_prevue'): void {
    if (this.verrouille()) return;
    this.contenu.statut = statut;
    if (statut === 'planifiee' && !this.contenu.organismes?.length && !this.contenu.rh_lignes?.length) {
      // Repartir de la programmation du plan de gestion plutôt que de zéro.
      const pg = copie(this.detail()!.pg);
      Object.assign(this.contenu, pg, { statut, commentaire: this.contenu.commentaire });
      this.majReglages();
    }
    this.completerTemps();
  }

  // --- Réglages de l'année (retour 13/11) ---------------------------------------

  /** La fiche action impose la déclinaison : la case est cochée et figée. */
  reglageImpose(nom: keyof ReglagesAnnee): boolean {
    const r = this.detail()?.reglages;
    if (!r) return false;
    if (nom === 'declinaison_par_type_cout') return r.declinaison_par_type_cout;
    if (nom === 'declinaison_par_poste') return r.temps_par_poste;
    return false;
  }

  /** Case « coût salarial calculé » : coûts détaillés et temps par poste. */
  optionSalaire(): boolean {
    const disp = this.disposition();
    return !!disp && salaryOptionAvailable(disp.detail, disp.rhMode === 'postes');
  }

  /**
   * Change un réglage de l'année : le serveur réécrit la saisie en cours
   * (enveloppe ↔ autres coûts, coût salarial calculé → saisi, temps par poste
   * regroupé), total conservé. Rien n'est enregistré avant « Enregistrer ».
   *
   * Retour 17/11 : passer « par poste » retire le temps saisi sans poste (il
   * ne s'affiche ni ne se compte plus) ; il est gardé de côté et rendu si la
   * case est décochée avant qu'un poste ait été saisi.
   */
  changerReglage(nom: keyof ReglagesAnnee, valeur: boolean): void {
    const op = this.operationId(), annee = this.annee();
    if (!op || !annee || this.verrouille() || this.reglageImpose(nom)) return;
    const envoye = this.contenuAEnvoyer();
    if (nom === 'declinaison_par_poste' && valeur) {
      this.tempsSansPoste = (envoye.rh_lignes ?? []).filter(l => l.id_poste == null);
    }
    this.conversion.set(true);
    this.service.convertir(op, annee, envoye, { [nom]: valeur }).subscribe({
      next: (r) => {
        this.conversion.set(false);
        const contenu = copie(r.contenu);
        contenu.organismes ??= [];
        contenu.rh_lignes ??= [];
        contenu.financeurs ??= [];
        contenu.periodicite_mensuelle ??= {};
        if (nom === 'declinaison_par_poste' && !valeur) {
          if (!contenu.rh_lignes.length) contenu.rh_lignes = copie(this.tempsSansPoste);
          this.tempsSansPoste = [];
        }
        this.contenu = contenu;
        this.majReglages();
        this.completerTemps();
      },
      error: (err) => {
        this.conversion.set(false);
        this.snackBar.open(this.messageErreur(err),
          this.translate.instant('common.actions.close'), { duration: 6000 });
      },
    });
  }

  /** « Modifier » : l'action revue repasse en saisie. */
  modifier(): void {
    if (!this.lectureSeule()) this.editionDemandee.set(true);
  }

  /**
   * Lignes de temps attendues par la disposition, ajoutées vides : une par
   * organisme (temps par organisme), ou la ligne du temps total. Les lignes
   * restées vides ne partent pas au serveur.
   */
  private completerTemps(): void {
    const mode = this.disposition()?.rhMode;
    const lignes = [...(this.contenu.rh_lignes ?? [])];
    if (mode === 'organismes') {
      for (const org of this.contenu.organismes ?? []) {
        if (!lignes.some(l => l.id_poste == null && l.id_organisme === org.id_organisme)) {
          lignes.push({ id_organisme: org.id_organisme, jours: null, finance: true,
            categorie_depense: 'fonctionnement' });
        }
      }
    } else if (mode === 'global' && !lignes.some(l => l.id_poste == null && l.id_organisme == null)) {
      lignes.push({ jours: null, finance: true, categorie_depense: 'fonctionnement' });
    }
    this.contenu.rh_lignes = lignes;
  }

  basculerMois(m: string): void {
    if (this.verrouille() || !this.planifiee()) return;
    const mois = { ...(this.contenu.periodicite_mensuelle ?? {}) };
    if (mois[m]) delete mois[m]; else mois[m] = true;
    this.contenu.periodicite_mensuelle = mois;
  }

  moisActif(m: string): boolean {
    return !!this.contenu.periodicite_mensuelle?.[m];
  }

  moisPg(m: string): boolean {
    return !!this.detail()?.pg.periodicite_mensuelle?.[m];
  }

  moisCourt(m: string): string {
    return this.translate.instant('plans.suivis.planification.monthsShort').split(',')[Number(m) - 1];
  }

  // --- Organismes et budget ----------------------------------------------------

  nomOrganisme(id: number | null | undefined): string {
    return this.detail()?.choix.organismes.find(o => o.id_organisme === id)?.nom ?? '—';
  }

  organismesDisponibles(): { id_organisme: number; nom: string }[] {
    const pris = new Set((this.contenu.organismes ?? []).map(o => o.id_organisme));
    return (this.detail()?.choix.organismes ?? []).filter(o => !pris.has(o.id_organisme));
  }

  ajouterOrganisme(id: number | string | null): void {
    if (id == null || id === '') return;
    this.contenu.organismes = [...(this.contenu.organismes ?? []), { id_organisme: Number(id) }];
    this.completerTemps();
  }

  retirerOrganisme(org: OrganismeAjuste): void {
    this.contenu.organismes = (this.contenu.organismes ?? []).filter(o => o !== org);
    this.contenu.rh_lignes = (this.contenu.rh_lignes ?? []).filter(
      l => l.id_poste != null || l.id_organisme !== org.id_organisme);
  }

  /** Valeur du plan de gestion pour un champ (année ou organisme). */
  valeurPg(champ: ChampCout, organisme?: number): number | null {
    const pg = this.detail()?.pg;
    if (!pg) return null;
    const source = organisme === undefined
      ? (pg as unknown as Record<string, string | null>)
      : (pg.organismes?.find(o => o.id_organisme === organisme) as unknown as Record<string, string | null>);
    const v = source?.[champ];
    return v == null || v === '' ? null : Number(v);
  }

  /**
   * Montant du plan de gestion pour une ligne du budget, lu avec les réglages
   * du PLAN et non ceux de l'année (retour 17/11) : son coût salarial reste
   * calculé ou saisi comme la fiche action le règle, quelle que soit la case
   * de l'année. `null` : le plan ne porte pas cette ligne (coûts détaillés
   * pour la seule année) — seul son total se compare.
   */
  montantPg(ligne: LigneBudget, organisme?: number): number | null {
    const auPlan = this.dispositionPg()?.lignes.find(l => l.champ === ligne.champ);
    if (!auPlan) return null;
    return auPlan.calcule ? this.salairePg(ligne, organisme) : (this.valeurPg(ligne.champ, organisme) ?? 0);
  }

  /** Coût salarial calculé (jours × coût jour), affiché à la place du champ. */
  salaire(ligne: LigneBudget, organisme?: number): number {
    const d = this.detail();
    return d ? salaireCalcule(this.contenu, d.choix, ligne.invest, organisme) : 0;
  }

  salairePg(ligne: LigneBudget, organisme?: number): number {
    const d = this.detail();
    return d ? salaireCalcule(d.pg, d.choix, ligne.invest, organisme) : 0;
  }

  lignesFonct(): LigneBudget[] {
    return this.disposition()?.lignes.filter(l => !l.invest) ?? [];
  }

  lignesInvest(): LigneBudget[] {
    return this.disposition()?.lignes.filter(l => l.invest) ?? [];
  }

  // --- Temps de travail --------------------------------------------------------

  libellePoste(id: number | null | undefined): string {
    return this.detail()?.choix.postes.find(p => p.id_poste === id)?.libelle ?? '—';
  }

  postesDisponibles(): { id_poste: number; libelle: string }[] {
    const pris = new Set((this.contenu.rh_lignes ?? []).map(l => l.id_poste));
    return (this.detail()?.choix.postes ?? []).filter(p => !pris.has(p.id_poste));
  }

  ajouterPoste(id: number | string | null): void {
    if (id == null || id === '') return;
    const poste = this.detail()?.choix.postes.find(p => p.id_poste === Number(id));
    if (!poste) return;
    this.contenu.rh_lignes = [...(this.contenu.rh_lignes ?? []), {
      id_poste: poste.id_poste, jours: null, finance: poste.finance_par_defaut,
      categorie_depense: poste.finance_par_defaut ? 'fonctionnement' : 'benevolat_partenariat',
    }];
  }

  /** Lignes de temps par organisme : une par organisme de l'action. */
  lignesParOrganisme(): RhAjuste[] {
    return (this.contenu.rh_lignes ?? []).filter(l => l.id_poste == null && l.id_organisme != null);
  }

  /** Temps total (sans poste ni organisme) : une seule ligne. */
  lignesGlobales(): RhAjuste[] {
    return (this.contenu.rh_lignes ?? []).filter(l => l.id_poste == null && l.id_organisme == null);
  }

  lignesPostes(): RhAjuste[] {
    return (this.contenu.rh_lignes ?? []).filter(l => l.id_poste != null);
  }

  /** Temps décliné par poste : lignes saisies sans poste (avant que la case
   *  soit cochée), gardées à répartir par poste. */
  lignesSansPoste(): RhAjuste[] {
    return (this.contenu.rh_lignes ?? []).filter(l => l.id_poste == null && (l.jours ?? '') !== '');
  }

  libelleSansPoste(ligne: RhAjuste): string {
    return ligne.id_organisme != null
      ? this.nomOrganisme(ligne.id_organisme)
      : this.translate.instant('plans.suivis.planificationAnnuelle.ajustement.tempsTotal');
  }

  retirerLigne(ligne: RhAjuste): void {
    this.contenu.rh_lignes = (this.contenu.rh_lignes ?? []).filter(l => l !== ligne);
  }

  joursPg(ligne: RhAjuste): number | null {
    const pg = this.detail()?.pg.rh_lignes ?? [];
    const meme = pg.filter(l => (l.id_poste ?? null) === (ligne.id_poste ?? null)
      && (ligne.id_poste != null || (l.id_organisme ?? null) === (ligne.id_organisme ?? null)));
    if (!meme.length) return null;
    return meme.reduce((t, l) => t + Number(l.jours ?? 0), 0);
  }

  organismeDuPoste(ligne: RhAjuste): string {
    const d = this.detail();
    return d ? this.nomOrganisme(organismeDeLaLigne(ligne, d.choix)) : '';
  }

  // --- Financeurs --------------------------------------------------------------

  nomFinanceur(id: number): string {
    return this.detail()?.choix.financeurs.find(f => f.id_financeur === id)?.nom ?? '—';
  }

  montantPgFinanceur(id: number): string | null {
    return this.detail()?.financeurs_pg.find(f => f.id_financeur === id)?.montant ?? null;
  }

  financeursDisponibles(): { id_financeur: number; nom: string }[] {
    const pris = new Set((this.contenu.financeurs ?? []).map(f => f.id_financeur));
    return (this.detail()?.choix.financeurs ?? []).filter(f => !pris.has(f.id_financeur));
  }

  ajouterFinanceur(id: number | string | null): void {
    if (id == null || id === '') return;
    this.contenu.financeurs = [...(this.contenu.financeurs ?? []), { id_financeur: Number(id), montant: null }];
  }

  retirerFinanceur(id: number): void {
    this.contenu.financeurs = (this.contenu.financeurs ?? []).filter(f => f.id_financeur !== id);
  }

  // --- Totaux ------------------------------------------------------------------

  totaux(): { budget: number; jours: number } {
    const d = this.detail(), r = this.reglagesAnnee();
    return d && r ? totauxSaisis(this.contenu, d.choix, r) : { budget: 0, jours: 0 };
  }

  /** Totaux du budget ajusté (fonctionnement, investissement, total), d'un
   *  organisme ou de l'année. */
  totalAjuste(organisme?: number): { fonctionnement: number; investissement: number; total: number } {
    const d = this.detail(), r = this.reglagesAnnee();
    return d && r ? totauxBudget(this.contenu, d.choix, r, organisme)
      : { fonctionnement: 0, investissement: 0, total: 0 };
  }

  /** Mêmes totaux pour la programmation du plan de gestion. */
  totalPg(organisme?: number): { fonctionnement: number; investissement: number; total: number } {
    const d = this.detail();
    return d ? totauxBudget(d.pg, d.choix, reglagesDeLAnnee(d.reglages, d.pg), organisme)
      : { fonctionnement: 0, investissement: 0, total: 0 };
  }

  /** Montant ajusté d'une ligne du budget, tous organismes confondus. */
  totalLigne(ligne: LigneBudget): number {
    if (ligne.calcule) return this.salaire(ligne);
    return (this.contenu.organismes ?? []).reduce(
      (t, o) => t + this.num((o as unknown as Record<string, string | null>)[ligne.champ]), 0);
  }

  joursTotaux(source: 'pg' | 'ajuste'): number {
    const lignes = source === 'pg' ? this.detail()?.pg.rh_lignes : this.contenu.rh_lignes;
    return (lignes ?? []).reduce((t, l) => t + this.num(l.jours), 0);
  }

  num(valeur: string | number | null | undefined): number {
    return Number(valeur ?? 0);
  }

  tag(): TagAppearance {
    const r = this.detail()?.effectif_resume;
    return r ? PLANIFICATION_STATUT_TAG[statutAnnuelKey(r)] : PLANIFICATION_STATUT_TAG['non_prevue'];
  }

  statutLabel(): string {
    const r = this.detail()?.effectif_resume;
    if (!r) return '';
    return this.translate.instant(
      `plans.suivis.planificationAnnuelle.statut.${statutAnnuelKey(r)}`, { annee: r.annee_report });
  }

  // --- Actions -----------------------------------------------------------------

  /** Enregistre l'ajustement (l'action est revue) ; `ensuite` : action suivante. */
  enregistrer(ensuite = false): void {
    // #857 — l'action enregistrée est celle AFFICHÉE (pas celle de l'adresse,
    // qui peut déjà désigner la suivante) ; rien pendant un chargement.
    const affichee = this.detail();
    if (!affichee || !this.estAffichable(affichee) || this.verrouille() || this.enregistrement()) return;
    const op = affichee.id_operation, annee = affichee.annee;
    this.enregistrement.set(true);
    this.service.enregistrer(op, annee, this.contenuAEnvoyer()).subscribe({
      next: (detail) => {
        this.enregistrement.set(false);
        this.snackBar.open(this.translate.instant('plans.suivis.planificationAnnuelle.ajustement.enregistre'),
          this.translate.instant('common.actions.close'), { duration: 3000 });
        const suivante = this.suivante();
        if (ensuite && suivante) {
          // #855 — enregistré : la garde de sortie ne doit rien demander.
          this.reference = JSON.stringify(this.contenu);
          this.allerA(suivante);
        } else if (this.estAffichable(detail)) {
          this.afficher(detail);
        }
      },
      error: (err) => {
        this.enregistrement.set(false);
        this.snackBar.open(this.messageErreur(err),
          this.translate.instant('common.actions.close'), { duration: 6000 });
      },
    });
  }

  /** Lignes vides retirées : seules les saisies partent au serveur. */
  private contenuAEnvoyer(): ContenuAnnuel {
    const c = copie(this.contenu);
    c.rh_lignes = (c.rh_lignes ?? []).filter(l => l.jours != null && String(l.jours) !== '');
    c.financeurs = (c.financeurs ?? []).filter(f => f.id_financeur != null);
    for (const ligne of c.rh_lignes) {
      ligne.finance = ligne.categorie_depense !== 'benevolat_partenariat';
    }
    return c;
  }

  private messageErreur(err: { error?: Record<string, unknown> } | null): string {
    const e = err?.error;
    if (e && typeof e['detail'] === 'string') return e['detail'];
    if (e) {
      const premier = Object.values(e)[0];
      if (Array.isArray(premier) && typeof premier[0] === 'string') return premier[0];
      if (typeof premier === 'string') return premier;
    }
    return this.translate.instant('plans.suivis.planificationAnnuelle.ajustement.erreurEnregistrement');
  }

  /**
   * « Annuler les modifications » : revient à la programmation du plan de
   * gestion pour l'année. Ajustement enregistré : supprimé après confirmation ;
   * sinon la saisie en cours est simplement abandonnée.
   */
  revenirAuPlan(): void {
    const op = this.operationId(), annee = this.annee();
    const d = this.detail();
    if (!op || !annee || !d || this.lectureSeule()) return;
    if (!d.ajustement) {
      this.afficher(d);
      return;
    }
    const data: ConfirmDialogData = {
      title: this.translate.instant('plans.suivis.planificationAnnuelle.ajustement.revenirTitre'),
      message: this.translate.instant('plans.suivis.planificationAnnuelle.ajustement.revenirMessage'),
      confirmText: this.translate.instant('plans.suivis.planificationAnnuelle.ajustement.revenir',
        { annee: this.annee() }),
    };
    this.dialog.open(ConfirmDialogComponent, { data, width: '560px', maxWidth: '95vw' })
      .afterClosed().subscribe(ok => {
        if (!ok) return;
        this.service.revenirAuPlan(op, annee).subscribe({
          next: () => this.charger(),
          error: (err) => this.snackBar.open(this.messageErreur(err),
            this.translate.instant('common.actions.close'), { duration: 6000 }),
        });
      });
  }

  reporter(): void {
    const d = this.detail(), annee = this.annee();
    if (!d || !annee) return;
    const data: ReportAjustementData = {
      operationId: d.id_operation, annee, annees: this.anneesReport(),
      libelle: `${d.code} ${d.libelle}`.trim(),
    };
    this.dialog.open(ReportAjustementDialogComponent, {
      data, width: '1300px', maxWidth: '95vw', maxHeight: '90vh',
    }).afterClosed().subscribe((resultat?: ApercuReport) => {
      if (!resultat) return;
      this.snackBar.open(this.translate.instant('plans.suivis.planificationAnnuelle.report.fait',
        { annee: resultat.annee_report }), this.translate.instant('common.actions.close'), { duration: 4000 });
      this.charger();
    });
  }

  allerA(operationId: number): void {
    this.router.navigate(['/plans', this.planSlug(), 'planification-annuelle', operationId, this.annee()]);
  }

  retourTableau(): void {
    this.router.navigate(['/plans', this.planSlug(), 'planification-annuelle'],
      { queryParams: { annee: this.annee() } });
  }
}
