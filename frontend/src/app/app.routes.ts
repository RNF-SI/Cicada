import { inject } from '@angular/core';
import { ResolveFn, Routes } from '@angular/router';
import { authGuard } from './core/guards/auth.guard';
import { ModuleService } from './core/services/module.service';

export const DEFAULT_MODULE_PAGE_TITLE = 'Module · CICADA';

export const resolveModuleTitle: ResolveFn<string> = (route) => {
  const code = route.paramMap.get('code');
  if (!code) return DEFAULT_MODULE_PAGE_TITLE;
  const moduleService = inject(ModuleService);
  const mod =
    moduleService.accessibleModules().find((m) => m.code === code && m.module_type === 'docker') ??
    moduleService.allModules().find((m) => m.code === code && m.module_type === 'docker');
  const nom = mod?.name?.trim();
  return nom ? `${nom} · CICADA` : DEFAULT_MODULE_PAGE_TITLE;
};

// Titres de page dans l'onglet du navigateur (revue design — Amandine demandait que
// le titre se mette à jour selon la page, pas "mon profil" partout)
export const routes: Routes = [
  {
    path: '',
    redirectTo: '/accueil',
    pathMatch: 'full'
  },
  {
    path: 'accueil',
    title: 'Accueil · CICADA',
    loadChildren: () => import('./features/home/home.routes').then(m => m.HOME_ROUTES)
  },
  {
    // #746 — Conditions générales d'utilisation, publiques.
    path: 'cgu',
    title: "Conditions générales d'utilisation · CICADA",
    loadComponent: () => import('./features/cgu/cgu-page.component').then(m => m.CguPageComponent)
  },
  {
    path: 'auth',
    title: 'Connexion · CICADA',
    loadChildren: () => import('./features/auth/auth.routes').then(m => m.AUTH_ROUTES)
  },
  {
    path: 'plans',
    title: 'Plans de gestion · CICADA',
    loadChildren: () => import('./features/plans/plans.routes').then(m => m.PLANS_ROUTES)
  },
  {
    path: 'administration',
    title: 'Administration · CICADA',
    loadChildren: () => import('./features/admin/admin.routes').then(m => m.ADMIN_ROUTES)
  },
  {
    path: 'notifications',
    title: 'Notifications · CICADA',
    loadChildren: () => import('./features/notifications/notifications.routes').then(m => m.NOTIFICATIONS_ROUTES)
  },
  {
    path: 'profile',
    title: 'Mon profil · CICADA',
    loadChildren: () => import('./features/profile/profile.routes').then(m => m.PROFILE_ROUTES)
  },
  {
    path: 'mes-demandes',
    title: 'Mes demandes · CICADA',
    loadChildren: () => import('./features/my-requests/my-requests.routes').then(m => m.MY_REQUESTS_ROUTES)
  },
  {
    path: 'sites',
    title: 'Sites · CICADA',
    loadChildren: () => import('./features/sites/sites.routes').then(m => m.SITES_ROUTES)
  },
  {
    path: 'activite',
    title: 'Activité · CICADA',
    loadChildren: () => import('./features/activity/activity.routes').then(m => m.ACTIVITY_ROUTES)
  },
  {
    path: 'exploration',
    title: 'Exploration des données · CICADA',
    loadChildren: () => import('./features/exploration/exploration.routes').then(m => m.EXPLORATION_ROUTES)
  },
  {
    // #778 — « Référentiels de données » (bouton de l'accueil) : versions et téléchargements.
    path: 'referentiels',
    title: 'Référentiels de données · CICADA',
    canActivate: [authGuard],
    loadComponent: () => import('./features/referentiels-donnees/referentiels-donnees.component')
      .then(m => m.ReferentielsDonneesComponent)
  },
  {
    // #751 — actions dont le type est à actualiser après un passage du
    // référentiel des types d'action (lien des notifications).
    path: 'actions-a-actualiser',
    title: "Référentiels à actualiser · CICADA",
    canActivate: [authGuard],
    loadComponent: () => import('./features/referentiel-actions/actions-a-actualiser.component')
      .then(m => m.ActionsAActualiserComponent)
  },
  {
    path: 'inventaires',
    title: 'Inventaires & suivis · CICADA',
    loadChildren: () => import('./features/inventaires/inventaires.routes').then(m => m.INVENTAIRES_ROUTES)
  },
  {
    path: 'modules/:code',
    title: resolveModuleTitle,
    canActivate: [authGuard],
    loadComponent: () => import('./features/modules/module-viewer.component')
      .then(m => m.ModuleViewerComponent)
  }
];