import { ComponentFixture, TestBed } from '@angular/core/testing';
import { TranslateLoader, TranslateModule, TranslateService } from '@ngx-translate/core';
import { of } from 'rxjs';

import { ChampsAdditionnelsFormComponent } from './champs-additionnels-form.component';
import { ChampAdditionnel, TypeChamp, ValeursChamps } from '../../../core/models/champ-additionnel.model';

class FakeLoader implements TranslateLoader {
  getTranslation() {
    return of({
      champsAdditionnels: {
        nonRenseigne: '—', oui: 'Oui', non: 'Non',
        erreurs: { requis: 'Obligatoire', lien: 'Adresse invalide' },
      },
    });
  }
}

function champ(code: string, type_champ: TypeChamp = 'texte', plus: Partial<ChampAdditionnel> = {}): ChampAdditionnel {
  return {
    id: 1, code, emplacement: 'plan', libelle: `Libellé ${code}`, aide: '', type_champ, choix: [],
    obligatoire: false, ordre: 0, actif: true, repris_nouvelle_version: true, api_publique: false,
    modifiable_plan_valide: false, nb_valeurs: 0, ...plus,
  };
}

describe('ChampsAdditionnelsFormComponent', () => {
  let fixture: ComponentFixture<ChampsAdditionnelsFormComponent>;
  let component: ChampsAdditionnelsFormComponent;

  async function creer(definitions: ChampAdditionnel[], valeurs: ValeursChamps | null = null): Promise<void> {
    await TestBed.configureTestingModule({
      imports: [
        ChampsAdditionnelsFormComponent,
        TranslateModule.forRoot({ loader: { provide: TranslateLoader, useClass: FakeLoader } }),
      ],
    }).compileComponents();
    TestBed.inject(TranslateService).use('fr');
    fixture = TestBed.createComponent(ChampsAdditionnelsFormComponent);
    component = fixture.componentInstance;
    fixture.componentRef.setInput('definitions', definitions);
    fixture.componentRef.setInput('valeurs', valeurs);
    fixture.detectChanges();
  }

  const saisie = (code: string) => fixture.nativeElement.querySelector(`[data-testid="champ-${code}"]`);
  function saisir(code: string, valeur: string, evenement = 'input'): void {
    const element = saisie(code);
    element.value = valeur;
    element.dispatchEvent(new Event(evenement));
    fixture.detectChanges();
  }

  it('sans définition, n’affiche rien', async () => {
    await creer([]);
    expect(fixture.nativeElement.querySelector('[data-testid="champs-additionnels"]')).toBeNull();
    expect(component.valide()).toBe(true);
    expect(component.valeursSaisies()).toEqual({});
  });

  it('dessine un champ de saisie par type', async () => {
    await creer([
      champ('t'), champ('tl', 'texte_long'), champ('n', 'nombre'), champ('d', 'date'),
      champ('b', 'booleen'), champ('l', 'liste', { choix: [{ code: 'a', libelle: 'Archivé' }] }), champ('u', 'lien'),
    ]);
    expect(saisie('t').type).toBe('text');
    expect(saisie('tl').tagName).toBe('TEXTAREA');
    expect(saisie('n').type).toBe('number');
    expect(saisie('d').type).toBe('date');
    expect(saisie('u').type).toBe('url');
    expect(saisie('b').tagName).toBe('SELECT');
    expect(Array.from(saisie('l').options as HTMLOptionElement[]).map(o => o.textContent!.trim())).toEqual(['—', 'Archivé']);
  });

  it('reprend les valeurs enregistrées', async () => {
    await creer(
      [champ('t'), champ('n', 'nombre'), champ('b', 'booleen'), champ('l', 'liste', { choix: [{ code: 'a', libelle: 'A' }] })],
      { t: 'DG-42', n: 12.5, b: false, l: 'a' },
    );
    expect(saisie('t').value).toBe('DG-42');
    expect(saisie('n').value).toBe('12.5');
    // « Non » est une réponse enregistrée, pas un champ vide.
    expect(saisie('b').value).toBe('non');
    expect(saisie('l').value).toBe('a');
  });

  it('envoie chaque valeur dans son type, et null pour un champ vidé', async () => {
    await creer(
      [champ('t'), champ('n', 'nombre'), champ('b', 'booleen'), champ('d', 'date'), champ('vide')],
      { vide: 'ancienne valeur' },
    );
    saisir('t', '  DG-42 ');
    saisir('n', '12.5');
    saisir('b', 'oui', 'change');
    saisir('d', '2026-11-26');
    saisir('vide', '');
    expect(component.valeursSaisies()).toEqual({ t: 'DG-42', n: 12.5, b: true, d: '2026-11-26', vide: null });
  });

  it('un champ obligatoire vide bloque et affiche son erreur', async () => {
    await creer([champ('t', 'texte', { obligatoire: true })]);
    expect(component.valide()).toBe(false);
    fixture.detectChanges();
    expect(fixture.nativeElement.textContent).toContain('Obligatoire');
    saisir('t', 'x');
    expect(component.valide()).toBe(true);
  });

  it('un lien doit commencer par http(s)', async () => {
    await creer([champ('u', 'lien')]);
    saisir('u', 'ged.example');
    expect(component.valide()).toBe(false);
    fixture.detectChanges();
    expect(fixture.nativeElement.textContent).toContain('Adresse invalide');
    saisir('u', 'https://ged.example/42');
    expect(component.valide()).toBe(true);
  });

  it('affiche l’erreur du serveur, jusqu’à ce que le champ soit corrigé', async () => {
    await creer([champ('n', 'nombre')]);
    fixture.componentRef.setInput('erreurs', { n: 'Nombre attendu.' });
    fixture.detectChanges();
    expect(fixture.nativeElement.textContent).toContain('Nombre attendu.');
    saisir('n', '12');
    expect(fixture.nativeElement.textContent).not.toContain('Nombre attendu.');
  });

  it('une saisie en cours n’est pas perdue quand les définitions arrivent après', async () => {
    await creer([champ('t')]);
    saisir('t', 'en cours');
    fixture.componentRef.setInput('definitions', [champ('t'), champ('autre')]);
    fixture.detectChanges();
    expect(saisie('t').value).toBe('en cours');
    expect(saisie('autre')).not.toBeNull();
  });
});
