import { Component, inject, signal, OnInit, ChangeDetectionStrategy } from '@angular/core';

import { FormsModule, ReactiveFormsModule, FormControl } from '@angular/forms';
import { MatDialog, MatDialogModule, MatDialogRef, MAT_DIALOG_DATA } from '@angular/material/dialog';
import { ConfirmDialogComponent } from '../../confirm-dialog/confirm-dialog.component';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatAutocompleteModule } from '@angular/material/autocomplete';
import { MatButtonModule } from '@angular/material/button';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatInputModule } from '@angular/material/input';
import { MatIconModule } from '@angular/material/icon';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { catchError, forkJoin, of } from 'rxjs';
import { AdminService } from '../../../../core/services/admin.service';
import { AuthService } from '../../../../core/services/auth.service';
import { AdminUser, RedacteurExterneDisponible, UtilisateurGestionnaireDisponible } from '../../../../core/models/admin.model';
import { TagComponent } from '../../tag/tag.component';
import { toutesLesPages } from '../../../utils/toutes-les-pages';

// Interface for user linked to plan
interface PlanUserInfo {
  id_role: number;
  email: string;
  nom_role?: string;
  prenom_role?: string;
  nom_complet?: string;
  referent: boolean;
  /** #714 — compte « Rédacteur externe ». */
  is_redacteur_externe?: boolean;
}

// Interface for a user assignment in the modal
interface UserAssignment {
  user: PlanUserInfo;
  isNew?: boolean;
  isDeleted?: boolean;
  roleChanged?: boolean; // true if referent status changed
}

export interface LinkPlanReferentModalData {
  plan: {
    id_pg: number;
    nom: string;
    referents?: { id_role: number; email: string; nom_role?: string; prenom_role?: string; nom_complet?: string }[];
    membres?: { id_role: number; email: string; nom_role?: string; prenom_role?: string; nom_complet?: string; referent: boolean; is_redacteur_externe?: boolean }[];
  };
}

@Component({
  selector: 'app-link-plan-referent-modal',
  standalone: true,
  imports: [
    FormsModule,
    ReactiveFormsModule,
    MatDialogModule,
    MatFormFieldModule,
    MatAutocompleteModule,
    MatButtonModule,
    MatProgressSpinnerModule,
    MatInputModule,
    MatIconModule,
    TranslateModule,
    TagComponent
],
  templateUrl: './link-plan-referent-modal.component.html',
  changeDetection: ChangeDetectionStrategy.Eager,
  styleUrl: './link-plan-referent-modal.component.scss'
})
export class LinkPlanReferentModalComponent implements OnInit {
  private readonly adminService = inject(AdminService);
  private readonly authService = inject(AuthService);
  private readonly dialogRef = inject(MatDialogRef<LinkPlanReferentModalComponent>);
  private readonly dialog = inject(MatDialog);
  private readonly translate = inject(TranslateService);
  readonly data = inject<LinkPlanReferentModalData>(MAT_DIALOG_DATA);

  readonly isSuperAdmin = this.authService.isSuperAdmin;
  readonly isAdminOrganisme = this.authService.isAdminOrganisme;
  readonly hasGlobalAccess = this.authService.hasGlobalAccess;
  readonly currentUser = this.authService.currentUser;

  isLoading = signal(false);
  isLoadingData = signal(true);
  errorMessage = signal<string | null>(null);
  successMessage = signal<string | null>(null);

  // All available users
  allUsers = signal<AdminUser[]>([]);

  /** #737 — rédacteurs externes de l'instance (id → organisme), hors du périmètre de /api/users/. */
  private readonly redacteursExternes = signal<Map<number, string | null>>(new Map());

  /** #900 — organisme et rôle de chaque compte proposé, affichés sous son nom. */
  private readonly contextes = signal<Map<number, { organisme: string | null; role: string }>>(new Map());

  // Users currently assigned to plan (with modifications tracking)
  userAssignments = signal<UserAssignment[]>([]);

