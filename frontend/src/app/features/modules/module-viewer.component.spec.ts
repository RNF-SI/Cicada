import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ModuleService } from '../../core/services/module.service';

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
