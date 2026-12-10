import { Component, inject, computed, OnInit, OnDestroy, signal, ChangeDetectionStrategy } from '@angular/core';

import { Router, RouterModule, NavigationEnd } from '@angular/router';
import { AuthService } from '../../core/services/auth.service';
import { ErrorLogService } from '../../core/services/error-log.service';
import { OrphansService } from '../../core/services/orphans.service';
import { SystemUpdateService } from '../../core/services/system-update.service';
import { ReferentielActionsService } from '../../core/services/referentiel-actions.service';
import { HeaderComponent } from '../../shared/components/header/header.component';
import { filter } from 'rxjs/operators';
import { TranslateModule } from '@ngx-translate/core';

// Note: 'referent' is an access level (is_referent computed), not a role level
type AccessLevel = 'referent' | 'admin_og' | 'super_admin';

interface NavItem {
  /** Clé de fr.json (#899). */
  labelKey: string;
  icon: string;
  route: string;
  minRole?: AccessLevel;
  maxRole?: AccessLevel; // Exclusive to this role and below
  exactRole?: 'admin_og' | 'super_admin'; // Only for this exact role (not referent since it's not a role)
  badgeSignal?: string; // Name of signal to use for badge count (e.g., 'errorLogCount')
}

@Component({
  selector: 'app-admin-layout',
  standalone: true,
  imports: [RouterModule, HeaderComponent, TranslateModule],
  templateUrl: './admin-layout.component.html',
  changeDetection: ChangeDetectionStrategy.Eager,
  styleUrl: './admin-layout.component.scss'
})
export class AdminLayoutComponent implements OnInit, OnDestroy {
  private readonly authService = inject(AuthService);
  private readonly router = inject(Router);
  private readonly errorLogService = inject(ErrorLogService);
  private readonly orphansService = inject(OrphansService);
  private readonly systemUpdateService = inject(SystemUpdateService);
  private readonly referentielService = inject(ReferentielActionsService);

  readonly currentUser = this.authService.currentUser;
  readonly isSuperAdmin = this.authService.isSuperAdmin;
  readonly isAdminOrganisme = this.authService.isAdminOrganisme;

  // Signal pour le badge des logs d'erreur
  readonly errorLogCount = this.errorLogService.unacknowledgedCount;

  // Signal pour le badge des sites/plans orphelins
  readonly orphansCount = this.orphansService.count;

  // #956 — versions de référentiel livrées qui attendent la décision du super admin
  readonly referentielsCount = this.referentielService.versionsADecider;

  // #957 — version de CICADA plus récente publiée (null : à jour)
  readonly miseAJourDisponible = this.systemUpdateService.miseAJourDisponible;

  // Impersonation state
  readonly isImpersonating = this.authService.isImpersonating;
  readonly impersonationInfo = this.authService.impersonationInfo;

  // Mobile sidebar state
  readonly sidebarOpen = signal(false);

  /** #646 — Version de l'application, affichée en pied de sidebar.
   *  Null tant qu'elle n'est pas chargée (ou si l'appel échoue) : on n'affiche
   *  alors rien plutôt qu'un numéro faux. */
  readonly appVersion = signal<string | null>(null);

  get userDisplayName(): string {
    return this.authService.getUserDisplayName();
  }

  get originalUserDisplayName(): string {
    return this.authService.getOriginalUserDisplayName();
  }

  ngOnInit(): void {
    // #646 — Version affichée en pied de sidebar (tous les accès admin)
    this.systemUpdateService.getAppVersion().subscribe(version => this.appVersion.set(version));

    // Demarrer le rafraichissement du badge si super_admin
    if (this.isSuperAdmin()) {
      this.errorLogService.startAutoRefresh(60000);
      // #956 — ne change qu'avec une mise à jour ou un passage : lu une fois,
      // puis tenu à jour par la page « Référentiels ».
      this.referentielService.rafraichirVersionsADecider();
      // #957 — le heartbeat ne passe qu'une fois par nuit : lu à l'ouverture.
      this.systemUpdateService.rafraichirMiseAJourDisponible();
    }

    // Badge orphelins : visible pour admin_og (ses sites) et super_admin (sites + plans)
    if (this.authService.hasRole('admin_og')) {
      this.orphansService.startAutoRefresh(300000);
    }

    // Fermer le sidebar mobile lors de la navigation
    this.router.events.pipe(
      filter((event): event is NavigationEnd => event instanceof NavigationEnd)
    ).subscribe(() => {
      this.closeSidebar();
    });
  }

  toggleSidebar(): void {
    this.sidebarOpen.update(open => !open);
    document.body.style.overflow = this.sidebarOpen() ? 'hidden' : '';
  }

  closeSidebar(): void {
    this.sidebarOpen.set(false);
    document.body.style.overflow = '';
  }

