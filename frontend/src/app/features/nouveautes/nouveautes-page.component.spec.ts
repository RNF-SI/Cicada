import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { Component } from '@angular/core';
import { provideRouter } from '@angular/router';
import { TranslateLoader, TranslateModule } from '@ngx-translate/core';
import { of } from 'rxjs';

import { Nouveautes, URL_NOUVEAUTES } from '../../core/services/nouveautes.service';
import { HeaderComponent } from '../../shared/components/header/header.component';
import { NouveautesPageComponent } from './nouveautes-page.component';

const fr = require('../../../assets/i18n/fr.json');

class FrLoader implements TranslateLoader {
  getTranslation() {
    return of(fr);
  }
}

@Component({ selector: 'app-header', standalone: true, template: '' })
class FauxHeader {}

const ETAT: Nouveautes = {
  version_en_service: '1.0.8',
  a_voir: true,
  versions: [
    { version: '1.0.8', resume: null, lien: 'https://github.com/RNF-SI/Cicada/releases/tag/v1.0.8' },
    { version: '1.0.7', resume: '- Archiver un site\n- Pressions <b>propres</b>',
      lien: 'https://github.com/RNF-SI/Cicada/releases/tag/v1.0.7' },
  ],
};

/** #974 — page « Nouveautés » : dernières versions installées, la plus récente en tête. */
describe('NouveautesPageComponent (#974)', () => {
  let fixture: ComponentFixture<NouveautesPageComponent>;
  let http: HttpTestingController;
  let page: HTMLElement;

  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [NouveautesPageComponent,
        TranslateModule.forRoot({ loader: { provide: TranslateLoader, useClass: FrLoader }, fallbackLang: 'fr' })],
      providers: [provideHttpClient(), provideHttpClientTesting(), provideRouter([])],
    });
    TestBed.overrideComponent(NouveautesPageComponent, {
      remove: { imports: [HeaderComponent] }, add: { imports: [FauxHeader] },
    });
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(NouveautesPageComponent);
    fixture.detectChanges();
    http.expectOne(URL_NOUVEAUTES).flush(ETAT);
    fixture.detectChanges();
    page = fixture.nativeElement;
  });

  it('une section par version, la version en service en tête ; sans résumé : la phrase type', () => {
    const sections = Array.from(page.querySelectorAll('[data-testid="nouveautes-version"]'));
    expect(sections.map(s => s.querySelector('h2')!.textContent!.trim().split(/\s+/).slice(0, 2).join(' ')))
      .toEqual(['Version 1.0.8', 'Version 1.0.7']);
    expect(sections[0].textContent).toContain('version en service');
    expect(sections[0].querySelector('[data-testid="nouveautes-resume"]')!.textContent)
      .toContain('Corrections et améliorations de stabilité.');
  });

  it('résumé en liste, HTML saisi échappé ; lien vers les notes détaillées', () => {
    const section = page.querySelectorAll('[data-testid="nouveautes-version"]')[1];
    const items = Array.from(section.querySelectorAll('li')).map(li => li.textContent);
    expect(items).toEqual(['Archiver un site', 'Pressions <b>propres</b>']);
    expect(section.querySelector('b')).toBeNull();
    expect(section.querySelector('[data-testid="nouveautes-lien"]')!.getAttribute('href'))
      .toBe('https://github.com/RNF-SI/Cicada/releases/tag/v1.0.7');
  });

  it('ouvrir la page vaut lecture : le bandeau ne revient pas', () => {
    const vues = http.expectOne(`${URL_NOUVEAUTES}vues/`);
    expect(vues.request.method).toBe('POST');
    vues.flush(null, { status: 204, statusText: 'No Content' });
    http.verify();
  });
});
