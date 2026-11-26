import { TestBed } from '@angular/core/testing';
import { MatSnackBar } from '@angular/material/snack-bar';
import { TranslateService } from '@ngx-translate/core';

import { AuthService } from './auth.service';
import { SEUIL_AVERTISSEMENT_MS, SessionEcheanceService } from './session-echeance.service';

describe('SessionEcheanceService (#856)', () => {
  const FIN = 2_000_000_000_000;
  let auth: { isAuthenticated: jest.Mock; isImpersonating: jest.Mock; finDeSession: jest.Mock };
  let snack: { open: jest.Mock };
  let service: SessionEcheanceService;

  beforeEach(() => {
    auth = {
      isAuthenticated: jest.fn(() => true),
      isImpersonating: jest.fn(() => false),
      finDeSession: jest.fn(() => FIN),
    };
    snack = { open: jest.fn() };
    TestBed.configureTestingModule({
      providers: [
        SessionEcheanceService,
        { provide: AuthService, useValue: auth },
        { provide: MatSnackBar, useValue: snack },
        { provide: TranslateService, useValue: { instant: (k: string, p?: object) => `${k}${p ? JSON.stringify(p) : ''}` } },
      ],
    });
    service = TestBed.inject(SessionEcheanceService);
  });

  it('prévient une fois, dans les 10 dernières minutes', () => {
    service.verifier(FIN - SEUIL_AVERTISSEMENT_MS - 60_000);
    expect(snack.open).not.toHaveBeenCalled();
    service.verifier(FIN - 9 * 60_000);
    expect(snack.open).toHaveBeenCalledTimes(1);
    expect(snack.open.mock.calls[0][0]).toBe('session.echeance{"minutes":9}');
    service.verifier(FIN - 5 * 60_000);
    expect(snack.open).toHaveBeenCalledTimes(1);
  });

  it('une nouvelle session sera de nouveau annoncée', () => {
    service.verifier(FIN - 60_000);
    auth.finDeSession.mockReturnValue(FIN + 7 * 86_400_000);
    service.verifier(FIN + 7 * 86_400_000 - 60_000);
    expect(snack.open).toHaveBeenCalledTimes(2);
  });

  it('rien sans session, en impersonation, sans échéance connue ou une fois l\'échéance passée', () => {
    auth.isAuthenticated.mockReturnValue(false);
    service.verifier(FIN - 60_000);
    auth.isAuthenticated.mockReturnValue(true);
    auth.isImpersonating.mockReturnValue(true);
    service.verifier(FIN - 60_000);
    auth.isImpersonating.mockReturnValue(false);
    auth.finDeSession.mockReturnValue(null);
    service.verifier(FIN - 60_000);
    auth.finDeSession.mockReturnValue(FIN);
    service.verifier(FIN + 1);
    expect(snack.open).not.toHaveBeenCalled();
  });
});