  ngOnDestroy(): void {
    this.errorLogService.stopAutoRefresh();
    this.orphansService.stopAutoRefresh();
  }

  stopImpersonation(): void {
    this.authService.stopImpersonation().subscribe({
      next: () => {
        // Force full page reload to reset Angular state and sync all tabs
        window.location.href = '/administration/utilisateurs';
      },
      error: () => {
        window.location.href = '/';
      }
    });
  }

  // Navigation items with role-based visibility
  // referent: sees Validations, Sites (their assigned), Plans (their assigned)
  // admin_og: sees Utilisateurs, Organismes, Sites, Plans, Validations (filtered by their organisme)
  // super_admin: sees everything (dashboard, utilisateurs, organismes, sites, plans, validations)
  // utilisateur: NO access to admin
  readonly navItems: NavItem[] = [
    { labelKey: 'admin.nav.dashboard', icon: 'fi-rr-dashboard', route: '/administration/dashboard', exactRole: 'super_admin' },
    { labelKey: 'admin.nav.validations', icon: 'fi-rr-check-circle', route: '/administration/validations', minRole: 'referent' },
    { labelKey: 'admin.nav.users', icon: 'fi-rr-users', route: '/administration/utilisateurs', minRole: 'admin_og' },
    { labelKey: 'admin.nav.organismes', icon: 'fi-rr-building', route: '/administration/organismes', minRole: 'admin_og' },
    { labelKey: 'admin.nav.sites', icon: 'fi-rr-marker', route: '/administration/sites', minRole: 'referent' },
    { labelKey: 'admin.nav.plans', icon: 'fi-rr-document', route: '/administration/plans', minRole: 'referent' },
    { labelKey: 'admin.nav.orphans', icon: 'fi-rr-link-slash', route: '/administration/orphelins', minRole: 'admin_og', badgeSignal: 'orphansCount' },
    { labelKey: 'admin.nav.redacteursPrincipaux', icon: 'fi-rr-pen-nib', route: '/administration/redacteurs-principaux', exactRole: 'super_admin' },
    { labelKey: 'admin.nav.modules', icon: 'fi-rr-apps', route: '/administration/modules', exactRole: 'super_admin' },
    { labelKey: 'admin.nav.errorLogs', icon: 'fi-rr-bug', route: '/administration/logs', exactRole: 'super_admin', badgeSignal: 'errorLogCount' },
    { labelKey: 'admin.nav.serverLogs', icon: 'fi-rr-file-code', route: '/administration/logs-serveur', exactRole: 'super_admin' },
    { labelKey: 'admin.nav.rgpd', icon: 'fi-rr-shield-check', route: '/administration/rgpd', exactRole: 'super_admin' },
    { labelKey: 'admin.nav.settings', icon: 'fi-rr-settings', route: '/administration/parametres', exactRole: 'super_admin' },
    { labelKey: 'admin.nav.referentiels', icon: 'fi-rr-book-alt', route: '/administration/referentiels', exactRole: 'super_admin', badgeSignal: 'referentielsCount' },
    { labelKey: 'admin.nav.update', icon: 'fi-rr-refresh', route: '/administration/mise-a-jour', exactRole: 'super_admin', badgeSignal: 'miseAJourDisponible' }
  ];

  visibleNavItems = computed(() => {
    const user = this.currentUser();
    if (!user) return [];

    // Access level hierarchy (referent is computed, not a role)
    const accessHierarchy = ['utilisateur', 'referent', 'admin_og', 'redacteur_principal', 'super_admin'];

    // Get user's effective access level
    const getUserAccessIndex = (): number => {
      if (user.niveau_role === 'super_admin') return 4;
      if (user.niveau_role === 'redacteur_principal') return 3;
      if (user.niveau_role === 'admin_og') return 2;
      if (user.is_referent) return 1;
      return 0;
    };
    const userAccessIndex = getUserAccessIndex();

    return this.navItems.filter(item => {
      // exactRole: only for this specific role level
      if (item.exactRole) {
        return user.niveau_role === item.exactRole;
      }

      // maxRole: only for access levels up to this level (excludes higher)
      if (item.maxRole) {
        const maxAccessIndex = accessHierarchy.indexOf(item.maxRole);
        if (userAccessIndex > maxAccessIndex) return false;
      }

      // minRole: requires at least this access level
      if (item.minRole) {
        return this.authService.hasRole(item.minRole);
      }

      return true;
    });
  });

  /** #899 — clé du badge de rôle, traduite dans le gabarit (pipe : suit le chargement de fr.json). */
  roleLabelKey = computed(() => {
    const user = this.currentUser();
    if (!user) return '';

    // Référent : niveau calculé (référent d'un site ou d'un plan), pas un rôle.
    const niveau = user.is_referent && user.niveau_role === 'utilisateur' ? 'referent' : user.niveau_role;
    return `admin.layout.roles.${niveau}`;
  });
}
