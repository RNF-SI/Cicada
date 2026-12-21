import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { MatDialog } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';
import { TranslateLoader, TranslateModule, TranslateService, TranslationObject } from '@ngx-translate/core';
import { Observable, of } from 'rxjs';

import { AdminService } from '../../../core/services/admin.service';
import { ModuleService } from '../../../core/services/module.service';
import { ValidationService } from '../../../core/services/validation.service';
import {
  CatalogModule,
  DockerLocalImage,
  Module,
  ModuleCatalogResponse,
} from '../../../core/models/module.model';
import { AdminModulesComponent } from './admin-modules.component';

class FakeTranslateLoader implements TranslateLoader {
  getTranslation(): Observable<TranslationObject> {
    return of({
      admin: {
        modules: {
          docker: {
            actions: {
              updateAvailable: 'Mise à jour disponible',
              upToDate: 'À jour',
            },
          },
        },
      },
    });
  }
}

const INSTALLED_MODULE: Module = {
  id: 10,
  code: 'zonages_reglementaires',
  name: 'Zonages réglementaires',
  icon: 'fi-rr-layers',
  color: 'primary',
  route: '/modules/zonages_reglementaires',
  requires_access: true,
  access_mode: 'resource',
  display_order: 10,
  module_type: 'docker',
  image_source: 'ghcr',
  image_ref: 'ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.2',
  container_status: 'running',
  container_port: 8080,
  module_version: '0.3.2',
};

const CATALOG_ENTRY_UP_TO_DATE: CatalogModule = {
  code: 'zonages_reglementaires',
  name: 'Zonages réglementaires',
  description: 'Module ZPF',
  version: '0.3.2',
  official: true,
  category: 'reglementation',
  category_label: 'Réglementation',
  maintainer: 'RNF-SI',
  license: 'GPL-3.0',
  min_cicada_version: '0.1.0',
  repository_url: 'https://github.com/RNF-SI/cicada-module-zonage-reglementaire',
  release_url: 'https://github.com/RNF-SI/cicada-module-zonage-reglementaire/releases/tag/v0.3.2',
  image_ref: 'ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.2',
  registry_prefix: 'ghcr.io/rnf-si/',
  registry_trusted: true,
  icon: 'fi-rr-layers',
  color: 'primary',
  port: 8080,
  requires_access: true,
  access_mode: 'resource',
  database: 'postgres',
  storage: 'volume',
  memory: '512M',
  cpus: '1.0',
  installed: true,
  installed_module_id: 10,
  installed_version: '0.3.2',
  installed_image_ref: 'ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.2',
  update_available: false,
};

