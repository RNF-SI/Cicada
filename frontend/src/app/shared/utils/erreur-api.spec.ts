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
