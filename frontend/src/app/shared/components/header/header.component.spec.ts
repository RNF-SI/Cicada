import { ComponentFixture, TestBed, fakeAsync, tick } from '@angular/core/testing';
import { Router, NavigationEnd, provideRouter, Routes } from '@angular/router';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { TranslateModule } from '@ngx-translate/core';
import { Component, computed, signal, WritableSignal } from '@angular/core';
import { of, throwError } from 'rxjs';

// Dummy component for routes
@Component({ template: '' })
class DummyComponent { }
import { HeaderComponent } from './header.component';
import { AuthService } from '../../../core/services/auth.service';
import { SettingsService } from '../../../core/services/settings.service';
import { ImpersonationGuardService } from '../../../core/services/impersonation-guard.service';
import { ModuleService } from '../../../core/services/module.service';
import { Module } from '../../../core/models/module.model';
import { NotificationService } from '../../../core/services/notification.service';
import { User } from '../../../core/models/user.model';

describe('HeaderComponent', () => {
  let component: HeaderComponent;
  let fixture: ComponentFixture<HeaderComponent>;
  let router: Router;

  // Writable signals for mocking
  let isAuthenticatedSignal: WritableSignal<boolean>;
  let currentUserSignal: WritableSignal<User | null>;
  let canAccessAdminSignal: WritableSignal<boolean>;
  let isImpersonatingSignal: WritableSignal<boolean>;
  let impersonationInfoSignal: WritableSignal<any>;
  let isReadOnlySignal: WritableSignal<boolean>;
  let accessibleModulesSignal: WritableSignal<Module[]>;

  // Mock functions
  let logoutMock: jest.Mock;
  let stopImpersonationMock: jest.Mock;
  let getMyAccessibleModulesMock: jest.Mock;

  const mockUser: User = {
    id: 1,
    email: 'test@example.com',
    prenom_role: 'John',
    nom_role: 'Doe',
    niveau_role: 'super_admin',
    is_staff: true,
    is_active: true
  };

  const setupTestBed = async () => {
    // Create writable signals
    isAuthenticatedSignal = signal(true);
    currentUserSignal = signal<User | null>(mockUser);
    canAccessAdminSignal = signal(true);
    isImpersonatingSignal = signal(false);
    impersonationInfoSignal = signal(null);
    isReadOnlySignal = signal(false);
    accessibleModulesSignal = signal<Module[]>([]);

    // Create mock functions
    logoutMock = jest.fn().mockReturnValue(of(undefined));
    stopImpersonationMock = jest.fn().mockReturnValue(of(undefined));
    getMyAccessibleModulesMock = jest.fn().mockReturnValue(of([
      { id: 1, code: 'zonages', name: 'Zonages', active: true }
    ]));

    const authServiceMock = {
      isAuthenticated: isAuthenticatedSignal.asReadonly(),
      currentUser: currentUserSignal.asReadonly(),
      canAccessAdmin: canAccessAdminSignal.asReadonly(),
      isSuperAdmin: computed(() => currentUserSignal()?.niveau_role === 'super_admin'),
      isImpersonating: isImpersonatingSignal.asReadonly(),
      impersonationInfo: impersonationInfoSignal.asReadonly(),
      getUserDisplayName: jest.fn().mockReturnValue('John Doe'),
      getOriginalUserDisplayName: jest.fn().mockReturnValue('Admin User'),
      logout: logoutMock,
      stopImpersonation: stopImpersonationMock
    };

    const impersonationGuardMock = {
      isReadOnly: isReadOnlySignal.asReadonly()
    };

    const moduleServiceMock = {
      getMyAccessibleModules: getMyAccessibleModulesMock,
      accessibleModules: accessibleModulesSignal.asReadonly()
    };

    // Mock NotificationService for NotificationBellComponent
    const notificationServiceMock = {
      notifications: signal([]),
      unreadCount: signal(0),
      pendingValidations: signal(0),
      hasUnread: signal(false),
      hasPendingValidations: signal(false),
      totalBadgeCount: signal(0),
      poll: jest.fn().mockReturnValue(of({ notifications: [], unread_count: 0, pending_validations: 0 })),
      startPolling: jest.fn(),
      stopPolling: jest.fn(),
      markAsRead: jest.fn().mockReturnValue(of({ status: 'ok' })),
      markAllAsRead: jest.fn().mockReturnValue(of({ status: 'ok' })),
      refresh: jest.fn().mockReturnValue(of({ notifications: [], unread_count: 0, pending_validations: 0 }))
    };

    // #448 — le header lit le thème (couleur bandeau + logo) via SettingsService.
    const settingsServiceMock = {
      config: signal(null),
      defaultHeaderColor: '#025359',
      loadSettings: jest.fn().mockReturnValue(of(null))
    };

    await TestBed.configureTestingModule({
      imports: [
        HeaderComponent,
        NoopAnimationsModule,
        TranslateModule.forRoot()
      ],
      providers: [
        provideRouter([
          { path: '', component: DummyComponent },
          { path: 'accueil', component: DummyComponent },
          { path: 'plans', component: DummyComponent },
          { path: 'modules/:code', component: DummyComponent },
          { path: 'administration', component: DummyComponent },
          { path: 'administration/utilisateurs', component: DummyComponent }
        ]),
        { provide: AuthService, useValue: authServiceMock },
        { provide: ImpersonationGuardService, useValue: impersonationGuardMock },
        { provide: ModuleService, useValue: moduleServiceMock },
        { provide: NotificationService, useValue: notificationServiceMock },
        { provide: SettingsService, useValue: settingsServiceMock }
      ]
    }).compileComponents();

    router = TestBed.inject(Router);
    fixture = TestBed.createComponent(HeaderComponent);
    component = fixture.componentInstance;
  };

  beforeEach(async () => {
    await setupTestBed();
  });

  afterEach(() => {
    // Clean up body overflow style
    document.body.style.overflow = '';
  });

  // ==================== BASIC TESTS ====================

  describe('Basic Operations', () => {
    it('should create', () => {
      fixture.detectChanges();
      expect(component).toBeTruthy();
    });

    it('should have menu closed initially', () => {
      fixture.detectChanges();
      expect(component.menuOpen).toBe(false);
    });

    it('should expose auth state to template', () => {
      fixture.detectChanges();
      expect(component.isAuthenticated()).toBe(true);
      expect(component.currentUser()).toEqual(mockUser);
      expect(component.canAccessAdmin()).toBe(true);
    });

    it('should have sidebar modules defined', () => {
      fixture.detectChanges();
      expect(component.sidebarModules.length).toBe(4);
      expect(component.sidebarModules[0].code).toBe('plans');
      expect(component.sidebarModules[1].code).toBe('sites');
    });

    it('should expose the inventaires module as a developed sidebar entry (#590)', () => {
      fixture.detectChanges();
      const inventaires = component.sidebarModules.find(m => m.code === 'inventaires');
      expect(inventaires).toBeDefined();
      expect(inventaires!.route).toBe('/inventaires');
      expect(inventaires!.isDeveloped).toBe(true);
      expect(inventaires!.requiresAccess).toBe(false);
      expect(component.shouldShowModule(inventaires!)).toBe(true);
      expect(component.hasModuleAccess(inventaires!)).toBe(true);
    });
  });

  // ==================== USER DISPLAY ====================

  describe('User Display', () => {
    it('should get user display name from auth service', () => {
      fixture.detectChanges();
      expect(component.userDisplayName).toBe('John Doe');
    });

    it('should get original user display name when impersonating', () => {
      fixture.detectChanges();
      expect(component.originalUserDisplayName).toBe('Admin User');
    });

    it('should compute user initials from first and last name', () => {
      fixture.detectChanges();
      expect(component.userInitials).toBe('JD');
    });

    it('should compute user initials from email when no name', () => {
      currentUserSignal.set({
        ...mockUser,
        prenom_role: undefined,
        nom_role: undefined
      });
      fixture.detectChanges();

      expect(component.userInitials).toBe('T');
    });

    it('should return empty initials when no user', () => {
      currentUserSignal.set(null);
      fixture.detectChanges();

      expect(component.userInitials).toBe('');
    });
  });

  // ==================== MODULE ACCESS ====================

  describe('Module Access', () => {
    it('should have access to modules that do not require access', () => {
      fixture.detectChanges();
      const plansModule = component.sidebarModules.find(m => m.code === 'plans')!;
      expect(component.hasModuleAccess(plansModule)).toBe(true);
    });

    it('should check API for modules requiring access', fakeAsync(() => {
      fixture.detectChanges();
      tick();

      const restrictedModule = { code: 'zonages', name: 'Zonages', icon: 'fi-rr-layers', route: '/modules/zonages', requiresAccess: true, isDeveloped: true };
      expect(component.hasModuleAccess(restrictedModule)).toBe(true);
    }));

    it('should not have access when module requires access but not granted', fakeAsync(() => {
      getMyAccessibleModulesMock.mockReturnValue(of([]));
      fixture.detectChanges();
      tick();

      const restrictedModule = { code: 'zonages', name: 'Zonages', icon: 'fi-rr-layers', route: '/modules/zonages', requiresAccess: true, isDeveloped: true };
      expect(component.hasModuleAccess(restrictedModule)).toBe(false);
    }));

    it('should show module when user has access', fakeAsync(() => {
      fixture.detectChanges();
      tick();

      const plansModule = component.sidebarModules.find(m => m.code === 'plans')!;
      expect(component.shouldShowModule(plansModule)).toBe(true);
    }));

    it('should load modules when authenticated', fakeAsync(() => {
      fixture.detectChanges();
      tick();

      expect(getMyAccessibleModulesMock).toHaveBeenCalled();
    }));

    it('should handle module loading error gracefully', fakeAsync(() => {
      getMyAccessibleModulesMock.mockReturnValue(throwError(() => new Error('API Error')));
      fixture.detectChanges();
      tick();

      // Should not throw, accessible modules should be empty
      const restrictedModule = { code: 'zonages', name: 'Zonages', icon: 'fi-rr-layers', route: '/modules/zonages', requiresAccess: true, isDeveloped: true };
      expect(component.hasModuleAccess(restrictedModule)).toBe(false);
    }));

    it('should include installed external Docker modules in the sidebar without duplicating builtin ones', fakeAsync(() => {
      getMyAccessibleModulesMock.mockReturnValue(of([
        {
          id: 1,
          code: 'plans',
          name: 'Mes plans de gestion',
          icon: 'fi-rr-document',
          color: 'primary',
          route: '/plans',
          requires_access: false,
          display_order: 0,
          module_type: 'builtin',
        },
        {
          id: 10,
          code: 'zonages_reglementaires',
          name: 'Zonages réglementaires',
          icon: 'fi-rr-layers',
          color: 'terra-cotta',
          route: '/modules/zonages_reglementaires',
          requires_access: true,
          access_mode: 'resource',
          display_order: 10,
          module_type: 'docker',
          container_status: 'running',
        },
        {
          id: 11,
          code: 'test-langage',
          name: 'Test langage',
          icon: 'fi-rr-terminal',
          color: 'primary',
          route: '/modules/test-langage',
          requires_access: false,
          display_order: 11,
          module_type: 'docker',
          container_status: 'running',
        },
      ]));

      fixture.detectChanges();
      tick();
      fixture.detectChanges();

      const displayed = component.displayedSidebarModules();
      expect(displayed.map(m => m.code)).toEqual([
        'plans',
        'sites',
        'zonages_reglementaires',
        'test-langage',
        'inventaires',
        'exploration',
      ]);

      const sidebarLinks = Array.from(
        fixture.nativeElement.querySelectorAll('.sidebar-menu a.sidebar-item')
      ) as HTMLAnchorElement[];
      const hrefs = sidebarLinks.map(a => a.getAttribute('href'));
      expect(hrefs).toEqual([
        '/accueil',
        '/plans',
        '/sites',
        '/modules/zonages_reglementaires',
        '/modules/test-langage',
        '/inventaires',
        '/exploration',
        null,
      ]);
      expect(sidebarLinks.find(a => a.getAttribute('href') === '/modules/test-langage')?.textContent)
        .toContain('Test langage');
    }));

    it('should reactively update sidebar modules when ModuleService.accessibleModules changes', fakeAsync(() => {
      getMyAccessibleModulesMock.mockReturnValue(of([]));
      fixture.detectChanges();
      tick();
      fixture.detectChanges();

      expect(component.displayedSidebarModules().length).toBe(4);

      accessibleModulesSignal.set([
        {
          id: 12,
          code: 'nouveau_module',
          name: 'Nouveau module externe',
          icon: 'fi-rr-box',
          color: 'primary',
          route: '/modules/nouveau_module',
          requires_access: false,
          display_order: 10,
          module_type: 'docker',
          container_status: 'running',
        },
      ]);
      fixture.detectChanges();

      expect(component.displayedSidebarModules().map(m => m.code)).toContain('nouveau_module');

      // Uninstall / clear
      accessibleModulesSignal.set([]);
      fixture.detectChanges();

      expect(component.displayedSidebarModules().map(m => m.code)).not.toContain('nouveau_module');
    }));

    it('should clear external modules from sidebar on logout', fakeAsync(() => {
      getMyAccessibleModulesMock.mockReturnValue(of([
        {
          id: 10,
          code: 'test-langage',
          name: 'Test langage',
          icon: 'fi-rr-terminal',
          color: 'primary',
          route: '/modules/test-langage',
          requires_access: false,
          display_order: 10,
          module_type: 'docker',
        },
      ]));
      fixture.detectChanges();
      tick();
      expect(component.displayedSidebarModules().map(m => m.code)).toContain('test-langage');

      isAuthenticatedSignal.set(false);
      fixture.detectChanges();
      expect(component.displayedSidebarModules().map(m => m.code)).not.toContain('test-langage');
    }));
  });

  // ==================== MENU OPERATIONS ====================

  describe('Menu Operations', () => {
    it('should toggle menu open', () => {
      fixture.detectChanges();
      expect(component.menuOpen).toBe(false);

      component.toggleMenu();

      expect(component.menuOpen).toBe(true);
      expect(document.body.style.overflow).toBe('hidden');
    });

    it('should toggle menu closed', () => {
      fixture.detectChanges();
      component.menuOpen = true;
      document.body.style.overflow = 'hidden';

      component.toggleMenu();

      expect(component.menuOpen).toBe(false);
      expect(document.body.style.overflow).toBe('');
    });
  });

  // ==================== ROUTE DETECTION ====================

  describe('Route Detection', () => {
    it('should detect home page at root', async () => {
      await router.navigate(['/']);
      fixture.detectChanges();

      expect(component.isHomePage()).toBe(true);
    });

    it('should detect home page at /accueil', async () => {
      await router.navigate(['/accueil']);
      fixture.detectChanges();

      expect(component.isHomePage()).toBe(true);
    });

    it('should not detect other routes as home page', async () => {
      // Depuis Angular 21, une navigation ne se termine pas sous fakeAsync/tick
      await router.navigate(['/plans']);
      fixture.detectChanges();

      expect(component.isHomePage()).toBe(false);
    });

    it('should check if route is active for home', async () => {
      await router.navigate(['/']);
      fixture.detectChanges();

      expect(component.isActiveRoute('/accueil')).toBe(true);
    });

    it('should match external module routes exactly without prefix collision', async () => {
      await router.navigate(['/modules/test-langage']);
      fixture.detectChanges();

      expect(component.isActiveRoute('/modules/test-langage')).toBe(true);
      expect(component.isActiveRoute('/modules/test')).toBe(false);
    });
  });

  // ==================== LOGOUT ====================

  describe('Logout', () => {
    it('should call auth service logout', () => {
      fixture.detectChanges();

      component.logout();

      expect(logoutMock).toHaveBeenCalled();
    });
  });

  // ==================== ADMIN ACCESS ====================

  describe('Admin Access', () => {
    it('should navigate to admin when impersonating', fakeAsync(() => {
      isImpersonatingSignal.set(true);
      fixture.detectChanges();
      const navigateSpy = jest.spyOn(router, 'navigate');

      component.openAdmin();
      tick();

      expect(navigateSpy).toHaveBeenCalledWith(['/administration']);
    }));

    it('should open admin in new tab when not impersonating', () => {
      const originalOpen = window.open;
      window.open = jest.fn();

      fixture.detectChanges();

      component.openAdmin();

      expect(window.open).toHaveBeenCalledWith('/administration', '_blank');

      window.open = originalOpen;
    });
  });

  // ==================== SETTINGS SHORTCUT (#723) ====================

  describe('Settings shortcut (#723)', () => {
    const openUserMenu = (): HTMLElement | null => {
      fixture.detectChanges();
      (fixture.nativeElement.querySelector('[data-testid="user-menu-trigger"]') as HTMLButtonElement).click();
      fixture.detectChanges();
      return document.querySelector('[data-testid="header-settings-link"]');
    };

    it('mène le super admin à la page des paramètres de l\'instance', () => {
      const link = openUserMenu();
      expect(link).not.toBeNull();
      expect(link!.getAttribute('href')).toBe('/administration/parametres');
    });

    it('n\'est pas proposé aux autres rôles (la page leur est fermée)', () => {
      currentUserSignal.set({ ...mockUser, niveau_role: 'admin_og' });
      expect(openUserMenu()).toBeNull();
    });
  });

  // ==================== HELP LINK (documentation /aide/) ====================

  describe('Help link', () => {
    const helpLink = () =>
      fixture.nativeElement.querySelector('[data-testid="help-link"]') as HTMLAnchorElement | null;

    it('should link to the documentation in a new tab when authenticated', () => {
      fixture.detectChanges();
      const link = helpLink();
      expect(link).not.toBeNull();
      expect(link!.getAttribute('href')).toBe('/aide/');
      expect(link!.getAttribute('target')).toBe('_blank');
      expect(link!.getAttribute('rel')).toContain('noopener');
    });

    it('should stay visible for guests (the notice covers login and sign-up)', () => {
      isAuthenticatedSignal.set(false);
      currentUserSignal.set(null);
      fixture.detectChanges();
      expect(helpLink()).not.toBeNull();
    });
  });

  // ==================== IMPERSONATION ====================

  describe('Impersonation', () => {
    it('should expose impersonation state', () => {
      isImpersonatingSignal.set(true);
      impersonationInfoSignal.set({
        impersonatedUserId: 2,
        impersonatedUserEmail: 'impersonated@test.com',
        originalUserId: 1,
        originalUserEmail: 'admin@test.com'
      });
      fixture.detectChanges();

      expect(component.isImpersonating()).toBe(true);
      expect(component.impersonationInfo()).toBeTruthy();
    });

    it('should expose read-only state', () => {
      isReadOnlySignal.set(true);
      fixture.detectChanges();

      expect(component.isReadOnly()).toBe(true);
    });

    it('should stop impersonation and reload to admin page', fakeAsync(() => {
      fixture.detectChanges();
      // Le rechargement complet de la page n'est pas exécutable sous jsdom
      const reloadSpy = jest.spyOn(component as any, 'reloadTo').mockImplementation(() => { });

      component.stopImpersonation();
      tick();

      expect(stopImpersonationMock).toHaveBeenCalled();
      expect(reloadSpy).toHaveBeenCalledWith('/administration/utilisateurs');
    }));

    it('should reload to home on stop impersonation error', fakeAsync(() => {
      stopImpersonationMock.mockReturnValue(throwError(() => new Error('Error')));
      fixture.detectChanges();
      const reloadSpy = jest.spyOn(component as any, 'reloadTo').mockImplementation(() => { });

      component.stopImpersonation();
      tick();

      expect(stopImpersonationMock).toHaveBeenCalled();
      expect(reloadSpy).toHaveBeenCalledWith('/');
    }));
  });

  // ==================== NAVIGATION EVENTS ====================

  describe('Navigation Events', () => {
    it('should update home page detection on navigation', async () => {
      await router.navigate(['/']);
      fixture.detectChanges();

      expect(component.isHomePage()).toBe(true);

      // Simulate navigation to plans
      await router.navigate(['/plans']);
      fixture.detectChanges();

      expect(component.isHomePage()).toBe(false);
    });
  });
});
