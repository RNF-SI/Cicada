import { TestBed } from '@angular/core/testing';
import { HttpClientTestingModule } from '@angular/common/http/testing';
import { Router } from '@angular/router';
import { AuthService } from './auth.service';

/**
 * #864 — Une session illisible dans le stockage du navigateur (valeur non JSON,
 * stockage bloqué) ne doit pas faire échouer le service à chaque injection :
 * l'application démarre déconnectée, et les clés illisibles sont purgées.
 */
describe('AuthService — session illisible dans le navigateur (#864)', () => {
  function creer(): AuthService {
    TestBed.configureTestingModule({
      imports: [HttpClientTestingModule],
      providers: [AuthService, { provide: Router, useValue: { navigate: jest.fn(), url: '/' } }],
    });
    return TestBed.inject(AuthService);
  }

  afterEach(() => {
    jest.restoreAllMocks();
    localStorage.clear();
    TestBed.resetTestingModule();
  });

  it.each(['auth_tokens', 'current_user', 'impersonation_info'])(
    'valeur non JSON dans « %s » : démarrage déconnecté, clé purgée',
    (cle) => {
      localStorage.setItem('auth_tokens', JSON.stringify({ access: 'a', refresh: 'r' }));
      localStorage.setItem('current_user', JSON.stringify({ id: 1, email: 'a@b.fr' }));
      localStorage.setItem(cle, '{pas du json');

      let service!: AuthService;
      expect(() => { service = creer(); }).not.toThrow();

      expect(localStorage.getItem(cle)).toBeNull();
      if (cle !== 'impersonation_info') {
        expect(service.currentUser()).toBeNull();
      }
    },
  );

  it('stockage bloqué par le navigateur : démarrage déconnecté, sans erreur', () => {
    const origine = Object.getOwnPropertyDescriptor(window, 'localStorage')!;
    Object.defineProperty(window, 'localStorage', {
      configurable: true,
      get: () => { throw new DOMException('Accès refusé', 'SecurityError'); },
    });
    try {
      let service!: AuthService;
      expect(() => { service = creer(); }).not.toThrow();
      expect(service.currentUser()).toBeNull();
      expect(service.isAuthenticated()).toBe(false);
    } finally {
      Object.defineProperty(window, 'localStorage', origine);
    }
  });
});