describe('AdminModulesComponent (détection de mise à jour)', () => {
  let moduleServiceMock: {
    getDockerStatus: jest.Mock;
    getLocalDockerImages: jest.Mock;
    getModuleCatalog: jest.Mock;
    getAllModules: jest.Mock;
    getModulesRequiringAccess: jest.Mock;
    updateDockerModule: jest.Mock;
    refreshAccessibleModules: jest.Mock;
  };
  let dialogMock: { open: jest.Mock };

  function buildCatalogResponse(modules: CatalogModule[]): ModuleCatalogResponse {
    return {
      enabled: true,
      catalog_url: 'https://rnf-si.github.io/cicada-catalogue-modules/catalog.json',
      categories: [{ id: 'reglementation', label: 'Réglementation' }],
      modules,
    };
  }

  beforeEach(async () => {
    moduleServiceMock = {
      getDockerStatus: jest.fn().mockReturnValue(
        of({
          available: true,
          docker_version: '27.0',
          api_version: '1.46',
          message: 'OK',
        })
      ),
      getLocalDockerImages: jest.fn().mockReturnValue(of([])),
      getModuleCatalog: jest
        .fn()
        .mockReturnValue(of(buildCatalogResponse([CATALOG_ENTRY_UP_TO_DATE]))),
      getAllModules: jest.fn().mockReturnValue(of([INSTALLED_MODULE])),
      getModulesRequiringAccess: jest.fn().mockReturnValue(of([])),
      updateDockerModule: jest.fn().mockReturnValue(
        of({
          ...INSTALLED_MODULE,
          module_version: '0.3.3',
          image_ref: 'ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.3',
        })
      ),
      refreshAccessibleModules: jest.fn(),
    };

    dialogMock = {
      open: jest.fn().mockReturnValue({ afterClosed: () => of(true) }),
    };

    await TestBed.configureTestingModule({
      imports: [
        AdminModulesComponent,
        TranslateModule.forRoot({
          loader: { provide: TranslateLoader, useClass: FakeTranslateLoader },
        }),
      ],
      providers: [
        provideRouter([]),
        { provide: ModuleService, useValue: moduleServiceMock },
        {
          provide: AdminService,
          useValue: { getUsers: jest.fn().mockReturnValue(of({ results: [], next: null })) },
        },
        {
          provide: ValidationService,
          useValue: { getValidationRequests: jest.fn().mockReturnValue(of({ results: [] })) },
        },
        { provide: MatSnackBar, useValue: { open: jest.fn() } },
      ],
    })
      .overrideProvider(MatDialog, { useValue: dialogMock })
      .compileComponents();

    TestBed.inject(TranslateService).use('fr');
  });

  it('affiche « À jour » lorsqu’aucune mise à jour n’est disponible', () => {
    const fixture = TestBed.createComponent(AdminModulesComponent);
    fixture.detectChanges();

    const comp = fixture.componentInstance;
    expect(comp.miseAJourDisponible(INSTALLED_MODULE)).toBeNull();

    const text = (fixture.nativeElement as HTMLElement).textContent || '';
    expect(text).toContain('À jour');
    expect(text).not.toContain('Mise à jour disponible');
  });

  it('affiche « Mise à jour disponible » et utilise la nouvelle image du catalogue au clic', () => {
    moduleServiceMock.getModuleCatalog.mockReturnValue(
      of(
        buildCatalogResponse([
          {
            ...CATALOG_ENTRY_UP_TO_DATE,
            version: '0.3.3',
            image_ref: 'ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.3',
            update_available: true,
          },
        ])
      )
    );

    const fixture = TestBed.createComponent(AdminModulesComponent);
    fixture.detectChanges();

    const comp = fixture.componentInstance;
    const maj = comp.miseAJourDisponible(INSTALLED_MODULE);
    expect(maj).toEqual({
      version: '0.3.3',
      image_ref: 'ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.3',
      pull: true,
    });

    const text = (fixture.nativeElement as HTMLElement).textContent || '';
    expect(text).toContain('Mise à jour disponible');

    comp.mettreAJour(INSTALLED_MODULE);
    expect(dialogMock.open).toHaveBeenCalled();
    expect(moduleServiceMock.updateDockerModule).toHaveBeenCalledWith(10, {
      image_ref: 'ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.3',
      pull: true,
    });
  });

  it('détecte aussi une image locale plus récente lorsque le catalogue est hors-ligne', () => {
    const localNewer: DockerLocalImage = {
      image_ref: 'ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.4',
      has_cicada_labels: true,
      code: 'zonages_reglementaires',
      name: 'Zonages réglementaires',
      description: '',
      version: '0.3.4',
      icon: 'fi-rr-layers',
      color: 'primary',
      port: 8080,
      requires_access: true,
      in_use: false,
    };
    moduleServiceMock.getModuleCatalog.mockReturnValue(of(buildCatalogResponse([])));
    moduleServiceMock.getLocalDockerImages.mockReturnValue(of([localNewer]));

    const fixture = TestBed.createComponent(AdminModulesComponent);
    fixture.detectChanges();

    expect(fixture.componentInstance.miseAJourDisponible(INSTALLED_MODULE)).toEqual({
      version: '0.3.4',
      image_ref: 'ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.4',
      pull: false,
    });
  });
});
