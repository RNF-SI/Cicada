import { ComponentFixture, TestBed } from '@angular/core/testing';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { TranslateModule } from '@ngx-translate/core';

import { PressrefComplementairesComponent } from './pressref-complementaires.component';

/** #929 — codes PressRef complémentaires d'une pression. */
describe('PressrefComplementairesComponent', () => {
  let fixture: ComponentFixture<PressrefComplementairesComponent>;
  let component: PressrefComplementairesComponent;
  const opt = (id: number, code: string) =>
    ({ id_nomenclature: id, cd_nomenclature: code, label: `Pression ${code}`, mnemonique: code }) as any;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [PressrefComplementairesComponent, TranslateModule.forRoot(), NoopAnimationsModule],
    }).compileComponents();
    fixture = TestBed.createComponent(PressrefComplementairesComponent);
    component = fixture.componentInstance;
    fixture.componentRef.setInput('options', [opt(1, '1.1'), opt(2, '1.2'), opt(3, '2.1')]);
    fixture.componentRef.setInput('principalId', 1);
    fixture.detectChanges();
  });

  const proposes = () => component.groupes().flatMap((g) => g.options.map((o) => o.id_nomenclature));

  it('ne propose ni le code principal ni les codes déjà choisis', () => {
    component.selection.set([3]);
    expect(proposes()).toEqual([2]);
  });

  it('ajoute puis retire un code', () => {
    const champ = document.createElement('input');
    champ.value = '1.2';
    component.ajouter({ option: { value: opt(2, '1.2') } } as any, champ);
    expect(component.selection()).toEqual([2]);
    expect(champ.value).toBe('');
    fixture.detectChanges();
    expect(fixture.nativeElement.querySelector('[data-testid=pressref-complementaires]').textContent)
      .toContain('1.2');
    component.retirer(2);
    expect(component.selection()).toEqual([]);
  });
});
