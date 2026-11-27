import { TestBed } from '@angular/core/testing';
import { HttpErrorResponse } from '@angular/common/http';
import { NgZone } from '@angular/core';
import { MatSnackBar } from '@angular/material/snack-bar';
import { TranslateService } from '@ngx-translate/core';
import { Subject } from 'rxjs';

import { GlobalErrorHandler } from './global-error.handler';
import { LoggingService } from '../services/logging.service';

// Mock PromiseRejectionEvent for Node.js/Jest environment
class MockPromiseRejectionEvent extends Event {
  promise: Promise<any>;
  reason: any;

  constructor(type: string, init: { promise: Promise<any>; reason: any }) {
    super(type);
    this.promise = init.promise;
    this.reason = init.reason;
  }
}

// Define PromiseRejectionEvent globally if it doesn't exist
if (typeof globalThis.PromiseRejectionEvent === 'undefined') {
  (globalThis as any).PromiseRejectionEvent = MockPromiseRejectionEvent;
}

describe('GlobalErrorHandler', () => {
  let handler: GlobalErrorHandler;
  let loggingServiceMock: {
    error: jest.Mock;
  };
  let consoleErrorSpy: jest.SpyInstance;
  let snackBarMock: { open: jest.Mock };
  let actionRecharger: Subject<void>;

  beforeEach(() => {
    loggingServiceMock = {
      error: jest.fn()
    };
    actionRecharger = new Subject<void>();
    snackBarMock = {
      open: jest.fn().mockReturnValue({ onAction: () => actionRecharger.asObservable() }),
    };

    TestBed.configureTestingModule({
      providers: [
        GlobalErrorHandler,
        { provide: LoggingService, useValue: loggingServiceMock },
        { provide: MatSnackBar, useValue: snackBarMock },
        { provide: TranslateService, useValue: { instant: (cle: string) => cle } },
      ]
    });

    handler = TestBed.inject(GlobalErrorHandler);
    consoleErrorSpy = jest.spyOn(console, 'error').mockImplementation();
  });

  afterEach(() => {
    consoleErrorSpy.mockRestore();
    TestBed.resetTestingModule();
  });

  // ==================== BASIC TESTS ====================

  describe('Basic Operations', () => {
    it('should be created', () => {
      expect(handler).toBeTruthy();
    });

    it('should implement ErrorHandler interface', () => {
      expect(handler.handleError).toBeDefined();
      expect(typeof handler.handleError).toBe('function');
    });
  });

  // ==================== HTTP ERROR HANDLING ====================

  describe('HTTP Error Handling', () => {
    it('should not re-log HTTP errors (already handled by interceptor)', () => {
      const httpError = new HttpErrorResponse({
        status: 404,
        statusText: 'Not Found',
        url: '/api/test'
      });

      handler.handleError(httpError);

      // HTTP errors should not be logged again
      expect(loggingServiceMock.error).not.toHaveBeenCalled();
    });

    it('should not log HTTP 500 errors', () => {
      const httpError = new HttpErrorResponse({
        status: 500,
        statusText: 'Internal Server Error'
      });

      handler.handleError(httpError);

      expect(loggingServiceMock.error).not.toHaveBeenCalled();
    });

    it('should not log HTTP 401 errors', () => {
      const httpError = new HttpErrorResponse({
        status: 401,
        statusText: 'Unauthorized'
      });

      handler.handleError(httpError);

      expect(loggingServiceMock.error).not.toHaveBeenCalled();
    });
  });

  // ==================== JAVASCRIPT ERROR HANDLING ====================

  describe('JavaScript Error Handling', () => {
    it('should log regular JavaScript errors', () => {
      const error = new Error('Test error');

      handler.handleError(error);

      expect(loggingServiceMock.error).toHaveBeenCalledWith(
        'Unhandled error',
        error,
        expect.objectContaining({
          type: 'javascript_error'
        })
      );
    });

    it('should log to console in development', () => {
      const error = new Error('Console test error');

      handler.handleError(error);

      expect(consoleErrorSpy).toHaveBeenCalledWith(
        'GlobalErrorHandler caught:',
        error
      );
    });

    it('should handle errors with no message', () => {
      const error = new Error();

      handler.handleError(error);

      expect(loggingServiceMock.error).toHaveBeenCalledWith(
        'Unhandled error',
        error,
        expect.objectContaining({
          type: 'javascript_error'
        })
      );
    });

    it('should handle TypeError', () => {
      const error = new TypeError('Cannot read property of undefined');

      handler.handleError(error);

      expect(loggingServiceMock.error).toHaveBeenCalledWith(
        'Unhandled error',
        error,
        expect.objectContaining({
          type: 'javascript_error'
        })
      );
    });

    it('should handle RangeError', () => {
      const error = new RangeError('Invalid array length');

      handler.handleError(error);

      expect(loggingServiceMock.error).toHaveBeenCalledWith(
        'Unhandled error',
        error,
        expect.objectContaining({
          type: 'javascript_error'
        })
      );
    });
  });

  // ==================== CHUNK LOAD ERROR HANDLING ====================

  describe('Chunk Load Error Handling', () => {
    it('should detect ChunkLoadError by name', () => {
      const error = new Error('Loading chunk failed');
      error.name = 'ChunkLoadError';

      handler.handleError(error);

      expect(loggingServiceMock.error).toHaveBeenCalledWith(
        'Chunk loading failed - application may need refresh',
        error,
        expect.objectContaining({
          type: 'chunk_load_error'
        })
      );
    });

    it('should detect chunk errors by message containing "Loading chunk"', () => {
      const error = new Error('Loading chunk 5 failed');

      handler.handleError(error);

      expect(loggingServiceMock.error).toHaveBeenCalledWith(
        'Chunk loading failed - application may need refresh',
        error,
        expect.objectContaining({
          type: 'chunk_load_error'
        })
      );
    });

    it('should detect dynamic import failures', () => {
      const error = new Error('Failed to fetch dynamically imported module');

      handler.handleError(error);

      expect(loggingServiceMock.error).toHaveBeenCalledWith(
        'Chunk loading failed - application may need refresh',
        error,
        expect.objectContaining({
          type: 'chunk_load_error'
        })
      );
    });
  });

  // ==================== NOUVELLE VERSION (#863) ====================

  describe('Page impossible à charger après une mise à jour (#863)', () => {
    const erreurDeChargement = () =>
      new Error('Failed to fetch dynamically imported module: https://cicada.test/chunk-ABC123.js');

    it('prévient l\'utilisateur et propose « Recharger », sans recharger d\'office', () => {
      const recharger = jest.spyOn(handler as any, 'recharger').mockImplementation(() => undefined);

      handler.handleError(erreurDeChargement());

      expect(snackBarMock.open).toHaveBeenCalledTimes(1);
      const [message, action, config] = snackBarMock.open.mock.calls[0];
      expect(message).toBe('errors.nouvelleVersion.message');
      expect(action).toBe('errors.nouvelleVersion.recharger');
      // Le message reste affiché tant que l'utilisateur n'a pas choisi.
      expect(config?.duration).toBeUndefined();
      // Pas de rechargement automatique : une saisie en cours serait perdue.
      expect(recharger).not.toHaveBeenCalled();

      actionRecharger.next();
      expect(recharger).toHaveBeenCalledTimes(1);
    });

    it('n\'empile pas les messages quand plusieurs clics échouent', () => {
      handler.handleError(erreurDeChargement());
      handler.handleError(erreurDeChargement());
      handler.handleError(erreurDeChargement());

      expect(snackBarMock.open).toHaveBeenCalledTimes(1);
    });

    it.each([
      'error loading dynamically imported module: https://cicada.test/chunk-ABC123.js',   // Firefox
      'Importing a module script failed.',                                               // Safari
      'Uncaught (in promise): TypeError: Failed to fetch dynamically imported module: x', // rejet de navigation
    ])('reconnaît aussi « %s »', (texte) => {
      handler.handleError(new Error(texte));
      expect(snackBarMock.open).toHaveBeenCalledTimes(1);
    });

    it('ne dit rien pour une autre erreur', () => {
      handler.handleError(new Error('Cannot read properties of undefined'));
      expect(snackBarMock.open).not.toHaveBeenCalled();
    });
  });

  // ==================== COMPONENT NAME EXTRACTION ====================

  describe('Component Name Extraction', () => {
    it('should extract component name from stack trace', () => {
      const error = new Error('Test error');
      error.stack = `Error: Test error
    at LoginComponent.ngOnInit (http://localhost:4200/main.js:12345)
    at callHook (http://localhost:4200/vendor.js:6789)`;

      handler.handleError(error);

      expect(loggingServiceMock.error).toHaveBeenCalledWith(
        'Unhandled error',
        error,
        expect.objectContaining({
          type: 'javascript_error',
          component: 'LoginComponent'
        })
      );
    });

    it('should return undefined if no component in stack trace', () => {
      const error = new Error('Test error');
      error.stack = `Error: Test error
    at someFunction (http://localhost:4200/main.js:12345)`;

      handler.handleError(error);

      expect(loggingServiceMock.error).toHaveBeenCalledWith(
        'Unhandled error',
        error,
        expect.objectContaining({
          type: 'javascript_error',
          component: undefined
        })
      );
    });

    it('should handle errors without stack trace', () => {
      const error = new Error('Test error');
      delete error.stack;

      handler.handleError(error);

      expect(loggingServiceMock.error).toHaveBeenCalledWith(
        'Unhandled error',
        error,
        expect.objectContaining({
          type: 'javascript_error',
          component: undefined
        })
      );
    });

    it('should extract first component name if multiple in stack', () => {
      const error = new Error('Test error');
      error.stack = `Error: Test error
    at ChildComponent.handleClick (http://localhost:4200/main.js:111)
    at ParentComponent.onButtonClick (http://localhost:4200/main.js:222)`;

      handler.handleError(error);

      expect(loggingServiceMock.error).toHaveBeenCalledWith(
        'Unhandled error',
        error,
        expect.objectContaining({
          component: 'ChildComponent'
        })
      );
    });
  });

  // ==================== NGZONE INTEGRATION ====================

  describe('NgZone Integration', () => {
    it('should run error processing in Angular zone', () => {
      const ngZone = TestBed.inject(NgZone);
      const runSpy = jest.spyOn(ngZone, 'run');

      const error = new Error('Zone test');
      handler.handleError(error);

      expect(runSpy).toHaveBeenCalled();
    });
  });

  // ==================== PROMISE REJECTION HANDLING ====================

  describe('Promise Rejection Handling', () => {
    it('should handle PromiseRejectionEvent', () => {
      // Create a mock PromiseRejectionEvent using our polyfill
      const mockPromiseRejection = new (globalThis as any).PromiseRejectionEvent('unhandledrejection', {
        promise: Promise.resolve(),
        reason: 'Test rejection'
      });

      handler.handleError(mockPromiseRejection as any);

      expect(loggingServiceMock.error).toHaveBeenCalledWith(
        'Unhandled promise rejection',
        mockPromiseRejection,
        expect.objectContaining({
          type: 'unhandled_rejection'
        })
      );
    });
  });
});
