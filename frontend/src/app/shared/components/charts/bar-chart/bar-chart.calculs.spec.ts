import { TestBed } from '@angular/core/testing';
import { BarChartComponent } from './bar-chart.component';

/** #870 — Graphique en barres : graduations de l'axe Y et empilement. */
describe('BarChartComponent — calculs (#870)', () => {
  function graphique(data: any[], mode: 'simple' | 'stacked' | 'grouped' = 'stacked', extra: Partial<BarChartComponent> = {}) {
    const c = TestBed.runInInjectionContext(() => new BarChartComponent());
    Object.assign(c, { data, mode, ...extra });
    c.ngOnChanges();
    return c.vm!;
  }
  const seg = (value: number) => ({ value, color: '#025359' });
  /** Ordonnée du haut d'un rectangle (« M x y … »). */
  const haut = (d: string) => Number(d.split(' ')[1].split('a')[0].split('h')[0]);

  it('axe Y : maximum arrondi à une graduation propre, graduations régulières', () => {
    const vm = graphique([{ label: 'A', segments: [seg(23)] }], 'simple');
    expect(vm.grid.map((g) => g.label)).toEqual(['0', '5', '10', '15', '20', '25']);
    // du bas vers le haut, à pas constant
    const pas = vm.grid.map((g, i) => (i ? vm.grid[i - 1].y - g.y : 0)).slice(1);
    expect(new Set(pas.map((p) => p.toFixed(6))).size).toBe(1);
  });

  it('axe Y : petits nombres, graduations décimales au format français', () => {
    const vm = graphique([{ label: 'A', segments: [seg(0.7)] }], 'simple');
    expect(vm.grid.map((g) => g.label)).toEqual(['0', '0,2', '0,4', '0,6', '0,8', '1']);
  });

  it('sans valeur : axe 0 à 5, rien à dessiner', () => {
    const vm = graphique([{ label: 'A', segments: [seg(0)] }]);
    expect(vm.grid.at(-1)!.label).toBe('5');
    expect(vm.hasData).toBe(false);
  });

  it('empilé : le maximum est la somme des segments positifs, le sommet touche la graduation haute', () => {
    const vm = graphique([
      { label: '2024', segments: [seg(3), seg(0), seg(2)] },
      { label: '2025', segments: [seg(1), seg(-4)] },          // négatif ignoré en empilé
    ]);
    expect(vm.grid.at(-1)!.label).toBe('5');
    const [col2024, col2025] = vm.columns;
    expect(col2024.rects.length).toBe(2);                         // segment nul ignoré
    const plotTop = vm.grid.at(-1)!.y;
    // 3 + 2 = 5 : en haut de l'axe (le tracé du segment du haut, arrondi,
    // commence au rayon de l'arrondi, 4 px sous le sommet).
    expect(haut(col2024.rects[1].d) - 4).toBeCloseTo(plotTop, 6)
    expect(haut(col2024.rects[0].d)).toBeGreaterThan(haut(col2024.rects[1].d));
    expect(col2025.rects.length).toBe(1);
  });

  it('groupé : une barre par série, valeur absolue', () => {
    const vm = graphique([{ label: 'A', segments: [seg(4), seg(-2)] }], 'grouped');
    expect(vm.columns[0].rects.length).toBe(2);
    expect(vm.grid.at(-1)!.label).toBe('5');
  });

  it('maximum imposé (maxY) : respecté et arrondi', () => {
    const vm = graphique([{ label: 'A', segments: [seg(2)] }], 'simple', { maxY: 100 });
    expect(vm.grid.at(-1)!.label).toBe('100');
  });
});