  // For adding new user
  userControl = new FormControl<AdminUser | string>('');
  filteredUsers = signal<AdminUser[]>([]);
  addAsReferent = false;
  /** #714 — rattacher l'utilisateur ajouté comme rédacteur externe (implique référent). */
  addAsRedacteurExterne = false;

  get hasChanges(): boolean {
    return this.userAssignments().some(a => a.isNew || a.isDeleted || a.roleChanged);
  }

  get visibleAssignments(): UserAssignment[] {
    return this.userAssignments().filter(a => !a.isDeleted);
  }

  get availableUsersForAdd(): AdminUser[] {
    const assignedIds = new Set(this.userAssignments()
      .filter(a => !a.isDeleted)
      .map(a => a.user.id_role));
    return this.allUsers().filter(u => !assignedIds.has(u.id_role));
  }

  ngOnInit(): void {
    this.loadUsersAndAssignments();
    this.userControl.valueChanges.subscribe(value => {
      this.filterAvailableUsers(value);
    });
  }

  private loadUsersAndAssignments(): void {
    this.isLoadingData.set(true);

    const currentOrgId = this.currentUser()?.organisme?.id_organisme;
    const filterByOrg = !this.hasGlobalAccess() && this.isAdminOrganisme() && currentOrgId;

    // Load users - if admin_org, only load users from their organisme
    const params = filterByOrg ? { organisme: currentOrgId } : {};

    // #737 — les rédacteurs externes (bureaux d'étude) n'appartiennent pas à
    // l'organisme gestionnaire : on les ajoute à la liste, quel que soit le rôle.
    const redacteurs$ = this.adminService.getRedacteursExternesForPlan(this.data.plan.id_pg)
      .pipe(catchError(() => of([] as RedacteurExterneDisponible[])));

    // #900 — un référent non administrateur ne voit que lui-même par /api/users/ :
    // les comptes des organismes gestionnaires du plan viennent d'une liste dédiée.
    const gestionnaires$ = this.adminService.getUtilisateursGestionnairesForPlan(this.data.plan.id_pg)
      .pipe(catchError(() => of([] as UtilisateurGestionnaireDisponible[])));

    forkJoin([toutesLesPages((p) => this.adminService.getUsers(p), params), redacteurs$, gestionnaires$]).subscribe({
      next: ([response, redacteurs, gestionnaires]) => {
        this.redacteursExternes.set(new Map(redacteurs.map(r => [r.id_role, r.nom_organisme])));
        const contextes = new Map<number, { organisme: string | null; role: string }>();
        for (const u of response.results) {
          contextes.set(u.id_role, { organisme: u.organisme?.nom_organisme ?? null, role: u.role_level });
        }
        for (const g of gestionnaires) contextes.set(g.id_role, { organisme: g.nom_organisme, role: g.role_level });
        for (const r of redacteurs) contextes.set(r.id_role, { organisme: r.nom_organisme, role: 'redacteur' });
        this.contextes.set(contextes);

        const known = new Set(response.results.map(u => u.id_role));
        const extra: AdminUser[] = [];
        for (const r of [...gestionnaires, ...redacteurs]) {
          if (known.has(r.id_role)) continue;
          known.add(r.id_role);
          extra.push({
            id_role: r.id_role,
            email: r.email,
            nom_role: r.nom_role ?? undefined,
            prenom_role: r.prenom_role ?? undefined,
            active: true,
          } as AdminUser);
        }
        this.allUsers.set([...response.results, ...extra]);
        this.initUserAssignments();
      },
      error: (error: Error) => {
        this.errorMessage.set(error.message);
        this.isLoadingData.set(false);
      }
    });
  }

