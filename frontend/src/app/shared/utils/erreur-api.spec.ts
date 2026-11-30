import { messageErreurApi } from './erreur-api';

describe('messageErreurApi', () => {
  it('lit detail, error ou les messages par champ', () => {
    expect(messageErreurApi({ error: { detail: 'Refusé.' } })).toBe('Refusé.');
    expect(messageErreurApi({ error: { error: 'Interdit.' } })).toBe('Interdit.');
    expect(messageErreurApi({ error: { scores: ['Seuils incohérents.'], nom: ['Requis.'] } }))
      .toBe('Seuils incohérents. Requis.');
    expect(messageErreurApi({ error: 'Texte brut' })).toBe('Texte brut');
  });

  it('ignore l\'identifiant de corrélation et rend null sans message', () => {
    expect(messageErreurApi({ error: { correlation_id: 'abc' } })).toBeNull();
    expect(messageErreurApi(new Error('réseau'))).toBeNull();
    expect(messageErreurApi(null)).toBeNull();
  });
});

describe('messageErreur (#860)', () => {
  const { HttpErrorResponse } = jest.requireActual('@angular/common/http');
  const { messageErreur } = jest.requireActual('./erreur-api');

  it('montre le motif de l\'API, jamais le texte technique d\'Angular', () => {
    const err = new HttpErrorResponse({ status: 400, url: '/api/plans/operations/12/',
      error: { nom_indicateur: ['Ce champ est obligatoire.'] } });
    expect(err.message).toContain('Http failure');
    expect(messageErreur(err, 'Erreur de mise à jour')).toBe('Ce champ est obligatoire.');
  });

  it('se replie sur le texte traduit sans motif (coupure, page HTML d\'un proxy)', () => {
    expect(messageErreur(new HttpErrorResponse({ status: 0 }), 'Repli')).toBe('Repli');
    expect(messageErreur(new HttpErrorResponse({ status: 502, error: '<html>Bad gateway</html>' }), 'Repli'))
      .toBe('Repli');
  });

  it('garde le message d\'une erreur déjà mise en forme par un service', () => {
    expect(messageErreur(new Error('Vous n\'avez pas les droits.'), 'Repli')).toBe('Vous n\'avez pas les droits.');
    expect(messageErreur(undefined, 'Repli')).toBe('Repli');
  });
});
