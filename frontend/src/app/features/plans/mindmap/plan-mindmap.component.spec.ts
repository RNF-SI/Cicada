import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { ActivatedRoute } from '@angular/router';
import { provideRouter } from '@angular/router';
import { TranslateModule } from '@ngx-translate/core';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';

import { PlanMindmapComponent } from './plan-mindmap.component';
import { MindmapNode } from '../../../core/models/mindmap.model';

/**
 * #591 — Tableau d'arborescence : libellés, palette par colonne, alignement
 * (l'état actuel occupe deux colonnes) et suppression de la légende.
 */
describe('PlanMindmapComponent (#591)', () => {
  let fixture: ComponentFixture<PlanMindmapComponent>;
  let component: PlanMindmapComponent;

  const node = (entityType: string, branche?: 'etat' | 'pression'): MindmapNode =>
    ({ name: 'x', entityType, branche } as MindmapNode);

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [PlanMindmapComponent, TranslateModule.forRoot(), NoopAnimationsModule],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        provideRouter([]),
        {
          provide: ActivatedRoute,
          useValue: { snapshot: { paramMap: new Map<string, string>() } },
        },
      ],
    }).compileComponents();

    fixture = TestBed.createComponent(PlanMindmapComponent);
    component = fixture.componentInstance;
  });

  describe('libellés', () => {
    it('nomme « Action » et non « Opération » (item 1)', () => {
      expect(component.getEntityLabelKey(node('operation')))
        .toBe('plans.mindmap.entities.operation');
    });

    it('distingue indicateur d\'état et indicateur de pression', () => {
      expect(component.getEntityLabelKey(node('indicateur', 'etat')))
        .toBe('plans.mindmap.entities.indicateur');
      expect(component.getEntityLabelKey(node('indicateur', 'pression')))
        .toBe('plans.mindmap.entities.indicateur_pression');
    });

    it('retourne une chaîne vide pour un nœud absent', () => {
      expect(component.getEntityLabelKey(null)).toBe('');
    });
  });

  describe('palette par colonne (item 3)', () => {
    const cases: [string, 'etat' | 'pression' | undefined, string, string][] = [
      ['enjeu', undefined, '#025359', '#ffffff'],
      ['etat_enjeu', undefined, '#C0E3CF', '#025359'],
      ['olt', undefined, '#F5B399', '#025359'],
      ['niveau_exigence', undefined, '#F5B399', '#025359'],
      ['indicateur', 'etat', '#F8CAB8', '#025359'],
      ['metrique', 'etat', '#F8CAB8', '#025359'],
      ['facteur', undefined, '#C0E3CF', '#025359'],
      ['pression', undefined, '#C0E3CF', '#025359'],
      ['oo', undefined, '#FEC180', '#025359'],
      ['resultat_attendu', undefined, '#FEC180', '#025359'],
      ['indicateur', 'pression', '#FED4A6', '#025359'],
      ['metrique', 'pression', '#FED4A6', '#025359'],
      ['operation', undefined, '#B74D5D', '#ffffff'],
    ];

    it.each(cases)('%s (%s) → fond %s / texte %s', (type, branche, bg, fg) => {
      const n = node(type, branche);
      expect(component.getEntityColor(n)).toBe(bg);
      expect(component.getTextColor(n)).toBe(fg);
    });

    it('retombe sur un calcul de luminance hors tableau principal', () => {
      // mesure = #746F6E (foncé) → texte blanc, aucune couleur imposée.
      expect(component.getTextColor(node('mesure'))).toBe('#ffffff');
    });
  });

  describe('alignement (item 2)', () => {
    it('fait occuper deux colonnes à l\'état actuel', () => {
      expect(component.getSpan(node('etat_enjeu'))).toBe(2);
    });

    it('laisse une seule colonne aux autres types', () => {
      for (const t of ['enjeu', 'facteur', 'pression', 'olt', 'indicateur', 'operation']) {
        expect(component.getSpan(node(t))).toBe(1);
      }
    });

    it('aligne la colonne Action des deux branches d\'un enjeu', () => {
      // Branche état : enjeu → état actuel (2 col.) → OLT → NE → ind. → métrique → action
      // Branche pression : enjeu → facteur → pression → OO → RA → ind. → métrique → action
      const chain = (types: [string, ('etat' | 'pression')?][]): MindmapNode => {
        let leaf: MindmapNode | undefined;
        for (let i = types.length - 1; i >= 0; i--) {
          const [t, b] = types[i];
          const n = node(t, b);
          if (leaf) n.children = [leaf];
          leaf = n;
        }
        return leaf!;
      };

      const brancheEtat = chain([
        ['etat_enjeu'], ['olt'], ['niveau_exigence'],
        ['indicateur', 'etat'], ['metrique', 'etat'], ['operation'],
      ]);
      const brancheReponse = chain([
        ['facteur'], ['pression'], ['oo'], ['resultat_attendu'],
        ['indicateur', 'pression'], ['metrique', 'pression'], ['operation'],
      ]);

      const columns = (n: MindmapNode) => component['subtreeColumns'](n);
      expect(columns(brancheEtat)).toBe(7);
      expect(columns(brancheReponse)).toBe(7);
    });
  });

  describe('OO rattaché directement à un FCR, sans facteur ni pression (#931)', () => {
    const arbre = (): { racine: MindmapNode; fcr: MindmapNode; oo: MindmapNode } => {
      const oo: MindmapNode = {
        name: 'OO du FCR', entityType: 'oo', id: 7,
        children: [{
          name: 'RA', entityType: 'resultat_attendu', id: 8,
          children: [{
            name: 'Indicateur', entityType: 'indicateur', branche: 'pression', id: 9,
            children: [{
              name: 'Métrique', entityType: 'metrique', branche: 'pression', id: 10,
              children: [{ name: 'Action', entityType: 'operation', id: 11 }],
            }],
          }],
        }],
      };
      const fcr: MindmapNode = {
        name: 'Gouvernance', entityType: 'fcr', id: 1, slug: 'gouvernance',
        children: [{ name: 'État', entityType: 'etat_enjeu', id: 1, children: [] }, oo],
      };
      return { racine: { name: 'Plan', entityType: 'plan', id: 1, children: [fcr] }, fcr, oo };
    };

    const charger = (racine: MindmapNode, inverse?: MindmapNode): void => {
      component.treeData.set(racine);
      component.inverseTreeData.set(inverse ?? { name: 'Plan', entityType: 'plan', children: [] });
      component['buildParentMap'](racine);
      if (inverse) component['buildParentMap'](inverse);
      component.loading.set(false);
    };

    it('décale l\'OO de deux colonnes, sous la colonne des OO', () => {
      const { racine, fcr, oo } = arbre();
      charger(racine);
      expect(component.getOffset(oo)).toBe(2);
      expect(component.getOffset(fcr)).toBe(0);
      expect(component.getOffset(oo.children![0])).toBe(0);
    });

    it('termine la branche sur la colonne Action, comme les autres', () => {
      const { racine, fcr } = arbre();
      charger(racine);
      // FCR + (2 colonnes vides + OO + RA + indicateur + métrique + action)
      expect(component['subtreeColumns'](fcr)).toBe(8);
    });

    it('ne décale pas un OO rangé sous une pression', () => {
      const oo: MindmapNode = { name: 'OO', entityType: 'oo', id: 3 };
      const racine: MindmapNode = {
        name: 'Plan', entityType: 'plan', children: [{
          name: 'Enjeu', entityType: 'enjeu', id: 1, children: [{
            name: 'Facteur', entityType: 'facteur', id: 1, children: [{
              name: 'Pression', entityType: 'pression', id: 2, children: [oo],
            }],
          }],
        }],
      };
      charger(racine);
      expect(component.getOffset(oo)).toBe(0);
    });

    it('ne décale plus l\'OO sur lequel on a zoomé', () => {
      const { racine, oo } = arbre();
      charger(racine);
      component.focusNode.set(oo);
      expect(component.getOffset(oo)).toBe(0);
    });

    it('vue par actions : le FCR reste dans la colonne des enjeux', () => {
      const fcr: MindmapNode = { name: 'Gouvernance', entityType: 'fcr', id: 1 };
      const inverse: MindmapNode = {
        name: 'Plan', entityType: 'plan', children: [{
          name: 'Action', entityType: 'operation', id: 11, children: [{
            name: 'OO du FCR', entityType: 'oo', id: 7, children: [fcr],
          }],
        }],
      };
      charger({ name: 'Plan', entityType: 'plan', children: [] }, inverse);
      expect(component.getOffset(fcr)).toBe(2);
    });

    it('affiche l\'emplacement vide avant la case de l\'OO', () => {
      const { racine } = arbre();
      charger(racine);
      fixture.detectChanges();
      const lignes: HTMLElement[] = Array.from(fixture.nativeElement.querySelectorAll('.tree-row'));
      const ligneOo = lignes.find(l => l.querySelector(':scope > .tree-cell .cell-name')?.textContent === 'OO du FCR');
      expect(ligneOo).toBeTruthy();
      const vide = ligneOo!.querySelector(':scope > .tree-gap') as HTMLElement;
      expect(vide).toBeTruthy();
      expect(vide.style.getPropertyValue('--cell-span')).toBe('2');
      expect(vide.getAttribute('aria-hidden')).toBe('true');
      expect(fixture.nativeElement.querySelectorAll('.tree-gap').length).toBe(1);
    });
  });

  // #948 — OO rattaché à plusieurs pressions : l'OO une fois, ses couples
  // facteur / pression répétés à sa gauche.
  describe('OO rattaché à plusieurs pressions (#948)', () => {
    const lien = (i: number) => ({
      facteur: { name: `Facteur ${i}`, entityType: 'facteur', id: i } as MindmapNode,
      pression: { name: `Pression ${i}`, entityType: 'pression', id: 10 + i } as MindmapNode,
    });
    const oo: MindmapNode = {
      name: 'F.1', entityType: 'oo', id: 7,
      children: [{ name: 'RA', entityType: 'resultat_attendu', id: 8, children: [] }],
    };
    const groupe = { name: 'F.1', entityType: 'liens_oo', id: 7, liens: [lien(1), lien(2), lien(3)], children: [oo] } as MindmapNode;
    const enjeu: MindmapNode = { name: 'Forêt', entityType: 'enjeu', id: 1, slug: 'foret', children: [groupe] };
    const racine: MindmapNode = { name: 'Plan', entityType: 'plan', id: 1, children: [enjeu] };

    beforeEach(() => {
      component.treeData.set(racine);
      component.inverseTreeData.set({ name: 'Plan', entityType: 'plan', children: [] });
      component['buildParentMap'](racine);
      component.loading.set(false);
      fixture.detectChanges();
    });

    it('affiche l\'OO une seule fois et ses trois couples facteur / pression', () => {
      const noms = (Array.from(fixture.nativeElement.querySelectorAll('.cell-name')) as HTMLElement[])
        .map(e => e.textContent?.trim());
      expect(noms.filter(n => n === 'F.1')).toHaveLength(1);
      expect(fixture.nativeElement.querySelectorAll('[data-testid="mindmap-lien-facteur"]')).toHaveLength(3);
      expect(fixture.nativeElement.querySelectorAll('[data-testid="mindmap-lien-pression"]')).toHaveLength(3);
    });

    it('garde l\'OO dans sa colonne, et le double-clic d\'un facteur remonte à l\'enjeu', () => {
      expect(component.getOffset(oo)).toBe(0);
      // Enjeu + 2 colonnes (facteur, pression) + OO + RA
      expect(component['subtreeColumns'](enjeu)).toBe(5);
      expect(component['parentMap'].get(groupe.liens![0].facteur)).toBe(groupe);
    });
  });

  describe('légende (item 4)', () => {
    it('n\'expose plus de légende', () => {
      expect((component as unknown as Record<string, unknown>)['legendItems']).toBeUndefined();
    });
  });
});