  private initUserAssignments(): void {
    // #789 — `membres` porte le rôle de chacun ; un référent sans ligne membre
    // (données antérieures) n'y figure pas : on le reprend depuis `referents`.
    const membres = this.data.plan.membres || [];
    const dejaListes = new Set(membres.map(m => m.id_role));
    const existingAssignments: UserAssignment[] = [
      ...membres.map(m => ({
        user: {
          id_role: m.id_role,
          email: m.email,
          nom_role: m.nom_role,
          prenom_role: m.prenom_role,
          nom_complet: m.nom_complet,
          referent: m.referent,
          is_redacteur_externe: m.is_redacteur_externe,
        },
        isNew: false,
        isDeleted: false,
        roleChanged: false,
      })),
      ...(this.data.plan.referents || [])
        .filter(ref => !dejaListes.has(ref.id_role))
        .map(ref => ({
          user: {
            id_role: ref.id_role,
            email: ref.email,
            nom_role: ref.nom_role,
            prenom_role: ref.prenom_role,
            nom_complet: ref.nom_complet,
            referent: true,
          },
          isNew: false,
          isDeleted: false,
          roleChanged: false,
        })),
    ];

    this.userAssignments.set(existingAssignments);
    this.filterAvailableUsers('');
    this.isLoadingData.set(false);
  }

  private filterAvailableUsers(value: AdminUser | string | null): void {
    const available = this.availableUsersForAdd;
    if (!value) {
      this.filteredUsers.set(available);
      return;
    }
    const query = typeof value === 'string' ? value.toLowerCase() : value.email.toLowerCase();
    const filtered = available.filter(user =>
      (user.nom_role?.toLowerCase().includes(query) || false) ||
      (user.prenom_role?.toLowerCase().includes(query) || false) ||
      user.email.toLowerCase().includes(query)
    );
    this.filteredUsers.set(filtered);
  }

  isRedacteurExterne(userId: number): boolean {
    return this.redacteursExternes().has(userId);
  }

  redacteurOrganisme(userId: number): string | null {
    return this.redacteursExternes().get(userId) ?? null;
  }

  /** #900 — organisme et rôle d'un compte proposé (null si inconnus). */
  contexteUtilisateur(userId: number): { organisme: string | null; role: string } | null {
    return this.contextes().get(userId) ?? null;
  }

  displayUser(user: AdminUser | null): string {
    if (!user) return '';
    if (user.prenom_role && user.nom_role) {
      return `${user.prenom_role} ${user.nom_role} (${user.email})`;
    }
    return user.email;
  }

  getUserDisplayName(user: PlanUserInfo): string {
    if (user.nom_complet) {
      return user.nom_complet;
    }
    if (user.prenom_role && user.nom_role) {
      return `${user.prenom_role} ${user.nom_role}`;
    }
    return user.email;
  }

  // Add a new user to the list
  addUser(user: AdminUser): void {
    const assignments = [...this.userAssignments()];
    assignments.push({
      user: {
        id_role: user.id_role,
        email: user.email,
        nom_role: user.nom_role,
        prenom_role: user.prenom_role,
        referent: this.addAsReferent || this.addAsRedacteurExterne,
        is_redacteur_externe: this.addAsRedacteurExterne || this.isRedacteurExterne(user.id_role),
      },
      isNew: true,
      isDeleted: false,
      roleChanged: false,
    });
    this.userAssignments.set(assignments);

    // Reset the form
    this.userControl.setValue('');
    this.filterAvailableUsers('');

    const userName = user.prenom_role && user.nom_role
      ? `${user.prenom_role} ${user.nom_role}`
      : user.email;
    this.successMessage.set(this.translate.instant('modals.linkPlanReferent.messages.userAdded', { name: userName }));
    setTimeout(() => this.successMessage.set(null), 3000);
  }

  /** #738 — la case vaut aussi pour les utilisateurs déjà choisis mais pas encore
   *  enregistrés : cocher après avoir choisi l'utilisateur ne doit pas le laisser membre. */
  setAddAsReferent(value: boolean): void {
    this.addAsReferent = value;
    this.applyAddOptionsToPending();
  }

