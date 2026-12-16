import { Component, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { HttpErrorResponse, provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { Title } from '@angular/platform-browser';
import { ActivatedRoute, ActivatedRouteSnapshot, convertToParamMap, ParamMap, RouterStateSnapshot } from '@angular/router';
import { TranslateLoader, TranslateModule, TranslationObject } from '@ngx-translate/core';
import { BehaviorSubject, Observable, of, throwError } from 'rxjs';
import { resolveModuleTitle } from '../../app.routes';
import { Module } from '../../core/models/module.model';
import { AuthService } from '../../core/services/auth.service';
import { ModuleService } from '../../core/services/module.service';
import { HeaderComponent } from '../../shared/components/header/header.component';
import { ModuleViewerComponent } from './module-viewer.component';

class FakeTranslateLoader implements TranslateLoader {
  getTranslation(): Observable<TranslationObject> {
    return of({});
  }
}

@Component({
  selector: 'app-header',
  standalone: true,
  template: '',
})
class HeaderStubComponent {}

const makeModule = (overrides: Partial<Module> = {}): Module => ({
  id: 1,
  code: 'zonages_reglementaires',
  name: 'Zonages réglementaires',
  icon: 'fi-rr-layers',
  color: 'primary',
  route: '/modules/zonages_reglementaires',
  requires_access: false,
  display_order: 1,
  module_type: 'docker',
  container_status: 'running',
  has_access: true,
  ...overrides,
});

describe('ModuleService cross-origin bootstrap', () => {
  let service: ModuleService;
  let httpMock: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [ModuleService, provideHttpClient(), provideHttpClientTesting()],
    });
    service = TestBed.inject(ModuleService);
    httpMock = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    httpMock.verify();
  });

  it('launchModuleSession calls main API endpoint', () => {
    let responseData: unknown;
    service.launchModuleSession(42).subscribe((res) => {
      responseData = res;
    });

    const req = httpMock.expectOne('/api/modules/42/launch-session/');
    expect(req.request.method).toBe('POST');
    req.flush({
      proxy_url: 'https://modules.cicada.example.org/api/modules/proxy/zonages/',
      module_code: 'zonages',
      expires_in: 3600,
      module_origin: 'https://modules.cicada.example.org',
      bootstrap_url: 'https://modules.cicada.example.org/api/modules/proxy/zonages/_cicada_bootstrap/',
      bootstrap_ticket: 'ticket-ephemere-30s',
    });

    expect(responseData).toEqual(
      expect.objectContaining({
        module_origin: 'https://modules.cicada.example.org',
        bootstrap_ticket: 'ticket-ephemere-30s',
      })
    );
  });

  it('bootstrapModuleCookie posts ticket with credentials and without Authorization header', () => {
    let completed = false;
    service
      .bootstrapModuleCookie(
        'https://modules.cicada.example.org/api/modules/proxy/zonages/_cicada_bootstrap/',
        'ticket-ephemere-30s'
      )
      .subscribe(() => {
        completed = true;
      });

    const req = httpMock.expectOne(
      'https://modules.cicada.example.org/api/modules/proxy/zonages/_cicada_bootstrap/'
    );
    expect(req.request.method).toBe('POST');
    expect(req.request.withCredentials).toBe(true);
    expect(req.request.headers.has('Authorization')).toBe(false);
    expect(req.request.body).toEqual({ ticket: 'ticket-ephemere-30s' });
    req.flush(null, { status: 204, statusText: 'No Content' });

    expect(completed).toBe(true);
  });
});

