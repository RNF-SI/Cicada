import { of } from 'rxjs';
import { toutesLesPages } from './toutes-les-pages';

describe('toutesLesPages (#840)', () => {
  it('au-delà d\'une page, charge les suivantes au lieu de tronquer', () => {
    const charger = jest.fn(({ page, page_size }: { page: number; page_size: number }) => {
      const debut = (page - 1) * page_size;
      const results = Array.from({ length: Math.max(0, Math.min(page_size, 1203 - debut)) }, (_, i) => debut + i);
      return of({ results, pagination: { count: 1203, total_pages: Math.ceil(1203 / page_size) } });
    });
    let recu: any;
    toutesLesPages(charger, { scope: 'mine' }, 500).subscribe((r) => (recu = r));
    expect(recu.results.length).toBe(1203);
    expect(recu.results[1202]).toBe(1202);
    expect(charger).toHaveBeenCalledTimes(3);
    expect(charger).toHaveBeenCalledWith({ scope: 'mine', page: 3, page_size: 500 });
  });

  it('une seule page : un seul appel, format DRF accepté', () => {
    const charger = jest.fn(() => of({ results: [1, 2], count: 2 }));
    let recu: any;
    toutesLesPages(charger).subscribe((r) => (recu = r));
    expect(charger).toHaveBeenCalledTimes(1);
    expect(recu.count).toBe(2);
  });
});