  setAddAsRedacteurExterne(value: boolean): void {
    this.addAsRedacteurExterne = value;
    this.applyAddOptionsToPending();
  }

  private applyAddOptionsToPending(): void {
    const referent = this.addAsReferent || this.addAsRedacteurExterne;
    this.userAssignments.update(assignments => assignments.map(a => a.isNew
      ? { ...a, user: {
          ...a.user,
          referent,
          is_redacteur_externe: this.addAsRedacteurExterne || this.isRedacteurExterne(a.user.id_role),
        } }
      : a));
  }

  // Toggle referent status for an assignment
  toggleReferent(assignment: UserAssignment): void {
    const assignments = [...this.userAssignments()];
    const index = assignments.findIndex(a => a.user.id_role === assignment.user.id_role);

    if (index >= 0) {
      const newReferent = !assignments[index].user.referent;
      assignments[index] = {
        ...assignments[index],
        user: { ...assignments[index].user, referent: newReferent },
        roleChanged: !assignments[index].isNew ? true : assignments[index].roleChanged,
      };
      this.userAssignments.set(assignments);
    }
  }

  // Remove a user from the list
  removeUser(assignment: UserAssignment): void {
    const assignments = [...this.userAssignments()];
    const index = assignments.findIndex(a => a.user.id_role === assignment.user.id_role);

    if (index >= 0) {
      if (assignment.isNew) {
        assignments.splice(index, 1);
      } else {
        assignments[index] = { ...assignments[index], isDeleted: true };
      }
      this.userAssignments.set(assignments);
      this.filterAvailableUsers(this.userControl.value);
    }
  }

  // Restore a user marked for deletion
  restoreUser(assignment: UserAssignment): void {
    const assignments = [...this.userAssignments()];
    const index = assignments.findIndex(a => a.user.id_role === assignment.user.id_role);

    if (index >= 0) {
      assignments[index] = { ...assignments[index], isDeleted: false };
      this.userAssignments.set(assignments);
      this.filterAvailableUsers(this.userControl.value);
    }
  }

  // Save all changes
  onSave(): void {
    const planId = this.data.plan.id_pg;
    const toAdd = this.userAssignments().filter(a => a.isNew && !a.isDeleted);
    const toDelete = this.userAssignments().filter(a => a.isDeleted && !a.isNew);
    const toChangeRole = this.userAssignments().filter(a => a.roleChanged && !a.isNew && !a.isDeleted);

    if (toAdd.length === 0 && toDelete.length === 0 && toChangeRole.length === 0) {
      this.dialogRef.close({ success: true, changed: false });
      return;
    }

    // Confirmation explicite si l'utilisateur retire au moins un membre/référent (#267)
    // ou si le plan se retrouve sans référent (#789).
    if (toDelete.length > 0 || this.retireDernierReferent()) {
      this.confirmDeletionsThenSave(planId, toAdd, toDelete, toChangeRole);
      return;
    }

    this.isLoading.set(true);
    this.errorMessage.set(null);
    this.processOperations(planId, toAdd, toDelete, toChangeRole);
  }

  /** #789 — le plan avait au moins un référent et n'en aurait plus aucun. */
  retireDernierReferent(): boolean {
    const avant = this.userAssignments().some(a => !a.isNew && (a.roleChanged ? !a.user.referent : a.user.referent));
    const apres = this.userAssignments().some(a => !a.isDeleted && a.user.referent);
    return avant && !apres;
  }