describe('ModuleViewerComponent browser tab title', () => {
  let paramMap$: BehaviorSubject<ParamMap>;
  let titleService: Title;
  let moduleServiceMock: {
    getModuleDetailByCode: jest.Mock;
    launchModuleSession: jest.Mock;
    bootstrapModuleCookie: jest.Mock;
  };

  beforeEach(async () => {
    paramMap$ = new BehaviorSubject(convertToParamMap({ code: 'zonages_reglementaires' }));
    moduleServiceMock = {
      getModuleDetailByCode: jest.fn(() => of(makeModule())),
      launchModuleSession: jest.fn(() =>
        of({
          proxy_url: '/api/modules/proxy/zonages_reglementaires/',
          module_code: 'zonages_reglementaires',
          expires_in: 3600,
        })
      ),
      bootstrapModuleCookie: jest.fn(() => of(undefined)),
    };

    await TestBed.configureTestingModule({
      imports: [
        ModuleViewerComponent,
        TranslateModule.forRoot({ loader: { provide: TranslateLoader, useClass: FakeTranslateLoader } }),
      ],
      providers: [
        { provide: ActivatedRoute, useValue: { paramMap: paramMap$.asObservable() } },
        { provide: ModuleService, useValue: moduleServiceMock },
        { provide: AuthService, useValue: { isSuperAdmin: signal(false) } },
      ],
    })
      .overrideComponent(ModuleViewerComponent, {
        remove: { imports: [HeaderComponent] },
        add: { imports: [HeaderStubComponent] },
      })
      .compileComponents();

    titleService = TestBed.inject(Title);
    titleService.setTitle('Module · CICADA');
  });

  it('sets tab title to "<module name> · CICADA" once module is loaded', () => {
    const fixture = TestBed.createComponent(ModuleViewerComponent);
    fixture.detectChanges();

    expect(titleService.getTitle()).toBe('Zonages réglementaires · CICADA');
  });

  it('updates tab title when navigating to another module', () => {
    const fixture = TestBed.createComponent(ModuleViewerComponent);
    fixture.detectChanges();
    expect(titleService.getTitle()).toBe('Zonages réglementaires · CICADA');

    moduleServiceMock.getModuleDetailByCode.mockReturnValue(
      of(makeModule({ id: 2, code: 'test_langage_cpp', name: 'Test langage C++' }))
    );
    paramMap$.next(convertToParamMap({ code: 'test_langage_cpp' }));
    fixture.detectChanges();

    expect(titleService.getTitle()).toBe('Test langage C++ · CICADA');
  });

  it('falls back to "Module · CICADA" when module is not found or not a docker module', () => {
    moduleServiceMock.getModuleDetailByCode.mockReturnValue(
      throwError(() => new HttpErrorResponse({ status: 404 }))
    );
    const fixture = TestBed.createComponent(ModuleViewerComponent);
    fixture.detectChanges();
    expect(titleService.getTitle()).toBe('Module · CICADA');

    moduleServiceMock.getModuleDetailByCode.mockReturnValue(
      of(makeModule({ code: 'plans', name: 'Plans de gestion', module_type: 'builtin' }))
    );
    paramMap$.next(convertToParamMap({ code: 'plans' }));
    fixture.detectChanges();
    expect(titleService.getTitle()).toBe('Module · CICADA');
  });
});

describe('resolveModuleTitle', () => {
  const runResolver = (code: string | null, accessible: Module[] = [], all: Module[] = []) => {
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({
      providers: [
        {
          provide: ModuleService,
          useValue: {
            accessibleModules: signal(accessible),
            allModules: signal(all),
          },
        },
      ],
    });
    const route = {
      paramMap: convertToParamMap(code ? { code } : {}),
    } as ActivatedRouteSnapshot;
    return TestBed.runInInjectionContext(() =>
      resolveModuleTitle(route, {} as RouterStateSnapshot)
    );
  };

  it('returns "<module name> · CICADA" from cached accessible docker modules', () => {
    const result = runResolver('zonages_reglementaires', [makeModule()]);
    expect(result).toBe('Zonages réglementaires · CICADA');
  });

  it('falls back to "Module · CICADA" when module is unknown or builtin', () => {
    expect(runResolver('inconnu', [makeModule()])).toBe('Module · CICADA');
    expect(
      runResolver('plans', [makeModule({ code: 'plans', name: 'Plans de gestion', module_type: 'builtin' })])
    ).toBe('Module · CICADA');
  });
});
