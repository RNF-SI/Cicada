import { readFileSync } from 'fs';
import { join } from 'path';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { TranslateModule } from '@ngx-translate/core';
import { of, throwError } from 'rxjs';

import { InventairesListComponent } from './inventaires-list.component';
import { InventaireService } from '../../../core/services/inventaire.service';
import { AdminService } from '../../../core/services/admin.service';
import * as telechargement from '../../../shared/utils/chart-image-export';

/**
 * #828 — « Générer » télécharge l'export Excel de la liste, avec les filtres
 * et la recherche affichés (sans la pagination).
 */
describe('InventairesListComponent — « Générer » (#828)', () => {
  let exporter: jest.Mock;
  let telecharger: jest.SpyInstance;

  async function creer() {
    exporter = jest.fn().mockReturnValue(of(new Blob(['xlsx'])));
    telecharger = jest.spyOn(telechargement, 'downloadBlob').mockImplementation(() => undefined);
    await TestBed.configureTestingModule({
      imports: [InventairesListComponent, NoopAnimationsModule, TranslateModule.forRoot()],
      providers: [
        provideRouter([]),
        { provide: InventaireService, useValue: {
          getInventaires: jest.fn().mockReturnValue(of({ results: [], pagination: { count: 0 } })),
          exporterInventaires: exporter,
        } },
        { provide: AdminService, useValue: {
          getNomenclaturesByType: jest.fn().mockReturnValue(of([])),
          getSites: jest.fn().mockReturnValue(of({ results: [] })),
        } },
      ],
    }).compileComponents();
    const fixture = TestBed.createComponent(InventairesListComponent);
    fixture.detectChanges();
    return fixture.componentInstance;
  }

  afterEach(() => jest.restoreAllMocks());

  it('le bouton appelle generer()', () => {
    const gabarit = readFileSync(join(__dirname, 'inventaires-list.component.html'), 'utf8');
    expect(gabarit).toMatch(/class="btn-generate"[^>]*\(click\)="generer\(\)"|\(click\)="generer\(\)"[^>]*class="btn-generate"/);
  });

  it('exporte avec les filtres et la recherche affichés, sans pagination', async () => {
    const c = await creer();
    c.searchQuery.set('limicoles');
    c.filters.statut.set([3]);
    c.generer();
    expect(exporter).toHaveBeenCalledWith(expect.objectContaining({ search: 'limicoles', id_statut: 3 }));
    const filtres = exporter.mock.calls[0][0];
    expect(filtres.page).toBeUndefined();
    expect(filtres.page_size).toBeUndefined();
    expect(telecharger).toHaveBeenCalledWith(expect.stringMatching(/^inventaires-suivis-.*\.xlsx$/), expect.any(Blob));
    expect(c.generation()).toBe(false);
  });

  it('signale un échec sans rester bloqué', async () => {
    const c = await creer();
    exporter.mockReturnValue(throwError(() => new Error('500')));
    c.generer();
    expect(telecharger).not.toHaveBeenCalled();
    expect(c.generation()).toBe(false);
    expect(c.errorMessage()).toBeTruthy();
  });
});
