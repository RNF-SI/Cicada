import { TestBed } from '@angular/core/testing';
import { MatDialog, MatDialogRef } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';
import { TranslateLoader, TranslateModule, TranslationObject } from '@ngx-translate/core';
import { Observable, of } from 'rxjs';

import {
  CatalogModule,
  Module,
  ModuleCatalogResponse,
} from '../../../core/models/module.model';
import { ModuleService } from '../../../core/services/module.service';
import { AllowedRegistriesDialogComponent } from './allowed-registries-dialog.component';
import { DockerModulesPanelComponent } from './docker-modules-panel.component';

class FakeTranslateLoader implements TranslateLoader {
  getTranslation(): Observable<TranslationObject> {
    return of({});
  }
}

const SAMPLE_CATALOG_MODULE: CatalogModule = {
  code: 'zonages_reglementaires',
  name: 'Zonages réglementaires',
  description: 'Module ZPF / LIFE Biodiv',
  version: '0.3.0',
  official: true,
  category: 'reglementation',
  category_label: 'Réglementation',
  maintainer: 'RNF-SI',
  license: 'GPL-3.0',
  min_cicada_version: '0.1.0',
  highlights: ['Standard ZPF'],
  repository_url: 'https://github.com/RNF-SI/cicada-module-zonage-reglementaire',
  release_url: 'https://github.com/RNF-SI/cicada-module-zonage-reglementaire/releases/tag/v0.3.0',
  image_ref: 'ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.0',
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
  installed: false,
  installed_module_id: null,
  installed_version: '',
  installed_image_ref: '',
  update_available: false,
};

const CREATED_MODULE: Module = {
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
  image_ref: 'ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.0',
  container_status: 'running',
  module_version: '0.3.0',
};