  /** Demande confirmation avant d'appliquer les retraits d'utilisateurs (#267). */
  private confirmDeletionsThenSave(
    planId: number,
    toAdd: UserAssignment[],
    toDelete: UserAssignment[],
    toChangeRole: UserAssignment[],
  ): void {
    const names = toDelete.map(a => `• ${a.user.nom_complet || a.user.email}`).join('\n');
    const count = toDelete.length;
    const dernierReferent = this.retireDernierReferent();
    const parts: string[] = [];
    let title: string;
    if (count > 0) {
      title = count === 1
        ? this.translate.instant('modals.linkPlanReferent.confirmRemove.titleSingle')
        : this.translate.instant('modals.linkPlanReferent.confirmRemove.titlePlural', { count });
      parts.push(this.translate.instant('modals.linkPlanReferent.confirmRemove.message', { count }) + '\n\n' + names);
    } else {
      title = this.translate.instant('modals.linkPlanReferent.confirmRemove.titleNoReferent');
    }
    if (dernierReferent) {
      parts.push(this.translate.instant('modals.linkPlanReferent.confirmRemove.lastReferent'));
    }
    const message = parts.join('\n\n');

    const ref = this.dialog.open(ConfirmDialogComponent, {
      width: '500px',
      data: {
        title,
        message,
        confirmText: this.translate.instant(count > 0 ? 'common.actions.delete' : 'common.actions.confirm'),
        cancelText: this.translate.instant('common.actions.cancel'),
        confirmColor: 'warn',
      },
    });
    ref.afterClosed().subscribe((confirmed) => {
      if (!confirmed) return;
      this.isLoading.set(true);
      this.errorMessage.set(null);
      this.processOperations(planId, toAdd, toDelete, toChangeRole);
    });
  }

  private processOperations(
    planId: number,
    toAdd: UserAssignment[],
    toDelete: UserAssignment[],
    toChangeRole: UserAssignment[]
  ): void {
    let completed = 0;
    let hasError = false;
    const totalOperations = toAdd.length + toDelete.length + toChangeRole.length;

    if (totalOperations === 0) {
      this.isLoading.set(false);
      this.dialogRef.close({ success: true, changed: true });
      return;
    }

    const checkComplete = () => {
      if (completed === totalOperations && !hasError) {
        this.isLoading.set(false);
        this.dialogRef.close({ success: true, changed: true });
      }
    };

    // Add new users (as referent or member)
    toAdd.forEach(assignment => {
      const obs = assignment.user.is_redacteur_externe
        ? this.adminService.assignRedacteurExterneToPlan(planId, assignment.user.id_role)
        : assignment.user.referent
          ? this.adminService.assignReferentToPlan(planId, assignment.user.id_role)
          : this.adminService.assignMemberToPlan(planId, assignment.user.id_role);

      obs.subscribe({
        next: () => { completed++; checkComplete(); },
        error: (error: Error) => {
          hasError = true;
          this.isLoading.set(false);
          this.errorMessage.set(this.translate.instant('modals.linkPlanReferent.messages.addError', { error: error.message }));
        }
      });
    });

    // Delete users (remove from plan completely)
    toDelete.forEach(assignment => {
      this.adminService.removeMemberFromPlan(planId, assignment.user.id_role).subscribe({
        next: () => { completed++; checkComplete(); },
        error: (error: Error) => {
          hasError = true;
          this.isLoading.set(false);
          this.errorMessage.set(this.translate.instant('modals.linkPlanReferent.messages.removeError', { error: error.message }));
        }
      });
    });

    // Role changes (referent ↔ member)
    toChangeRole.forEach(assignment => {
      if (assignment.user.referent) {
        // Was member → now referent
        this.adminService.assignReferentToPlan(planId, assignment.user.id_role).subscribe({
          next: () => { completed++; checkComplete(); },
          error: (error: Error) => {
            hasError = true;
            this.isLoading.set(false);
            this.errorMessage.set(error.message);
          }
        });
      } else {
        // Was referent → now member
        this.adminService.removeReferentFromPlan(planId, assignment.user.id_role).subscribe({
          next: () => { completed++; checkComplete(); },
          error: (error: Error) => {
            hasError = true;
            this.isLoading.set(false);
            this.errorMessage.set(error.message);
          }
        });
      }
    });
  }

  onCancel(): void {
    this.dialogRef.close();
  }
}