describe('DockerModulesPanelComponent (Catalogue GHCR 1-clic)', () => {
  let moduleServiceMock: {
    getModuleCatalog: jest.Mock;
    getAllowedRegistries: jest.Mock;
    addAllowedRegistry: jest.Mock;
    removeAllowedRegistry: jest.Mock;
    installDockerModule: jest.Mock;
    updateDockerModule: jest.Mock;
    inspectLocalDockerImage: jest.Mock;
    deleteLocalDockerImage: jest.Mock;
    refreshAccessibleModules: jest.Mock;
  };
  let dialogMock: { open: jest.Mock };

  beforeEach(async () => {
    const catalogResp: ModuleCatalogResponse = {
      enabled: true,
      catalog_url: 'https://rnf-si.github.io/cicada-catalogue-modules/catalog.json',
      generated_at: '2026-12-21T10:00:00Z',
      categories: [{ id: 'reglementation', label: 'Réglementation' }],
      modules: [SAMPLE_CATALOG_MODULE],
    };

    moduleServiceMock = {
      getModuleCatalog: jest.fn().mockReturnValue(of(catalogResp)),
      getAllowedRegistries: jest.fn().mockReturnValue(
        of({
          locked: false,
          system_registries: ['ghcr.io/rnf-si/'],
          extra_registries: [],
          effective_registries: ['ghcr.io/rnf-si/'],
        })
      ),
      addAllowedRegistry: jest.fn().mockReturnValue(
        of({
          locked: false,
          system_registries: ['ghcr.io/rnf-si/'],
          extra_registries: ['ghcr.io/reseau-cen/'],
          effective_registries: ['ghcr.io/rnf-si/', 'ghcr.io/reseau-cen/'],
        })
      ),
      removeAllowedRegistry: jest.fn().mockReturnValue(
        of({
          locked: false,
          system_registries: ['ghcr.io/rnf-si/'],
          extra_registries: [],
          effective_registries: ['ghcr.io/rnf-si/'],
        })
      ),
      installDockerModule: jest.fn().mockReturnValue(of(CREATED_MODULE)),
      updateDockerModule: jest.fn().mockReturnValue(of(CREATED_MODULE)),
      inspectLocalDockerImage: jest.fn(),
      deleteLocalDockerImage: jest.fn().mockReturnValue(of(void 0)),
      refreshAccessibleModules: jest.fn(),
    };

    dialogMock = {
      open: jest.fn().mockReturnValue({ afterClosed: () => of(true) }),
    };

    await TestBed.configureTestingModule({
      imports: [
        DockerModulesPanelComponent,
        TranslateModule.forRoot({
          loader: { provide: TranslateLoader, useClass: FakeTranslateLoader },
        }),
      ],
      providers: [
        { provide: ModuleService, useValue: moduleServiceMock },
        { provide: MatSnackBar, useValue: { open: jest.fn() } },
      ],
    })
      .overrideProvider(MatDialog, { useValue: dialogMock })
      .compileComponents();
  });

  it('ouvre l’onglet Catalogue (GHCR) par défaut et charge les modules du catalogue', () => {
    const fixture = TestBed.createComponent(DockerModulesPanelComponent);
    fixture.componentInstance.dockerStatus = {
      available: true,
      docker_version: '27.0',
      api_version: '1.46',
      message: 'OK',
    };
    fixture.detectChanges();

    expect(fixture.componentInstance.selectedSource()).toBe('ghcr');
    expect(moduleServiceMock.getModuleCatalog).toHaveBeenCalledWith(false);
    expect(fixture.componentInstance.filteredCatalogModules().length).toBe(1);
    expect(fixture.componentInstance.filteredCatalogModules()[0].code).toBe('zonages_reglementaires');
  });

  it('installe en un clic depuis le catalogue sans saisie manuelle', () => {
    const fixture = TestBed.createComponent(DockerModulesPanelComponent);
    const comp = fixture.componentInstance;
    comp.dockerStatus = {
      available: true,
      docker_version: '27.0',
      api_version: '1.46',
      message: 'OK',
    };
    fixture.detectChanges();

    let emitted: Module | undefined;
    comp.moduleInstalled.subscribe((m) => (emitted = m));

    comp.installerDepuisCatalogue(SAMPLE_CATALOG_MODULE);

    expect(moduleServiceMock.installDockerModule).toHaveBeenCalledWith({
      image_source: 'ghcr',
      image_ref: 'ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.0',
      auto_start: true,
    });
    expect(moduleServiceMock.refreshAccessibleModules).toHaveBeenCalled();
    expect(emitted).toEqual(CREATED_MODULE);
  });

  it('met à jour en un clic un module installé ayant une version plus récente au catalogue', () => {
    const fixture = TestBed.createComponent(DockerModulesPanelComponent);
    const comp = fixture.componentInstance;
    comp.dockerStatus = {
      available: true,
      docker_version: '27.0',
      api_version: '1.46',
      message: 'OK',
    };
    fixture.detectChanges();

    let updatedEmitted: Module | undefined;
    comp.moduleUpdated.subscribe((m) => (updatedEmitted = m));

    comp.mettreAJourDepuisCatalogue({
      ...SAMPLE_CATALOG_MODULE,
      installed: true,
      installed_module_id: 10,
      installed_version: '0.2.0',
      update_available: true,
    });

    expect(dialogMock.open).toHaveBeenCalled();
    expect(moduleServiceMock.updateDockerModule).toHaveBeenCalledWith(10, {
      image_ref: 'ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.0',
      pull: true,
    });
    expect(updatedEmitted).toEqual(CREATED_MODULE);
  });

  it('autorise l’installation depuis l’onglet Registre personnalisé / URL sans saisie manuelle des métadonnées', () => {
    const fixture = TestBed.createComponent(DockerModulesPanelComponent);
    const comp = fixture.componentInstance;
    comp.dockerStatus = {
      available: true,
      docker_version: '27.0',
      api_version: '1.46',
      allowed_registries: ['ghcr.io/rnf-si/', 'registry.cen.fr/cicada/'],
      message: 'OK',
    };
    fixture.detectChanges();

    comp.choisirSource('url');
    comp.imageRef = 'https://registry.cen.fr/cicada/mon-module:1.0.0';
    expect(comp.formulaireValide()).toBe(true);

    comp.installerModule();
    expect(moduleServiceMock.installDockerModule).toHaveBeenCalledWith({
      image_source: 'url',
      image_ref: 'https://registry.cen.fr/cicada/mon-module:1.0.0',
      auto_start: true,
    });
  });

  it('demande confirmation puis autorise l’organisation avant d’installer un module externe du catalogue', () => {
    const fixture = TestBed.createComponent(DockerModulesPanelComponent);
    const comp = fixture.componentInstance;
    comp.dockerStatus = {
      available: true,
      docker_version: '27.0',
      api_version: '1.46',
      message: 'OK',
    };
    fixture.detectChanges();

    comp.installerDepuisCatalogue({
      ...SAMPLE_CATALOG_MODULE,
      code: 'suivi_flore',
      name: 'Suivi Flore CEN',
      image_ref: 'ghcr.io/reseau-cen/cicada-module-flore:1.0.0',
      registry_prefix: 'ghcr.io/reseau-cen/',
      registry_trusted: false,
    });

    expect(dialogMock.open).toHaveBeenCalled();
    expect(moduleServiceMock.addAllowedRegistry).toHaveBeenCalledWith('ghcr.io/reseau-cen/');
    expect(moduleServiceMock.installDockerModule).toHaveBeenCalledWith({
      image_source: 'ghcr',
      image_ref: 'ghcr.io/reseau-cen/cicada-module-flore:1.0.0',
      auto_start: true,
    });
  });

  it('AllowedRegistriesDialogComponent permet d’ajouter et supprimer une organisation autorisée', () => {
    const closeSpy = jest.fn();
    TestBed.overrideProvider(MatDialogRef, { useValue: { close: closeSpy } });

    const fixture = TestBed.createComponent(AllowedRegistriesDialogComponent);
    const comp = fixture.componentInstance;
    fixture.detectChanges();

    expect(moduleServiceMock.getAllowedRegistries).toHaveBeenCalled();

    comp.newRegistryInput = 'reseau-cen';
    comp.ajouter();
    expect(dialogMock.open).toHaveBeenCalled();
    expect(moduleServiceMock.addAllowedRegistry).toHaveBeenCalledWith('reseau-cen');
    expect(comp.state()?.extra_registries).toContain('ghcr.io/reseau-cen/');

    comp.retirer('ghcr.io/reseau-cen/');
    expect(moduleServiceMock.removeAllowedRegistry).toHaveBeenCalledWith('ghcr.io/reseau-cen/');

    comp.fermer();
    expect(closeSpy).toHaveBeenCalledWith(true);
  });

  it('permet de choisir une version précise du catalogue pour installer ou changer de version', () => {
    const fixture = TestBed.createComponent(DockerModulesPanelComponent);
    const comp = fixture.componentInstance;
    comp.dockerStatus = {
      available: true,
      docker_version: '27.0',
      api_version: '1.46',
      message: 'OK',
    };
    fixture.detectChanges();

    const modMultiVersion: CatalogModule = {
      ...SAMPLE_CATALOG_MODULE,
      version: '0.3.2',
      image_ref: 'ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.2',
      releases: [
        {
          version: '0.3.2',
          tag: 'v0.3.2',
          image_ref: 'ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.2',
        },
        {
          version: '0.3.1',
          tag: 'v0.3.1',
          image_ref: 'ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.1',
        },
        {
          version: '0.3.0',
          tag: 'v0.3.0',
          image_ref: 'ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.0',
        },
      ],
    };

    comp.choisirVersionCatalogue(modMultiVersion, '0.3.1');
    expect(comp.versionSelectionnee(modMultiVersion).version).toBe('0.3.1');

    comp.installerDepuisCatalogue(modMultiVersion);
    expect(moduleServiceMock.installDockerModule).toHaveBeenCalledWith({
      image_source: 'ghcr',
      image_ref: 'ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.1',
      auto_start: true,
    });

    // Bascule d'un module déjà installé en 0.3.2 vers la version choisie 0.3.0
    const modInstalle: CatalogModule = {
      ...modMultiVersion,
      installed: true,
      installed_module_id: 10,
      installed_version: '0.3.2',
      installed_image_ref: 'ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.2',
      update_available: false,
    };
    comp.choisirVersionCatalogue(modInstalle, '0.3.0');
    expect(comp.estVersionInstallee(modInstalle, comp.versionSelectionnee(modInstalle))).toBe(false);
    expect(comp.estMiseAJourVers(modInstalle, comp.versionSelectionnee(modInstalle))).toBe(false);

    comp.mettreAJourDepuisCatalogue(modInstalle);
    expect(moduleServiceMock.updateDockerModule).toHaveBeenCalledWith(10, {
      image_ref: 'ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.0',
      pull: true,
    });
  });

  it('supprime une image locale inutilisée après confirmation et bloque la suppression d’une image active', () => {
    const fixture = TestBed.createComponent(DockerModulesPanelComponent);
    const comp = fixture.componentInstance;
    comp.dockerStatus = {
      available: true,
      docker_version: '27.0',
      api_version: '1.46',
      message: 'OK',
    };
    fixture.detectChanges();

    let changedCount = 0;
    comp.localImagesChanged.subscribe(() => (changedCount += 1));

    // Image en cours d'utilisation : aucune suppression déclenchée
    comp.supprimerImageLocale({
      image_ref: 'ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.2',
      has_cicada_labels: true,
      code: 'zonages_reglementaires',
      name: 'Zonages réglementaires',
      description: '',
      version: '0.3.2',
      icon: 'fi-rr-layers',
      color: 'primary',
      port: 8080,
      requires_access: true,
      in_use: true,
    });
    expect(moduleServiceMock.deleteLocalDockerImage).not.toHaveBeenCalled();

    // Image locale inutilisée : confirmation + suppression + émission localImagesChanged
    comp.imageRef = 'ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.0';
    comp.supprimerImageLocale({
      image_ref: 'ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.0',
      has_cicada_labels: true,
      code: 'zonages_reglementaires',
      name: 'Zonages réglementaires',
      description: '',
      version: '0.3.0',
      icon: 'fi-rr-layers',
      color: 'primary',
      port: 8080,
      requires_access: true,
      in_use: false,
    });

    expect(dialogMock.open).toHaveBeenCalled();
    expect(moduleServiceMock.deleteLocalDockerImage).toHaveBeenCalledWith(
      'ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.0'
    );
    expect(comp.imageRef).toBe('');
    expect(changedCount).toBe(1);
  });
});
